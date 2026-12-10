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


# ------------------------------------------------------------ film voices (H3 voice reference)
MAX_VOICE_REFS = 3  # MiniMaxH3ReferenceToVideo takes up to 3 reference audios


def film_voice(run: Run, cid: str) -> Path:
    """A character's voice as viewers heard it in a film (the video model's own voice, which cast/<id>_voice.wav
    is not), 5-15 s; H3 speaks their lines in it when the voice workflow is set. Copied along with the portrait
    when a character comes back (the doctor of Fascinating in GRAVITY, 2026-12-10)."""
    return run.path / "cast" / f"{cid}_filmvoice.wav"


def voice_refs(run: Run, film: FilmScript, shots: list[int], provider) -> list[tuple[str, Path]]:
    """The speakers of these shots that have a film voice, in the order they first speak (at most 3), when the
    provider can take voice references; [] otherwise."""
    if not getattr(provider, "voice_refs", False):
        return []
    out: dict[str, Path] = {}
    for i in shots:
        s = film.shots[i]
        if s.kind == "dialogue" and s.speaker not in ("", "narrator") and s.speaker not in out:
            if (f := film_voice(run, s.speaker)).exists():
                out[s.speaker] = f
    return list(out.items())[:MAX_VOICE_REFS]


def _voiced(path: Path, rate: int = 24000, top_db: float = 25.0, margin: float = 0.1):
    """The samples of a recording from its first to its last loud moment (within top_db of the loudest), with a
    small margin; peak-normalized to 0.7."""
    import subprocess

    import numpy as np

    raw = subprocess.run([ffmpeg.ffmpeg_bin(), "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(rate), "-f",
                          "s16le", "-"], capture_output=True, check=True).stdout
    a = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    win = rate // 50
    if len(a) < win:
        return a[:0]
    db = 20 * np.log10(np.sqrt((a[: len(a) // win * win].reshape(-1, win) ** 2).mean(axis=1)) + 1e-9)
    loud = np.flatnonzero(db > db.max() - top_db)
    pad = int(margin * rate)
    a = a[max(0, loud[0] * win - pad): min(len(a), (loud[-1] + 1) * win + pad)]
    return a / (np.abs(a).max() + 1e-9) * 0.7


def make_film_voice(run: Run, cid: str, extra: list[Path] = (), rate: int = 24000) -> tuple[Path, float]:
    """The character's film voice from their lines in this run (audio/scene_NN.wav of their dialogue shots: the
    video model's voice taken from the take) plus any extra recordings, trimmed to the speech, 0.35 s apart.
    Returns the file and its length. A single short word was too little for cloning (the doctor's
    "Fascinating.", 2026-12-10); H3 caught his voice from 7 s."""
    import numpy as np

    film = load(run)
    if cid not in {c.id for c in film.cast}:
        raise ValueError(f"{cid!r} is not in the cast of {run.id}")
    # before the takes exist the lines are TTS from the stock sample, not the voice viewers hear
    rendered = run.stage("motion").status == "done"
    sources = [run.scene_file("audio", i, "wav") for i, s in enumerate(film.shots)
               if rendered and s.kind == "dialogue" and s.speaker == cid]
    sources = [p for p in sources if p.exists()] + [Path(p) for p in extra]
    gap = np.zeros(int(0.35 * rate), np.float32)
    parts = [x for p in sources if len(v := _voiced(p, rate)) for x in (v, gap)]
    if not parts:
        raise ValueError(f"no recorded lines of {cid!r} in {run.id}; give recordings with extra")
    out = film_voice(run, cid)
    out.parent.mkdir(parents=True, exist_ok=True)
    raw = out.with_suffix(".s16")
    (np.concatenate(parts[:-1]) * 32767).astype(np.int16).tofile(raw)
    try:
        ffmpeg.run(["-f", "s16le", "-ar", str(rate), "-ac", "1", "-i", raw, out])
    finally:
        raw.unlink(missing_ok=True)
    return out, ffmpeg.duration(out)
