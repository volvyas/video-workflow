"""`shorts film`: short photorealistic 1950s-60s style sci-fi films (trailer, narrated story or dialogue).

A film run is a normal run (`kind: film`) that reuses voice, align, music, storyboard and assembly. What differs:
- script: the LLM writes film.json (format, look, cast, shots); script.json is derived from it for the rest of
  the pipeline (one scene per shot, the shot's line as its narration);
- review: skipped (fiction, nothing to fact-check);
- cast: a photorealistic portrait per character (IMAGE_PROVIDER, e.g. Z-Image) and a voice sample per character
  (a Kokoro preset, cloned per line by the Chatterbox TTS);
- voice: each line in its speaker's voice (narrator = the default TTS voice), plus a voice effect
  (alien, robot, radio);
- images: each shot's first frame built from the portraits of the characters in it (FILM_IMAGE_PROVIDER=klein),
  so faces and clothes stay the same across shots;
- motion: dialogue shots lip-sync to the line, action shots get LTX motion with generated sound, quiet shots
  use parallax;
- assemble: the action shots' sound under the voices, no whooshes, and the era grade (B&W or Technicolor,
  grain, gate weave).
"""

from __future__ import annotations

import json
import logging
import math
import re
import shutil
from pathlib import Path

from shorts.context import Context
from shorts.media import ffmpeg
from shorts.media.speech import MARK, plain
from shorts.models import FilmScript, FilmShot, Idea, MusicSpec, Scene, Script
from shorts.prompts import render
from shorts.providers.base import ProviderError
from shorts.run import Run

log = logging.getLogger("shorts.film")

FORMATS = ("trailer", "story", "dialogue", "legend", "movie", "quick")
# quick: a 15-20 s action gag (the user, 2026-12-04: "two cavemen play rock-paper-scissors, the winner takes the
# meat"; "blue foam bursts into a scientist's face"): two continuous takes (the setup, then the payoff), characters
# acting, no narrator, at most a few short exclamations, any era (the film's own `style`), LTX sound + music
# movie: `shorts movie`, a 3-5 minute 16:9 film of any genre (the user, 2026-11-29). It is a legend made long: its
# scenes are filmed as continuous takes (a scene longer than one take is several, split at `new_take` shots), the
# script is written as an outline and then scene by scene, and the run's sizes are the MOVIE_* settings.
# legend: "Urban Legends: <name>" shorts that tell the legend (the user, 2026-11-24: not trailers, no promo at the end).
# Each scene is ONE continuous LTX take (up to TAKE_SECONDS) cut into its shots at the lines: the user picked one
# 20 s generation over chained clips in the long-take test (scratch/film/longtake/compare_ABC.mp4).
TAKE_SECONDS = 20.0
LOOKS = ("technicolor", "black_and_white")
WORDS_PER_SECOND = 2.6
SHOT_SECONDS = 6.5  # long takes: LTX at 576x1024 renders 10 s clips in ~70 s
RETRIES = 2

# 1950s-60s films had practical effects only: miniatures on wires, smoke, sparks, rubber suits, painted backdrops.
# Don't name smoke, fire or suits here: the image model then adds smoke and fire to every shot and a man in a black
# suit next to the monster.
PRACTICAL = ("any spacecraft is a matte unlit metal studio miniature, any giant creature is a detailed practical "
             "model, nothing glows, everything lit by ordinary film studio lights")
LOOK_PROMPT = ("1950s science fiction movie still, photorealistic, Technicolor color film, 35mm, fine film grain, "
               f"{PRACTICAL}, vertical 9:16 frame, no text, no letters, no signs")
PORTRAIT = ("1950s science fiction film still, photorealistic, {look}, upper body, facing the camera, plain grey "
            "studio backdrop, Technicolor color film, 35mm, fine film grain, soft studio key light")
CREATURE_PORTRAIT = ("1950s science fiction film still, photorealistic, {look}, the whole body seen from the side in "
                     "its natural stance (an insect or animal low on its legs, body level), plain grey studio "
                     "backdrop, Technicolor color film, 35mm, fine film grain, soft studio key light")
PROP_PICTURE = ("1950s film still, photorealistic, {look}, the whole object in the frame, plain grey studio backdrop, "
                "Technicolor color film, 35mm, fine film grain, soft studio key light, no people")
NEGATIVE = ("cartoon, illustration, painting, 3d render, cgi, anime, text, letters, watermark, deformed, "
            "extra fingers, bad anatomy, modern clothes")



def is_movie(film: FilmScript) -> bool:
    return film.format == "movie"


def landscape(film: FilmScript) -> bool:
    return film.aspect == "landscape"


def look_prompt(film: FilmScript) -> str:
    """The style line of every keyframe: the 1950s sci-fi look, or the film's own `style` (movies, any genre)."""
    if not film.style.strip():
        base = LOOK_PROMPT
        return base.replace("vertical 9:16 frame", "wide 16:9 frame") if landscape(film) else base
    frame = "wide 16:9 frame" if landscape(film) else "vertical 9:16 frame"
    return f"{film.style.strip().rstrip('.')}, photorealistic movie still, {frame}, no text, no letters, no signs"


def _studio(film: FilmScript | None, template: str) -> str:
    """A portrait/prop template in the film's own style instead of the 1950s one."""
    if film is None or not film.style.strip():
        return template
    tail = template.split("{look}", 1)[1]
    tail = re.sub(r",\s*Technicolor color film, 35mm, fine film grain", "", tail)
    return f"{film.style.strip().rstrip('.')}, photorealistic film still, {{look}}{tail}"


def negative(film: FilmScript | None) -> str:
    """Keyframe negative prompt; a film in another era may show modern clothes."""
    if film is not None and film.style.strip():
        return NEGATIVE.replace(", modern clothes", "")
    return NEGATIVE


def sizes(app, film: FilmScript) -> dict[str, int]:
    """Keyframe, LTX and output sizes for a film: the shorts' portrait settings, or the MOVIE_* ones."""
    if landscape(film):
        return {"image_width": app.movie_image_width, "image_height": app.movie_image_height,
                "video_width": app.movie_video_width, "video_height": app.movie_video_height,
                "ltx_width": app.movie_ltx_width, "ltx_height": app.movie_ltx_height}
    return {"image_width": app.image_width, "image_height": app.image_height, "video_width": app.video_width,
            "video_height": app.video_height, "ltx_width": 0, "ltx_height": 0}


def app_for(app, run: Run):
    """The settings with this run's frame sizes (landscape movies), for assembly and previews."""
    if not is_film(run) or not (run.path / "film.json").exists():
        return app
    f = load(run)
    if not landscape(f):
        return app
    z = sizes(app, f)
    return app.model_copy(update={k: z[k] for k in ("image_width", "image_height", "video_width", "video_height")})


class styled_motion:
    """A movie's LTX settings while its shots render: the landscape size and the film's own style line (the
    provider's default style is the 1950s sci-fi one). Restored afterwards; other providers are left alone."""

    def __init__(self, provider, film: FilmScript, app):
        self.p, self.film, self.app, self.old = provider, film, app, {}

    def __enter__(self):
        st = getattr(self.p, "settings", None)
        if st is None:
            return self.p
        new = {}
        if landscape(self.film) and hasattr(st, "width"):
            z = sizes(self.app, self.film)
            new.update(width=z["ltx_width"], height=z["ltx_height"])
        if self.film.style.strip() and hasattr(st, "style"):
            new["style"] = f"{self.film.style.strip().rstrip('.')}, photorealistic"
            if hasattr(st, "negative"):
                new["negative"] = st.negative.replace("modern clothes, smartphone, ", "")
        for k, v in new.items():
            self.old[k] = getattr(st, k)
            setattr(st, k, v)
        return self.p

    def __exit__(self, *exc):
        for k, v in self.old.items():
            setattr(self.p.settings, k, v)
        return False


VOICE_EFFECTS = {
    "alien": "aresample=24000,asetrate=24000*0.84,aresample=24000,atempo=1.19,aecho=0.7:0.6:35|70:0.35|0.2,"
             "chorus=0.6:0.8:40:0.4:0.25:2",
    "robot": "afftfilt=real='hypot(re,im)*cos(0)':imag='hypot(re,im)*sin(0)':win_size=512:overlap=0.75,"
             "aecho=0.8:0.6:12:0.4",
    "radio": "highpass=f=350,lowpass=f=3200,acompressor=threshold=0.1:ratio=6,volume=1.6",
    # the 1950s trailer announcer: lower pitch at the same pace, warm low end, period bandwidth, a little room
    "announcer": "aresample=24000,asetrate=24000*0.9,aresample=24000,atempo=1.1111,highpass=f=70,"
                 "equalizer=f=140:t=q:w=1:g=4,equalizer=f=3000:t=q:w=1.5:g=2,lowpass=f=7000,"
                 "acompressor=threshold=0.125:ratio=3:attack=10:release=200,aecho=0.8:0.4:45:0.12",
}


# ------------------------------------------------------------ runs
def is_film(run: Run) -> bool:
    return run.manifest.kind == "film"


def create(ctx: Context, premise: str, fmt: str = "auto", look: str = "auto", promo: str = "",
           minutes: float | None = None) -> Run:
    """`promo`: the narrator's closing line instead of the season one, e.g. "The Mothman... Check your theater
    today!" (it must name the theater and a when: today, tonight, now, a season, soon). `minutes`: a movie's
    length (MOVIE_MINUTES when not given)."""
    if promo and not _PROMO.search(promo):
        raise ValueError("the promo line must name the theater and when (today, tonight, now, a season, soon)")
    if fmt not in ("auto", *FORMATS):
        raise ValueError(f"format must be auto, {', '.join(FORMATS)}")
    if look not in ("auto", *LOOKS):
        raise ValueError(f"look must be auto, {', '.join(LOOKS)}")
    idea = Idea(title=premise[:60], hook="", angle=premise, why_it_works="")
    # films: the date only (yyyymmdd), the user doesn't need the time in the folder name (2026-11-22)
    run = Run.create(ctx.app.runs_dir, "film", idea, ctx.new_seed(), stamp="%Y%m%d")
    run.manifest.kind = "film"
    run.save()
    run.write_json("film_request.json", {"premise": premise, "format": fmt, "look": look,
                                         **({"promo": promo} if promo else {}),
                                         **({"minutes": minutes or ctx.app.movie_minutes} if fmt == "movie" else {})})
    return run


def create_from(ctx: Context, script: FilmScript, premise: str = "") -> Run:
    """A film run from a hand-written script (film.json): the script stage is done, the rest runs as usual."""
    run = create(ctx, premise or script.film_title, script.format, script.look)
    _clean(script)
    run.write_json("film.json", script)
    run.write_json("script.json", to_script(script))
    run.finish("script", format=script.format, look=script.look, shots=len(script.shots), hand_written=True)
    return run


def load(run: Run) -> FilmScript:
    return FilmScript.model_validate_json((run.path / "film.json").read_text())


def request(run: Run) -> dict:
    return json.loads((run.path / "film_request.json").read_text())


# ------------------------------------------------------------ script
def _words(film: FilmScript) -> int:
    return sum(len(plain(s.line).split()) for s in film.shots)


# share of the shot time that is spoken: trailers are short punchy lines over longer shots
# thrillers: short tense lines over long takes, with silences (measured: the LLM writes ~65-90 words for 55 s)
SPOKEN = {"trailer": 0.5, "story": 0.65, "dialogue": 0.75, "legend": 0.6, "quick": 0.15}
# legends: words per scene instead of a total. A total of 72-98 words plus the 19 s limit per take was too hard to
# balance: Qwen3.8-27B, Gemma 4 31B and Gemma 4 26B all failed it in 3 tries (2026-12-03). 26 words + breaths fill a
# take; the finished legends had 54-67 words in 3-4 scenes
LEGEND_SCENES = (2, 3)  # 3-4 until 2026-12-04; 20-25 s films have room for 2-3
LEGEND_SCENE_WORDS = (10, 26)  # asked for; only the top is enforced: a short beat ("Tommy? Tommy!") is fine
LEGEND_WORDS = (25, 65)  # the whole legend (40-90 for the 35-45 s legends before 2026-12-04)


