"""The office video (src/shorts/office_video.py): journal, squeezing the day, the Marionette client."""
import numpy as np
import json
import socket
import threading

from shorts import office_video as ov


def _snap(state="idle", pct=None, events=(), runs=(), desk="camera"):
    task = {"state": state, "run": "r", "stage": "motion", "since": 1.0}
    if pct is not None:
        task["progress"] = {"percent": pct, "eta_s": 99}
    return {"desks": [{"id": desk, "state": state, "tasks": [task] if state != "idle" else []}],
            "events": list(events), "runs": list(runs), "box": {}}


def test_change_key_ignores_ticking_times_and_small_progress():
    a, b = _snap("working", 41), _snap("working", 43)
    b["desks"][0]["tasks"][0]["since"] = 500.0
    b["desks"][0]["tasks"][0]["progress"]["eta_s"] = 5
    assert ov.change_key(a) == ov.change_key(b)
    assert ov.change_key(a) != ov.change_key(_snap("working", 46))  # next 5 % step
    assert ov.change_key(a) != ov.change_key(_snap("idle"))


def test_video_times_squeeze_long_waits_and_leave_time_for_handoffs():
    ev = {"key": "r:script", "from": "writer", "to": "checker"}
    entries = [{"t": 0.0, "snap": _snap("working", desk="painter")},
               {"t": 2.0, "snap": _snap("working", events=[ev], desk="painter")},          # 2 s gap, but a courier walks
               {"t": 3602.0, "snap": _snap("idle", events=[ev], desk="painter")},          # an hour later
               {"t": 3662.0, "snap": _snap("working", 10, events=[ev], desk="painter")},
               {"t": 3722.0, "snap": _snap("working", 15, events=[ev], desk="painter")}]   # only the bar moved
    v = ov.video_times(entries)
    assert v[0] == ov.INTRO
    steps = [b - a for a, b in zip(v, v[1:])]
    assert steps[0] == 2.0                       # short gaps play in real time
    assert steps[1] >= 6.5                       # the handoff plays out
    assert steps[1] < 15                         # an hour is seconds, not minutes
    assert steps[3] < steps[2]                   # progress-only steps pass quickly
    assert ov.video_times(entries, max_seconds=20)[-1] < v[-1]


def test_a_fresh_run_is_announced_at_the_start():
    run = {"id": "r1", "title": "T", "created_at": 1000.0}
    hold, fresh = ov.holds([{"t": 1060.0, "snap": _snap(runs=[run])}, {"t": 1070.0, "snap": _snap(runs=[run])}])
    assert fresh == ["r1"] and hold[0] >= 9
    hold, fresh = ov.holds([{"t": 1000.0 + 3600, "snap": _snap(runs=[run])}])
    assert fresh == []


def test_record_writes_changes_only(tmp_path):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    snaps = iter([_snap("idle"), _snap("idle"), _snap("working", 10), _snap("working", 11)])

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):  # noqa: N802
            body = json.dumps(next(snaps)).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        out = ov.record(f"http://127.0.0.1:{srv.server_address[1]}", tmp_path, every=0.01,
                        out=tmp_path / "j.jsonl", max_polls=4)
    finally:
        srv.shutdown()
    lines = ov.load_journal(out)
    assert [e["snap"]["desks"][0]["state"] for e in lines] == ["idle", "working"]
    assert ov.latest_journal(tmp_path) is None  # the default folder is runs/.office
    (tmp_path / ov.JOURNAL_DIR).mkdir()
    (tmp_path / ov.JOURNAL_DIR / "journal-20261209-1000.jsonl").write_text("")
    assert ov.latest_journal(tmp_path).name == "journal-20261209-1000.jsonl"


def test_marionette_client_frames_messages():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def fake_firefox():
        conn, _ = srv.accept()
        f = conn.makefile("rb")

        def send(obj):
            d = json.dumps(obj).encode()
            conn.sendall(str(len(d)).encode() + b":" + d)

        send({"applicationType": "gecko", "marionetteProtocol": 3})
        for _ in range(2):
            n = b""
            while (c := f.read(1)) != b":":
                n += c
            _, mid, name, params = json.loads(f.read(int(n)))
            if name == "WebDriver:ExecuteScript":
                send([1, mid, None, {"value": params["args"][0] * 2}])
            else:
                send([1, mid, {"error": "unknown command"}, None])
        conn.close()

    threading.Thread(target=fake_firefox, daemon=True).start()
    m = ov.Marionette(port, timeout=5)
    assert m.hello["applicationType"] == "gecko"
    assert m.call("WebDriver:ExecuteScript", {"script": "x", "args": [21]}) == 42
    try:
        m.call("Nope")
        raise AssertionError("expected an error")
    except RuntimeError as e:
        assert "unknown command" in str(e)
    srv.close()


def test_sound_args_place_each_score_at_its_cue(tmp_path):
    (tmp_path / "r1").mkdir()
    (tmp_path / "r1" / "music.mp3").write_bytes(b"x")
    cues = [{"t": 12.5, "run": "r1", "file": "music.mp3", "seconds": 10},
            {"t": 40.0, "run": "r1", "file": "music.mp3", "seconds": 10},
            {"t": 50.0, "run": "gone", "file": "music.mp3"}]          # no such file: skipped
    a = ov.sound_args(cues, tmp_path, length=45.0)
    f = a[a.index("-filter_complex") + 1]
    assert a.count("-i") == 2 and "adelay=12500|12500" in f and "adelay=40000|40000" in f
    assert "amix=inputs=2" in f and "atrim=0:45.00" in f
    assert a[a.index("-t", a.index("-t") + 1) + 1] == "5.00"          # the last one is cut at the video's end
    assert ov.sound_args([{"t": 1, "run": "r1", "file": None}], tmp_path, 10) == []


