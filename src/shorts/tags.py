"""Run tags for sorting and filtering videos on the storyboard (the user, 2026-12-05).

Every run starts with one base tag, its video type (fact, trailer, legend, gag, ...); the user adds their own tags
and can remove any, the base tag included. Tags are unique per run, kept lower-case.

They live in the run's own `tags.json`, not in manifest.json: a render runs in another process that rewrites the
whole manifest when it ends, which would drop tags edited on the page in the meantime. No `tags.json` means the run
was never edited and has just its base tag. These are not the YouTube upload tags (film.json/script.json `tags`)."""
from __future__ import annotations

import json
import re

from shorts.run import Run

FILE = "tags.json"
MAX_LEN = 40
# a film format's tag where the format's name isn't what the user calls it ("quick" films are gags)
FORMAT_TAG = {"quick": "gag"}


def base_tag(run: Run) -> str:
    """The run's video type: `fact` for narrated fact videos, else the film's format (trailer, legend, gag...)."""
    if run.manifest.kind != "film":
        return "fact"
    fmt = ""
    p = run.path / "film.json"
    if p.exists():
        try:
            fmt = json.loads(p.read_text()).get("format") or ""
        except (OSError, ValueError):
            fmt = ""
    script = run.manifest.stages.get("script")
    fmt = fmt or (script.notes.get("format") if script else "") or "film"
    return FORMAT_TAG.get(fmt, fmt)


def clean(tag: str) -> str:
    """One tag as stored: trimmed, lower-case, inner spaces collapsed; a leading '#' dropped."""
    t = re.sub(r"\s+", " ", str(tag)).strip().lstrip("#").strip().lower()
    if not t:
        raise ValueError("a tag can't be empty")
    if len(t) > MAX_LEN:
        raise ValueError(f"a tag is at most {MAX_LEN} characters")
    return t


def get(run: Run) -> list[str]:
    p = run.path / FILE
    if not p.exists():
        return [base_tag(run)]
    try:
        raw = json.loads(p.read_text())
    except (OSError, ValueError):
        return [base_tag(run)]
    return _unique(raw if isinstance(raw, list) else [])


def _unique(tags: list) -> list[str]:
    out: list[str] = []
    for t in tags:
        try:
            t = clean(t)
        except ValueError:
            continue
        if t not in out:
            out.append(t)
    return out


def set_tags(run: Run, tags: list[str]) -> list[str]:
    out = _unique(tags)
    (run.path / FILE).write_text(json.dumps(out, ensure_ascii=False))
    return out


def add(run: Run, tag: str) -> list[str]:
    return set_tags(run, [*get(run), clean(tag)])


def remove(run: Run, tag: str) -> list[str]:
    t = clean(tag)
    return set_tags(run, [x for x in get(run) if x != t])
