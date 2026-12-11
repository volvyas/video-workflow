"""Final assembly: normalize scene clips, fit them to the narration, mix audio, burn captions."""

from __future__ import annotations

import functools
import logging
import math
import random
from pathlib import Path

from shorts.config import AppSettings
from shorts.media import ffmpeg
from shorts.media.captions import build_ass
from shorts.run import Run

log = logging.getLogger("shorts.assemble")

_MUSIC_EXT = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac"}


def _filter_escape(path: Path) -> str:
    return str(path).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")


_SFX_WINDOW = 0.02  # seconds per envelope step


@functools.lru_cache(maxsize=256)
def _sfx_profile(path: str, mtime_ns: int, attack_db: float = 0.0) -> tuple[float, float]:
    """(time of the loudest moment in seconds, RMS level of that moment in dB) for a sound effect. With `attack_db`
    the time is instead the attack: the first moment within that many dB of the loudest (a hit that stays loud for
    seconds has its loudest moment somewhere in the middle)."""
    env = ffmpeg.envelope(Path(path), _SFX_WINDOW)
    if not env or max(env) <= 0:
        return 0.0, -120.0
    peak = max(env)
    i = env.index(peak)
    if attack_db > 0:
        floor = peak * 10 ** (-attack_db / 20)
        i = next(k for k, v in enumerate(env) if v >= floor)
    return (i + 0.5) * _SFX_WINDOW, 20 * math.log10(peak)


def sfx_plan(app: AppSettings, files: list[Path], cuts: list[float], *, level_db: float | None = None,
             volume: float | None = None, max_lead: float | None = None, attack_db: float = 0.0) -> list[dict]:
    """When and how loud to play each effect. With SFX_ALIGN=peak the loudest moment of the effect lands on the
    cut (whatever its leading silence or build-up), and SFX_LEVEL_DB levels every effect to the same loudness.
    The keyword arguments override those settings (film stings); `max_lead` caps how much of the build-up plays
    before the cut (the rest is skipped, with a short fade-in); `attack_db` lands the attack on the cut instead of
    the loudest moment (see `_sfx_profile`)."""
    level_db = app.sfx_level_db if level_db is None else level_db
    volume = app.sfx_volume if volume is None else volume
    plan = []
    for f, cut in zip(files, cuts):
        peak_t, peak_db = _sfx_profile(str(f), f.stat().st_mtime_ns, attack_db)
        lead = peak_t if app.sfx_align == "peak" or max_lead is not None else app.sfx_lead
        if max_lead is not None:
            lead = min(lead, max_lead)
        start = cut - lead
        skip = max(0.0, -start) + (peak_t - lead if max_lead is not None else 0.0)
        gain_db = 0.0
        if level_db is not None and peak_db > -90:
            gain_db = max(-30.0, min(24.0, level_db - peak_db))  # don't blow up near-silent files
        plan.append({"file": f, "delay_ms": max(0, round(start * 1000)), "skip": round(skip, 3),
                     "gain": round(volume * 10 ** (gain_db / 20), 4), "peak_at": round(peak_t, 3)})
    return plan


def pick_sfx(app: AppSettings, seed: int, count: int) -> list[Path]:
    d = app.sfx_dir
    if count <= 0 or not d or not Path(d).is_dir():
        return []
    files = sorted(p for p in Path(d).iterdir() if p.suffix.lower() in _MUSIC_EXT)  # README.md etc. ignored
    if not files:
        return []
    rnd = random.Random(seed + 7)
    return [rnd.choice(files) for _ in range(count)]


def music_gain(app: AppSettings, voice: Path, music: Path) -> float:
    """Linear gain for the music: MUSIC_LEVEL_DB relative to the voice's loudness (tracks vary by 10 dB or more),
    or the fixed MUSIC_VOLUME."""
    if app.music_level_db is None:
        return app.music_volume
    v, m = ffmpeg.loudness(voice), ffmpeg.loudness(music)
    if v is None or m is None:
        log.warning("could not measure loudness (voice %s, music %s): using MUSIC_VOLUME", v, m)
        return app.music_volume
    gain_db = (v + app.music_level_db) - m
    log.info("music: %.1f LUFS, voice %.1f LUFS -> gain %+.1f dB (music %+.0f dB vs voice)", m, v, gain_db,
             app.music_level_db)
    return 10 ** (gain_db / 20)


