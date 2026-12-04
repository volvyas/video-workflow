"""Films: shared basics: formats, looks, loading a film, its shot groups (takes), promo lines, sizes."""

from __future__ import annotations

import json
import logging
import re

from shorts.media.speech import plain
from shorts.models import FilmScript, Scene, Script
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


def _is_creature(c) -> bool:
    """A monster, animal or robot (not a person or a humanoid alien): drawn and named by what it is."""
    return c.voice == "creature" and "alien" not in c.id.lower()