def test_room_sounds_are_mixed_with_the_score(tmp_path):
    from shorts import office_sounds as snd
    from shorts.media.ffmpeg import ffmpeg_bin

    rng = np.random.default_rng(1)
    for make in (snd.typewriter, snd.pencil, snd.projector, snd.scissors) * 5:  # random starts, some below 0
        x = make(2.0, rng)
        assert len(x) == 2 * snd.SR and 0.5 < np.max(np.abs(x)) <= 0.91
    fast = snd.booth(np.sin(np.arange(snd.SR * 12) / 20.0))
    assert abs(len(fast) / snd.SR - 5.0) < 0.1                   # 11 s of lines in 5 s
    run = tmp_path / "r1" / "audio"
    run.mkdir(parents=True)
    import wave
    with wave.open(str(run / "scene_01.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
        w.writeframes((np.sin(np.arange(24000 * 3) / 9.0) * 8000).astype("<i2").tobytes())
    cues = [{"t": 1.0, "sound": "typewriter", "seconds": 3.0}, {"t": 2.0, "sound": "mumble", "seconds": 2.0},
            {"t": 4.0, "sound": "scissors", "seconds": 0.0}, {"t": 5.0, "sound": "booth", "run": "gone", "seconds": 5}]
    out = snd.track(cues, tmp_path, 8.0, ffmpeg_bin(), tmp_path / "sfx.wav")
    with wave.open(str(out)) as w:
        a = np.frombuffer(w.readframes(w.getnframes()), "<i2")
    assert abs(len(a) / snd.SR - 8.0) < 0.01
    assert np.abs(a[: int(0.9 * snd.SR)]).max() == 0 and np.abs(a[snd.SR: 4 * snd.SR]).max() > 1000
    assert np.abs(a[int(4.2 * snd.SR):]).max() == 0              # nothing after the typing: the booth's run is gone
    assert snd.track([{"t": 1, "sound": "kazoo", "seconds": 2}], tmp_path, 5, ffmpeg_bin(), tmp_path / "x.wav") is None
    a = ov.sound_args([{"t": 1.0, "sound": "pencil", "seconds": 2}], tmp_path, 8.0, sfx=out)
    f = a[a.index("-filter_complex") + 1]
    assert a.count("-i") == 1 and str(out) in a and "amix" not in f   # the room alone; a cue with "sound" has no file


def test_a_finished_film_at_the_end_leaves_time_for_the_editors_walk():
    e = [{"t": 0.0, "snap": {"events": []}}, {"t": 10.0, "snap": {"events": [{"what": "assemble"}]}}]
    assert ov.duration(e, [0.0, 10.0]) >= 10.0 + ov.FINALE
    e[1]["snap"]["events"] = [{"what": "music"}]
    assert ov.duration(e, [0.0, 10.0]) < 10.0 + ov.FINALE


def test_the_shooting_takes_at_most_five_seconds_of_video():
    cam = lambda state, p: {"desks": [{"id": "camera", "state": state, "tasks": [{"progress": p}]}], "events": [], "runs": []}  # noqa: E731
    entries = [{"t": 0.0, "snap": cam("idle", None)}] + [{"t": 60.0 * k, "snap": cam("working", k)} for k in range(1, 30)] \
        + [{"t": 3000.0, "snap": cam("idle", None)}]
    v = ov.video_times(entries)
    assert v[30] - v[2] <= ov.CAMERA_MAX + 1e-6
    entries[15]["snap"] = cam("idle", None)                       # a break between two takes: still one stretch
    v = ov.video_times(entries)
    assert v[30] - v[2] <= ov.CAMERA_MAX + 1e-6


def test_a_new_film_leaves_room_for_the_speech_before_its_script():
    run = {"id": "r2", "title": "New", "created_at": 5.0}
    entries = [{"t": 0.0, "snap": _snap(desk="writer")}, {"t": 5.0, "snap": _snap("working", runs=[run], desk="writer")}]
    v = ov.video_times(entries)
    assert v[1] - v[0] >= ov.ANNOUNCE_LEAD


def test_the_directors_speech_is_heard_all_through(tmp_path):
    from shorts import office_sounds as snd
    from shorts.media.ffmpeg import ffmpeg_bin
    import wave
    (tmp_path / "r1" / "audio").mkdir(parents=True)
    with wave.open(str(tmp_path / "r1" / "audio" / "scene_01.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
        w.writeframes((np.sin(np.arange(24000 * 3) / 7.0) * 8000).astype("<i2").tobytes())
    out = snd.track([{"t": 1.0, "sound": "speech", "seconds": 7.0}], tmp_path, 10.0, ffmpeg_bin(), tmp_path / "s.wav")
    with wave.open(str(out)) as w:
        a = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(float)
    sec = [np.sqrt(np.mean(a[i * snd.SR:(i + 1) * snd.SR] ** 2)) for i in range(10)]
    assert sec[0] == 0 and all(x > 300 for x in sec[2:7]) and sec[9] == 0