def words_text(fmt: str, seconds: int) -> str:
    """The word budget as the script prompt states it."""
    if fmt == "quick":
        return f"at most {QUICK_WORDS} words in all, or none (short exclamations; the action tells it)"
    if fmt == "legend":
        return (f"about {LEGEND_SCENE_WORDS[0]}-{LEGEND_SCENE_WORDS[1]} words per scene (never more than "
                f"{LEGEND_SCENE_WORDS[1]}) in {LEGEND_SCENES[0]}-{LEGEND_SCENES[1]} scenes, "
                f"{LEGEND_WORDS[0]}-{LEGEND_WORDS[1]} words in all")
    lo, hi = word_range(fmt if fmt != "auto" else "story", seconds)
    return f"{lo}-{hi} words"


MIN_CHARACTER_LINES = {"trailer": 4, "story": 1, "dialogue": 4, "legend": 1, "movie": 4, "quick": 0}
QUICK_SECONDS = (12, 22)  # a quick action gag, all its beats
QUICK_WORDS = 12  # short exclamations at most


def word_range(fmt: str, seconds: int) -> tuple[int, int]:
    target = seconds * WORDS_PER_SECOND * SPOKEN.get(fmt, 0.85)
    return int(target * 0.85), int(target * 1.15)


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


_WHEN = r"summer|winter|spring|fall|autumn|coming soon|soon|today|tonight|now"
_PROMO = re.compile(rf"\b({_WHEN})\b.*\b(theat(er|re)s?|cinemas?|screens?)\b"
                    rf"|\b(theat(er|re)s?|cinemas?)\b.*\b({_WHEN})\b", re.IGNORECASE)


def one_take(film: FilmScript) -> bool:
    """Each scene is one continuous take (legends) or a few (movies), cut into its shots at the lines."""
    return film.format in ("legend", "movie", "quick")


def take_groups(film: FilmScript) -> list[list[int]]:
    """Shot indexes grouped by continuous take: a legend's scene is one take; a movie's scene is split where a shot
    starts a new take (`new_take`)."""
    out: list[list[int]] = []
    for g in scene_groups(film):
        for i in g:
            if out and i != g[0] and not (is_movie(film) and film.shots[i].new_take):
                out[-1].append(i)
            else:
                out.append([i])
    return out


def silent(shot) -> bool:
    """A beat with no line (movies): its audio is silence of its planned length."""
    return not plain(shot.line).strip()


def shot_need(shot) -> float:
    """Seconds a shot needs: its line with a breath, or its planned length (movies), whichever is longer."""
    return max(0.0 if silent(shot) else line_seconds(shot), shot.seconds)


def line_seconds(shot) -> float:
    """About how long a shot's line takes to say, with its pauses and a breath after it."""
    pauses = sum(float(m) for m in re.findall(r"\[\s*pause\s+(\d+(?:\.\d+)?)\s*\]", shot.line, re.IGNORECASE))
    n = len(plain(shot.line).split())
    return n / 2.4 + pauses + (1.8 if shot.kind == "dialogue" else 0.8)


def is_promo(shot) -> bool:
    return shot.speaker == "narrator" and bool(_PROMO.search(shot.line))


def promo_line(today=None) -> str:
    """The narrator's closing line with the coming season."""
    import datetime

    m = (today or datetime.date.today()).month
    season = {12: "spring", 1: "spring", 2: "spring", 3: "summer", 4: "summer", 5: "summer", 6: "fall", 7: "fall",
              8: "fall", 9: "winter", 10: "winter", 11: "winter"}[m]
    return f"This {season}... at a theater near you."


def add_promo(film: FilmScript, line: str = "") -> None:
    """Append the promo shot when the script has none: the narrator over the film's closing image."""
    if not film.shots or is_promo(film.shots[-1]):
        return
    last = film.shots[-1]
    film.shots.append(last.model_copy(update={
        "speaker": "narrator", "line": line or promo_line(), "kind": "quiet", "accent": "",
        "action": "The scene holds; a slow camera push-in", "sound": last.sound}))


def to_script(film: FilmScript) -> Script:
    """The pipeline's per-scene script: one scene per shot, the line as narration."""
    scenes = []
    last = len(film.shots) - 1
    for i, s in enumerate(film.shots):
        text = film.film_title if i == 0 else film.tagline if i == last else ""
        scenes.append(Scene(narration=s.line, image_prompt=s.image_prompt, motion_prompt=s.action,
                            camera=s.camera, on_screen_text=text, accent=s.accent))
    return Script(title=film.title, description=film.description, tags=film.tags,
                  visual_style=film.look.replace("_", " "), scenes=scenes, music=film.music)


# FILM_COLD_OPEN: viewers decide in the first second; the Mothman trailer, a face saying "It's an owl, for sure." at
# once, kept 64 % of them, the films opening on a still wide shot or a title over the face 50 % (2026-12-02)
COLD_OPEN = """- COLD OPEN: shot 1 is a 'dialogue' shot, a medium close-up of a character whose face is clearly visible, saying
  a short, tense line from the very first second (a denial, a fear, an urgent question) that makes the viewer
  wonder what is going on. No narrator and no wide establishing shot first: they come after it."""


# FILM_NARRATOR_END: YouTube retention graphs (2026-12-04) dropped at every narrator line (Mothman trailer 85 -> 55 %
# at "Something was watching them...", Row 13 at both its narrator lines) and held through characters' lines; so
# the characters tell it and the narrator speaks only at the very end
NARRATOR_RULES = {
    True: ("  * NO narrator before the end: the characters carry the whole trailer. The narrator speaks only in the\n"
           "    last shots: at most one short teaser fragment right before the promo, then the promo.",
           "the CHARACTERS tell it: one of them says the legend's rule on camera (a\n"
           "  warning, a mother's order, a scared friend's whisper), the others react and speak. The narrator speaks at\n"
           "  most once, in the last scene (the chilling end), or not at all; the title is shown as on-screen text,\n"
           "  nobody reads it."),
    False: ("  * The narrator only frames it, in 2-3 short fragments (\"Something is out there...\", \"No one believed\n"
            "    them...\") plus the promo; never narrate what happens next.",
            "the narrator tells it (the rule, what happened, the chilling end) and the\n"
            "  characters speak 1-3 short lines inside the scenes."),
}


def narrator_rules(end: bool) -> dict[str, str]:
    trailer, legend = NARRATOR_RULES[end]
    return {"trailer_narrator": trailer, "legend_telling": legend}


def write_script(ctx: Context, run: Run) -> FilmScript:
    req = request(run)
    if req["format"] == "movie":
        return write_movie(ctx, run, req)
    seconds = ctx.app.film_target_seconds
    shots = max(4, round(seconds / SHOT_SECONDS))  # 25 s films: 3-5 shots (min was 6 for 55 s)
    words = words_text(req["format"], seconds)
    system = render("film_system", ctx.app.prompts_dir, seconds=seconds, words=words, shots=f"{shots - 1}-{shots + 1}",
                    cold_open=COLD_OPEN if ctx.app.film_cold_open and req["format"] != "quick" else "",
                    **narrator_rules(ctx.app.film_narrator_end))
    base = render("film_user", ctx.app.prompts_dir, premise=req["premise"], format=req["format"], look=req["look"],
                  history="")
    llm = ctx.llm("script")
    best, best_n, feedback = None, 10**6, ""
    for attempt in range(RETRIES + 1):
        film = llm.generate_json(system=system, prompt=base + feedback, schema=FilmScript)
        if req["format"] != "quick":  # quick films are mostly silent action beats
            film.shots = [s for s in film.shots if s.line.strip()]
        if req["format"] != "auto":
            film.format = req["format"]
        if req["look"] != "auto":
            film.look = req["look"]
        issues = problems(film, seconds, cold_open=ctx.app.film_cold_open, narrator_end=ctx.app.film_narrator_end)
        if len(issues) < best_n:
            best, best_n = film, len(issues)
        if not issues:
            break
        log.info("[%s] film script attempt %d: %s", run.id, attempt + 1, "; ".join(issues[:4]))
        feedback = "\n\nYour previous answer had these problems, fix them all:\n- " + "\n- ".join(issues)
    if best is None or not best.shots:
        raise ProviderError("the film script has no shots")
    _clean(best)
    if one_take(best):  # a legend ends on its story, without a promo or a closing tagline
        best.tagline = ""
        if best.format == "quick":  # the action starts in the first frame; the title is only on YouTube
            best.film_title = ""
        best.shots = [s for s in best.shots if not is_promo(s)] or best.shots
    else:
        add_promo(best, req.get("promo", ""))
        best.shots[-1].line = req.get("promo") or promo_line()  # the user's promo, or the coming season
    if _PROMO.search(best.tagline) or re.search(r"coming soon", best.tagline, re.IGNORECASE):
        best.tagline = ""  # the promo cards say it; the same words twice on the closing image
    run.write_json("film.json", best)
    run.write_json("script.json", to_script(best))
    run.stage("script").notes.update({"format": best.format, "look": best.look, "shots": len(best.shots),
                                      "cast": [c.id for c in best.cast],
                                      "problems": problems(best, seconds, cold_open=ctx.app.film_cold_open,
                                                           narrator_end=ctx.app.film_narrator_end)})
    return best


MOVIE_DRAFT = "movie_draft.json"


def _best_json(llm, system: str, prompt: str, schema, check, label: str):
    """The LLM's answer with the fewest problems, retried with the problems as feedback."""
    best, best_n, feedback = None, 10**6, ""
    for attempt in range(RETRIES + 1):
        got = llm.generate_json(system=system, prompt=prompt + feedback, schema=schema)
        issues = check(got)
        if len(issues) < best_n:
            best, best_n = got, len(issues)
        if not issues:
            break
        log.info("%s attempt %d: %s", label, attempt + 1, "; ".join(issues[:4]))
        feedback = "\n\nYour previous answer had these problems, fix them all:\n- " + "\n- ".join(issues)
    return best, check(best) if best is not None else ["no answer"]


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


def _outline_film(o, shots: list[FilmShot]) -> FilmScript:
    return FilmScript(title=o.title, description=o.description, tags=o.tags, format="movie", look=o.look,
                      film_title=o.film_title, tagline=o.tagline, cast=o.cast, props=o.props, scenes=o.scenes,
                      shots=shots, music=o.acts[0].music if o.acts else MusicSpec(), aspect="landscape",
                      style=o.style, aged=o.aged, acts=o.acts)


