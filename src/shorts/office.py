"""The office: the pipeline drawn as a 2D office of workers, one desk per job (the user, 2026-12-08, after a
YouTube video of an "office of agents").

This module only works out who is doing what; `office.html` draws it. The sources, all of them already there:
- each run's manifest: a stage `running` puts its desk to work, `waiting` at approve puts a storyboard on the
  director's (the user's) desk, a recent `failed` shows a red mark; finished stages become handoffs (a folder
  carried from one desk to the next),
- the storyboard's own jobs (re-rolls, music, a single clip), which don't go through the manifest,
- the AI box: ComfyUI's /queue (what kind of workflow runs, by its node types) and llama-swap's /running (which
  model is loaded). Work on the box that no run or job explains (a scratch script) still shows at the right desk.
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Any

from shorts.run import STAGES, Run

log = logging.getLogger("shorts.office")

# desk id, title, the worker's name on the page, the stages it does (in pipeline order)
DESKS: list[dict[str, Any]] = [
    {"id": "writer", "title": "Writer", "stages": ["script"]},
    {"id": "checker", "title": "Fact-checker", "stages": ["review"]},
    {"id": "casting", "title": "Casting", "stages": ["cast"]},
    {"id": "voice", "title": "Voice booth", "stages": ["voice", "align"]},
    {"id": "composer", "title": "Composer", "stages": ["music"]},
    {"id": "painter", "title": "Painter", "stages": ["images"]},
    {"id": "director", "title": "Director (you)", "stages": ["approve"]},
    {"id": "camera", "title": "Camera crew", "stages": ["motion"]},
    {"id": "editor", "title": "Editor", "stages": ["assemble", "upload"]},
]
DESK_OF = {s: d["id"] for d in DESKS for s in d["stages"]}

# storyboard job kinds -> desk ("cast:<id>" jobs go to casting)
JOB_DESK = {"reroll": "painter", "narration": "voice", "music": "composer", "clip": "camera", "recheck": "checker",
            "preview": "editor", "add character": "casting", "add prop": "casting", "render": "camera"}

RECENT_S = 24 * 3600  # handoffs and failures older than this are history, not news
MAX_EVENTS = 60


def comfy_desk(class_types: set[str]) -> str:
    """Which desk a ComfyUI workflow belongs to, by its node types."""
    joined = " ".join(class_types)
    if "LTXV" in joined or "WanImageToVideo" in joined:
        return "camera"
    if "AceStep" in joined:
        return "composer"
    if any(k in joined for k in ("Chatterbox", "F5TTS", "StepAudio", "IndexTTS", "TTS")):
        return "voice"
    return "painter"  # klein keyframes, portraits, cut-outs


def _title(run: Run) -> str:
    try:
        if (run.path / "script.json").exists():
            return run.script().title
        return run.idea().title
    except Exception:  # noqa: BLE001 - a half-written run still has an id
        return run.id


def punchline(run: Run) -> str:
    """The film's last spoken line (the writer brags with it on the office page), else the title."""
    import json
    import re

    try:
        f = run.path / "film.json"
        if f.exists():
            for shot in reversed(json.loads(f.read_text()).get("shots", [])):
                line = re.sub(r"\[[^\]]*\]", " ", shot.get("line") or "")
                line = re.sub(r"\s{2,}", " ", line).strip()
                if line and shot.get("speaker") != "narrator":
                    return line
    except (OSError, ValueError):
        pass
    return _title(run)


def portraits(run: Run) -> list[dict[str, str]]:
    """The cast's portraits, for the casting desk's screen test on the office page."""
    import json

    out = []
    try:
        cast = json.loads((run.path / "film.json").read_text()).get("cast", [])
    except (OSError, ValueError):
        return out
    for c in cast:
        if (run.path / "cast" / f"{c.get('id')}.png").exists():
            out.append({"id": c["id"], "name": c.get("name") or c["id"], "file": f"cast/{c['id']}.png"})
    return out


def music_file(run: Run) -> str | None:
    """The run's score (the composer plays 10 s of it on the office page)."""
    from shorts.run import OUTPUTS

    for name in OUTPUTS["music"]:
        if name.startswith("music.") and (run.path / name).is_file():
            return name
    return None


def _desk_for_job(kind: str) -> str | None:
    return "casting" if kind.startswith("cast:") else JOB_DESK.get(kind)


