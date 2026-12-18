"""Storyboard approval gate, scene edits, animatic preview and the web API."""

import json
import threading
import time

import httpx

from shorts import history, pipeline, storyboard
from shorts.run import Run
from test_pipeline_e2e import make_ctx, new_run

FAST = dict(review_enabled="false", image_qa_enabled="false", llm_mock_scenes=2)


def test_gate_stops_before_motion_until_approved(tmp_path):
    ctx = make_ctx(tmp_path, storyboard_approval="true", **FAST)
    run = new_run(ctx)
    status = pipeline.execute(ctx, [run])
    assert status[run.id].startswith("waiting")
    assert run.stage("approve").status == "waiting" and run.is_done("images")
    assert not (run.path / "clips").exists() and not run.final_video.exists()
    assert storyboard.state(run) == "waiting"

    assert pipeline.execute(ctx, [run])[run.id].startswith("waiting")  # resume alone doesn't pass the gate
    storyboard.approve(run)
    assert pipeline.execute(ctx, [run])[run.id] == "ok"
    assert run.final_video.exists() and storyboard.state(run) == "done"


def test_gate_is_automatic_when_disabled(tmp_path):
    ctx = make_ctx(tmp_path, **FAST)
    run = new_run(ctx)
    assert pipeline.execute(ctx, [run])[run.id] == "ok"
    assert run.stage("approve").notes["by"] == "auto"


def test_reroll_pick_and_motion_choice(tmp_path):
    ctx = make_ctx(tmp_path, storyboard_approval="true", **FAST)
    run = new_run(ctx)
    pipeline.execute(ctx, [run])
    first = (run.path / "images" / "scene_01.png").read_bytes()

    storyboard.reroll(ctx, run, 0, prompt="a red lighthouse on a cliff at dawn", seed=123)
    assert run.script().scenes[0].image_prompt == "a red lighthouse on a cliff at dawn"
    (cand,) = storyboard.candidates(run, 0)
    assert cand.read_bytes() == first  # the old image is kept as a candidate
    assert (run.path / "images" / "scene_01.png").read_bytes() != first

    storyboard.pick(run, 0, cand.name)
    assert (run.path / "images" / "scene_01.png").read_bytes() == first
    assert len(storyboard.candidates(run, 0)) == 1  # the re-rolled one became the candidate

    storyboard.set_motion(run, 1, "still")
    storyboard.approve(run)
    assert pipeline.execute(ctx, [run])[run.id] == "ok"
    used = run.stage("motion").notes["providers"]
    assert used["1"].startswith("mock") and used["2"].startswith("kenburns")


def test_editing_after_approval_needs_a_new_approval(tmp_path):
    ctx = make_ctx(tmp_path, storyboard_approval="true", **FAST)
    run = new_run(ctx)
    pipeline.execute(ctx, [run])
    storyboard.approve(run)
    pipeline.execute(ctx, [run])
    storyboard.reroll(ctx, run, 1)
    assert not run.is_done("approve") and not run.is_done("assemble")
    assert storyboard.state(run) == "waiting"  # back at the gate, not a draft
    assert pipeline.execute(ctx, [run])[run.id].startswith("waiting")  # and resume still stops there
    assert not (run.path / "clips" / "scene_02.mp4").exists() and (run.path / "clips" / "scene_01.mp4").exists()


def test_preview_and_reject(tmp_path):
    ctx = make_ctx(tmp_path, storyboard_approval="true", **FAST)
    run = new_run(ctx)
    pipeline.execute(ctx, [run])
    out = storyboard.build_preview(ctx, run)
    assert out == storyboard.preview_path(run) and out.exists() and not run.final_video.exists()
    s = storyboard.summary(run)
    assert s["preview"] == "preview/preview.mp4" and len(s["scenes"]) == 2 and s["scenes"][0]["audio"]

    storyboard.reject(ctx, run, "boring hook")
    assert storyboard.state(run) == "rejected"
    e = history.load(ctx.app).get(run.id)
    assert e.status == "rejected" and e.log[-1].note == "boring hook"


