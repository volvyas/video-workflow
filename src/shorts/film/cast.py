"""Films: the cast: portraits, prop pictures, voice samples and voice effects."""

from __future__ import annotations

import re
from pathlib import Path

from shorts.context import Context
from shorts.media import ffmpeg
from shorts.models import FilmScript
from shorts.run import Run

from shorts.film.core import (
    CREATURE_PORTRAIT, PORTRAIT, PROP_PICTURE, VOICE_EFFECTS, _is_creature, _studio, load, log, negative,
)
from shorts.film.script import create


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
