"""Voice stage: per-scene TTS -> audio/scene_XX.wav, audio/voice.wav, timings.json."""

from __future__ import annotations

import logging

from shorts.context import Context
from shorts.media import ffmpeg, speech
from shorts.models import SceneTiming
from shorts.run import Run

log = logging.getLogger("shorts.stage.voice")


def _leveled(path, lufs: float):
    """A copy of the line at `lufs` loudness (peaks limited), for the voice track; the line itself is kept as made."""
    level = path.with_name(path.stem + "_lvl.wav")
    now = ffmpeg.loudness(path)
    if now is None:  # too short or silent to measure
        return path
    gain = max(-20.0, min(30.0, lufs - now))
    ffmpeg.run(["-i", path, "-af", f"volume={gain:.2f}dB,alimiter=limit=0.89:level=false", level])
    return level


def _spoken(ctx: Context, tts, text: str, out, sample) -> None:
    """A film line sentence by sentence, joined with controlled pauses, each with its delivery marks."""
    import inspect

    parts = speech.pieces(text, ctx.app.film_sentence_pause, ctx.app.film_ellipsis_pause)
    styled = "style" in inspect.signature(tts.synthesize).parameters
    files, gaps = [], []
    for k, p in enumerate(parts):
        f = out.with_name(f"{out.stem}_p{k}.wav")
        kw = {"style": p.tts} if styled and p.tts else {}
        tts.synthesize(p.text, f, voice=sample, **kw)
        if len(parts) > 1 or p.gain_db:  # each sentence's own silence off its ends, so the pause is what was asked
            trim = "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.03"
            gain = f",volume={p.gain_db}dB,alimiter=limit=0.95:level=false" if p.gain_db else ""
            g = f.with_name(f.stem + "_g.wav")
            ffmpeg.run(["-i", f, "-af", f"{trim},areverse,{trim},areverse{gain}", "-c:a", "pcm_s16le", g])
            g.replace(f)
        files.append(f)
        gaps.append(p.pause)
    if len(files) == 1:
        files[0].replace(out)
        return
    ffmpeg.concat_audio(files, gaps, out)
    for f in files:
        f.unlink(missing_ok=True)


def synthesize(ctx: Context, run: Run, only: set[int] | None = None) -> list[SceneTiming]:
    """Generate missing scene audio (or the scenes in `only`), then rebuild voice.wav and timings."""
    from shorts import film

    script = run.script()
    tts = ctx.tts()
    is_film = film.is_film(run)
    gap = ctx.app.scene_gap_ms / 1000
    min_slot = ctx.app.film_min_shot_seconds if is_film else 0.0
    files, gaps, timings, t = [], [], [], 0.0
    for i, scene in enumerate(script.scenes):
        out = run.scene_file("audio", i, "wav")
        if not out.exists() or (only is not None and i in only):
            log.info(f"[{run.id}] voice scene {i + 1}/{len(script.scenes)}")
            if is_film:  # each line in its speaker's voice, with the character's voice effect
                sample, effect = film.voice_for(run, i, ctx.app.film_narrator_effect)
                _spoken(ctx, tts, scene.narration, out, sample)
                dur = film.apply_voice_effect(out, effect)
                if i == len(script.scenes) - 1 and film.is_promo(film.load(run).shots[i]):
                    dur = film.promo_voice(out, ctx.app.film_promo_pause, ctx.app.film_promo_echo)
            else:
                dur = tts.synthesize(speech.plain(scene.narration), out)
        else:
            dur = ffmpeg.duration(out)
        slot = max(dur + gap, min_slot)  # films: short lines still get a watchable shot
        files.append(out)
        gaps.append(slot - dur)
        timings.append(SceneTiming(index=i, start=t, duration=dur, slot=slot))
        t += slot
    if is_film and ctx.app.film_line_lufs is not None:  # lines from TTS and from LTX differ by 20 dB or more
        files = [_leveled(f, ctx.app.film_line_lufs) for f in files]
    ffmpeg.concat_audio(files, gaps, run.sub("audio", "voice.wav"))
    run.write_json("timings.json", timings)
    return timings

