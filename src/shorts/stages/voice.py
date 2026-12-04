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


def match(expected: str, heard: str) -> float:
    """Share of the expected words heard, in order (0-1). Extra words count against it too: the TTS once repeated
    the end of a line ("...until it returned, until it returned", the Mothman, 2026-11-22) and every word was heard."""
    import difflib
    import re

    a = re.findall(r"[a-z0-9']+", speech.plain(expected).lower().replace("’", "'"))
    b = re.findall(r"[a-z0-9']+", heard.lower().replace("’", "'"))
    if not a:
        return 1.0
    hit = sum(m.size for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
    return hit / max(len(a), len(b))


def _spoken(ctx: Context, tts, text: str, out, sample) -> None:
    """A film line, recorded and then checked by ear: re-recorded with another seed while what's heard doesn't
    match the text (the TTS once returned a garbled mix of an older version of the line); the best take is kept.
    Lines with EditX marks ([joy], [fear]) are checked plain and edited afterwards: a whisper is misheard, so the
    check kept the least whispered take (The January Truck, 2026-12-03)."""
    import shutil

    app = ctx.app
    edited = app.film_emotion_edit == "editx" and any(p.tone in speech.EDITS for p in speech.pieces(text))
    best: tuple[float, object, int] | None = None
    chosen = 0
    for attempt in range(1 + max(0, app.film_line_retries)):
        _record(ctx, tts, text, out, sample, seed_offset=attempt, edits=not edited)
        chosen = attempt
        if app.film_line_check <= 0:
            break
        heard = ctx.aligner().transcribe(out)
        if heard is None:  # this aligner can't listen
            break
        score = match(text, heard)
        if best is None or score > best[0]:
            keep = out.with_name(out.stem + "_best.wav")
            shutil.copy(out, keep)
            best = (score, keep, attempt)
        if score >= app.film_line_check:
            break
        log.warning("line heard as %r (%.0f%% of the words); recording it again", heard, score * 100)
    if best is not None:
        best[1].replace(out)
        chosen = best[2]
    if edited:  # the same take again (same seed), now with its chuckle or whisper
        _record(ctx, tts, text, out, sample, seed_offset=chosen, edits=True)


def _record(ctx: Context, tts, text: str, out, sample, seed_offset: int = 0, edits: bool = True) -> None:
    """A film line sentence by sentence, joined with controlled pauses, each with its delivery marks."""
    import inspect

    parts = speech.pieces(text, ctx.app.film_sentence_pause, ctx.app.film_ellipsis_pause)
    if ctx.app.film_emotion_edit == "editx":  # a whispered phrase is one recording and one edit
        joined: list[speech.Piece] = []
        for p in parts:
            if joined and p.carried and p.tone in speech.EDIT_CARRIES and joined[-1].tone == p.tone:
                joined[-1].text = f"{joined[-1].text} {p.text}"
                joined[-1].pause = p.pause
            else:
                joined.append(p)
        parts = joined
    styled = "style" in inspect.signature(tts.synthesize).parameters
    base_seed = getattr(getattr(tts, "settings", None), "seed", 0) or 0
    files, gaps = [], []
    for k, p in enumerate(parts):
        f = out.with_name(f"{out.stem}_p{k}.wav")
        editx = ctx.app.film_emotion_edit == "editx" and p.tone in speech.EDITS
        edit = speech.EDITS[p.tone] if editx and edits else None
        if edit and p.carried and p.tone not in speech.EDIT_CARRIES:
            edit = None  # one chuckle per mark, not one per sentence
        if editx:  # recorded plain, then edited (a chuckle, a whisper): not the effect-based delivery
            p = speech.Piece(p.text, p.pause)
        style = {**p.tts, **({"seed": base_seed + 1000 * seed_offset} if seed_offset else {})}
        kw = {"style": style} if styled and style else {}
        tts.synthesize(p.text, f, voice=sample, **kw)
        if edit:
            _edit(ctx, f, p.text, edit)
        if len(parts) > 1 or p.gain_db or p.filter:  # trim each sentence's own silence, so the pause is as asked
            trim = "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.03"
            effect = f",{p.filter}" if p.filter else ""
            gain = f",volume={p.gain_db}dB,alimiter=limit=0.95:level=false" if p.gain_db else ""
            g = f.with_name(f.stem + "_g.wav")
            ffmpeg.run(["-i", f, "-af", f"{trim},areverse,{trim},areverse{effect}{gain}", "-c:a", "pcm_s16le", g])
            g.replace(f)
        files.append(f)
        gaps.append(p.pause)
    if len(files) == 1:
        files[0].replace(out)
        return
    ffmpeg.concat_audio(files, gaps, out)
    for f in files:
        f.unlink(missing_ok=True)


def editx_text(text: str) -> str:
    """The sentence as EditX is told it: no "..." (it cut the words short), a comma inside."""
    import re

    said = re.sub(r"\s*(\.\.\.|\u2026)\s*$", "", text)
    return re.sub(r"\s*(\.\.\.|\u2026)\s*", ", ", said)


def _edit(ctx: Context, path, text: str, edit: tuple[str, str, str]) -> None:
    """Edit a recorded sentence in place with Step Audio EditX on ComfyUI (FILM_EMOTION_EDIT): a chuckle before it
    ([joy]) or whispered ([fear])."""
    from shorts.comfy import template
    from shorts.comfy.client import ComfyClient

    app = ctx.app
    kind, option, words, passes = edit
    # EditX cut "And every January..." to its first syllable with the "..." in the text, and whispered every word
    # without it (The January Truck, 2026-12-03); the pause after it comes from our own silence anyway
    said = editx_text(text)
    before = ffmpeg.duration(path)
    c = ComfyClient(app.comfy_url, app.comfy_timeout, app.comfy_poll_interval)
    wf = template.fill(template.load(app.film_editx_workflow), {
        "model": app.film_editx_model, "source": c.upload_image(path), "text": words.format(text=said),
        "edit_type": kind, "emotion": "none", "style": option if kind == "style" else "none", "iterations": passes,
        "filename_prefix": "shorts/editx"})
    got = c.run(wf, path.with_name(path.stem + "_editx.flac"), kind="audio")
    if ffmpeg.duration(got) < 0.75 * before:  # words were lost: a plain sentence beats a missing one
        log.warning("EditX made %r %.2f s from %.2f s: keeping it plain", text, ffmpeg.duration(got), before)
        got.unlink(missing_ok=True)
        return
    ffmpeg.run(["-i", got, "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", path])
    got.unlink(missing_ok=True)


def synthesize(ctx: Context, run: Run, only: set[int] | None = None) -> list[SceneTiming]:
    """Generate missing scene audio (or the scenes in `only`), then rebuild voice.wav and timings."""
    from shorts import film

    script = run.script()
    tts = ctx.tts()
    is_film = film.is_film(run)
    gap = ctx.app.scene_gap_ms / 1000
    files, gaps, timings, t = [], [], [], 0.0
    fl = film.load(run) if is_film and (run.path / "film.json").exists() else None
    shots = fl.shots if fl else []
    # quick gags keep their planned beats: the 5 s minimum stretched Rock Beats Paper's 3 s beats into 16 s takes,
    # and LTX filled the time by walking the scientist out of the frame (2026-12-04)
    min_slot = ctx.app.film_min_shot_seconds if is_film and not (fl and fl.format == "quick") else 0.0
    for i, scene in enumerate(script.scenes):
        out = run.scene_file("audio", i, "wav")
        if i < len(shots) and film.silent(shots[i]):  # a silent beat (movies): silence as long as the shot, or as
            # its piece of the take once that exists; remade every time, since the piece changes with the take
            dur = film.take_slot(run, i) or max(shots[i].seconds, min_slot)
            ffmpeg.run(["-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", f"{dur:.3f}", "-c:a", "pcm_s16le",
                        out])
            files.append(out)
            gaps.append(0.0)
            timings.append(SceneTiming(index=i, start=t, duration=dur, slot=dur))
            t += dur
            continue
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
        if is_film and (piece := film.take_slot(run, i)):  # a shot cut from a continuous take: its own length
            slot = max(dur, piece)
        files.append(out)
        gaps.append(slot - dur)
        timings.append(SceneTiming(index=i, start=t, duration=dur, slot=slot))
        t += slot
    if is_film and ctx.app.film_line_lufs is not None:  # lines from TTS and from LTX differ by 20 dB or more
        files = [_leveled(f, ctx.app.film_line_lufs) for f in files]
    ffmpeg.concat_audio(files, gaps, run.sub("audio", "voice.wav"))
    run.write_json("timings.json", timings)
    return timings