def _next_desk(stages: dict, stage: str) -> str | None:
    """The desk the work goes to after `stage`: the next stage of the pipeline this run has. None when the same
    desk goes on (voice then align) or the run ends here."""
    if stage == "assemble":  # the finished film goes to the director (the editor's last walk, 2026-12-09)
        return "director"
    for s in STAGES[STAGES.index(stage) + 1:]:
        # a pending approve still counts: the storyboard waits on the director's desk
        if s in stages and (stages[s].status != "pending" or s == "approve"):
            return DESK_OF[s] if DESK_OF[s] != DESK_OF[stage] else None
    return None


def runs(runs_dir: Path) -> list[Run]:
    out = []
    for p in sorted(Path(runs_dir).glob("*/manifest.json")):
        try:
            out.append(Run.open(p.parent))
        except Exception as e:  # noqa: BLE001 - a broken folder must not empty the office
            log.debug("office: skipping %s: %s", p.parent.name, e)
    return out


def timeline(run: Run) -> dict[str, Any]:
    """One run's day in the office, for the replay: every stage with its desk and times."""
    st = run.manifest.stages
    items = []
    for s in STAGES:
        r = st.get(s)
        if r is None or r.status == "pending":
            continue
        start = r.started_at or r.finished_at
        if start is None:
            continue
        item = {"stage": s, "desk": DESK_OF[s], "status": r.status, "start": start,
                "end": r.finished_at if r.status in ("done", "failed") else None, "next": _next_desk(st, s)}
        if s == "cast":
            item["portraits"] = portraits(run)
        if s == "music":
            item["music"] = music_file(run)
        if s == "script":
            item["punch"] = punchline(run)
        items.append(item)
    items.sort(key=lambda i: i["start"])
    return {"run": run.id, "title": _title(run), "kind": run.manifest.kind, "items": items}


def snapshot(all_runs: list[Run], jobs: list[dict], box: dict[str, Any] | None = None,
             now: float | None = None) -> dict[str, Any]:
    """Every desk's state right now, the recent handoffs and the AI box."""
    now = now or time.time()
    desks = {d["id"]: {**d, "state": "idle", "tasks": []} for d in DESKS}
    events: list[dict[str, Any]] = []
    titles: dict[str, str] = {}
    punches: dict[str, str] = {}

    def task(desk: str, state: str, **info: Any) -> None:
        d = desks[desk]
        d["tasks"].append({"state": state, **info})
        rank = {"idle": 0, "failed": 1, "waiting": 2, "working": 3}
        if rank[state] > rank[d["state"]]:
            d["state"] = state

    for run in all_runs:
        st = run.manifest.stages
        title = titles.setdefault(run.id, _title(run))
        for s, r in st.items():
            if s not in DESK_OF:
                continue
            desk = DESK_OF[s]
            if r.status == "running":
                info: dict[str, Any] = {"run": run.id, "title": title, "stage": s, "since": r.started_at}
                if s in ("motion", "assemble"):
                    from shorts import progress

                    try:
                        info["progress"] = progress.estimate(run, now)
                    except Exception:  # noqa: BLE001
                        info["progress"] = None
                task(desk, "working", **info)
            elif r.status == "waiting":
                task(desk, "waiting", run=run.id, title=title, stage=s, since=r.started_at or r.finished_at)
            elif r.status == "failed" and now - (r.finished_at or r.started_at or 0) < RECENT_S:
                task(desk, "failed", run=run.id, title=title, stage=s, error=(r.error or "")[:200],
                     since=r.finished_at or r.started_at)
            if r.status == "done" and r.finished_at and now - r.finished_at < RECENT_S:
                to = _next_desk(st, s)
                if to:
                    ev = {"t": r.finished_at, "from": desk, "to": to, "run": run.id, "title": title,
                          "what": s, "key": f"{run.id}:{s}:{r.finished_at:.0f}"}
                    if s == "script":  # the writer brags with the punch line
                        ev["punch"] = punches.setdefault(run.id, punchline(run))
                    if s == "review":  # more than one round: the first draft failed the check
                        ev["fixes"] = max(0, int(r.notes.get("rounds") or 1) - 1)
                    if s == "cast":  # the screen test
                        ev["portraits"] = portraits(run)
                    if s == "music":
                        ev["music"] = music_file(run)
                    events.append(ev)

    busy_box = False  # does a run or job explain the work ComfyUI is doing?
    for j in jobs:
        desk = _desk_for_job(j.get("kind", ""))
        if desk is None:
            continue
        if j["status"] == "running" and j["kind"] != "render":  # a render already shows through its manifest
            task(desk, "working", run=j["run"], title=titles.get(j["run"], j["run"]), stage=j["kind"],
                 scene=j.get("scene"), since=j.get("started"), job=True)
            busy_box = True
        elif j["status"] == "queued":
            desks[desk]["tasks"].append({"state": "queued", "run": j["run"], "stage": j["kind"], "job": True})
        elif j["status"] in ("done", "failed") and j.get("finished") and j["kind"] != "render":
            ev = {"t": j["finished"], "from": desk, "to": "director", "run": j["run"],
                  "title": titles.get(j["run"], j["run"]), "what": j["kind"], "scene": j.get("scene"),
                  "failed": j["status"] == "failed", "key": f"job:{j['id']}"}
            if j["kind"] == "music" and j["status"] == "done":  # a new score: the composer plays it
                ev["music"] = next((music_file(r) for r in all_runs if r.id == j["run"]), None)
            events.append(ev)
    busy_box = busy_box or any(t["state"] == "working" and t.get("stage") in ("cast", "voice", "music", "images",
                                                                             "motion")
                               for d in desks.values() for t in d["tasks"])
    box = box or {}
    if box.get("comfy_desk") and not busy_box:  # GPU work outside the pipeline (a scratch script, a manual test)
        task(box["comfy_desk"], "working", run=None, title="outside the pipeline", stage="comfyui")

    events.sort(key=lambda e: e["t"])
    # new runs: the page's director announces each one he hasn't seen ("We need to shoot <title>!")
    new = [{"id": r.id, "title": titles[r.id], "created_at": r.manifest.created_at} for r in all_runs
           if now - r.manifest.created_at < RECENT_S]
    return {"now": now, "desks": list(desks.values()), "events": events[-MAX_EVENTS:], "box": box, "runs": new}


