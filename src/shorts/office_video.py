"""A FullHD video of the office at work (the user, 2026-12-08: "capture video of office work when we start these,
fullhd, not for shorts").

Two steps, so no browser has to stay open for the hours a film takes:
1. `record`: polls the storyboard server's /api/office every few seconds and writes each change of the office
   (desks, handoffs, new runs, the AI box) as one JSON line to runs/.office/journal-<time>.jsonl.
2. `render`: plays a journal back in the office page (`/office?video=1`) inside a headless Firefox driven over
   Marionette (Firefox's own remote protocol: plain TCP, no extra packages), steps its clock frame by frame and pipes
   the frames to ffmpeg. Busy moments play close to real speed; long waits (an hour of LTX) are squeezed into a few
   seconds while the wall clock spins.
"""

from __future__ import annotations

import base64
import json
import logging
import math
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Iterator

import httpx

log = logging.getLogger("shorts.office_video")

JOURNAL_DIR = ".office"  # inside the runs folder (not in git: real titles and times)


# ---------------------------------------------------------------- 1. the journal
def change_key(snap: dict[str, Any]) -> str:
    """What makes a snapshot worth a new journal line: desk states and tasks, handoffs, new runs, the AI box.
    Render progress counts in 5 % steps; times that only tick (since, eta) don't count."""
    desks = []
    for d in snap.get("desks", []):
        tasks = []
        for t in d.get("tasks", []):
            pr = (t.get("progress") or {}).get("percent")
            tasks.append([t.get("state"), t.get("run"), t.get("stage"), t.get("scene"), t.get("error"),
                          None if pr is None else int(pr) // 5])
        desks.append([d.get("id"), d.get("state"), tasks])
    box = snap.get("box") or {}
    comfy, llm = box.get("comfy") or {}, box.get("llm") or {}
    return json.dumps([desks, sorted(e.get("key", "") for e in snap.get("events", [])),
                       sorted(r.get("id", "") for r in snap.get("runs", [])),
                       [comfy.get("online"), comfy.get("running"), comfy.get("desks"), llm.get("online"),
                        llm.get("models")]], sort_keys=True)


def record(url: str, runs_dir: Path, every: float = 3.0, out: Path | None = None,
           stop: threading.Event | None = None, max_polls: int | None = None) -> Path:
    """Writes a journal until stopped (Ctrl+C, kill, `stop`, or `max_polls` polls for tests)."""
    out = out or Path(runs_dir) / JOURNAL_DIR / f"journal-{time.strftime('%Y%m%d-%H%M')}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    last, polls = None, 0
    with httpx.Client(timeout=10) as http, open(out, "a", encoding="utf-8") as f:
        while not (stop and stop.is_set()) and (max_polls is None or polls < max_polls):
            polls += 1
            try:
                snap = http.get(f"{url.rstrip('/')}/api/office").json()
            except (httpx.HTTPError, ValueError) as e:
                log.warning("office record: %s", e)
                snap = None
            if snap is not None and (key := change_key(snap)) != last:
                last = key
                f.write(json.dumps({"t": time.time(), "snap": snap}, ensure_ascii=False) + "\n")
                f.flush()
            if stop:
                stop.wait(every)
            elif max_polls is None or polls < max_polls:
                time.sleep(every)
    return out


def load_journal(path: Path, start: float | None = None, end: float | None = None) -> list[dict[str, Any]]:
    out = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            e = json.loads(line)
            if (start is None or e["t"] >= start) and (end is None or e["t"] <= end):
                out.append(e)
    return out


def latest_journal(runs_dir: Path) -> Path | None:
    files = sorted((Path(runs_dir) / JOURNAL_DIR).glob("journal-*.jsonl"))
    return files[-1] if files else None


# ---------------------------------------------------------------- 2. squeezing the day into minutes
INTRO = 4.0  # the title plate
OUTRO = 4.0


FRESH_RUN = 15 * 60  # a run created this long before the journal starts is still announced at the start


def squeeze(gap: float) -> float:
    """Video seconds for `gap` real seconds: the same up to 4 s, then only its logarithm (an hour ~ 13 s, capped)."""
    return gap if gap <= 4 else min(12.0, 4 + math.log2(gap / 4))


def holds(entries: list[dict[str, Any]]) -> tuple[list[float], list[str]]:
    """Per entry, how long its new things take to play out (couriers walking, the director's speech), and the runs
    the director announces at the start."""
    first = entries[0]["snap"] if entries else {}
    fresh = [r["id"] for r in first.get("runs", []) if entries[0]["t"] - r.get("created_at", 0) < FRESH_RUN]
    seen_e = {e.get("key") for e in first.get("events", [])}
    seen_r = {r.get("id") for r in first.get("runs", [])}
    out = [12.0 if fresh else 0.0]  # the title plate, then the walk and the speech
    for e in entries[1:]:
        new_e = [x for x in e["snap"].get("events", []) if x.get("key") not in seen_e]
        new_r = [x for x in e["snap"].get("runs", []) if x.get("id") not in seen_r]
        seen_e.update(x.get("key") for x in new_e)
        seen_r.update(x.get("id") for x in new_r)
        out.append(max(5.0 + 1.5 * min(len(new_e), 4) if new_e else 0.0, 9.0 if new_r else 0.0))
    return out, fresh


def _same_but_progress(a: dict[str, Any], b: dict[str, Any]) -> bool:
    strip = lambda s: change_key({**s, "desks": [{**d, "tasks": [{**t, "progress": None} for t in d.get("tasks", [])]}  # noqa: E731
                                                for d in s.get("desks", [])]})
    return strip(a) == strip(b)


CAMERA_MAX = 5.0
PLAY_AHEAD = 5.0  # office.html's PLAY_AHEAD
ANNOUNCE_LEAD = 18.0  # office.html's ANNOUNCE_LEAD: the walk, the gathering, the speech, the way back
CAMERA_GAP = 180.0  # real seconds of rest that end a shooting stretch


def _camera_works(e: dict[str, Any]) -> bool:
    return any(d.get("id") == "camera" and d.get("state") == "working" for d in (e.get("snap") or {}).get("desks", []))


def video_times(entries: list[dict[str, Any]], max_seconds: float | None = None) -> list[float]:
    """When each journal entry plays in the video (seconds). The step to the next entry is the squeezed real gap,
    but never shorter than what the entry before it needs to play out. `max_seconds` scales the steps down (never
    below 1.5 s each)."""
    if not entries:
        return []
    h, _ = holds(entries)
    steps = []
    for i, (a, b) in enumerate(zip(entries, entries[1:])):
        g = squeeze(b["t"] - a["t"])
        if _same_but_progress(a["snap"], b["snap"]):  # only the render bar moved: don't dwell on it
            g = max(1.5, g * 0.3)
        steps.append(max(g, h[i], 1.0))
    # A new film: the director's speech starts ANNOUNCE_LEAD s before its run shows up (the page looks ahead), so the
    # writer is back at the desk when the script starts (the user, 2026-12-09); the step before makes room for it.
    seen = {r.get("id") for r in entries[0]["snap"].get("runs", [])}
    for i, e in enumerate(entries[1:]):
        new = [r for r in e["snap"].get("runs", []) if r.get("id") not in seen]
        seen.update(r.get("id") for r in new)
        if new:
            steps[i] = max(steps[i], ANNOUNCE_LEAD + 0.5)
    # The voice booth and the composer play 5 s while still working (office.html playAhead): room for it
    for i, e in enumerate(entries[1:]):
        if any(x.get("from") == "voice" or (x.get("from") == "composer" and x.get("music"))
               for x in e["snap"].get("events", []) if not x.get("failed")):
            steps[i] = max(steps[i], PLAY_AHEAD + 0.5)
    # The camera crew's shooting (an hour of LTX) gets at most CAMERA_MAX s of video, whatever happens meanwhile
    # (the user, 2026-12-09: "limit camera animation to 5 seconds").
    # Takes come with short breaks between them (a moment the desk isn't "working"): one stretch from the first
    # take to the last, unless the camera rested for minutes.
    works = [i for i, e in enumerate(entries) if _camera_works(e)]
    groups: list[list[int]] = []
    for i in works:
        if groups and entries[i]["t"] - entries[groups[-1][-1]]["t"] < CAMERA_GAP:
            groups[-1].append(i)
        else:
            groups.append([i])
    for g in groups:
        # the stretch's steps, the one out of its last entry included; the first stays whole: the director walks
        # over with "Lights, camera... action!" before the shooting starts
        i, j = g[0] + 1, min(g[-1] + 1, len(steps))
        span = sum(steps[i:j])
        if span > CAMERA_MAX:
            steps[i:j] = [x * CAMERA_MAX / span for x in steps[i:j]]
    if max_seconds:
        room = max_seconds - INTRO - max(h[-1], OUTRO)
        if sum(steps) > room > 0:
            steps = [max(1.5, x * room / sum(steps)) for x in steps]
    v = [INTRO]
    for x in steps:
        v.append(v[-1] + x)
    return v


FINALE = 18.0  # a film finished near the end: the editor walks the film can to the director (2026-12-09)


def duration(entries: list[dict[str, Any]], times: list[float]) -> float:
    if not times:
        return 0.0
    tail = max(holds(entries)[0][-1], OUTRO)
    if any(ev.get("what") == "assemble" for e in entries[-6:] for ev in (e.get("snap") or {}).get("events") or []):
        tail = max(tail, FINALE)
    return times[-1] + tail


# ---------------------------------------------------------------- 3. rendering with headless Firefox
class Marionette:
    """The smallest client for Firefox's Marionette protocol: length-prefixed JSON over TCP."""

    def __init__(self, port: int, timeout: float = 60.0):
        deadline = time.time() + timeout
        while True:
            try:
                self.sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
                break
            except OSError:
                if time.time() > deadline:
                    raise
                time.sleep(0.3)
        self.file = self.sock.makefile("rb")
        self.hello = self._read()
        self.mid = 0

    def _read(self) -> Any:
        n = b""
        while (c := self.file.read(1)) != b":":
            if not c:
                raise ConnectionError("marionette closed the connection")
            n += c
        return json.loads(self.file.read(int(n)))

    def call(self, name: str, params: dict | None = None) -> Any:
        self.mid += 1
        data = json.dumps([0, self.mid, name, params or {}]).encode()
        self.sock.sendall(str(len(data)).encode() + b":" + data)
        while True:
            msg = self._read()
            if msg[0] == 1 and msg[1] == self.mid:
                if msg[2]:
                    raise RuntimeError(f"{name}: {msg[2]}")
                return (msg[3] or {}).get("value")

    def script(self, js: str, *args: Any, timeout_ms: int = 600_000) -> Any:
        self.call("WebDriver:SetTimeouts", {"script": timeout_ms})
        return self.call("WebDriver:ExecuteScript", {"script": js, "args": list(args)})

    def close(self) -> None:
        try:
            self.call("WebDriver:DeleteSession")
        except Exception:  # noqa: BLE001
            pass
        self.sock.close()


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def profile_dir() -> Path:
    """A throwaway Firefox profile. A snap Firefox can't read /tmp or hidden folders, so it gets one in its own
    folder."""
    snap = Path.home() / "snap" / "firefox" / "common"
    base = snap if snap.exists() else Path(tempfile.gettempdir())
    return Path(tempfile.mkdtemp(prefix="shorts-office-", dir=base))


def frames(page_url: str, entries: list[dict[str, Any]], times: list[float], fps: int, firefox: str,
           batch: int = 15, cues: list[dict[str, Any]] | None = None) -> Iterator[bytes]:
    """JPEG frames of the playback, one per 1/fps s of video. `cues` gets the page's sound cues (the composer
    playing a score) once all frames are made."""
    prof = profile_dir()
    port = _free_port()
    (prof / "user.js").write_text(f'user_pref("marionette.port", {port});\n'
                                  'user_pref("browser.shell.checkDefaultBrowser", false);\n')
    proc = subprocess.Popen([firefox, "--headless", "--marionette", "--no-remote", "--profile", str(prof),
                             "--window-size=1920,1080", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    m = None
    try:
        m = Marionette(port)
        m.call("WebDriver:NewSession", {"capabilities": {}})
        m.call("WebDriver:Navigate", {"url": page_url})
        for _ in range(100):
            if m.script("return typeof window.officeVideoLoad === 'function'"):
                break
            time.sleep(0.1)
        payload = [{"t": e["t"], "v": v, "snap": e["snap"]} for e, v in zip(entries, times)]
        total = m.script("return window.officeVideoLoad(arguments[0])", {
            "entries": payload, "end": duration(entries, times), "announce": holds(entries)[1]})
        n = int(math.ceil(float(total) * fps))
        log.info("office video: %d frames (%.0f s)", n, total)
        done = 0
        while done < n:
            k = min(batch, n - done)
            for url in m.script("return window.officeVideoFrames(arguments[0], arguments[1])", k, fps):
                yield base64.b64decode(url.split(",", 1)[1])
            done += k
        if cues is not None:
            cues.extend(m.script("return window.officeVideoCues ? window.officeVideoCues() : []") or [])
    finally:
        if m:
            m.close()
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(prof, ignore_errors=True)


def sound_args(cues: list[dict[str, Any]], runs_dir: Path, length: float, sfx: Path | None = None) -> list[str]:
    """ffmpeg inputs and filter for the video's sound: each cue's score from its start, `seconds` long, faded in and
    out, at its moment in the video (the user, 2026-12-08: "I did not hear music from composer in movie"), plus
    `sfx`, the room's sounds made by office_sounds.track. Empty when there is nothing to hear."""
    inputs, parts = [], []
    for c in cues:
        if "sound" in c:  # a room sound: it is in `sfx`
            continue
        f = Path(runs_dir) / str(c.get("run", "")) / str(c.get("file") or "")
        if not c.get("file") or not f.is_file():
            continue
        n, dur, at = len(inputs) // 4, float(c.get("seconds", 10)), max(0.0, float(c["t"]))
        dur = min(dur, max(0.5, length - at))
        inputs += ["-t", f"{dur:.2f}", "-i", str(f)]
        ms = int(at * 1000)
        parts.append(f"[{n + 1}:a]aformat=sample_rates=48000:channel_layouts=stereo,afade=t=in:d=0.4,"
                     f"afade=t=out:st={max(0.0, dur - 1.5):.2f}:d=1.5,adelay={ms}|{ms}[s{n}]")
    if sfx is not None and Path(sfx).is_file():
        n = len(inputs) // 4
        inputs += ["-t", f"{length:.2f}", "-i", str(sfx)]
        parts.append(f"[{n + 1}:a]aformat=sample_rates=48000:channel_layouts=stereo[s{n}]")
    if not parts:
        return []
    k = len(parts)
    mix = "".join(f"[s{i}]" for i in range(k)) + (f"amix=inputs={k}:normalize=0," if k > 1 else "")
    return inputs + ["-filter_complex", ";".join(parts) + f";{mix}apad,atrim=0:{length:.2f}[a]",
                     "-map", "0:v", "-map", "[a]", "-c:a", "aac", "-b:a", "192k"]


def render(page_url: str, journal: Path, out: Path, ffmpeg: str, firefox: str = "firefox", fps: int = 30,
           max_seconds: float | None = None, start: float | None = None, end: float | None = None,
           runs_dir: Path | None = None, sounds: bool = True) -> Path:
    entries = load_journal(journal, start, end)
    if not entries:
        raise ValueError(f"{journal}: no entries in that time window")
    times = video_times(entries, max_seconds)
    out.parent.mkdir(parents=True, exist_ok=True)
    silent = out.with_name(out.stem + ".silent" + out.suffix)
    enc = subprocess.Popen([ffmpeg, "-loglevel", "error", "-y", "-f", "image2pipe", "-framerate", str(fps),
                            "-c:v", "mjpeg", "-i", "-", "-c:v", "libx264", "-preset", "slow", "-crf", "18",
                            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(silent)], stdin=subprocess.PIPE)
    cues: list[dict[str, Any]] = []
    try:
        for jpg in frames(page_url, entries, times, fps, firefox, cues=cues):
            enc.stdin.write(jpg)  # type: ignore[union-attr]
    finally:
        enc.stdin.close()  # type: ignore[union-attr]
        rc = enc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg failed ({rc})")
    rd, length = runs_dir or Path(journal).parent.parent, duration(entries, times)
    sfx = None
    if sounds and any("sound" in c for c in cues):
        from shorts import office_sounds

        sfx = office_sounds.track(cues, rd, length, ffmpeg, out.with_name(out.stem + ".sfx.wav"))
    snd = sound_args(cues, rd, length, sfx) if cues else []
    if not snd:
        silent.replace(out)
        return out
    scores = [c for c in cues if "file" in c]
    for c in cues:
        if c.get("sound") == "booth":
            log.info("office video: voice booth at %.1f s", c["t"])
    log.info("office video: %d score cue(s) at %s s, %d room sound(s)", len(scores),
             ", ".join(f"{c['t']:.0f}" for c in scores), len(cues) - len(scores))
    # -nostdin and no stdin: run in the background, ffmpeg otherwise waits on a terminal forever at 100% CPU
    r = subprocess.run([ffmpeg, "-nostdin", "-loglevel", "error", "-y", "-i", str(silent), *snd, "-c:v", "copy",
                        "-movflags", "+faststart", str(out)], stdin=subprocess.DEVNULL)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg failed mixing the sound ({r.returncode})")
    silent.unlink()
    if sfx:
        sfx.unlink(missing_ok=True)
    return out


def has_firefox(firefox: str) -> bool:
    return bool(shutil.which(firefox) or os.path.exists(firefox))