def _env_file(tmp_path, **extra) -> str:
    ctx = make_ctx(tmp_path, **extra)  # builds music/sfx assets
    keys = {k: v for k, v in ctx.env.values.items() if k.isupper() and not k.startswith(("PATH", "HOME"))}
    p = tmp_path / "test.env"
    p.write_text("".join(f"{k}={v}\n" for k, v in keys.items() if k in {
        "LLM_PROVIDER", "TTS_PROVIDER", "ALIGN_PROVIDER", "IMAGE_PROVIDER", "MOTION_PROVIDER", "MOTION_FALLBACK",
        "LLM_MOCK_SCENES", "VIDEO_WIDTH", "VIDEO_HEIGHT", "IMAGE_WIDTH", "IMAGE_HEIGHT", "RUNS_DIR", "IDEAS_DIR",
        "MUSIC_DIR", "SFX_DIR", "CAPTION_FONT_SIZE", "SEED", "HISTORY_FILE", "STORYBOARD_APPROVAL",
        "REVIEW_ENABLED", "IMAGE_QA_ENABLED"}))
    return str(p)


def test_web_api(tmp_path, monkeypatch):
    from shorts.storyboard_server import serve

    for k in ("STYLE_PROFILE", "STYLE_PROMPT"):
        monkeypatch.delenv(k, raising=False)
    ctx = make_ctx(tmp_path, storyboard_approval="true", **FAST)
    run = new_run(ctx)
    pipeline.execute(ctx, [run])
    httpd = serve("127.0.0.1", 0, _env_file(tmp_path, storyboard_approval="true", **FAST))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        c = httpx.Client(base_url=base, timeout=30)
        assert "Storyboard" in c.get("/").text
        (listed,) = c.get("/api/runs").json()
        assert listed["id"] == run.id and listed["state"] == "waiting"
        d = c.get(f"/api/run/{run.id}").json()
        assert d["scenes"][0]["image"] == "images/scene_01.png"
        img = c.get(f"/files/{run.id}/images/scene_01.png")
        assert img.status_code == 200 and img.headers["content-type"] == "image/png"
        part = c.get(f"/files/{run.id}/images/scene_01.png", headers={"Range": "bytes=0-9"})
        assert part.status_code == 206 and len(part.content) == 10
        assert c.get(f"/files/{run.id}/../../test.env").status_code == 404  # no escaping the run folder

        job = c.post(f"/api/run/{run.id}/scene/1/reroll", json={"prompt": "a lighthouse"}).json()
        for _ in range(100):
            j = next(x for x in c.get("/api/jobs").json() if x["id"] == job["id"])
            if j["status"] in ("done", "failed"):
                break
            time.sleep(0.1)
        assert j["status"] == "done", j
        assert c.get(f"/api/run/{run.id}").json()["scenes"][0]["image_prompt"] == "a lighthouse"

        assert c.post(f"/api/run/{run.id}/scene/2/motion", json={"mode": "still"}).json() == {"ok": True}
        assert c.post(f"/api/run/{run.id}/scene/9/reroll", json={}).status_code == 400
        # a video render must be confirmed (an old page's click meant for Re-roll started H3 takes, 2026-12-09)
        assert c.post(f"/api/run/{run.id}/scene/1/clip", json={}).status_code == 409
        from shorts.comfy.client import ComfyClient

        stopped = []
        ComfyClient.interrupt, orig = (lambda self: stopped.append(1)), ComfyClient.interrupt
        try:  # Stop render on a take whose early preview looks wrong
            assert c.post(f"/api/run/{run.id}/stop_render", json={}).json() == {"ok": True} and stopped
        finally:
            ComfyClient.interrupt = orig
        assert c.post(f"/api/run/{run.id}/approve", json={"render": False}).json() == {"ok": True}
        r = Run.open(run.path)
        assert r.is_done("approve") and r.stage("approve").notes["motion"] == {"2": "still"}
        assert json.loads((run.path / "script.json").read_text())["scenes"][0]["image_prompt"] == "a lighthouse"
    finally:
        httpd.shutdown()


