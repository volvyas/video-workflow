"""Films: script checks: problems() for the LLM's film.json, the written prompt rules, outline checks, _clean."""

from __future__ import annotations

import re

from shorts.media.speech import MARK, plain
from shorts.models import FilmScript

from shorts.film.core import (
    LEGEND_SCENES, LEGEND_SCENE_WORDS, LEGEND_WORDS, MIN_CHARACTER_LINES, QUICK_SECONDS, QUICK_WORDS, TAKE_SECONDS,
    _PROMO, _words, is_movie, is_promo, one_take, scene_groups, setting_of, shot_need, silent, take_groups,
    word_range,
)


# example lines in film_system.txt: the LLM copied them word for word into every trailer (lake, signal and neighbours
# all had "Did you see it with your own eyes?" and "No one believed them...", 2026-11-22)
# AGENTS.md prompt rules that can be checked in text (outside feedback, 2026-12-04: rules as checks, not notes)
# a light beam: klein drew "projector beam" as a searchlight from the sky and LTX kept it (Row Thirteen, 2026-11-25)
_BEAM = re.compile(r"\b(projector beams?|light beams?|beams? of light|searchlights?|shafts? of light|light rays?)\b",
                   re.IGNORECASE)
# naming text makes LTX and klein draw it (burned-in subtitles), even "no text"
_TEXTY = re.compile(r"\b(subtitles?|captions?|on-screen text|title cards?|text|letters|lettering|written words)\b",
                    re.IGNORECASE)
# people named in a shot without people: "nobody comes" walked men into Row Thirteen's empty lot (2026-11-25)
# (crowd shots without cast are fine; it's naming the absence that brings people in)
_PEOPLE = re.compile(r"\b(nobody|no one|no-one|no people|no person|no man|no woman|no figures?|empty of people)\b",
                     re.IGNORECASE)
# a gaze at the camera, also negated: naming the camera draws the eyes to it (The January Truck, 2026-12-03)
_LENS_GAZE = re.compile(r"\b(look\w*|star\w*|gaz\w*|glanc\w*|eyes?)\b[^.;]{0,25}?\b(at|into|to|toward)\s+the\s+"
                        r"(camera|lens|viewer)\b", re.IGNORECASE)


def prompt_problems(film: FilmScript) -> list[str]:
    """The written rules for picture and video prompts (AGENTS.md), checked in the shots' text."""
    out = []
    ids = {c.id.lower() for c in film.cast}
    for i, s in enumerate(film.shots, 1):
        drawn = f"{s.image_prompt} {s.action}"
        if (m := _BEAM.search(f"{drawn} {setting_of(film, i - 1)}")):
            out.append(f"shot {i}: '{m.group(0)}': never write light beams, they are drawn as searchlights from the "
                       "sky; say where the light falls instead")
        if (m := _TEXTY.search(f"{drawn} {s.sound}")):
            out.append(f"shot {i}: '{m.group(0)}' in the picture, action or sound: naming text makes it appear on "
                       "screen; leave it out (also 'no text')")
        if not s.characters and (m := _PEOPLE.search(drawn)):
            out.append(f"shot {i}: '{m.group(0)}' in a shot without people: an empty shot must not mention people "
                       "at all; describe only what is there")
        named = {w.lower() for w in re.findall(r"\b[A-Z][A-Z0-9_]{1,}\b", drawn)} & ids
        if (missing := sorted(named - {c.lower() for c in s.characters})):
            out.append(f"shot {i}: {', '.join(x.upper() for x in missing)} in the picture but not in characters: "
                       "every visible person needs their portrait (add them, or leave them out of the prompt)")
        if len(s.characters) >= 2 and (m := _LENS_GAZE.search(drawn)):
            out.append(f"shot {i}: '{m.group(0)}': people in a conversation look at each other; say where they look "
                       "('eyes on the woman's face'), never mention the camera in a gaze")
    return out


EXAMPLE_LINES = ("it's just a rumor folks", "did you see it with your own eyes", "put one right between its eyes",
                 "something is out there", "no one believed them", "no one believed it", "you need to be prepared")


def _line_words(text: str) -> str:
    return " ".join(re.findall(r"[a-z']+", plain(text).lower().replace("\u2019", "'")))