def normalize_clip(app: AppSettings, clip: Path, target: float, out: Path, frames: int | None = None) -> None:
    """Scale/crop to the output frame, then trim, or slow down (≤ max_slowdown) and freeze, to hit `target`.

    `frames`: the exact frame count to cut to. `assemble` passes it so that the segments' rounding to whole frames
    doesn't add up: trimming each one to `target` rounded down lost up to a frame per shot, and a 40-shot movie's
    picture ended a second ahead of its voices."""
    W, H, fps = app.video_width, app.video_height, app.video_fps
    if frames is not None:
        target = frames / fps
    src = ffmpeg.duration(clip)
    chain = []
    if src < target - 0.02:
        factor = min(target / max(src, 0.01), app.max_slowdown)
        if factor > 1.001:
            chain.append(f"setpts={factor:.4f}*PTS")
        remaining = target - src * factor
        if remaining > 0.01 or frames is not None:  # a slowed clip can still end a frame short after `fps`
            chain.append(f"tpad=stop_mode=clone:stop_duration={max(remaining, 0) + 0.1:.3f}")
    elif frames is not None:  # rounding up may need one frame more than the clip has
        chain.append("tpad=stop_mode=clone:stop_duration=0.1")
    cut = f"trim=end_frame={frames}" if frames is not None else f"trim=duration={target:.3f}"
    chain += [f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos", f"crop={W}:{H}", "setsar=1",
              f"fps={fps}", cut, "setpts=PTS-STARTPTS"]
    ffmpeg.run(["-i", clip, "-an", "-vf", ",".join(chain), "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "17", "-pix_fmt", "yuv420p", out])


def assemble(app: AppSettings, run: Run, clips: list[Path], *, out: Path | None = None,
             work_dir: Path | None = None, preset: str = "medium", crf: int = 18) -> Path:
    """Build the video. `out`/`work_dir`/`preset`/`crf` let the storyboard preview render a cheap draft."""
    timings = run.timings()
    script = run.script()
    seg_dir = work_dir or run.path / "segments"
    seg_dir.mkdir(parents=True, exist_ok=True)
    segs = []
    fps, end = app.video_fps, 0.0
    for clip, t in zip(clips, timings):
        seg = seg_dir / f"seg_{t.index + 1:02d}.mp4"
        frames = round((end + t.slot) * fps) - round(end * fps)  # each cut on the frame nearest its true time
        end += t.slot
        normalize_clip(app, clip, t.slot, seg, frames=frames)
        segs.append(seg)
    concat_list = seg_dir / "list.txt"
    concat_list.write_text("".join(f"file '{s.resolve()}'\n" for s in segs))

    total = sum(t.slot for t in timings)
    args: list[str] = ["-f", "concat", "-safe", "0", "-i", concat_list, "-i", run.path / "audio" / "voice.wav"]
    from shorts.stages.music import music_file

    music = music_file(run)  # written by the music stage (generated or picked from MUSIC_DIR)
    if music:
        args += ["-stream_loop", "-1", "-i", music]
    is_film = run.manifest.kind == "film"
    cuts = [t.start for t in timings[1:]]  # a whoosh on every scene change (not in films)
    sfx = [] if is_film else pick_sfx(app, run.manifest.seed, len(cuts))
    plan_kw: dict = {}
    if is_film:  # no whooshes; a low hit on the first frame of each scary shot
        from shorts import film

        hits = film.stings(app, run, timings)
        sfx, cuts = [f for f, _ in hits], [t for _, t in hits]
        plan_kw = {"level_db": app.film_sting_db, "volume": 1.0, "max_lead": app.film_sting_lead,
                   "attack_db": app.film_sting_attack_db}
    sfx_first_input = 3 if music else 2
    for f in sfx:
        args += ["-i", f]
    sounds = []  # films: the LTX sound (effects, ambience) of action shots, under the voices
    tagged: list[tuple[Path, float, float, float]] = []  # films: sounds started by a tag in a line
    grade = ""
    if is_film:
        from shorts import film

        sounds = film.clip_sounds(run)
        for clip, _, _ in sounds:
            args += ["-i", clip]
        tagged = film.tag_sounds(app, run, timings)  # [statics-1] etc. in the lines
        for f, *_ in tagged:
            args += ["-i", f]
        aged = film.load(run).aged  # movies may have a clean modern picture
        if app.film_grade and aged:
            grade = film.grade_filter(film.load(run).look) + f",scale={app.video_width}:{app.video_height},setsar=1,"
        if app.film_damage > 0 and aged:  # scratches and dust on top of the graded picture, under the captions
            n_inputs = sum(1 for a in args if a == "-i")
            args += ["-stream_loop", "-1", "-i",
                     film.damage_overlay(app.video_width, app.video_height, app.video_fps, app.film_damage,
                                         cache_dir=Path(app.runs_dir).parent / ".cache")]
            grade += f"null[g0];[g0][{n_inputs}:v]overlay=0:0:format=auto[gd];[gd]"

    vf = f"[0:v]{grade}null[v]"
    if app.captions_enabled:
        ass_path = run.path / "captions.ass"
        if is_film:  # period title card, tagline and plain subtitles
            from shorts import film

            f = film.load(run)
            from shorts.media.captions import build_film_ass
            from shorts.media.speech import plain

            lines = [(plain(s.line), s.speaker == "narrator") for s in f.shots]
            text = build_film_ass(app, run.words(), timings, lines, f.film_title, f.tagline, f.look,
                                  promo_index=len(f.shots) - 1 if f.shots and film.is_promo(f.shots[-1]) else None,
                                  subtitles=not film.is_movie(f), hook=f.hook)
            if film.is_movie(f):  # movies: the subtitles go to YouTube as a captions file (the user, 2026-11-29)
                from shorts.media.captions import build_srt

                (out or run.final_video).with_suffix(".srt").write_text(
                    build_srt(run.words(), timings, lines), encoding="utf-8")
        else:
            text = build_ass(app, run.words(), script.scenes, timings)
        ass_path.write_text(text, encoding="utf-8")
        sub = f"subtitles='{_filter_escape(ass_path.resolve())}'"
        if app.caption_fonts_dir and Path(app.caption_fonts_dir).is_dir():
            sub += f":fontsdir='{_filter_escape(Path(app.caption_fonts_dir).resolve())}'"
        vf = f"[0:v]{grade}{sub}[v]"

    loud = "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000"
    parts, mix = [], []
    if music:
        parts += [
            "[1:a]aresample=48000,asplit=2[voice][key]",
            f"[2:a]aresample=48000,{'dynaudnorm=f=500:g=31:m=4,' if is_film else ''}"
            f"volume={music_gain(app, run.path / 'audio' / 'voice.wav', music):.4f}[m]",
            "[m][key]sidechaincompress=threshold=0.03:ratio=6:attack=15:release=350[duck]",
        ]
        mix += ["[voice]", "[duck]"]
    else:
        parts.append("[1:a]aresample=48000[voice]")
        mix.append("[voice]")
    for k, p in enumerate(sfx_plan(app, sfx, cuts, **plan_kw)):
        trim = f"atrim=start={p['skip']},asetpts=PTS-STARTPTS,afade=t=in:d=0.08," if p["skip"] else ""
        parts.append(f"[{sfx_first_input + k}:a]{trim}aresample=48000,aformat=channel_layouts=mono,"
                     f"volume={p['gain']},adelay=delays={p['delay_ms']}:all=1[s{k}]")
        mix.append(f"[s{k}]")
    if sounds:
        voice_lufs = ffmpeg.loudness(run.path / "audio" / "voice.wav") or -20.0
        first = sfx_first_input + len(sfx)
        levels = [ffmpeg.loudness(clip) for clip, _, _ in sounds]
        known = [x for x in levels if x is not None]
        common = voice_lufs + app.film_clip_audio_db - sum(known) / len(known) if known else None
        for k, (clip, start, dur) in enumerate(sounds):
            lufs = levels[k]
            if lufs is None:
                gain_db = -6.0
            elif app.film_clip_audio_natural and common is not None:  # a stomp stays louder than wind
                gain_db = min(common, voice_lufs + app.film_clip_audio_max_db - lufs)
            else:  # each shot's sound levelled to the same loudness
                gain_db = voice_lufs + app.film_clip_audio_db - lufs
            gain_db = max(-30.0, min(12.0, gain_db))
            parts.append(f"[{first + k}:a]atrim=duration={dur:.3f},asetpts=PTS-STARTPTS,aresample=48000,"
                         f"aformat=channel_layouts=mono,afade=t=in:d=0.15,"
                         f"afade=t=out:st={max(0.0, dur - 0.3):.3f}:d=0.3,"
                         f"volume={10 ** (gain_db / 20):.4f},adelay=delays={round(start * 1000)}:all=1[c{k}]")
            mix.append(f"[c{k}]")
    first_tag = sfx_first_input + len(sfx) + len(sounds)
    for k, (f, start, dur, volume) in enumerate(tagged):  # from its word to the end of the shot, then a short fade
        _, peak_db = _sfx_profile(str(f), f.stat().st_mtime_ns)
        gain_db = max(-30.0, min(24.0, app.film_tag_sound_db - peak_db)) if peak_db > -90 else 0.0
        fade = min(0.3, dur / 3)
        parts.append(f"[{first_tag + k}:a]atrim=duration={dur:.3f},asetpts=PTS-STARTPTS,aresample=48000,"
                     f"aformat=channel_layouts=mono,afade=t=out:st={max(0.0, dur - fade):.3f}:d={fade:.3f},"
                     f"volume={volume * 10 ** (gain_db / 20):.4f},adelay=delays={round(start * 1000)}:all=1[t{k}]")
        mix.append(f"[t{k}]")
    if is_film and len(mix) > 1:  # the music ducks hard under the voices, the effects (hits, shot sounds) lightly
        if music:
            parts.remove("[m][key]sidechaincompress=threshold=0.03:ratio=6:attack=15:release=350[duck]")
        parts[0] = "[1:a]aresample=48000,asplit=3[voice][key][key2]"
        fx = [m for m in mix[1:] if m != "[duck]"]
        out_mix = ["[voice]"]
        if music:
            parts.append("[m][key]sidechaincompress=threshold=0.02:ratio=8:attack=10:release=400[mduck]")
            out_mix.append("[mduck]")
        else:
            parts.append("[key]anullsink")
        if fx:
            parts.append(f"{''.join(fx)}amix=inputs={len(fx)}:duration=longest:normalize=0[fx]")
            ratio = max(1.0, app.film_fx_duck_ratio)
            parts.append(f"[fx][key2]sidechaincompress=threshold=0.02:ratio={ratio:g}:attack=10:release=300[fxduck]")
            out_mix.append("[fxduck]")
        else:
            parts.append("[key2]anullsink")
        mix = out_mix
    if len(mix) > 1:
        parts.append(f"{''.join(mix)}amix=inputs={len(mix)}:duration=first:normalize=0,{loud}[a]")
    else:
        parts.append(f"[voice]{loud}[a]")
    af = ";".join(parts)
    if is_film and app.film_static_loudness:  # mix once, then one gain for the whole film: loud moments stay loud
        raw = seg_dir / "mix_raw.wav"
        ffmpeg.run([*args, "-filter_complex", af.replace(f",{loud}[a]", "[a]").replace(f"{loud}[a]", "anull[a]"),
                    "-map", "[a]", "-t", f"{total:.3f}", "-c:a", "pcm_s16le", "-ar", "48000", raw])
        lufs = ffmpeg.loudness(raw)
        gain = -14.0 - lufs if lufs is not None else 0.0
        args += ["-i", raw]
        n = sum(1 for a in args if a == "-i") - 1
        af = f"[{n}:a]volume={gain:.2f}dB,alimiter=limit={10 ** (-1.5 / 20):.4f}:level=false,aresample=48000[a]"

    out = out or run.final_video
    out.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg.run([*args, "-filter_complex", f"{vf};{af}", "-map", "[v]", "-map", "[a]", "-t", f"{total:.3f}",
                "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p",
                "-r", str(app.video_fps), "-c:a", "aac", "-ar", "48000", "-b:a", "192k", "-movflags", "+faststart", out])
    log.info("[%s] final video: %s (%.1fs%s%s)", run.id, out, total, f", music: {music.name}" if music else "",
             f", {len(sfx)} sfx" if sfx else "")
    return out