def write_movie(ctx: Context, run: Run, req: dict) -> FilmScript:
    """A movie script in two steps: the outline (acts and scenes), then each scene's shots with the outline and
    the previous scene in view. Progress is kept in movie_draft.json, so a stopped run goes on where it was."""
    from shorts.models import MovieOutline, MovieSceneShots

    seconds = float(req.get("minutes") or ctx.app.movie_minutes) * 60
    llm = ctx.llm("script")
    draft = run.path / MOVIE_DRAFT
    state = json.loads(draft.read_text()) if draft.exists() else {}
    if "outline" not in state:
        system = render("movie_outline", ctx.app.prompts_dir, seconds=f"{seconds:.0f}",
                        minutes=f"{seconds / 60:g}", scenes=f"{max(3, round(seconds / 25))}-{max(4, round(seconds / 15))}")
        prompt = f"Premise: {req['premise']}\nLook: {req.get('look', 'auto')}"
        o, issues = _best_json(llm, system, prompt, MovieOutline, lambda x: outline_problems(x, seconds),
                               f"[{run.id}] movie outline")
        if o is None or not o.scenes:
            raise ProviderError("the movie outline has no scenes")
        state = {"outline": o.model_dump(), "outline_problems": issues, "scenes": {}}
        draft.write_text(json.dumps(state, indent=2, ensure_ascii=False))
    o = MovieOutline.model_validate(state["outline"])
    if req.get("look", "auto") != "auto":
        o.look = req["look"]
    cast = json.dumps({"cast": [c.model_dump() for c in o.cast], "props": [p.model_dump() for p in o.props]},
                      ensure_ascii=False)
    plan = json.dumps({"film_title": o.film_title, "style": o.style,
                       "acts": [{"act": a.act, "summary": a.summary} for a in o.acts],
                       "scenes": [{k: v for k, v in sc.model_dump().items()} for sc in o.scenes]}, ensure_ascii=False)
    prev: list[dict] = []
    for sc in o.scenes:
        key = str(sc.scene)
        if key not in state["scenes"]:
            system = render("movie_scene", ctx.app.prompts_dir, scene_seconds=f"{sc.seconds:.0f}")
            prompt = (f"FILM OUTLINE:\n{plan}\n\nCAST AND PROPS:\n{cast}\n\nPREVIOUS SCENE'S SHOTS:\n"
                      f"{json.dumps(prev, ensure_ascii=False) if prev else '(this is the first scene)'}\n\n"
                      f"WRITE THE SHOTS OF SCENE {sc.scene}: {sc.setting}\n{sc.summary}\n"
                      f"Characters in this scene: {', '.join(sc.characters) or 'none'}. About {sc.seconds:.0f} s.")

            def check(x, sc=sc):
                for s in x.shots:
                    s.scene = sc.scene
                    if not s.speaker.strip():  # a silent beat or the narrator: _clean makes it 'narrator' anyway,
                        s.speaker = "narrator"  # not worth an LLM retry (the Mothman, 2026-11-29)
                if x.shots:
                    x.shots[0].new_take = True
                f = _outline_film(o, x.shots)
                f.scenes = [sc]
                return problems(f, sc.seconds, whole=False)

            got, issues = _best_json(llm, system, prompt, MovieSceneShots, check, f"[{run.id}] movie scene {sc.scene}")
            if got is None or not got.shots:
                raise ProviderError(f"movie scene {sc.scene} has no shots")
            check(got)
            state["scenes"][key] = {"shots": [s.model_dump() for s in got.shots], "problems": issues}
            draft.write_text(json.dumps(state, indent=2, ensure_ascii=False))
        prev = state["scenes"][key]["shots"]
    shots = [FilmShot.model_validate(s) for sc in o.scenes for s in state["scenes"][str(sc.scene)]["shots"]]
    film = _outline_film(o, shots)
    _clean(film)
    if film.shots:
        film.shots[0].sting = False
    run.write_json("film.json", film)
    run.write_json("script.json", to_script(film))
    run.stage("script").notes.update({"format": "movie", "look": film.look, "shots": len(film.shots),
                                      "scenes": len(film.scenes), "takes": len(take_groups(film)),
                                      "seconds": round(sum(shot_need(s) for s in film.shots)),
                                      "cast": [c.id for c in film.cast], "problems": problems(film, seconds)})
    return film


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
            # voice-over over an 'action' shot the face stayed frozen: the screaming reporter, 2026-11-21)


# ------------------------------------------------------------ cast
def cast_dir(run: Run) -> Path:
    return run.path / "cast"


def portrait(run: Run, cid: str) -> Path:
    return run.path / "cast" / f"{cid}.png"


def voice_sample(run: Run, cid: str) -> Path:
    return run.path / "cast" / f"{cid}_voice.wav"


def _voice_map(ctx: Context) -> dict[str, str]:
    return dict(kv.split("=", 1) for kv in ctx.app.film_voices.split(",") if "=" in kv)


def make_cast(ctx: Context, run: Run) -> None:
    film = load(run)
    d = cast_dir(run)
    d.mkdir(parents=True, exist_ok=True)
    for k, c in enumerate(film.cast):
        out = portrait(run, c.id)
        if not out.exists():
            log.info("[%s] cast: portrait of %s", run.id, c.id)
            make_portrait(ctx, c, out, run.manifest.seed + 100 + k, film)
    for k, p in enumerate(film.props):
        out = portrait(run, p.id)
        if not out.exists():
            log.info("[%s] cast: reference picture of prop %s", run.id, p.id)
            make_prop(ctx, p, out, run.manifest.seed + 200 + k, film)
    ctx.unload("image")
    voices = _voice_map(ctx)
    narrator = voice_sample(run, "narrator")
    if ctx.app.film_narrator_voice and not narrator.exists():
        log.info("[%s] cast: narrator voice sample (%s)", run.id, ctx.app.film_narrator_voice)
        _kokoro_sample(ctx, ctx.app.film_narrator_voice, ctx.app.film_voice_sample, narrator)
    for c in film.cast:
        out = voice_sample(run, c.id)
        if out.exists():
            continue
        preset = voices.get(c.voice)
        if not preset:
            continue  # narrator type or unmapped: the default TTS voice
        log.info("[%s] cast: voice sample for %s (%s = %s)", run.id, c.id, c.voice, preset)
        _kokoro_sample(ctx, preset, ctx.app.film_voice_sample, out)
    run.stage("cast").notes.update({"cast": {c.id: {"name": c.name, "voice": c.voice, "effect": c.voice_effect}
                                             for c in film.cast}})


def make_portrait(ctx: Context, c, out: Path, seed: int, film: FilmScript | None = None) -> Path:
    """The character's reference portrait from their look; every shot with them is drawn from it."""
    template = _studio(film, CREATURE_PORTRAIT if _is_creature(c) else PORTRAIT)
    return ctx.image().generate(prompt=template.format(look=c.look),
                                negative=negative(film), width=ctx.app.film_portrait_width,
                                height=ctx.app.film_portrait_height, seed=seed, out_path=out)


def make_prop(ctx: Context, p, out: Path, seed: int, film: FilmScript | None = None) -> Path:
    """A prop's reference picture (landscape: cars and ships are wide); shots that list the prop are drawn from it."""
    return ctx.image().generate(prompt=_studio(film, PROP_PICTURE).format(look=p.look), negative=negative(film),
                                width=ctx.app.film_prop_width, height=ctx.app.film_prop_height, seed=seed,
                                out_path=out)


def prop_words(film: FilmScript, text: str) -> str:
    """Prop ids written in capitals (CAR_REAR) -> 'the car' for the video prompts (LTX sees no reference)."""
    for p in film.props:
        text = re.sub(rf"\b(?:[Tt]he )?{re.escape(p.id.upper())}\b", f"the {p.name}", text)
    return text


def _kokoro_sample(ctx: Context, preset: str, text: str, out: Path) -> None:
    """A clean sample of a Kokoro preset voice, which the cloning TTS then uses as the character's voice."""
    if ctx.app.tts_provider == "mock":
        ctx.tts().synthesize(text, out)
        return
    from shorts.config import Env
    from shorts.registry import create

    env = Env({**ctx.env.values, "TTS_KOKORO_VOICE": preset, "TTS_KOKORO_LANG_CODE": preset[0]})
    k = create("tts", "kokoro", env)
    try:
        k.synthesize(text, out)
    finally:
        k.unload()


def voice_for(run: Run, index: int, narrator_effect: str = "announcer") -> tuple[Path | None, str]:
    """(voice sample to clone or None for the default voice, voice effect) for scene `index` of a film run."""
    film = load(run)
    if index >= len(film.shots):
        return None, "none"
    s = film.shots[index]
    member = next((c for c in film.cast if c.id == s.speaker), None)
    if member is None:  # the narrator: the deep announcer sample if the cast stage made one
        sample = voice_sample(run, "narrator")
        return (sample if sample.exists() else None), narrator_effect
    sample = voice_sample(run, member.id)
    return (sample if sample.exists() else None), member.voice_effect


def promo_voice(path: Path, pause: float, echo: bool) -> float:
    """The promo line as a trailer announcer says it: the pause after 'This winter...' made `pause` seconds long,
    then (with `echo`) a hall echo that rings on after the last word. Rewrites `path`; returns the new duration."""
    import numpy as np
    import soundfile as sf

    x, sr = sf.read(str(path), always_2d=True)
    hop = int(sr * 0.02)
    env = np.array([np.sqrt((x[k:k + hop] ** 2).mean()) for k in range(0, len(x) - hop, hop)])
    if len(env) > 10 and pause > 0:
        quiet = env < env.max() * 10 ** (-35 / 20)
        lo, hi = int(len(env) * 0.15), int(len(env) * 0.8)  # the gap between the phrases, not the edges
        best, run_start = (0, 0), None
        for k in range(lo, hi + 1):
            if k < hi and quiet[k]:
                run_start = k if run_start is None else run_start
            elif run_start is not None:
                if k - run_start > best[1] - best[0]:
                    best = (run_start, k)
                run_start = None
        gap = (best[1] - best[0]) * hop / sr
        if best[1] > best[0] and gap < pause:
            mid = (best[0] + best[1]) // 2 * hop
            x = np.concatenate([x[:mid], np.zeros((int((pause - gap) * sr), x.shape[1])), x[mid:]])
            sf.write(str(path), x, sr)
    if echo:
        tmp = path.with_name(path.stem + "_echo.wav")
        ffmpeg.run(["-i", path, "-af", "apad=pad_dur=1.2,aecho=0.85:0.7:230|460|690:0.38|0.22|0.12", tmp])
        tmp.replace(path)
    return ffmpeg.duration(path)


def apply_voice_effect(path: Path, effect: str) -> float:
    chain = VOICE_EFFECTS.get(effect)
    if not chain:
        return ffmpeg.duration(path)
    tmp = path.with_suffix(".fx.wav")
    ffmpeg.run(["-i", path, "-af", chain, "-ac", "1", "-c:a", "pcm_s16le", tmp])
    tmp.replace(path)
    return ffmpeg.duration(path)


# ------------------------------------------------------------ shots
def setting_of(film: FilmScript, index: int) -> str:
    """The scene setting of shot `index` ('' when the script has no scenes)."""
    n = film.shots[index].scene
    return next((sc.setting.strip().rstrip(".") for sc in film.scenes if sc.scene == n and n > 0), "")


def scene_groups(film: FilmScript) -> list[list[int]]:
    """Shot indexes grouped by scene, in film order (shots without a scene are groups of one)."""
    groups: list[list[int]] = []
    for i, s in enumerate(film.shots):
        if groups and s.scene > 0 and film.shots[groups[-1][-1]].scene == s.scene:
            groups[-1].append(i)
        else:
            groups.append([i])
    return groups


_OPEN_MOUTH = re.compile(r",?\s*(?:with (?:the |her |his )?)?mouth (?:wide )?open(?:ed)?(?: wide)?(?: in an? \w+)?"
                         r"|,?\s*(?:mid-)?scream(?:ing|s)?\b", re.IGNORECASE)


def shot_prompt(film: FilmScript, index: int) -> tuple[str, list[str]]:
    """The keyframe prompt with character ids replaced by 'the ... from image N', and the reference ids in order."""
    s = film.shots[index]
    refs = list(s.characters) + list(s.props)
    names = {c.id: c for c in film.cast}
    text = s.image_prompt
    for cid, c in names.items():
        pat = re.compile(rf"\b{re.escape(cid)}\b", re.IGNORECASE)
        if cid in refs:
            text = pat.sub(f"the character from image {refs.index(cid) + 1}", text)
        else:
            text = pat.sub(c.name, text)
    for p in film.props:
        pat = re.compile(rf"\b(?:the )?{re.escape(p.id)}\b", re.IGNORECASE)
        text = pat.sub(f"the {p.name} from image {refs.index(p.id) + 1}" if p.id in refs else f"the {p.name}", text)
    keep = (" Keep each character's face, hair, body and clothes exactly as in their reference image."
            if s.characters else "")
    keep += "".join(f" Keep the {p.name} exactly as in its reference image: the same model, shape, colors and "
                    "details." for p in film.props if p.id in s.props)
    if s.kind == "dialogue":  # LTX falls back to the first frame's face after the line: never a frozen scream
        text = _OPEN_MOUTH.sub("", text)
        closed = "Every mouth is closed" if len(refs) > 1 else "The mouth is closed"
        text = f"{text.rstrip(' ,.')}. {closed}, a moment before speaking"
    setting = setting_of(film, index)
    where = f" Setting: {setting}." if setting else ""
    return f"{text.rstrip('. ')}.{where}{keep} {look_prompt(film)}.", refs


