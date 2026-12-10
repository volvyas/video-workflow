"""Run folders named by the film's title, not by its premise (the user, 2026-12-10: "20261209_grog-sits-proudly-
with-a-fur-cape-while-ugg-trim" says nothing; "20261209_the-cavemen-the-first-haircut" does).

A film run is created before its script exists, so it starts with the premise's name and is renamed once the script
has a title. The date at the front stays. Old names go to runs/.renamed.json, so `Run.open` still finds a run by a
path in an old scratch script, and the history file (`history/scripts.json`) follows the new id."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from shorts import history
from shorts.config import AppSettings
from shorts.run import RENAMED, Run, renamed, slugify

log = logging.getLogger("shorts.rename")

# the date (films: yyyymmdd) or date and time (older runs) that starts every run folder's name
_STAMP = re.compile(r"^(\d{8}|\d{4}-\d\d-\d\d_\d{6})_")


def title_of(run: Run) -> str:
    """The name the folder should carry: the film's title card (film_title), else the YouTube title without the
    series after ' | ' ("More tea? | 1950s robot" -> "More tea?"); '' before the script exists."""
    for name in ("film.json", "script.json"):
        p = run.path / name
        if p.exists():
            d = json.loads(p.read_text())
            t = (d.get("film_title") or "").strip() or (d.get("title") or "").split(" | ")[0].strip()
            if t:
                return t
    return ""


def folder_name(run: Run, title: str) -> str:
    """'<the run's date>_<title slug>'."""
    m = _STAMP.match(run.id)
    return f"{m.group(1) if m else ''}{'_' if m else ''}{slugify(title)}"


def rename(app: AppSettings, run: Run, title: str | None = None, suffix: str = "") -> Run:
    """Rename the run's folder to its title (or the given one). Updates the run object in place (a running
    pipeline keeps using it), the manifest's run_id, runs/.renamed.json and the history entry. A name taken by
    another run gets -2, -3..."""
    title = title or title_of(run)
    if not title:
        return run
    name = folder_name(run, title) + suffix
    if name == run.id:
        return run
    new, n = run.path.with_name(name), 2
    while new.exists() and new != run.path:  # its own folder is no clash (already "<title>-2")
        new, n = run.path.with_name(f"{name}-{n}"), n + 1
    if new == run.path:
        return run
    old = run.id
    run.path.rename(new)
    run.path = new
    run.manifest.run_id = new.name
    run.save()
    _remember(new.parent, old, new.name)
    h = history.load(app)
    if e := h.get(old):
        e.id = new.name
        history.save(app, h)
    log.info("run %s renamed to %s", old, new.name)
    return run


def _remember(runs_dir: Path, old: str, new: str) -> None:
    m = renamed(runs_dir)
    m = {k: (new if v == old else v) for k, v in m.items()}  # an older name follows to the newest
    m[old] = new
    m.pop(new, None)  # a run renamed back to an old name
    (runs_dir / RENAMED).write_text(json.dumps(m, indent=2, ensure_ascii=False))
