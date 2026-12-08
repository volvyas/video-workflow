"""The office page (src/shorts/office.py): desks from manifests, storyboard jobs and the AI box."""
import threading

import httpx

from shorts import office
from shorts.run import StageRecord
from test_pipeline_e2e import make_ctx, new_run


def _run(tmp_path):
    ctx = make_ctx(tmp_path, review_enabled="false", image_qa_enabled="false", llm_mock_scenes=2)
    return new_run(ctx)


def _desk(snap, id):
    return next(d for d in snap["desks"] if d["id"] == id)


def test_stages_put_desks_to_work_and_finished_ones_hand_over(tmp_path):
    run = _run(tmp_path)
    now = 10_000.0
    st = run.manifest.stages
    st["script"] = StageRecord(status="done", started_at=now - 300, finished_at=now - 200)
    st["review"] = StageRecord(status="done", started_at=now - 200, finished_at=now - 100)
    st["cast"] = StageRecord(status="running", started_at=now - 100)
    st["approve"] = StageRecord(status="pending")
    run.save()
    snap = office.snapshot([run], [], now=now)
    assert _desk(snap, "casting")["state"] == "working"
    assert _desk(snap, "casting")["tasks"][0]["since"] == now - 100
    assert _desk(snap, "writer")["state"] == "idle"
    assert office.snapshot([run], [], now=run.manifest.created_at + 60)["runs"][0]["id"] == run.id  # announced
    assert office.snapshot([run], [], now=run.manifest.created_at + office.RECENT_S + 1)["runs"] == []
    assert [(e["from"], e["to"], e["what"]) for e in snap["events"]] == [
        ("writer", "checker", "script"), ("checker", "casting", "review")]
    # the writer's punch line, the fact-checker's rewrites
    st["review"].notes["rounds"] = 3
    (run.path / "film.json").write_text('{"cast": [{"id": "bob", "name": "Bob"}, {"id": "amy", "name": "Amy"}], '
                                        '"shots": [{"speaker": "bob", "line": "[pause 1] Not easy!"}, '
                                        '{"speaker": "narrator", "line": "This winter..."}]}')
    (run.path / "cast").mkdir(exist_ok=True)
    (run.path / "cast" / "bob.png").write_bytes(b"png")
    st["cast"] = StageRecord(status="done", started_at=now - 100, finished_at=now - 95)
    st["music"] = StageRecord(status="done", started_at=now - 95, finished_at=now - 90)
    (run.path / "music.wav").write_bytes(b"wav")
    ev = {e["what"]: e for e in office.snapshot([run], [], now=now)["events"]}
    assert ev["script"]["punch"] == "Not easy!" and ev["review"]["fixes"] == 2
    assert ev["cast"]["portraits"] == [{"id": "bob", "name": "Bob", "file": "cast/bob.png"}]  # amy has no portrait
    assert ev["music"]["music"] == "music.wav"
    # a day later the handoffs are history
    assert office.snapshot([run], [], now=now + office.RECENT_S + 1)["events"] == []


def test_waiting_failed_and_jobs(tmp_path):
    run = _run(tmp_path)
    now = 10_000.0
    run.manifest.stages["approve"] = StageRecord(status="waiting", started_at=now - 50)
    run.manifest.stages["music"] = StageRecord(status="failed", finished_at=now - 10, error="ACE-Step OOM")
    jobs = [{"id": "a", "kind": "reroll", "run": run.id, "status": "running", "scene": 3, "started": now - 5},
            {"id": "b", "kind": "clip", "run": run.id, "status": "queued", "scene": 1},
            {"id": "c", "kind": "cast:hero", "run": run.id, "status": "done", "finished": now - 2}]
    snap = office.snapshot([run], jobs, now=now)
    assert _desk(snap, "director")["state"] == "waiting"
    assert _desk(snap, "composer")["state"] == "failed"
    assert "OOM" in _desk(snap, "composer")["tasks"][0]["error"]
    assert _desk(snap, "painter")["state"] == "working" and _desk(snap, "painter")["tasks"][0]["scene"] == 3
    assert _desk(snap, "camera")["state"] == "idle" and _desk(snap, "camera")["tasks"][0]["state"] == "queued"
    assert snap["events"][-1]["from"] == "casting" and snap["events"][-1]["to"] == "director"