def problems(film: FilmScript, seconds: float, whole: bool = True, cold_open: bool = False,
             narrator_end: bool = False) -> list[str]:
    """What's wrong with a film script (empty = fine). `whole=False`: only the shots' own rules (a movie scene
    written on its own). `cold_open`: a short film must open on a character saying a line (FILM_COLD_OPEN)."""
    out = []
    first = film.shots[0] if film.shots else None
    if cold_open and whole and first and not is_movie(film) and film.format != "quick" and (
            first.speaker == "narrator" or first.kind != "dialogue" or silent(first)):
        out.append("shot 1: open cold on a face: a 'dialogue' shot (medium close-up) where a character says a short, "
                   "tense line from the first second (a denial, a fear, a question); the narrator and the wide shot "
                   "come after")
    ids = {c.id for c in film.cast}
    if not film.cast:
        out.append("the cast is empty")
    if (clash := ids & {p.id for p in film.props}):
        out.append(f"props and characters share ids {sorted(clash)}")
    if "narrator" in ids or any(c.voice == "narrator" for c in film.cast):
        out.append("the narrator is not a cast member; remove it from the cast (use speaker 'narrator' in shots)")
    spoken = sum(1 for s in film.shots if s.speaker in ids and s.speaker != "narrator" and not silent(s))
    need = MIN_CHARACTER_LINES.get(film.format, 1)
    if whole and spoken < need:
        out.append(f"only {spoken} line(s) are spoken by characters; a {film.format} needs at least {need}")
    if whole and film.format in ("trailer", "movie") and len(film.cast) > 1 and not any(
            s.kind == "dialogue" and s.speaker in s.characters and len(s.characters) == 2 for s in film.shots):
        out.append("no two-shot: at least one dialogue shot must show two characters, one speaking to the other "
                   "who listens and reacts")  # the user's favourite shot type (2026-11-22)
    for i, s in enumerate(film.shots, 1):
        if (is_movie(film) or film.format == "quick") and silent(s) and s.seconds <= 0:
            out.append(f"shot {i}: a silent shot needs its length in seconds")
        if s.speaker != "narrator" and s.speaker not in ids:
            out.append(f"shot {i}: speaker '{s.speaker}' is not 'narrator' or a cast id")
        unknown = [c for c in s.characters if c not in ids]
        if unknown:
            out.append(f"shot {i}: characters {unknown} are not cast ids")
        if len(s.characters) > 2:
            out.append(f"shot {i}: {len(s.characters)} characters visible (max 2)")
        props = {p.id for p in film.props}
        if (bad := [p for p in s.props if p not in props]):
            out.append(f"shot {i}: unknown props {bad}")
        if len(s.characters) + len(s.props) > 2:
            out.append(f"shot {i}: {len(s.characters)} characters + {len(s.props)} props; a keyframe takes at most 2 "
                       "reference pictures")
        if s.kind == "dialogue" and s.speaker not in s.characters:
            out.append(f"shot {i}: a dialogue shot must show its speaker")
        if s.kind == "dialogue" and silent(s):
            out.append(f"shot {i}: a dialogue shot needs a line (a silent beat is 'action' or 'quiet')")
        copied = next((e for e in EXAMPLE_LINES if e in _line_words(s.line)), None)
        if copied and not is_promo(s):
            out.append(f"shot {i}: '{copied}' is an example from the instructions; write this film's own words")
        if len(plain(s.line).split()) > 18:
            out.append(f"shot {i}: line has {len(plain(s.line).split())} words (max 16)")
    out += prompt_problems(film)
    known = {sc.scene for sc in film.scenes}
    least, most = (1, 2) if film.format == "quick" else LEGEND_SCENES if one_take(film) else (2, 3)  # legends: short scenes are fine (Row Thirteen)
    if is_movie(film):
        if whole and len(film.scenes) < 3:
            out.append(f"a movie needs at least 3 scenes; you wrote {len(film.scenes)}")
        if any(s.scene not in known for s in film.shots):
            out.append("every shot's scene number must be one of the scenes in scenes[]")
    elif not least <= len(film.scenes) <= most:
        out.append(f"write {least}-{most} scenes (each one place and time) in scenes[]; you wrote {len(film.scenes)}")
    elif any(s.scene not in known for s in film.shots):
        out.append("every shot's scene number must be one of the scenes in scenes[]")
    if _PROMO.search(film.tagline) or re.search(r"coming soon", film.tagline, re.IGNORECASE):
        out.append("the tagline must be a teaser line, not about theaters, seasons or coming soon")
    if one_take(film):
        if any(is_promo(s) for s in film.shots):
            out.append(f"a {film.format} has no promo line: end on the story's last moment")
        for group in take_groups(film):
            need = sum(shot_need(film.shots[i]) for i in group)
            if need > TAKE_SECONDS - 1:
                if is_movie(film):
                    out.append(f"the take starting at shot {group[0] + 1} needs about {need:.0f} s; a take is at most "
                               f"{TAKE_SECONDS - 1:.0f} s: start a new take (new_take: true) on a later shot")
                else:
                    out.append(f"scene {film.shots[group[0]].scene} needs about {need:.0f} s of lines; one scene is "
                               f"one continuous take of at most {TAKE_SECONDS - 1:.0f} s: shorten its lines or move "
                               "some to another scene")
        if len({film.shots[g[0]].scene for g in scene_groups(film)}) != len(scene_groups(film)):
            out.append("each scene's shots must be together, in one run (a scene is one continuous take)")
    elif film.shots and not is_promo(film.shots[-1]):
        out.append("the last shot must be the narrator's promo line, e.g. 'This winter... at a theater near you.'")
    if narrator_end and film.format in ("trailer", "legend"):  # the narrator only at the very end
        told = [i for i, s in enumerate(film.shots) if s.speaker == "narrator" and not is_promo(s) and not silent(s)]
        last_scene = film.shots[-1].scene if film.shots else 0
        early = [i for i in told if (film.format == "legend" and film.shots[i].scene != last_scene)
                 or (film.format == "trailer" and i < len(film.shots) - 2)]
        if len(told) > 1 or early:
            where = "in the last scene" if film.format == "legend" else "right before the promo"
            out.append(f"the narrator speaks in shots {[i + 1 for i in told]}; it may speak at most once, {where}: "
                       "give those moments to the characters")
        if film.format == "legend" and whole and spoken < 3:
            out.append(f"only {spoken} line(s) are spoken by characters; the characters tell a legend: at least 3")
    if film.format == "trailer":  # the characters carry a trailer; the narrator only frames it
        told = [s for s in film.shots if s.speaker == "narrator" and not is_promo(s)]
        if len(told) > 3:
            out.append(f"a trailer has at most 3 narrator lines plus the promo; you wrote {len(told)}: give the "
                       "other moments to the characters")
    if is_movie(film):  # a movie's length is its shots' planned seconds, not a word count
        total = sum(shot_need(s) for s in film.shots)
        if seconds and not 0.7 * seconds <= total <= 1.3 * seconds:
            out.append(f"the shots add up to about {total:.0f} s; {'the scene' if not whole else 'the film'} "
                       f"should be about {seconds:.0f} s")
        return out
    if film.format == "quick":
        if any(s.speaker == "narrator" and not silent(s) for s in film.shots):
            out.append("a quick action film has no narrator: the characters act it out (short exclamations at most)")
        if (n := _words(film)) > QUICK_WORDS:
            out.append(f"the lines have {n} words; a quick action film has at most {QUICK_WORDS}: let the action tell it")
        total = sum(shot_need(s) for s in film.shots)
        if whole and not QUICK_SECONDS[0] <= total <= QUICK_SECONDS[1]:
            out.append(f"the shots add up to about {total:.0f} s; a quick action film is "
                       f"{QUICK_SECONDS[0]}-{QUICK_SECONDS[1]} s (give silent shots their seconds)")
        return out
    if one_take(film):  # legends: a word budget per scene (one take each), not a total
        top = LEGEND_SCENE_WORDS[1]
        for group in scene_groups(film):
            n = sum(len(plain(film.shots[i].line).split()) for i in group)
            if n > top:
                out.append(f"scene {film.shots[group[0]].scene} has {n} spoken words; at most {top} per scene "
                           "(about 10-26)")
        lo, hi = LEGEND_WORDS
        if whole and not lo <= (n := _words(film)) <= hi:
            out.append(f"the lines have {n} words in total; a legend has {lo}-{hi} (about 10-26 per scene)")
        return out
    lo, hi = word_range(film.format, seconds)
    n = _words(film)
    if not lo <= n <= hi:
        out.append(f"the lines have {n} words in total; write {lo}-{hi}")
    return out


