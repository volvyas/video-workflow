"""Films: assembly extras: stings, shot sounds, the era grade and print damage, summaries."""

from __future__ import annotations

import math
from pathlib import Path

from shorts.media import ffmpeg
from shorts.providers.base import ProviderError
from shorts.run import Run

from shorts.film.core import is_promo, load, log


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
    if film.format not in {f.strip() for f in app.film_sting_formats.split(",")}:
        return []  # quick gags: no fear sounds (FILM_STING_FORMATS)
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