class BoxProbe:
    """Asks the AI box what it's doing, at most every `every` seconds (the page polls more often), with short
    timeouts: when the box is off the office must still answer at once."""

    def __init__(self, comfy_url: str | None, llm_url: str | None, every: float = 5.0, timeout: float = 1.5):
        self.comfy_url = comfy_url.rstrip("/") if comfy_url else None
        self.llm_url = llm_url
        self.every, self.timeout = every, timeout
        self._last: tuple[float, dict[str, Any]] = (0.0, {})
        self._lock = threading.Lock()

    def get(self) -> dict[str, Any]:
        with self._lock:
            if time.time() - self._last[0] < self.every:
                return self._last[1]
            out = self._probe()
            self._last = (time.time(), out)
            return out

    def _probe(self) -> dict[str, Any]:
        import httpx

        out: dict[str, Any] = {"comfy": None, "llm": None, "comfy_desk": None}
        if self.comfy_url:
            try:
                q = httpx.get(f"{self.comfy_url}/queue", timeout=self.timeout).json()
                running, pending = q.get("queue_running") or [], q.get("queue_pending") or []
                kinds = []
                for item in running:
                    prompt = item[2] if len(item) > 2 and isinstance(item[2], dict) else {}
                    kinds.append(comfy_desk({n.get("class_type", "") for n in prompt.values()
                                             if isinstance(n, dict)}))
                out["comfy"] = {"online": True, "running": len(running), "pending": len(pending), "desks": kinds}
                out["comfy_desk"] = kinds[0] if kinds else None
                try:
                    stats = httpx.get(f"{self.comfy_url}/system_stats", timeout=self.timeout).json()
                    dev = (stats.get("devices") or [{}])[0]
                    if dev.get("vram_total"):
                        out["comfy"]["vram_used"] = round(1 - dev.get("vram_free", 0) / dev["vram_total"], 2)
                except Exception:  # noqa: BLE001 - VRAM is a nice-to-have
                    pass
            except Exception:  # noqa: BLE001 - the box is off or busy booting
                out["comfy"] = {"online": False}
        if self.llm_url:
            base = self.llm_url.rstrip("/")
            base = base[:-3] if base.endswith("/v1") else base
            try:
                r = httpx.get(f"{base}/running", timeout=self.timeout)  # llama-swap: the loaded models
                models = [m.get("model") for m in (r.json().get("running") or [])] if r.status_code == 200 else []
                out["llm"] = {"online": True, "models": [m for m in models if m]}
            except Exception:  # noqa: BLE001
                out["llm"] = {"online": False}
        return out