def outline_problems(o, seconds: float) -> list[str]:
    from shorts.models import MovieOutline  # noqa: F401 (type of o)

    out = []
    ids = {c.id for c in o.cast}
    if not o.cast:
        out.append("the cast is empty")
    if "narrator" in ids or any(c.voice == "narrator" for c in o.cast):
        out.append("the narrator is not a cast member; remove it from the cast")
    if (clash := ids & {p.id for p in o.props}):
        out.append(f"props and characters share ids {sorted(clash)}")
    if not 1 <= len(o.acts) <= 4:
        out.append(f"write 1-4 acts; you wrote {len(o.acts)}")
    acts = {a.act for a in o.acts}
    if len(o.scenes) < 3:
        out.append(f"write at least 3 scenes; you wrote {len(o.scenes)}")
    if [sc.scene for sc in o.scenes] != list(range(1, len(o.scenes) + 1)):
        out.append("number the scenes 1, 2, 3... in film order")
    for sc in o.scenes:
        if sc.act not in acts:
            out.append(f"scene {sc.scene}: act {sc.act} is not one of the acts")
        if (bad := [c for c in sc.characters if c not in ids]):
            out.append(f"scene {sc.scene}: characters {bad} are not cast ids")
        if not 8 <= sc.seconds <= 75:
            out.append(f"scene {sc.scene}: {sc.seconds:.0f} s; a scene is 10-60 s")
        if not sc.setting.strip() or not sc.summary.strip():
            out.append(f"scene {sc.scene}: write its setting and summary")
    total = sum(sc.seconds for sc in o.scenes)
    if not 0.85 * seconds <= total <= 1.15 * seconds:
        out.append(f"the scenes add up to {total:.0f} s; the film should be about {seconds:.0f} s")
    return out


