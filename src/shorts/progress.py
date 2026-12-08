"""Rough render progress for the storyboard ("rough estimate for render end, in percents is ok", the user,
2026-12-05).

The film motion stage is nearly all of a render's time: one LTX generation per take (legends, quick gags) or per
shot, each taking minutes, retakes included. So the render writes `render_progress.json` in the run: the units
(takes or shots) it has to make, each with its seconds of film, which are done, and when the current one started.
Every finished unit adds its real wall time per second of film to `.render_speed.json` in the runs folder; the
estimate uses the median of the recent ones (retakes and slow takes count, they are part of the real time).
ComfyUI reports live progress only over a websocket the client doesn't use, so this is time-based within a unit."""
from __future__ import annotations

import json
import statistics
import time
from pathlib import Path
from typing import Any

from shorts.run import Run

FILE = "render_progress.json"
SPEED_FILE = ".render_speed.json"
DEFAULT_RATE = 40.0  # wall seconds per second of film: a 13 s quick-gag take took 8-11 min (2026-12-04)
KEEP = 30  # recent units in the speed file
MOTION_SHARE = 0.93  # the rest is assembly (about 20-60 s of a render)
UNIT_CAP = 0.95  # a unit running longer than expected waits here instead of passing 100 %


def _write(run: Run, data: dict[str, Any]) -> None:
    (run.path / FILE).write_text(json.dumps(data))


def _read(run: Run) -> dict[str, Any] | None:
    p = run.path / FILE
    try:
        return json.loads(p.read_text()) if p.exists() else None
    except (OSError, ValueError):
        return None


def start(run: Run, units: list[float]) -> None:
    """The motion stage begins: `units` are the seconds of film of each take/shot it will make, in order."""
    _write(run, {"units": [round(max(s, 0.5), 2) for s in units], "done": 0, "current_started": None,
                 "started": time.time()})


def begin(run: Run) -> None:
    if (p := _read(run)) is not None:
        p["current_started"] = time.time()
        _write(run, p)


def retry(run: Run) -> None:
    """The current unit is rendered again (no motion, burned-in text, a cut): one more unit of the same length, so
    the bar steps back and the time left grows instead of sitting at the cap (the user, 2026-12-08: "camera has
    stuck on 90%"). The count is shown as "retake N"."""
    p = _read(run)
    if p is None or p["done"] >= len(p["units"]):
        return
    p["units"].insert(p["done"], p["units"][p["done"]])
    p["done"] += 1  # the failed try counts as made: its time is spent
    p["retries"] = p.get("retries", 0) + 1
    p["current_started"] = time.time()
    _write(run, p)


def finish(run: Run, n: int = 1) -> None:
    """The current unit is done (`n` units when one generation made several, a multishot scene's shots): count
    them and learn their speed."""
    p = _read(run)
    if p is None or p["done"] >= len(p["units"]):
        return
    n = min(n, len(p["units"]) - p["done"])
    secs, began = sum(p["units"][p["done"]:p["done"] + n]), p.get("current_started")
    if began:
        _learn(run.path.parent, (time.time() - began) / secs)
    p["done"] += n
    p["current_started"] = None
    _write(run, p)


def _learn(runs_dir: Path, rate: float) -> None:
    f = runs_dir / SPEED_FILE
    try:
        rates = json.loads(f.read_text()) if f.exists() else []
    except (OSError, ValueError):
        rates = []
    f.write_text(json.dumps([*rates, round(rate, 2)][-KEEP:]))


def rate(runs_dir: Path) -> float:
    f = runs_dir / SPEED_FILE
    try:
        rates = [float(r) for r in json.loads(f.read_text())] if f.exists() else []
    except (OSError, ValueError):
        rates = []
    return statistics.median(rates) if rates else DEFAULT_RATE


def estimate(run: Run, now: float | None = None) -> dict[str, Any] | None:
    """{"percent": 0-100, "eta_s": seconds left} for a render under way, or None when there's nothing to go on."""
    now = now or time.time()
    stages = run.manifest.stages
    if stages.get("assemble") and stages["assemble"].status == "running":
        return {"percent": round(MOTION_SHARE * 100 + 3), "eta_s": 30}
    motion = stages.get("motion")
    p = _read(run)
    if not motion or motion.status != "running" or p is None or not p["units"]:
        return None
    if motion.started_at and p.get("started", 0) < motion.started_at - 5:
        return None  # left over from an earlier render
    r = rate(run.path.parent)
    units, done = p["units"], min(p["done"], len(p["units"]))
    total = sum(units)
    made = sum(units[:done])
    left = sum(units[done:]) * r
    if done < len(units) and p.get("current_started"):
        cur = units[done]
        part = min((now - p["current_started"]) / (cur * r), UNIT_CAP)
        made += part * cur
        left -= part * cur * r
    pct = MOTION_SHARE * made / total * 100
    out = {"percent": round(min(pct, 99)), "eta_s": round(max(left, 0) + 30)}
    if p.get("retries"):
        out["retries"] = p["retries"]
    return out
