"""The YouTube title and description of a run, drafted and checked by docs/YOUTUBE_RULES.md (the user, 2026-12-09).

The storyboard shows both fields with the rules' problems under them. The first draft comes from the script's
title and description; the user's edits live in the run's own `youtube.json`, not in film.json/script.json (the
user edits those on the same page) nor in manifest.json (a render rewrites it whole when it ends). No
`youtube.json` means the run was never edited and shows the draft."""
from __future__ import annotations

import json
import re

from shorts import tags as run_tags
from shorts.config import AppSettings
from shorts.run import Run

FILE = "youtube.json"

# genre hashtag per video type (tags.base_tag); the rules: #shorts, genre, #1950s #retro, then the subject
GENRE = {"gag": "#comedy", "trailer": "#scifi", "legend": "#urbanlegends", "movie": "#shortfilm", "fact": "#facts"}
# what the second line says about the channel / series, per video type
SERIES_LINE = {"gag": "New retro gag every day.", "trailer": "A fake trailer for a 1950s movie that never was.",
               "legend": "An urban legend, told the 1950s way.", "movie": "A short film in the 1950s style."}
# hashtags that say nothing (ambiguous or used by millions of unrelated videos): never drafted, flagged if typed
BANNED = {"#50s", "#60s", "#shortvideo", "#action", "#shortsvideo", "#viral", "#fyp"}
# film tags too general to be the subject hashtag
GENERIC = {"shorts", "short", "funny", "comedy", "1950s", "1960s", "50s", "60s", "retro", "horror", "thriller",
           "urban legend", "urban legends", "scary stories", "creepy", "sci-fi", "scifi", "short film", "retro future",
           "classic tv", "black and white", "ghost story", "facts", "trailer"}
MAX_HASHTAGS = 5


def _source(run: Run) -> tuple[str, str, list[str]]:
    """The script's title, description and tags (films: film.json, else script.json)."""
    for name in ("film.json", "script.json"):
        p = run.path / name
        if p.exists():
            try:
                d = json.loads(p.read_text())
            except (OSError, ValueError):
                continue
            return d.get("title") or "", d.get("description") or "", list(d.get("tags") or [])
    return "", "", []


def _strip_tags(text: str) -> str:
    return re.sub(r"\s*#\w+", "", text).strip()


def draft_title(kind: str, title: str) -> str:
    """The script's title in the rules' form: no hashtags or wrapping quotes, no trailing dot, the series after `|`.
    Too long is left to title_problems: cutting it would break a word."""
    t = _strip_tags(title).strip().strip('"“”').strip()
    if kind == "legend":
        m = re.match(r"urban legends?\s*[:\-|]\s*(.+)", t, re.I)
        if m:
            t = f"{m.group(1).strip()} | Urban Legends"
    elif kind == "trailer":
        t = f"{t.split('|')[0].strip()} | 1950s Sci-Fi Trailer"
    else:  # gags: "More tea? | 1950s robot" -> the part before the bar
        t = t.split("|")[0].strip()
    return re.sub(r"(?<!\.)\.$", "", t).strip()  # "Fascinating." -> "Fascinating" (an ellipsis stays)


def hashtags(kind: str, film_tags: list[str]) -> list[str]:
    out = ["#shorts", GENRE.get(kind, "#comedy")]
    if kind != "fact":
        out += ["#1950s", "#retro"]
    for t in film_tags:  # the subject: the first specific tag (#caveman, #robot)
        tag = "#" + re.sub(r"[^\w]", "", str(t).lower())
        if str(t).strip().lower() not in GENERIC and len(tag) > 2 and tag not in out and tag not in BANNED:
            out.append(tag)
            break
    return out[:MAX_HASHTAGS]


def is_h3(run: Run) -> bool:
    """Rendered with MiniMax H3 (style profile h3): its licence exemption wants the film marked as powered by it."""
    return (run.manifest.style_profile or "") == "h3"


def draft(run: Run, app: AppSettings) -> dict:
    kind = run_tags.base_tag(run)
    title, desc, film_tags = _source(run)
    lines = [_strip_tags(desc), SERIES_LINE.get(kind, ""), app.youtube_ai_note,
             app.youtube_h3_note if is_h3(run) else "", " ".join(hashtags(kind, film_tags))]
    return {"title": draft_title(kind, title),
            "description": "\n".join(x for x in lines if x)}


def title_problems(title: str, kind: str, max_chars: int) -> list[str]:
    t = title.strip()
    if not t:
        return ["the title is empty"]
    out = []
    if len(t) > max_chars:
        out.append(f"{len(t)} characters, at most {max_chars} (longer titles are cut on phones)")
    if "#" in t:
        out.append("hashtags go in the description, not the title")
    if t[0] in "\"“'" and t[-1] in "\"”'":
        out.append("no quote marks around the whole title")
    inner = t.strip("\"“”'")
    if inner.endswith(".") and not inner.endswith("..."):
        out.append("no dot at the end")
    caps = [w for w in re.findall(r"[A-Za-z']+", t) if len(w) > 1 and w.isupper()]
    if kind != "trailer" and len(caps) > 1:
        out.append(f"one word in CAPITALS at most ({', '.join(caps)})")
    return out


def description_problems(text: str, app: AppSettings, h3: bool = False) -> list[str]:
    found = [h.lower() for h in re.findall(r"#\w+", text)]
    out = []
    if not found:
        out.append("no hashtags (3-5, #shorts first)")
    else:
        if found[0] != "#shorts":
            out.append("#shorts should be the first hashtag (the first three show above the title)")
        if len(found) > MAX_HASHTAGS:
            out.append(f"{len(found)} hashtags, at most {MAX_HASHTAGS}")
        bad = sorted({h for h in found if h in BANNED})
        if bad:
            out.append(f"hashtags that say nothing: {' '.join(bad)} (use #1950s #retro and the subject)")
        if len(set(found)) < len(found):
            out.append("a hashtag is repeated")
    words = _strip_tags(text)
    if "?" not in words:
        out.append("add a question for the comments (\"What should he invent next?\")")
    if app.youtube_ai_note and "ai" not in re.findall(r"[a-z]+", words.lower()):
        out.append(f'say it was made with AI ("{app.youtube_ai_note}")')
    if h3 and app.youtube_h3_note and "minimax h3" not in words.lower():
        out.append(f'an H3 film must say it is powered by MiniMax H3 ("{app.youtube_h3_note}"; its licence)')
    return out


def get(run: Run, app: AppSettings) -> dict:
    """Title, description, whether the user saved them, and the rules' problems with each."""
    p = run.path / FILE
    saved = None
    if p.exists():
        try:
            saved = json.loads(p.read_text())
        except (OSError, ValueError):
            saved = None
    d = saved if isinstance(saved, dict) else draft(run, app)
    title, desc = str(d.get("title") or ""), str(d.get("description") or "")
    kind = run_tags.base_tag(run)
    return {"title": title, "description": desc, "saved": saved is not None,
            "title_problems": title_problems(title, kind, app.youtube_title_max_chars),
            "description_problems": description_problems(desc, app, h3=is_h3(run))}


def save(run: Run, app: AppSettings, title: str, description: str) -> dict:
    (run.path / FILE).write_text(json.dumps({"title": title.strip(), "description": description.strip()},
                                            ensure_ascii=False, indent=2))
    return get(run, app)


def reset(run: Run, app: AppSettings) -> dict:
    """Back to the draft from the script."""
    (run.path / FILE).unlink(missing_ok=True)
    return get(run, app)
