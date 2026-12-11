"""Where a video is published, ticked by the user on the storyboard (the user, 2026-12-11: "we have a large number
of videos, and I cannot keep it in my head anymore").

Two checkboxes per run, YouTube and TikTok, shown as a second status next to the run's own one: "Not deployed",
"Deployed to YT", "Deployed to TT". They live in the run's own `published.json`, not in manifest.json, for the same
reason as tags.json: a render in another process rewrites the whole manifest when it ends. `shorts upload` ticks
YouTube itself."""
from __future__ import annotations

import json

from shorts.run import Run

FILE = "published.json"
PLATFORMS = {"youtube": "YT", "tiktok": "TT"}


def get(run: Run) -> dict[str, bool]:
    p = run.path / FILE
    try:
        raw = json.loads(p.read_text()) if p.exists() else {}
    except (OSError, ValueError):
        raw = {}
    return {k: bool(raw.get(k)) for k in PLATFORMS}


def set_(run: Run, platform: str, on: bool) -> dict[str, bool]:
    if platform not in PLATFORMS:
        raise ValueError(f"platform must be one of {', '.join(PLATFORMS)}")
    d = get(run)
    d[platform] = bool(on)
    (run.path / FILE).write_text(json.dumps(d, indent=2))
    return d


def labels(d: dict[str, bool]) -> list[str]:
    """The status words: ['Not deployed'] or one 'Deployed to ..' per ticked platform."""
    return [f"Deployed to {short}" for k, short in PLATFORMS.items() if d.get(k)] or ["Not deployed"]