def render_shot(ctx: Context, run: Run, film: FilmScript, i: int, out: Path, seed: int) -> Path:
    """The first frame of shot i, built from the portraits of the characters in it."""
    prompt, refs = shot_prompt(film, i)
    log.info("[%s] shot %d/%d (%s)", run.id, i + 1, len(film.shots), ", ".join(refs) or "no characters")
    gen = ctx.provider("image", ctx.app.film_image_provider)
    z = sizes(ctx.app, film)
    return gen.generate(prompt=prompt, negative=negative(film), width=z["image_width"], height=z["image_height"],
                        seed=seed, out_path=out, refs=tuple(portrait(run, r) for r in refs))


_TAG = re.compile(r"\[\s*([a-z][a-z0-9_-]*)\s*\]", re.IGNORECASE)


def speaker_parts(film: FilmScript, text: str) -> list[tuple[str | None, str]]:
    """A line typed with speaker tags, split at them: "We have to send help! [narrator] But they needed help..."
    -> [(None, "We have to send help!"), ("narrator", "But they needed help...")]. A tag is "narrator" or a cast id;
    None = the shot's speaker stays. Other [tags] (pauses, sounds) stay in the text."""
    ids = {"narrator": "narrator", **{c.id.lower(): c.id for c in film.cast}}
    parts: list[tuple[str | None, str]] = []
    who, pos = None, 0
    for m in _TAG.finditer(text):
        if m.group(1).lower() in ids:
            parts.append((who, text[pos:m.start()]))
            who, pos = ids[m.group(1).lower()], m.end()
    parts.append((who, text[pos:]))
    return [(w, " ".join(t.split())) for w, t in parts if plain(t).strip()]


def set_speaker(shot: FilmShot, speaker: str) -> None:
    """Who says the shot's line: on screen = LTX speaks it (dialogue), else a voice-over."""
    shot.speaker = speaker
    if speaker in shot.characters:
        shot.kind = "dialogue"
    elif shot.kind == "dialogue":
        shot.kind = "action"


def set_shot_prompt(run: Run, i: int, prompt: str) -> None:
    """Storyboard edit of a shot's first-frame prompt (kept in film.json and script.json)."""
    film = load(run)
    film.shots[i].image_prompt = prompt
    run.write_json("film.json", film)
    run.write_json("script.json", to_script(film))


def make_shots(ctx: Context, run: Run, only: set[int] | None = None) -> None:
    film = load(run)
    run.sub("images").mkdir(parents=True, exist_ok=True)
    firsts = {g[0]: g for g in take_groups(film)} if one_take(film) else {}
    later = {i: g[0] for g in firsts.values() for i in g[1:]}
    for i in range(len(film.shots)):
        out = run.scene_file("images", i, "png")
        if out.exists() and not (only and i in only):
            continue
        if i in later:  # a continuous take starts from its scene's first keyframe; this shot's picture is the
            # take's frame where it starts, made with the take (until then: the scene's keyframe)
            first = run.scene_file("images", later[i], "png")
            if first.exists():
                shutil.copyfile(first, out)
            continue
        render_shot(ctx, run, film, i, out, run.manifest.seed + i)
    ctx.provider("image", ctx.app.film_image_provider).unload()


# ------------------------------------------------------------ motion
def default_motion(film: FilmScript, index: int) -> str:
    """Storyboard motion choice for a shot that has none: every film shot gets real motion (LTX); parallax and
    Ken Burns are only fallbacks (they read as a moving still, not as film)."""
    return "ai"


_TEXT_WORDS = re.compile(r"\b(text|title|titles|caption|captions|subtitle|letters|words|lettering|credits|logo)\b",
                         re.IGNORECASE)


_FADE = re.compile(r"\b(?:(?:a |the )?slow(?:ly)? )?(?:fade|fades|fading|dissolve|dissolves)\s+(?:out|to (?:black|darkness|white))"
                   r"(?:\s+as\b)?", re.IGNORECASE)
_FADES_AWAY = re.compile(r"\b(?:fades|fading|fade) (?:out|away)\b", re.IGNORECASE)


_AMBIENT = [  # things in the frame that should keep moving (LTX animates only what the prompt names; the rest freezes)
    (r"\bsmok\w*", "the smoke billows and drifts"),
    (r"\b(?:fire|flames?|burning|blaz\w*)\b", "the flames flicker"),
    (r"\bdust\w*", "dust blows through the air"),
    (r"\b(?:steam|mist|fog)\b", "the mist drifts"),
    (r"\bclouds?\b", "clouds move across the sky"),
    (r"\b(?:flag|banner|curtains?|laundry)\b", "the cloth flaps in the wind"),
    (r"\b(?:trees?(?! trunk)|palms?|grass|bushes)\b", "the leaves sway in the wind"),
    (r"\b(?:sea|ocean|waves|river(?! town)|lake)\b", "the water ripples"),  # "river town": no water in view
    (r"\b(?:crowd|townspeople|people)\b", "the people in the background move"),
]


def ambient_motion(film: FilmScript, index: int) -> str:
    """'Behind: the smoke billows and drifts, the flames flicker.' for what the keyframe shows, or ''."""
    s = film.shots[index]
    text = f"{s.image_prompt} {setting_of(film, index)}"
    text = re.sub(r"\b(?:no|without) \w+(?:,? (?:or|nor|no) \w+)*", "", text, flags=re.IGNORECASE)  # "no fire, no smoke"
    found = [phrase for pat, phrase in _AMBIENT if re.search(pat, text, re.IGNORECASE)]
    return f" In the background {', '.join(found)}." if found else ""


def motion_prompt(film: FilmScript, index: int) -> str:
    """The video prompt: the shot's action and sound. Character names are left out (LTX writes them on screen),
    and an action about text (titles fading in) becomes subtle movement: our captions add the text."""
    s = film.shots[index]
    action = s.action.strip()
    if s.kind == "dialogue":  # lip sync: the face must stay visible and talking; other actions hide the mouth
        return ("The person faces the camera with the head up and speaks the line, lips clearly moving in sync, "
                "natural small gestures and expressions, the camera holds steady. "
                f"Sound: {s.sound.rstrip('. ')}.")
    # LTX obeys a fade literally: black, then the next shot
    action = _FADE.sub("", _FADES_AWAY.sub("recedes into the distance", action)).strip(" ,.")
    action = action or "Subtle natural movement, a slow camera push-in"
    if _TEXT_WORDS.search(action):
        action = "The scene holds; subtle natural movement, a slow camera push-in"
    for c in film.cast:  # ids written in capitals (ALIEN, HERO) -> plain nouns (names get drawn as on-screen text)
        action = re.sub(rf"\b(?:[Tt]he )?{re.escape(c.id.upper())}\b", _noun(c), action)
    action = prop_words(film, action)
    action = action[:1].upper() + action[1:]
    calm = " Subtle, natural movement only: breathing, blinking, small gestures, a slow camera move." \
        if s.kind == "quiet" else ""
    return f"{action.rstrip('. ')}.{calm}{ambient_motion(film, index)} Sound: {s.sound.rstrip('. ')}."


VOICE_DESC = {
    "man_deep": "in a deep, calm voice", "man_young": "in a young man's voice", "man_british": "in a crisp voice",
    "woman": "in a clear woman's voice", "woman_british": "in a crisp woman's voice", "child": "in a child's voice",
    "creature": "in a slow, strange, rasping voice",
}


def _who(film: FilmScript, cid: str, shot=None) -> str:
    """'the man' / 'the woman' / ...; in a shot with two people of the same kind, 'the man on the left' / 'on the
    right' by their order in the shot's characters (left to right), so LTX can tell the speaker from the listener
    (the lake's sheriff and fisherman, 2026-11-23)."""
    noun = _base_who(film, cid)
    if shot is not None and cid in shot.characters:
        same = [c for c in shot.characters if _base_who(film, c) == noun]
        if len(same) > 1:
            return f"{noun} on the {'left' if same.index(cid) == 0 else 'right'}"
    return noun


def _base_who(film: FilmScript, cid: str) -> str:
    c = next((m for m in film.cast if m.id == cid), None)
    if c is None:
        return "the person"
    if c.voice.startswith("woman"):
        return "the woman"
    if c.voice == "child":
        return "the child"
    if c.voice == "creature":
        return "the creature"
    return "the man"


def _is_creature(c) -> bool:
    """A monster, animal or robot (not a person or a humanoid alien): drawn and named by what it is."""
    return c.voice == "creature" and "alien" not in c.id.lower()


def _noun(c) -> str:
    """How the video prompt calls a cast member: creatures and aliens by what they are ('the ant', 'the alien'),
    people as 'the man' / 'the woman' (a creature called 'the person' became a man in the shot)."""
    if "alien" in c.id.lower():
        return "the alien"
    if c.voice == "creature" or c.voice_effect in ("alien", "robot"):
        return "the " + c.id.lower().replace("_", " ")
    return {"woman": "the woman", "woman_british": "the woman", "child": "the child"}.get(c.voice, "the man")


def talk_prompt(film: FilmScript, index: int) -> str:
    """Dialogue shots: LTX acts and speaks the line itself (natural face and body), from the first frame.
    The voice is converted to the character's cast voice afterwards, keeping the timing."""
    s = film.shots[index]
    scene = _OPEN_MOUTH.sub("", s.image_prompt)  # the line opens the mouth; a held scream comes back after it
    setting = setting_of(film, index)
    if setting:
        scene = f"{scene.rstrip('. ')}. {setting}"
    for c in film.cast:
        scene = re.sub(rf"\b(?:the )?{re.escape(c.id.upper())}\b", _who(film, c.id, s), scene)
    scene = prop_words(film, scene)
    speaker = _who(film, s.speaker, s)
    voice = VOICE_DESC.get(next((c.voice for c in film.cast if c.id == s.speaker), ""), "")
    line = plain(s.line).replace('"', "'")
    from shorts.media.speech import TONES, pieces

    parts = pieces(s.line, sentence_pause=0.0, ellipsis_pause=0.0)  # only a [pause] mark leaves a gap
    if any(x.tone in TONES or x.pause for x in parts):  # marks become acting directions, sentence by sentence
        said, cur, gap = [], None, 0.0
        for x in parts:
            tone = TONES.get(x.tone, "")
            text = x.text.replace('"', "'")
            if said and (gap or (tone and tone != cur)):
                beat = f", after a {'long ' if gap >= 1.2 else ''}silent pause with the mouth closed," if gap else ""
                said.append(f'then{beat} {tone or "says"}: "{text}"')
            elif said:
                said[-1] = said[-1][:-1] + f' {text}"'
            else:
                said.append((f"{tone}: " if tone else ": ") + f'"{text}"')
            cur, gap = tone or cur, x.pause
        delivery = " ".join(said)
        voice = voice.replace(", calm", "").replace("crisp", "clear")  # the base voice, not a mood fighting the mark
    else:
        delivery = f': "{line}"'
    after = _FADE.sub("", _FADES_AWAY.sub("recedes into the distance", s.action)).strip(" ,.")
    for c in film.cast:
        after = re.sub(rf"\b(?:[Tt]he )?{re.escape(c.id.upper())}(?:'s)?\b",
                       lambda m: _who(film, c.id, s) + ("'s" if m.group(0).endswith("'s") else ""), after)
    after = prop_words(film, after)
    # without something to do after the line, LTX snaps back to the first frame's expression and holds it
    then = (f" Right after the line: {after[0].lower() + after[1:]}, the face keeps reacting." if after else
            " After the line the face keeps reacting naturally.")
    others = dict.fromkeys(w for c in s.characters if c != s.speaker and (w := _who(film, c, s)) != speaker)
    # two people in the frame: LTX lets either one speak unless told who stays silent
    quiet = "".join(f" {w[0].upper() + w[1:]} only listens, mouth closed, looking at {speaker}, reacting silently."
                    for w in others)
    looks = f"looks at {next(iter(others))}" if others else "looks ahead with the head up"
    acting = "Natural facial expressions and small gestures while speaking, lips moving with the words."
    if _STILL.search(s.action):  # an inhuman stillness (the lake's swimmer, 2026-11-23): the usual gestures and
        # "the face keeps reacting" would undo it
        acting = ("Only the lips move with the words; the head, face and body stay unnaturally still, no "
                  "gestures, no breathing, no blinking, while everything around keeps moving.")
        then = f" Right after the line: {after[0].lower() + after[1:]}." if after else " After the line no one moves."
    look = next((c.look for c in film.cast if c.id == s.speaker), "")
    if _NO_BLINK.search(s.action) or _NO_BLINK.search(look):  # Mr. Grant blinked all through his line
        # (2026-11-23): "natural facial expressions" invites blinking, so the eyes get their own direction
        acting = acting.replace("Natural facial expressions", "A fixed expression").replace(
            ", no blinking", "") + (" The eyes stay wide open and staring the whole time, the eyelids never "
                                    "close, not a single blink from the first frame to the last.")
        then = then.replace(", the face keeps reacting.", ", the eyes stay wide open and staring.").replace(
            "the face keeps reacting naturally.", "the eyes stay wide open and staring.")
    text = (f"{scene.rstrip('. ')}. {speaker[0].upper() + speaker[1:]} {looks} and says "
            f"{voice}{', ' if delivery[0] != ':' else ''}{delivery} {acting}{quiet}{then} The camera holds steady."
            f"{ambient_motion(film, index)} Sound: {s.sound.rstrip('. ')}.")
    return re.sub(r"\b(on the (?:left|right))(?: on the (?:left|right))+", r"\1", text)  # 'SHERIFF on the left'