def _clean(film: FilmScript) -> None:
    """Repairs that don't need the LLM: unknown or extra characters dropped, dialogue without its speaker shown
    becomes a voice-over (action), a character's line with the character on screen becomes dialogue."""
    film.cast = [c for c in film.cast if c.id != "narrator" and c.voice != "narrator"]
    ids = {c.id for c in film.cast}
    for k, s in enumerate(film.shots):
        if is_movie(film):  # a take may go on from the previous take's last frame; inside a take it can't
            if k == 0:
                s.new_take = True
            if s.continues and (k == 0 or not s.new_take):
                s.continues = False
        elif s.continues and (k == 0 or film.shots[k - 1].scene != s.scene or one_take(film)):
            s.continues = False  # nothing to continue from
        s.characters = [c for c in dict.fromkeys(s.characters) if c in ids][:2]
        s.props = [p for p in dict.fromkeys(s.props) if p in {x.id for x in film.props}][:2 - len(s.characters)]
        if s.speaker not in ids:
            s.speaker = "narrator"
        # delivery marks: only the narrator's TTS performs them (LTX speaks characters' lines), and [emotion]
        # sounded weird to the user (2026-11-22): the rest stay. In characters' lines LTX acts them out from the
        # video prompt, a [pause] as a silent beat between the sentences (the Mothman witness, 2026-11-22)
        keep = ("pause", "loud", "soft", "slow", "joy", "fear", "sad")
        s.line = re.sub(r"\s{2,}", " ", MARK.sub(lambda m: m.group(0) if m.group(1).lower() in keep else " ",
                                                 s.line)).strip()
        if silent(s):  # a silent beat (movies): nobody speaks in it
            s.speaker = "narrator"
            if s.kind == "dialogue":
                s.kind = "action"
        if s.kind == "dialogue" and s.speaker not in s.characters:
            s.kind = "action"
        elif s.kind != "dialogue" and s.speaker in ids and s.speaker in s.characters:
            s.kind = "dialogue"  # a character on screen saying their line: LTX animates them saying it (as a