def test_several_candidates_per_scene(tmp_path):
    ctx = make_ctx(tmp_path, storyboard_approval="true", image_candidates=3, **FAST)
    run = new_run(ctx)
    pipeline.execute(ctx, [run])
    for i in range(2):
        assert len(storyboard.candidates(run, i)) == 2  # 3 made: one is the scene image, two kept to pick from


def test_candidates_with_image_check_keep_the_best(tmp_path):
    ctx = make_ctx(tmp_path, storyboard_approval="true", image_candidates=2, image_qa_enabled="true",
                   review_enabled="false", llm_mock_scenes=1)
    run = new_run(ctx)
    pipeline.execute(ctx, [run])
    tries = run.stage("images").notes["qa"]["1"]
    assert [t["try"] for t in tries] == [1, 2] and all("score" in t for t in tries)
    assert len(storyboard.candidates(run, 0)) == 1


def test_edit_narration_revoices_one_scene(tmp_path):
    ctx = make_ctx(tmp_path, storyboard_approval="true", **FAST)
    run = new_run(ctx)
    pipeline.execute(ctx, [run])
    before = run.timings()
    other = (run.path / "audio" / "scene_01.wav").stat().st_mtime_ns
    storyboard.edit_narration(ctx, run, 1, "A much longer second scene that now says something entirely different "
                                           "and takes noticeably more time to read aloud.")
    after = run.timings()
    assert run.script().scenes[1].narration.startswith("A much longer")
    assert after[1].duration > before[1].duration and after[0].duration == before[0].duration
    assert (run.path / "audio" / "scene_01.wav").stat().st_mtime_ns == other  # untouched scene not re-voiced
    words = json.loads((run.path / "words.json").read_text())
    assert any(w["word"] == "entirely" for w in words)
    notes = run.stage("review").notes
    assert notes["edited_scenes"] == [2] and notes["stale"] is True
    storyboard.approve(run)
    assert pipeline.execute(ctx, [run])[run.id] == "ok"


def test_recheck_facts_appends_a_round(tmp_path):
    ctx = make_ctx(tmp_path, storyboard_approval="true", image_qa_enabled="false", llm_mock_scenes=2)
    run = new_run(ctx)
    pipeline.execute(ctx, [run])
    n = len(json.loads((run.path / "review.json").read_text()))
    storyboard.edit_narration(ctx, run, 0, "An edited first scene.")
    assert storyboard.summary(run)["review"]["stale"] is True
    res = storyboard.recheck_facts(ctx, run)
    rounds = json.loads((run.path / "review.json").read_text())
    assert len(rounds) == n + 1 and rounds[-1]["recheck"] and res["score"] == 8
    s = storyboard.summary(run)["review"]
    assert s["stale"] is False and s["round"] == rounds[-1]["round"]


def test_show_in_folder_and_download(tmp_path, monkeypatch):
    from shorts import storyboard_server
    from shorts.storyboard_server import serve

    for k in ("STYLE_PROFILE", "STYLE_PROMPT"):
        monkeypatch.delenv(k, raising=False)
    shown = []
    monkeypatch.setattr(storyboard_server, "reveal", lambda p: shown.append(p))
    ctx = make_ctx(tmp_path, **FAST)
    run = new_run(ctx)
    pipeline.execute(ctx, [run])
    httpd = serve("127.0.0.1", 0, _env_file(tmp_path, **FAST))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        c = httpx.Client(base_url=f"http://127.0.0.1:{httpd.server_address[1]}", timeout=30)
        assert c.post(f"/api/run/{run.id}/reveal", json={"file": "final.mp4"}).json() == {"ok": True}
        assert shown == [run.final_video.resolve()]
        opened = []
        monkeypatch.setattr(storyboard_server, "open_folder", lambda p: opened.append(p))
        assert c.post(f"/api/run/{run.id}/reveal", json={"folder": True}).json() == {"ok": True}
        assert opened == [run.path] and shown == [run.final_video.resolve()]
        assert c.post(f"/api/run/{run.id}/reveal", json={"file": "../../test.env"}).status_code == 404
        r = c.get(f"/files/{run.id}/final.mp4?download=1")
        assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
        # from another machine (not loopback) the folder can't be opened
        code, _ = httpd.storyboard.handle("POST", ["run", run.id, "reveal"], {"file": "final.mp4"}, local=False)
        assert code == 403
    finally:
        httpd.shutdown()