_NO_BLINK = re.compile(r"\b(never (?:once )?blinks?|unblinking|without (?:a )?blink\w*|(?:does not|doesn't) blink|"
                       r"no blinking)\b", re.IGNORECASE)
_STILL = re.compile(r"\b(motionless|like a statue|unnaturally still|stock[- ]still|barely breath\w*|not breathing)\b",
                    re.IGNORECASE)


def speech_from_clip(ctx: Context, run: Run, i: int, clip: Path) -> float:
    """The line as LTX spoke it in the clip, converted to the character's cast voice (same timing, so the lips
    stay in sync) plus the character's voice effect; it replaces the scene's line audio. Returns its duration."""
    sample, effect = voice_for(run, i, ctx.app.film_narrator_effect)
    out = run.scene_file("audio", i, "wav")
    raw = out.with_name(out.stem + "_ltx.wav")
    ffmpeg.run(["-i", clip, "-vn", "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", raw])
    length = ffmpeg.duration(raw)
    f = load(run)
    member = next((c for c in f.cast if c.id == f.shots[i].speaker), None)
    keep = {v.strip() for v in ctx.app.film_keep_ltx_voice.split(",") if v.strip()}
    if ctx.app.film_take_ltx_voice and one_take(f):
        keep.add(member.voice if member else "")
    if sample is not None and ctx.app.film_voice_convert and not (member and member.voice in keep):
        # The Chatterbox VC node caches conversions by the source's *length* (not its content), so two lines of the
        # same length came back as the same speech. A few samples of padding, unique per content, avoid that.
        import zlib

        pad = 1 + zlib.crc32(raw.read_bytes()) % 997
        padded = raw.with_name(raw.stem + "_p.wav")
        ffmpeg.run(["-i", raw, "-af", f"apad=pad_len={pad}", "-c:a", "pcm_s16le", padded])
        padded.replace(raw)
        from shorts.comfy import template
        from shorts.comfy.client import ComfyClient

        app = ctx.app
        c = ComfyClient(app.comfy_url, app.comfy_timeout, app.comfy_poll_interval)
        wf = template.fill(template.load(app.film_vc_workflow), {
            "source": c.upload_image(raw), "target": c.upload_image(sample), "filename_prefix": "shorts/vc"})
        got = c.run(wf, out.with_name(out.stem + "_vc.flac"), kind="audio")
        ffmpeg.run(["-i", got, "-ac", "1", "-t", f"{length:.3f}", "-c:a", "pcm_s16le", out])
        got.unlink(missing_ok=True)
        raw.unlink(missing_ok=True)
    else:
        raw.replace(out)
    return apply_voice_effect(out, effect)


def _plain(film: FilmScript, text: str) -> str:
    for c in film.cast:
        text = re.sub(rf"\b(?:the )?{re.escape(c.id.upper())}\b", _who(film, c.id), text)
    return prop_words(film, text).strip().rstrip(".")


def scene_prompt(film: FilmScript, shots: list[int]) -> str:
    """LTX-2.5 multishot: the whole scene as ONE chronological paragraph with named hard cuts; each cut re-states
    the framing; spoken lines are quoted; narrator lines are not (the narration is added later)."""
    first = shots[0]
    parts = [f"Use the provided start image as the first frame. {setting_of(film, first)}."]
    for k, i in enumerate(shots):
        s = film.shots[i]
        frame = _plain(film, s.image_prompt)
        body = _plain(film, s.action) if s.kind != "dialogue" else ""
        if s.kind == "dialogue":
            who = _who(film, s.speaker)
            voice = VOICE_DESC.get(next((c.voice for c in film.cast if c.id == s.speaker), ""), "")
            other = next((_who(film, c, s) for c in s.characters if c != s.speaker), "")
            face = (f"turns to {other}, looks at {other} and says {voice}" if other else
                    f"faces the camera with the head up and says {voice}")  # people talking face each other
            body = (f"{who[0].upper() + who[1:]} {face}: "
                    f"\"{plain(s.line).replace(chr(34), chr(39))}\", lips moving with the words")
        sound = f" Sound: {s.sound.rstrip('. ')}."
        if k == 0:
            parts.append(f"{frame}. {body}.{sound}" if body else f"{frame}.{sound}")
        else:
            parts.append(f"A hard cut transitions to {frame[0].lower() + frame[1:]}. {body}.{sound}" if body
                         else f"A hard cut transitions to {frame[0].lower() + frame[1:]}.{sound}")
    parts.append("The same people, place and lighting continue across every cut. No one else speaks. "
                 "No black frames.")
    return " ".join(p.replace("..", ".") for p in parts)