def test_comfy_work_outside_the_pipeline_shows_at_its_desk(tmp_path):
    run = _run(tmp_path)
    assert office.comfy_desk({"LTXVConditioning", "SaveVideo"}) == "camera"
    assert office.comfy_desk({"ChatterboxVC", "LoadAudio"}) == "voice"
    assert office.comfy_desk({"TextEncodeAceStepAudio1.5"}) == "composer"
    assert office.comfy_desk({"UNETLoader", "SaveImage"}) == "painter"
    snap = office.snapshot([run], [], {"comfy_desk": "camera"}, now=10_000.0)
    assert _desk(snap, "camera")["state"] == "working"
    run.manifest.stages["images"] = StageRecord(status="running", started_at=9_000.0)  # the pipeline explains it
    snap = office.snapshot([run], [], {"comfy_desk": "camera"}, now=10_000.0)
    assert _desk(snap, "camera")["state"] == "idle" and _desk(snap, "painter")["state"] == "working"


def test_timeline_for_the_replay(tmp_path):
    run = _run(tmp_path)
    st = run.manifest.stages
    st.clear()
    st["script"] = StageRecord(status="done", started_at=100.0, finished_at=110.0)
    st["approve"] = StageRecord(status="done", started_at=200.0, finished_at=300.0)
    st["motion"] = StageRecord(status="done", started_at=300.0, finished_at=900.0)
    st["assemble"] = StageRecord(status="pending")
    st["voice"] = StageRecord(status="done", started_at=111.0, finished_at=120.0)
    st["align"] = StageRecord(status="done", started_at=120.0, finished_at=121.0)
    t = office.timeline(run)
    assert [(i["stage"], i["desk"], i["next"]) for i in t["items"]] == [
        ("script", "writer", "voice"), ("voice", "voice", None), ("align", "voice", "director"), ("approve", "director", "camera"), ("motion", "camera", None)]


def test_box_probe_answers_quickly_when_the_box_is_off():
    probe = office.BoxProbe("http://127.0.0.1:9", "http://127.0.0.1:9/v1", timeout=0.3)
    b = probe.get()
    assert b["comfy"] == {"online": False} and b["llm"] == {"online": False} and b["comfy_desk"] is None
    assert probe.get() is b  # cached


def test_office_page_and_api(tmp_path, monkeypatch):
    from shorts.storyboard_server import serve
    from test_storyboard import _env_file

    for k in ("STYLE_PROFILE", "STYLE_PROMPT"):
        monkeypatch.delenv(k, raising=False)
    run = _run(tmp_path)
    run.manifest.stages["script"] = StageRecord(status="running", started_at=1.0)
    run.save()
    env = _env_file(tmp_path, review_enabled="false", image_qa_enabled="false", llm_mock_scenes=2)
    with open(env, "a") as f:
        f.write("OFFICE_BOX_PROBE=false\n")
    httpd = serve("127.0.0.1", 0, env)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        c = httpx.Client(base_url=f"http://127.0.0.1:{httpd.server_address[1]}", timeout=30)
        assert "The Office" in c.get("/office").text
        snap = c.get("/api/office").json()
        assert next(d for d in snap["desks"] if d["id"] == "writer")["state"] == "working"
        assert c.get(f"/api/office/timeline/{run.id}").json()["items"][0]["stage"] == "script"
        assert c.get("/api/office/timeline/nope").status_code == 404
    finally:
        httpd.shutdown()


def test_the_finished_film_goes_to_the_director():
    assert office._next_desk({}, "assemble") == "director"