def test_screenshot_saves_a_full_size_frame(tmp_path):
    import pytest
    from PIL import Image

    from shorts.storyboard_server import Storyboard

    ctx = make_ctx(tmp_path, **FAST)
    run = new_run(ctx)
    pipeline.execute(ctx, [run])
    assert storyboard.sample_name("The Girl on Route 9") == "The-Girl-on-Route-9-sample.png"
    assert storyboard.sample_name("Halloran's Window!") == "Hallorans-Window-sample.png"
    first = storyboard.screenshot(run, "final.mp4", 0.5)
    assert first.parent == run.path and first.name.endswith("-sample.png")
    import subprocess

    from shorts.media.ffmpeg import ffmpeg_bin
    probe = subprocess.run([ffmpeg_bin(), "-i", str(run.final_video)], capture_output=True, text=True).stderr
    w, h = Image.open(first).size
    assert f"{w}x{h}" in probe  # the video's own size, not the page's
    assert storyboard.screenshot(run, "final.mp4", 1.0).name == first.name.replace("-sample.png", "-sample-2.png")
    with pytest.raises(FileNotFoundError):
        storyboard.screenshot(run, "../../x.mp4", 0)
    with pytest.raises(ValueError):
        storyboard.screenshot(run, "final.mp4", 9999)
    sb = Storyboard(env_file=__import__("pathlib").Path(_env_file(tmp_path, **FAST)))
    code, body = sb.handle("POST", ["run", run.id, "screenshot"], {"file": "final.mp4", "t": 0.2})
    assert code == 200 and body["file"].endswith("-sample-3.png")


def test_tags_base_custom_unique_and_api(tmp_path):
    """Run tags (src/shorts/tags.py): the base tag is the video type, custom tags are unique, any can be removed,
    and the API answers them in the run list and the run summary."""
    import pytest

    from shorts import tags
    from shorts.storyboard_server import Storyboard

    ctx = make_ctx(tmp_path, **FAST)
    run = new_run(ctx)
    assert tags.get(run) == ["fact"] and not (run.path / tags.FILE).exists()
    assert tags.add(run, "  Funny   Cats ") == ["fact", "funny cats"]
    assert tags.add(run, "#FUNNY cats") == ["fact", "funny cats"]  # unique
    assert tags.remove(run, "fact") == ["funny cats"]  # the base tag can go too
    assert tags.get(run) == ["funny cats"]
    with pytest.raises(ValueError):
        tags.add(run, "   ")
    run.manifest.kind = "film"
    (run.path / "film.json").write_text(json.dumps({"format": "quick"}))
    assert tags.base_tag(run) == "gag"
    (run.path / "film.json").write_text(json.dumps({"format": "legend"}))
    assert tags.base_tag(run) == "legend"
    run.manifest.kind = "facts"
    (run.path / "film.json").unlink()

    sb = Storyboard(env_file=__import__("pathlib").Path(_env_file(tmp_path, **FAST)))
    code, body = sb.handle("POST", ["run", run.id, "tags"], {"add": "Batch 1"})
    assert code == 200 and body["tags"] == ["funny cats", "batch 1"]
    assert sb.handle("POST", ["run", run.id, "tags"], {"add": ""})[0] == 400
    assert sb.handle("POST", ["run", run.id, "tags"], {"remove": "funny cats"})[1]["tags"] == ["batch 1"]
    assert next(r for r in sb.list_runs() if r["id"] == run.id)["tags"] == ["batch 1"]
    assert storyboard.summary(run)["tags"] == ["batch 1"]