def find_cuts(clip: Path, n: int, min_gap: float = 1.0, ratio: float = 4.0) -> list[float] | None:
    """Times of the n-1 hard cuts in a multishot clip (frame-difference peaks), or None if they aren't clear."""
    import subprocess

    import numpy as np

    if n <= 1:
        return []
    fps = 25
    raw = subprocess.run([ffmpeg.ffmpeg_bin(), "-v", "error", "-i", str(clip), "-vf", f"fps={fps},scale=64:112",
                          "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, 112, 64).astype(np.float32)
    if len(f) < n * fps * min_gap:
        return None
    d = np.abs(np.diff(f, axis=0)).mean(axis=(1, 2))
    base = float(np.median(d)) + 1e-3
    order = np.argsort(d)[::-1]
    picked: list[int] = []
    for k in order:
        if d[k] < ratio * base:
            break
        t = (k + 1) / fps
        if t < min_gap or t > len(f) / fps - min_gap or any(abs(t - (p + 1) / fps) < min_gap for p in picked):
            continue
        picked.append(int(k))
        if len(picked) == n - 1:
            break
    if len(picked) < n - 1:
        return None
    return sorted((k + 1) / fps for k in picked)


def split_clip(clip: Path, cuts: list[float], outs: list[Path], start: float = 0.0) -> None:
    """Write the pieces of `clip` between the cuts (video and audio) to `outs`; `start`: the first piece's start (the
    take's head before it is left out)."""
    bounds = [start, *cuts, ffmpeg.duration(clip)]
    for k, out in enumerate(outs):
        a, b = bounds[k], bounds[k + 1]
        ffmpeg.run(["-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-i", clip, "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", out])


def _beat(film: FilmScript, i: int) -> str:
    """One shot of a continuous take as a beat: its action, or the character saying the line (quoted) and then
    the action."""
    s = film.shots[i]
    action = _FADE.sub("", _FADES_AWAY.sub("recedes into the distance", s.action)).strip(" ,.")
    for c in film.cast:
        action = re.sub(rf"\b(?:[Tt]he )?{re.escape(c.id.upper())}(?:'s)?\b",
                        lambda m, c=c: _who(film, c.id, s) + ("'s" if m.group(0).endswith("'s") else ""), action)
    action = prop_words(film, action)
    if s.kind != "dialogue":
        return action
    who = _who(film, s.speaker, s)
    voice = VOICE_DESC.get(next((c.voice for c in film.cast if c.id == s.speaker), ""), "")
    others = [w for c in s.characters if c != s.speaker and (w := _who(film, c, s)) != who]
    # people talking look at each other, not into the lens: LTX turned Tommy to the camera for his line though
    # the keyframe had him looking up at his mother (The January Truck, 2026-12-03)
    quiet = "".join(f" {w[0].upper() + w[1:]} only listens, mouth closed, looking at {who}." for w in others)
    # said positively, without "camera": naming the camera (even "not at the camera") draws the eyes to it, as
    # "subtitles" draws text; LTX follows what a prompt names, not its negations (the user's find, 2026-12-03)
    them = "them" if len(others) > 1 else others[0] if others else ""
    to = f" to {others[0]}, turned toward {them}, eyes on {them}'s face" if others else ""
    from shorts.media.speech import TONES, pieces

    tone = next((TONES[x.tone] for x in pieces(s.line, 0.0, 0.0) if x.tone in TONES), "")
    said = f'{who[0].upper() + who[1:]} says {voice}{to}{", " + tone if tone else ""}: ' \
           f'"{plain(s.line).replace(chr(34), chr(39))}", lips moving with the words.{quiet}'
    return f"{said} Then {action[0].lower() + action[1:]}" if action else said


def take_prompt(film: FilmScript, shots: list[int], plan: list[float] | None = None) -> str:
    """A scene as ONE continuous LTX take: the start image, the setting, then the shots' beats in order. Timed
    beats kept two characters in sync in the long-take test (Walter speaks, then the mannequins turn behind him,
    2026-11-24). `plan`: seconds per shot; the beats then get times, so a character doesn't speak over the
    narrator's part (Jane spoke at 2.4 s of a take that opened with 6 s of narration, 2026-11-24)."""
    first = shots[0]
    setting = setting_of(film, first)
    setting = setting[:1].upper() + setting[1:]
    # an empty scene must not mention people at all: "the people in the picture stay..." and even "nobody comes"
    # made LTX walk men into Row Thirteen's empty morning lot (2026-11-25)
    # the count, said positively: Going Down's lobby got a woman in a grey suit walking in after Cole (2026-11-28)
    who = {c for i in shots for c in film.shots[i].characters}
    count = {1: "this one person", 2: "these two people", 3: "these three people"}.get(len(who), f"these {len(who)} people")
    people = (" the people in the picture stay in the frame until the end, each one keeps doing something "
              f"(breathing, looking around, small gestures) when their part is done. The whole shot shows only "
              f"{count}." if who else
              " the place stays as empty as in the first frame, only the things named below move.")
    parts = [f"Use the provided start image as the first frame.{' ' + setting + '.' if setting else ''} One "
             f"continuous shot with no cuts;{people}"]
    # LTX walks a person out of the frame once their beat is over (Walter left before the mannequins turned
    # behind him, 2 of 3 takes, 2026-11-24)
    at = 0.0
    for k, i in enumerate(shots):
        beat = _beat(film, i).rstrip(". ")
        end = at + (plan[k] if plan else 0.0)
        if beat:
            beat = beat[0].upper() + beat[1:]
            if not plan:
                parts.append(f"{'At first' if k == 0 else 'Then'}: {beat}.")
            elif film.shots[i].kind == "dialogue":
                parts.append(f"At {at:.0f} seconds: {beat}.")
            elif film.format == "quick":  # grunts and gasps are the gag's sound
                parts.append(f"From {at:.0f} to {end:.0f} seconds: {beat}.")
            else:
                parts.append(f"From {at:.0f} to {end:.0f} seconds, nobody speaks: {beat}.")
        at = end
    sounds = list(dict.fromkeys(film.shots[i].sound.strip().rstrip(".") for i in shots if film.shots[i].sound.strip()))
    if sounds:
        parts.append(f"Sound: {', '.join(sounds)}.")
    spoken = any(film.shots[i].kind == "dialogue" for i in shots)
    if film.format == "quick":  # no words beyond the quoted ones, but the effort and surprise are heard; "laugh"
        # made everyone laugh, the loser too (Rock Beats Paper, 2026-12-04): a laugh belongs in a beat's action
        parts.append(("The quoted words are the only words; " if spoken else "Nobody says any words; ") +
                     "the people grunt and gasp with the effort of what they do.")
    else:
        parts.append("Only the quoted words are spoken; no one else speaks." if spoken else
                     "No speech, no dialogue, no voices.")
    return " ".join(p.replace("..", ".") for p in parts)


def take_cuts(plan: list[float], total: float, spans: dict[int, tuple[float, float]],
              min_piece: float = 1.0, lead: float = 0.0) -> list[float]:
    """Where to cut a continuous take into its shots: at the planned lengths (scaled to the take), moved so that
    each character line (spans: shot k -> (first word start, last word end) in the take) stays whole in its own
    shot, with a breath before and after. `lead` > 0: a shot with a line starts that long before its first word,
    also when LTX spoke later than planned (the silence then ends the shot before; FILM_LINE_LEAD)."""
    n = len(plan)
    scale = total / sum(plan)
    bounds = [0.0]
    for x in plan[:-1]:
        bounds.append(bounds[-1] + x * scale)
    bounds.append(total)
    for k, (a, b) in sorted(spans.items()):
        if k > 0 and lead > 0:
            bounds[k] = a - lead
            if k - 1 in spans:  # never into the line before
                bounds[k] = max(bounds[k], min(spans[k - 1][1] + 0.3, a - 0.2))
        elif k > 0:
            bounds[k] = min(bounds[k], a - 0.2)
        if k + 1 < n:
            bounds[k + 1] = max(bounds[k + 1], b + 0.3)
    for k in range(1, n):  # every shot keeps at least min_piece seconds
        bounds[k] = min(max(bounds[k], bounds[k - 1] + min_piece), total - (n - k) * min_piece)
    return bounds[1:-1]


def take_start(spans: dict[int, tuple[float, float]], lead: float) -> float:
    """Where a take's first shot starts when it opens on a character line: `lead` before the first word (LTX waits
    ~2 s before it, the Mothman movie's 11 takes, 2026-11-30); 0 when it opens otherwise or lead is 0."""
    return max(0.0, spans[0][0] - lead) if lead > 0 and 0 in spans else 0.0


def _cut_plan(film: FilmScript, shots: list[int], need: list[float], total: float,
              spans: dict[int, tuple[float, float]], lead: float) -> tuple[float, list[float]]:
    """(start, cuts) of a take: its head before the first line left out, unless the first shot continues the clip
    before it (the join must stay seamless)."""
    start = 0.0 if film.shots[shots[0]].continues else take_start(spans, lead)
    moved = {k: (a - start, b - start) for k, (a, b) in spans.items()}
    return start, [c + start for c in take_cuts(need, total - start, moved, lead=lead)]


def _line_spans(ctx: Context, take: Path, film: FilmScript, shots: list[int]) -> dict[int, tuple[float, float]]:
    """Where each character line is spoken in a take: k (position in shots) -> (start, end), from whisper."""
    lines = [(k, plain(film.shots[i].line).split()) for k, i in enumerate(shots) if film.shots[i].kind == "dialogue"]
    if not lines:
        return {}
    wav = take.with_name(take.stem + "_speech.wav")
    ffmpeg.run(["-i", take, "-vn", "-ac", "1", "-ar", "16000", wav])
    try:
        words = ctx.aligner().align(wav, " ".join(w for _, ws in lines for w in ws))
    except Exception as e:  # noqa: BLE001 - without timings the planned cuts stand
        log.warning("take %s: no word timings (%s); cutting at the planned lengths", take.name, e)
        return {}
    finally:
        wav.unlink(missing_ok=True)
    out, at = {}, 0
    for k, ws in lines:
        got = words[at:at + len(ws)]
        at += len(ws)
        if got:
            out[k] = (got[0].start, got[-1].end)
    return out


def _render_take(ctx: Context, run: Run, film: FilmScript, shots: list[int], timings, primary) -> None:
    """A scene as one continuous take, cut into its shots at the lines; later shots' keyframes become the take's
    frames where they start (the storyboard then shows what the shot really is)."""
    lead = getattr(getattr(primary, "settings", None), "lead_in", 0.0) or 0.0
    need = [_take_need(film, i, timings) for i in shots]
    room = TAKE_SECONDS - lead - 0.01
    length = min(room, max(sum(need), sum(timings[i].slot for i in shots)))
    raw = run.sub("clips", take_file(film, shots))
    log.info("[%s] scene %d as one take of %.1f s: shots %s", run.id, film.shots[shots[0]].scene, length,
             [i + 1 for i in shots])
    plan = [x * length / sum(need) for x in need]
    seed = run.manifest.seed
    best: tuple[float, Path, tuple[float, list[float]]] | None = None
    try:
        for attempt in range(1 + max(0, ctx.app.film_take_retries)):
            run.manifest.seed = seed + 7919 * attempt  # in memory only: another seed for the whole take
            take = raw if attempt == 0 else raw.with_name(f"{raw.stem}_try{attempt}{raw.suffix}")
            _animate_clean(ctx, run, primary, shots[0], take, camera=film.shots[shots[0]].camera,
                           prompt=take_prompt(film, shots, plan), duration=length,
                           speech=any(film.shots[i].kind == "dialogue" for i in shots))
            total = ffmpeg.duration(take)
            spans = _line_spans(ctx, take, film, shots)
            start, cuts = _cut_plan(film, shots, need, total, spans, ctx.app.film_line_lead)
            pieces = [b - a for a, b in zip([start, *cuts], [*cuts, total])]
            # a narrator piece shorter than its line would be slowed down to fit it: visible in a continuous take
            short = sum(max(0.0, timings[i].duration + 0.3 - p) for i, p in zip(shots, pieces)
                        if film.shots[i].speaker == "narrator" and not silent(film.shots[i]))
            log.info("[%s] take %d from %.2f s, cut at %s s (lines at %s), narration short by %.1f s", run.id,
                     attempt + 1, start, [round(c, 2) for c in cuts],
                     {shots[k] + 1: (round(a, 2), round(b, 2)) for k, (a, b) in spans.items()}, short)
            if best is None or short < best[0]:
                if best is not None:
                    best[1].unlink(missing_ok=True)
                best = (short, take, (start, cuts))
            elif take != best[1]:
                take.unlink(missing_ok=True)
            if short < 0.5:
                break
    finally:
        run.manifest.seed = seed
    assert best is not None
    if best[1] != raw:
        best[1].replace(raw)
    _split_take(run, shots, raw, *best[2])


def _split_take(run: Run, shots: list[int], raw: Path, start: float, cuts: list[float]) -> None:
    """Cut the take into its shots' clips; later shots' keyframes become the take's frames where they start."""
    outs = [run.scene_file("clips", i, "mp4") for i in shots]
    split_clip(raw, cuts, outs, start=start)
    key0 = run.scene_file("images", shots[0], "png")
    size = ""
    if key0.exists():
        from PIL import Image

        with Image.open(key0) as im:
            size = f",scale={im.width}:{im.height}:flags=lanczos"
    for i, clip in zip(shots[1:], outs[1:]):
        key = run.scene_file("images", i, "png")
        if key.exists():
            _keep_old_keyframe(run, i)
        ffmpeg.run(["-i", clip, "-frames:v", "1", "-vf", f"format=rgb24{size}", "-update", "1", key])


def recut_takes(ctx: Context, run: Run, only: set[int] | None = None) -> dict[int, tuple[list[float], list[float]]]:
    """Cut the finished takes that have a character line into their shots again with the current rules
    (FILM_LINE_LEAD), without rendering; the dialogue shots' line audio is taken from the new clips. A take whose
    clips don't add up to it (trimmed by hand, or its head already cut) is left alone. Returns the take's first
    shot -> (old, new) piece lengths. Then voice.synthesize + align + assemble."""
    film, timings = load(run), run.timings()
    out: dict[int, tuple[list[float], list[float]]] = {}
    for shots in take_groups(film) if one_take(film) else []:
        raw = run.sub("clips", take_file(film, shots))
        clips = [run.scene_file("clips", i, "mp4") for i in shots]
        if (only and not set(shots) & only) or not raw.exists() or not all(c.exists() for c in clips):
            continue
        if not any(film.shots[i].kind == "dialogue" for i in shots):
            continue
        total = ffmpeg.duration(raw)
        old = [ffmpeg.duration(c) for c in clips]
        if abs(sum(old) - total) > 0.3:
            log.warning("[%s] take of shot %d: its clips (%.2f s) don't add up to it (%.2f s), left alone", run.id,
                        shots[0] + 1, sum(old), total)
            continue
        need = [_take_need(film, i, timings) for i in shots]
        start, cuts = _cut_plan(film, shots, need, total, _line_spans(ctx, raw, film, shots), ctx.app.film_line_lead)
        new = [b - a for a, b in zip([start, *cuts], [*cuts, total])]
        if all(abs(a - b) < 0.05 for a, b in zip(old, new)):
            continue
        _split_take(run, shots, raw, start, cuts)
        for i in shots:
            if film.shots[i].kind == "dialogue":
                speech_from_clip(ctx, run, i, run.scene_file("clips", i, "mp4"))
        log.info("[%s] take of shot %d re-cut: %s -> %s s", run.id, shots[0] + 1, [round(x, 2) for x in old],
                 [round(x, 2) for x in new])
        out[shots[0]] = (old, new)
    return out


def refresh_take_lines(ctx: Context, run: Run, shots: list[int]) -> None:
    """Before a take is made again: the lines LTX spoke in it were cut from the old take (speech_from_clip), and
    their length set the shots' length; record them from the TTS again so the new take is planned from the line."""
    from shorts.stages import align, voice

    film = load(run)
    spoken = {i for i in shots if film.shots[i].kind == "dialogue" and not silent(film.shots[i])}
    if spoken:
        voice.synthesize(ctx, run, only=spoken)
        align.align(ctx, run)


RETAKE_SEED_STEP = 104729  # a prime: retake seeds never meet the take tries' own steps (7919)


def retake_scene(ctx: Context, run: Run, scene: int, backup_root: Path = Path("scratch/film/retake")) -> list[int]:
    """Render scene `scene` (1-based, as the user counts) again with fresh seeds: its takes (legends, quick, movies)
    or its shots. Backs up final.mp4, the scene's clips and audio first; lines LTX spoke are recorded again from
    the TTS, so the shots get their planned length back instead of the old take's piece (a re-take of Rock Beats
    Paper stayed 13 s long, 2026-12-04). Returns the 0-based shots. The fix done by hand four times before
    (The January Truck, the quick films), now one call: `shorts retake <run> --scene N`."""
    import shutil

    from shorts.stages.visuals import scene_file

    film = load(run)
    groups = [g for g in (take_groups(film) if one_take(film) else scene_groups(film))
              if film.shots[g[0]].scene == scene]
    shots = [i for g in groups for i in g]
    if not shots:
        raise ValueError(f"{run.id} has no scene {scene}")
    notes = run.stage("motion").notes
    n = int(notes.setdefault("retakes", {}).get(str(scene), 0)) + 1
    backup = backup_root / run.id / f"scene{scene}_retake{n}"
    backup.mkdir(parents=True, exist_ok=True)
    olds = [run.path / "final.mp4"] + [f for i in shots for f in (scene_file(run, "clips", i),
                                                                  scene_file(run, "audio", i)) if f]
    olds += [run.sub("clips", take_file(film, g)) for g in groups] if one_take(film) else []
    for f in olds:
        if f.exists():
            shutil.copy(f, backup / f.name)
    for f in olds[1:]:
        if f.parent.name == "clips":
            f.unlink(missing_ok=True)
    refresh_take_lines(ctx, run, shots)
    seed = run.manifest.seed
    try:
        run.manifest.seed = seed + RETAKE_SEED_STEP * n  # in memory: seeds no earlier try of this scene used
        generate_motion(ctx, run, only=set(shots), strict=True)
    finally:
        run.manifest.seed = seed
    notes = run.stage("motion").notes
    notes.setdefault("retakes", {})[str(scene)] = n
    run.save()
    log.info("[%s] scene %d re-taken (%d), shots %s; backup %s", run.id, scene, n, [i + 1 for i in shots], backup)
    return shots


def take_file(film: FilmScript, shots: list[int]) -> str:
    """The raw take's name in clips/: one per scene (legends), one per take (movies: several takes a scene)."""
    if is_movie(film):
        return f"take_shot{shots[0] + 1:02d}.mp4"
    return f"take_scene{film.shots[shots[0]].scene}.mp4"


def _take_need(film: FilmScript, i: int, timings) -> float:
    """Seconds shot i takes in its continuous take: the narrator's recorded line with a breath, a character's line
    as LTX will say it, or a silent beat's planned length; never shorter than the shot's planned seconds."""
    s = film.shots[i]
    if silent(s):
        return max(s.seconds, 1.5)
    base = timings[i].duration + 0.8 if s.speaker == "narrator" else line_seconds(s)
    return max(base, s.seconds)


def take_slot(run: Run, i: int) -> float | None:
    """A shot cut from a continuous take keeps its piece's length on the timeline (slowing or freezing it would
    show at the cut); None for other shots or before the take exists."""
    clip = run.scene_file("clips", i, "mp4")
    if not clip.exists() or not (run.path / "film.json").exists() or not one_take(load(run)):
        return None
    return ffmpeg.duration(clip)


def _render_scene(ctx: Context, run: Run, film: FilmScript, shots: list[int], timings, primary) -> bool:
    """One multishot generation for the whole scene, split back into its shots. False = do them one by one."""
    from shorts.stages.visuals import scene_file

    need = 0.0
    for i in shots:
        s = film.shots[i]
        need += max(timings[i].slot, len(plain(s.line).split()) / 2.4 + 1.8) if s.kind == "dialogue" else timings[i].slot
    raw = run.sub("clips", f"scene_{shots[0] + 1:02d}_multishot.mp4")
    try:
        primary.animate(image=run.scene_file("images", shots[0], "png"), prompt=scene_prompt(film, shots),
                        camera=film.shots[shots[0]].camera, duration=need, seed=run.manifest.seed + shots[0],
                        out_path=raw, speech=any(film.shots[i].kind == "dialogue" for i in shots))
        cuts = find_cuts(raw, len(shots))
        if cuts is None:
            log.warning("[%s] scene with shots %s: no clear cuts in the multishot clip; rendering shot by shot",
                        run.id, [i + 1 for i in shots])
            return False
        split_clip(raw, cuts, [run.scene_file("clips", i, "mp4") for i in shots])
        return True
    finally:
        raw.unlink(missing_ok=True)


def _continue_from(run: Run, i: int) -> bool:
    """A shot that continues the previous one without a cut (the user wants those seamless, 2026-11-23) starts
    from the previous clip's last frame. Made again whenever that clip is newer. True when the frame changed."""
    prev = run.scene_file("clips", i - 1, "mp4")
    key = run.scene_file("images", i, "png")
    if not prev.exists() or (key.exists() and key.stat().st_mtime >= prev.stat().st_mtime):
        return False
    size = ""
    if key.exists():
        from PIL import Image

        with Image.open(key) as im:
            size = f",scale={im.width}:{im.height}:flags=lanczos"
        _keep_old_keyframe(run, i)
    cut = end_cut(prev)  # never continue from a picture LTX cut to (shot 3 became another woman, 2026-11-23)
    at = ["-ss", f"{max(0.0, cut[0] - 0.12):.3f}"] if cut else ["-sseof", "-0.08"]
    ffmpeg.run([*at, "-i", prev, "-frames:v", "1", "-vf", f"format=rgb24{size}", "-update", "1", key])
    log.info("[%s] shot %d starts from the last frame of shot %d", run.id, i + 1, i)
    return True


def _keep_old_keyframe(run: Run, i: int) -> None:
    import time

    key = run.scene_file("images", i, "png")
    d = run.path / "images" / "candidates"
    d.mkdir(parents=True, exist_ok=True)
    key.replace(d / f"{key.stem}_{time.time_ns()}.png")


def _animate_clean(ctx: Context, run: Run, p, i: int, out: Path, keep_start: bool = False, **kw) -> int:
    """Render shot i; while the clip has burned-in text (LTX prints the spoken line as subtitles now and then) or
    fades to black at the end, render it again with another seed, up to FILM_TEXT_RETRIES times, and keep the
    cleanest take. Returns the kept take's defect score (frames with text, +1 for a fade-out; 0 = clean)."""
    from shorts.media.textcheck import fades_out, motion_amount, text_frames

    run_still_check = load(run).shots[i].kind == "action"  # quiet shots may be calm; dialogue moves by talking

    best: tuple[int, float, Path] | None = None  # (defects, -motion, take): fewest defects, then most motion
    for attempt in range(1 + max(0, ctx.app.film_text_retries)):
        take = out if attempt == 0 else out.with_name(f"{out.stem}_take{attempt}{out.suffix}")
        lead = getattr(getattr(p, "settings", None), "lead_in", None)
        if keep_start and lead:  # a seamless shot keeps its first frames: LTX zoomed in during the cut lead-in, so
            p.settings.lead_in = 0.0  # the lake's shot 3 jumped closer at the seam (2026-11-23)
        try:
            p.animate(image=run.scene_file("images", i, "png"), out_path=take,
                      seed=run.manifest.seed + i + 1000 * attempt, **kw)
        finally:
            if keep_start and lead:
                p.settings.lead_in = lead
        n, m = 0, 0.0
        if ctx.app.film_text_retries >= 0 and getattr(p, "speaks", False):
            n = text_frames(take)
            if n:
                log.warning("[%s] shot %d take %d has burned-in text (%d frames)", run.id, i + 1, attempt + 1, n)
            if fades_out(take):
                log.warning("[%s] shot %d take %d fades to black", run.id, i + 1, attempt + 1)
                n += 1
            cut = hard_cut(take)
            if cut:  # LTX cut to another picture by itself (the lake's shots 2 and 6 ended on a new place)
                log.warning("[%s] shot %d take %d cuts to another picture at %.1f s", run.id, i + 1, attempt + 1,
                            cut[0])
                n += 1
            m = motion_amount(take)
            if run_still_check and m < ctx.app.film_min_motion:
                log.warning("[%s] shot %d take %d barely moves (%.2f)", run.id, i + 1, attempt + 1, m)
                n += 1
        if best is None or (n, -m) < best[:2]:
            if best is not None and best[2] != take:
                best[2].unlink(missing_ok=True)
            best = (n, -m, take)
        elif take != best[2]:
            take.unlink(missing_ok=True)
        if n == 0:
            break
    assert best is not None
    if best[2] != out:
        best[2].replace(out)
    if getattr(p, "speaks", False) and (cut := end_cut(out)):  # every take cut away: end it just before the cut
        # (a held last frame fills the slot) rather than show another picture (the lake's empty pier, 2026-11-23)
        tmp = out.with_name(out.stem + "_trim" + out.suffix)
        ffmpeg.run(["-i", out, "-t", f"{max(0.5, cut[0] - 0.08):.3f}", "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", tmp])
        tmp.replace(out)
        log.warning("[%s] shot %d: every take cut to another picture; ended at %.1f s", run.id, i + 1, cut[0])
    deblink(ctx, run, i, out)
    return best[0]


def unblinking(film: FilmScript, i: int) -> list[int] | None | bool:
    """Which faces in shot i must not blink: None = all of them (the action says so: 'all four... unblinking'),
    a list of positions left to right (characters whose look says so, in the shot's order), or False."""
    s = film.shots[i]
    if _NO_BLINK.search(s.action) or _NO_BLINK.search(s.image_prompt):
        return None
    looks = {c.id: c.look for c in film.cast}
    who = [k for k, c in enumerate(s.characters) if _NO_BLINK.search(looks.get(c, ""))]
    if not who:
        return False
    return None if len(who) == len(s.characters) else who


def deblink(ctx: Context, run: Run, i: int, clip: Path) -> int:
    """Remove the blinks of the shot's never-blinking characters from its clip (FILM_DEBLINK)."""
    film = load(run)
    faces = unblinking(film, i)
    if not ctx.app.film_deblink or faces is False or not clip.exists():
        return 0
    from shorts.media.blinks import remove_blinks

    try:
        n = remove_blinks(clip, Path(ctx.app.film_face_model), faces=faces, people=len(film.shots[i].characters))
    except Exception as e:  # noqa: BLE001 - a clip with a blink beats no clip
        log.warning("[%s] shot %d: blink removal failed: %s", run.id, i + 1, e)
        return 0
    if n:
        log.info("[%s] shot %d: %d blink(s) removed", run.id, i + 1, n)
    return n


def hard_cut(clip: Path) -> list[float] | None:
    """Where a single-shot clip cuts to another picture by itself (LTX does it near the end too), or None."""
    return find_cuts(clip, 2, min_gap=0.3) or None


def end_cut(clip: Path) -> list[float] | None:
    """A cut in the last part of a clip, where LTX drifts to another picture: the clip can end before it. (An
    early 'cut' is more likely a fast move; cutting the clip there would lose the shot.)"""
    cut = hard_cut(clip)
    return cut if cut and cut[0] >= 0.6 * ffmpeg.duration(clip) else None


def generate_motion(ctx: Context, run: Run, only: set[int] | None = None, strict: bool = False) -> dict[str, str]:
    """Clips for the shots that have none, plus the shots in `only` made again. `strict`: only the shots in `only`
    (and their takes), missing ones left alone (the storyboard's Regenerate on a run without clips rendered the
    whole film while shots were being inserted, 2026-11-29)."""
    from shorts.stages.visuals import scene_accents, scene_file

    film, script, timings = load(run), run.script(), run.timings()
    primary = ctx.provider("motion", ctx.app.film_motion_provider)
    secondary, fallback = ctx.motion(secondary=True), ctx.motion(fallback=True)
    notes = run.stage("motion").notes
    used: dict[str, str] = {}
    errors: dict[str, str] = {}
    sound: dict[str, bool] = {}
    spoken: dict[str, bool] = {}
    text: dict[str, int] = dict(notes.get("text", {}))
    if one_take(film):  # legends: every scene is one continuous take, cut into its shots (movies: a few takes)
        approve = run.stage("approve").notes.get("motion", {})
        for group in take_groups(film):
            first = film.shots[group[0]]
            moved = is_movie(film) and first.continues and group[0] > 0 and _continue_from(run, group[0])
            if not moved and all((scene_file(run, "clips", i) or strict) and not (only and i in only) for i in group):
                continue
            if any(approve.get(str(i + 1), "ai") != "ai" for i in group):
                continue  # the user chose another motion for a shot: shot by shot below
            for i in group:
                if (old := scene_file(run, "clips", i)):
                    old.unlink()
            with styled_motion(primary, film, ctx.app):
                _render_take(ctx, run, film, group, timings, primary)
            for i in group:
                used[str(i + 1)] = f"{primary.describe()}+take"
                talking = film.shots[i].kind == "dialogue"
                sound[str(i + 1)] = not talking
                if talking:
                    speech_from_clip(ctx, run, i, run.scene_file("clips", i, "mp4"))
                    spoken[str(i + 1)] = True
    if getattr(primary, "multishot", False):  # LTX-2.5: a whole scene in one generation, cut back into shots
        approve = run.stage("approve").notes.get("motion", {})
        for group in scene_groups(film):
            todo = [i for i in group if (not scene_file(run, "clips", i) and not strict) or (only and i in only)]
            if len(group) < 2 or todo != group or any(approve.get(str(i + 1), "ai") != "ai" for i in group):
                continue
            for i in group:
                if (old := scene_file(run, "clips", i)):
                    old.unlink()
            log.info("[%s] multishot scene: shots %s", run.id, [i + 1 for i in group])
            if _render_scene(ctx, run, film, group, timings, primary):
                for i in group:
                    used[str(i + 1)] = f"{primary.describe()}+multishot"
                    talking = film.shots[i].kind == "dialogue"
                    sound[str(i + 1)] = not talking
                    if talking:
                        speech_from_clip(ctx, run, i, run.scene_file("clips", i, "mp4"))
                        spoken[str(i + 1)] = True
    for i, (scene, t) in enumerate(zip(script.scenes, timings)):
        existing = scene_file(run, "clips", i)
        if str(i + 1) in used:  # made by a multishot scene above
            continue
        if film.shots[i].continues and i > 0 and _continue_from(run, i) and existing:
            existing.unlink()  # its first frame changed: the clip is made again
            existing = None
        if (existing or strict) and not (only and i in only):
            used[str(i + 1)] = notes.get("providers", {}).get(str(i + 1), "existing" if existing else "none")
            sound[str(i + 1)] = notes.get("sound", {}).get(str(i + 1), False)
            continue
        if existing:
            existing.unlink()
        choice = run.stage("approve").notes.get("motion", {}).get(str(i + 1)) or default_motion(film, i)
        chain = [p for p in {"ai": [primary, secondary], "parallax": [secondary]}.get(choice, []) + [fallback] if p]
        shot = film.shots[i]
        out = run.scene_file("clips", i, "mp4")
        for p in dict.fromkeys(chain):
            try:
                log.info("[%s] motion %d/%d via %s (%s)", run.id, i + 1, len(film.shots), p.describe(), shot.kind)
                talking = shot.kind == "dialogue" and getattr(p, "speaks", False)
                if talking:  # LTX acts and speaks the line; long enough for the words plus a breath
                    need = max(t.slot, len(plain(shot.line).split()) / 2.4 + 1.8)
                    kw = dict(prompt=talk_prompt(film, i), duration=need, speech=True)
                else:
                    kw = dict(prompt=motion_prompt(film, i), duration=t.slot,
                              accents=scene_accents(run, scene, t.start, t.duration))
                with styled_motion(p, film, ctx.app):
                    text[str(i + 1)] = _animate_clean(ctx, run, p, i, out, camera=scene.camera,
                                                      keep_start=shot.continues, **kw)
                if talking:
                    speech_from_clip(ctx, run, i, out)
                    spoken[str(i + 1)] = True
                used[str(i + 1)] = p.describe()
                sound[str(i + 1)] = p is primary and shot.kind != "dialogue"  # dialogue audio is in the voice track
                break
            except Exception as e:  # noqa: BLE001 - try the next provider
                log.warning("motion shot %d failed with %s: %s", i + 1, p.describe(), e)
                errors[str(i + 1)] = f"{p.describe()}: {e}"
        else:
            raise RuntimeError(f"all motion providers failed for shot {i + 1}: {errors.get(str(i + 1))}")
    notes.update({"providers": used, "errors": errors, "sound": sound, "text": text})
    if spoken:  # the spoken lines replaced their scene audio: re-time the shots and re-align the captions
        from shorts.stages import align, voice

        notes.setdefault("spoken", {}).update(spoken)
        voice.synthesize(ctx, run)
        align.align(ctx, run)
    return used


# ------------------------------------------------------------ assembly
def stings(app, run: Run, timings) -> list[tuple[Path, float]]:
    """(hit file, shot start) for every shot marked `sting`: a different hit each time while there are enough
    (shuffled per run), never on the first shot (the title) or the promo."""
    d = app.film_sting_dir
    if not d or not Path(d).is_dir():
        return []
    import random

    from shorts.media.assemble import _MUSIC_EXT

    files = sorted(p for p in Path(d).iterdir() if p.suffix.lower() in _MUSIC_EXT)
    film = load(run)
    starts = [t.start for i, t in enumerate(timings)
              if 0 < i < len(film.shots) and film.shots[i].sting and not is_promo(film.shots[i])]
    if not files or not starts:
        return []
    order: list[Path] = []
    rnd = random.Random(run.manifest.seed + 13)
    while len(order) < len(starts):
        batch = files[:]
        rnd.shuffle(batch)
        order += batch
    return list(zip(order, starts))


def tag_sounds(app, run: Run, timings) -> list[tuple[Path, float, float, float]]:
    """(sound file, start, duration, volume factor) for every sound tag in the lines ("[statics-1] Ten... nine..."): the file
    FILM_TAG_SOUND_DIR/<name>.* starts at the word right after the tag (a tag before every word: at the shot's
    start) and is cut off where the shot ends. "[statics-1 0.5]": half as loud."""
    from shorts.media.assemble import _MUSIC_EXT
    from shorts.media.speech import sound_tags

    d = app.film_tag_sound_dir
    files = {p.stem.lower(): p for p in sorted(Path(d).iterdir()) if p.suffix.lower() in _MUSIC_EXT} \
        if d and Path(d).is_dir() else {}
    film = load(run)
    words = run.words() if (run.path / "words.json").exists() else []
    out = []
    for t in timings:
        if t.index >= len(film.shots):
            continue
        tags = sound_tags(film.shots[t.index].line)
        if not tags:
            continue
        end = t.start + t.slot
        shot_words = [w for w in words if t.start - 0.05 <= w.start < end]
        for name, before, volume in tags:
            f = files.get(name)
            if f is None:
                log.warning("shot %d: no sound file for [%s] in %s", t.index + 1, name, d)
                continue
            start = t.start if before == 0 or not shot_words else \
                max(t.start, shot_words[min(before, len(shot_words) - 1)].start - 0.05)
            if before >= len(shot_words) and shot_words:
                start = shot_words[-1].end  # a tag after the last word: when the line ends
            if end - start > 0.1:
                out.append((f, start, end - start, volume))
    return out


def grade_filter(look: str) -> str:
    """An aged print: faded colour (or B&W), very slight softness, heavy grain, gentle flicker, vignette and gate
    weave (the film moving in the projector)."""
    soft = "gblur=sigma=0.7"  # a touch out of focus
    flicker = "eq=brightness=0.012*sin(n*1.31)+0.008*sin(n*3.7):eval=frame"
    weave = "crop=iw-8:ih-8:4+1.5*sin(n*0.83)+0.5*sin(n*2.1):4+1.5*cos(n*0.61)+0.5*sin(n*1.7)"
    if look == "black_and_white":
        grade = ("hue=s=0,eq=contrast=1.22:gamma=0.95,curves=all='0/0.05 0.5/0.48 1/0.93',"
                 f"{soft},noise=alls=24:allf=t+u,{flicker},vignette=PI/4")
    else:  # faded Technicolor: rich but not neon, lifted blacks, warm highlights
        grade = ("eq=saturation=1.18:contrast=1.04:gamma=0.97,colorbalance=rs=0.05:bs=-0.05:rh=0.05:bh=-0.06,"
                 "curves=all='0/0.06 0.5/0.5 1/0.92',"
                 f"{soft},noise=alls=18:allf=t+u,{flicker},vignette=PI/4.5")
    return f"{grade},{weave}"


def damage_overlay(W: int, H: int, fps: int, amount: float = 1.0, seconds: float = 10.0, seed: int = 1950,
                   cache_dir: Path = Path(".cache")) -> Path:
    """A loopable transparent overlay of print damage: thin white vertical scratches that last a few frames and
    drift, and gray dust specks / hairs that flash for one frame. Rendered once per size and cached."""
    import random

    from PIL import Image, ImageDraw, ImageFilter

    out = Path(cache_dir) / f"film_damage_{W}x{H}_{fps}_{amount:g}_{seed}.mov"
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(seed)
    k = W / 1080
    n = round(seconds * fps)
    scratches: list[dict] = []
    tmp = out.with_suffix(".tmp.mov")
    import subprocess

    proc = subprocess.Popen([ffmpeg.ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo",
                             "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", "-c:v", "png",
                             "-pix_fmt", "rgba", str(tmp)], stdin=subprocess.PIPE)
    try:
        for _ in range(n):
            frame = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            d = ImageDraw.Draw(frame)
            if rnd.random() < 0.025 * amount and len(scratches) < 2:  # a new scratch
                # a running scratch: the projector drags it through every frame, so it spans the full height
                scratches.append({"x": rnd.uniform(0.05, 0.95) * W, "life": rnd.randint(8, 40),
                                  "a": rnd.randint(140, 230), "w": rnd.choice([1, 2, 2]) * max(1, round(k))})
            for sc in scratches:
                sc["x"] += rnd.uniform(-1.5, 1.5) * k
                a = int(sc["a"] * rnd.uniform(0.6, 1.0))
                d.line([(sc["x"], 0), (sc["x"] + rnd.uniform(-2, 2) * k, H)], fill=(255, 255, 255, a), width=sc["w"])
                sc["life"] -= 1
            scratches = [sc for sc in scratches if sc["life"] > 0]
            if rnd.random() < 0.1 * amount:  # a one-frame scratch on a single frame: short, within 30° of vertical
                x, y = rnd.uniform(0, W), rnd.uniform(0, H)
                length = rnd.uniform(80, 420) * k
                ang = math.radians(rnd.uniform(-30, 30))
                dx, dy = math.sin(ang) * length, math.cos(ang) * length
                light = rnd.random() < 0.75  # mostly white (emulsion scratched off), sometimes dark
                c = 255 if light else rnd.randint(40, 90)
                pts = [(x + dx * t / 4 + rnd.uniform(-1.5, 1.5) * k, y + dy * t / 4) for t in range(5)]
                d.line(pts, fill=(c, c, c, rnd.randint(210, 255)), width=rnd.choice([2, 3, 3, 4]) * max(1, round(k)))
            for _ in range(rnd.choices([0, 1, 2, 3], [72, 20, 6, 2])[0] if amount > 0 else 0):
                x, y = rnd.uniform(0, W), rnd.uniform(0, H)
                g = rnd.randint(25, 80)
                a = rnd.randint(190, 250)
                if rnd.random() < 0.15:  # a hair
                    pts = [(x, y)]
                    for _ in range(5):
                        x, y = x + rnd.uniform(-10, 10) * k, y + rnd.uniform(-10, 10) * k
                        pts.append((x, y))
                    d.line(pts, fill=(g, g, g, a), width=2 * max(1, round(k)))
                else:
                    r = rnd.uniform(2.0, 6.0) * k
                    d.ellipse((x - r, y - r * rnd.uniform(0.6, 1.0), x + r, y + r), fill=(g, g, g, a))
            frame = frame.filter(ImageFilter.GaussianBlur(0.35 * k))
            proc.stdin.write(frame.tobytes())
    finally:
        proc.stdin.close()
        proc.wait()
    if proc.returncode != 0:
        raise ProviderError("could not render the film damage overlay")
    tmp.replace(out)
    return out


def clip_sounds(run: Run) -> list[tuple[Path, float, float]]:
    """(clip, start in the video, duration) for shots whose LTX sound goes into the mix."""
    from shorts.stages.visuals import scene_file

    sound = run.stage("motion").notes.get("sound", {})
    out = []
    for t in run.timings():
        clip = scene_file(run, "clips", t.index)
        if clip and sound.get(str(t.index + 1)) and ffmpeg.has_audio(clip):
            out.append((clip, t.start, t.slot))
    return out


def summary_lines(run: Run) -> list[str]:
    film = load(run)
    rows = [f"{film.film_title} ({film.format}, {film.look}); cast: " +
            ", ".join(f"{c.id}={c.name} [{c.voice}{'' if c.voice_effect == 'none' else '+' + c.voice_effect}]"
                      for c in film.cast)]
    for i, s in enumerate(film.shots, 1):
        rows.append(f"{i:2}. [{s.kind}] {s.speaker}: {s.line}  | shows: {', '.join(s.characters) or '-'}")
    return rows