def test_youtube_title_and_description_by_the_rules(tmp_path):
    """docs/YOUTUBE_RULES.md: the draft drops hashtags/quotes/trailing dots from the title, the description gets
    3-5 hashtags (#shorts first, no #50s); the checks name what breaks a rule; edits save to youtube.json."""
    from shorts import youtube
    from shorts.storyboard_server import Storyboard

    ctx = make_ctx(tmp_path, **FAST)
    app = ctx.app
    run = new_run(ctx)
    run.manifest.kind = "film"
    (run.path / "film.json").write_text(json.dumps({
        "format": "quick", "title": "Fascinating. | 1950s lab", "description": "Science requires a closer look. #science #50s",
        "tags": ["1950s", "funny", "lab accident", "science"]}))
    assert youtube.draft_title("gag", "Fascinating. | 1950s lab") == "Fascinating"
    assert youtube.draft_title("legend", "Urban Legends: The Stain") == "The Stain | Urban Legends"
    d = youtube.draft(run, app)
    assert d["title"] == "Fascinating"
    assert d["description"].splitlines()[0] == "Science requires a closer look."
    assert d["description"].splitlines()[-1] == "#shorts #comedy #1950s #retro #labaccident"
    assert "Made with AI tools." not in d["description"] and "MiniMax H3" not in d["description"]  # the upload's AI flag
    noted = app.model_copy(update={"youtube_ai_note": "Made with AI tools."})
    assert "Made with AI tools." in youtube.draft(run, noted)["description"]
    run.manifest.style_profile = "h3"  # H3's licence exemption (2026-12-11): marked as powered by MiniMax H3
    assert "Video powered by MiniMax H3." in youtube.draft(run, app)["description"]
    ok = "What next?\nMade with AI tools.\n#shorts #comedy #1950s"
    assert any("MiniMax H3" in p for p in youtube.description_problems(ok, app, h3=True))
    assert youtube.description_problems(ok + "\nVideo powered by MiniMax H3.", app, h3=True) == []
    run.manifest.style_profile = None

    assert youtube.title_problems("Fascinating", "gag", 50) == []
    bad = youtube.title_problems('"Mothman #trailer #shorts NOT REAL."', "gag", 20)
    assert len(bad) == 5  # too long, hashtags, quotes, dot... and two CAPS words
    assert youtube.title_problems("THEY NEVER BLINK | 1950s Sci-Fi Trailer", "trailer", 50) == []
    probs = youtube.description_problems("Nice. #50s #shorts", app)
    assert any("#shorts should be the first" in p for p in probs) and any("#50s" in p for p in probs)
    assert any("question" in p for p in probs) and not any("AI" in p for p in probs)
    assert any("AI" in p for p in youtube.description_problems("Nice. #50s #shorts", noted))
    assert youtube.description_problems("What next?\nMade with AI tools.\n#shorts #comedy #1950s", app) == []

    sb = Storyboard(env_file=__import__("pathlib").Path(_env_file(tmp_path, **FAST)))
    assert sb.handle("GET", ["run", run.id], {})[1]["youtube"]["saved"] is False
    code, y = sb.handle("POST", ["run", run.id, "youtube"], {"title": " Lab coat meets blue foam ", "description": "x"})
    assert code == 200 and y["saved"] and y["title"] == "Lab coat meets blue foam" and y["title_problems"] == []
    assert y["description_problems"]
    assert json.loads((run.path / youtube.FILE).read_text())["title"] == "Lab coat meets blue foam"
    y = sb.handle("POST", ["run", run.id, "youtube"], {"reset": True})[1]
    assert not y["saved"] and y["title"] == "Fascinating" and not (run.path / youtube.FILE).exists()

