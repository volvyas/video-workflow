"""Films: rendering the motion: LTX takes, cuts, retries, retakes, line audio from the clips, deblinking."""

from __future__ import annotations

import shutil
from pathlib import Path

from shorts import progress
from shorts.context import Context
from shorts.media import ffmpeg
from shorts.media.speech import plain
from shorts.models import FilmScript
from shorts.run import Run

from shorts.film.core import (
    TAKE_SECONDS, is_movie, line_seconds, load, log, one_take, scene_groups, silent, styled_motion, take_groups,
)
from shorts.film.cast import apply_voice_effect, voice_for, voice_refs
from shorts.film.prompts import _NO_BLINK, default_motion, motion_prompt, scene_prompt, take_prompt, talk_prompt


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
    own = bool(member and member.own_voice and sample is not None)  # a real person's voice: always converted
    if own or (sample is not None and ctx.app.film_voice_convert and not (member and member.voice in keep)):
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
    refs = voice_refs(run, film, shots, primary)  # H3: the speakers in their own film voices
    voiced = dict(voices=tuple(f for _, f in refs)) if refs else {}
    best: tuple[float, Path, tuple[float, list[float]]] | None = None
    try:
        for attempt in range(1 + max(0, ctx.app.film_take_retries)):
            run.manifest.seed = seed + 7919 * attempt  # in memory only: another seed for the whole take
            if attempt:
                progress.retry(run)
            take = raw if attempt == 0 else raw.with_name(f"{raw.stem}_try{attempt}{raw.suffix}")
            _animate_clean(ctx, run, primary, shots[0], take, camera=film.shots[shots[0]].camera,
                           prompt=take_prompt(film, shots, plan, refs=[c for c, _ in refs]), duration=length,
                           speech=any(film.shots[i].kind == "dialogue" for i in shots), **voiced)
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
        if attempt:
            progress.retry(run)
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
            n = text_frames(take) if ctx.app.film_text_check else 0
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
    """Where a single-shot clip cuts to another picture by itself (LTX does it near the end too), or None. Most of
    the picture must change (`look.cut_times`): the strongest frame change alone took Betty's dash to the window
    in GRAVITY for a cut, twice, and would have trimmed the take there (2026-12-09)."""
    from shorts.media.look import cut_times

    end = ffmpeg.duration(clip) - 0.3
    return [t for t in cut_times(clip) if 0.3 <= t <= end][:1] or None


def end_cut(clip: Path) -> list[float] | None:
    """A cut in the last part of a clip, where LTX drifts to another picture: the clip can end before it. (An
    early 'cut' is more likely a fast move; cutting the clip there would lose the shot.)"""
    cut = hard_cut(clip)
    return cut if cut and cut[0] >= 0.6 * ffmpeg.duration(clip) else None


def _plan_progress(run: Run, film: FilmScript, timings: list, only: set[int] | None, strict: bool,
                   scene_file) -> None:
    """The units this motion stage will render, for the storyboard's rough percent (shorts.progress): the takes
    still to make (one-take films), else the shots. Close to generate_motion's own skip rules, not exact: an
    estimate."""
    def need(i: int) -> bool:
        return bool(only and i in only) or (not strict and not scene_file(run, "clips", i))

    slot = lambda i: timings[i].slot if i < len(timings) else 3.0  # noqa: E731
    approve = run.stage("approve").notes.get("motion", {})
    units: list[float] = []
    done_shots: set[int] = set()
    if one_take(film):
        for group in take_groups(film):
            if any(need(i) for i in group) and all(approve.get(str(i + 1), "ai") == "ai" for i in group):
                units.append(sum(slot(i) for i in group))
                done_shots.update(group)
    units += [slot(i) for i in range(len(film.shots)) if i not in done_shots and need(i)]
    progress.start(run, units)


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
    _plan_progress(run, film, timings, only, strict, scene_file)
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
            progress.begin(run)
            with styled_motion(primary, film, ctx.app):
                _render_take(ctx, run, film, group, timings, primary)
            progress.finish(run)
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
            progress.begin(run)
            if _render_scene(ctx, run, film, group, timings, primary):
                progress.finish(run, len(group))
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
        progress.begin(run)
        for p in dict.fromkeys(chain):
            try:
                log.info("[%s] motion %d/%d via %s (%s)", run.id, i + 1, len(film.shots), p.describe(), shot.kind)
                talking = shot.kind == "dialogue" and getattr(p, "speaks", False)
                if talking:  # LTX acts and speaks the line; long enough for the words plus a breath
                    need = max(t.slot, len(plain(shot.line).split()) / 2.4 + 1.8)
                    kw = dict(duration=need, speech=True)
                else:
                    kw = dict(prompt=motion_prompt(film, i), duration=t.slot,
                              accents=scene_accents(run, scene, t.start, t.duration))
                with styled_motion(p, film, ctx.app):  # the film's profile decides if voices can be referenced
                    if talking:
                        refs = voice_refs(run, film, [i], p)
                        kw["prompt"] = talk_prompt(film, i, refs=[c for c, _ in refs])
                        if refs:
                            kw["voices"] = tuple(f for _, f in refs)
                    text[str(i + 1)] = _animate_clean(ctx, run, p, i, out, camera=scene.camera,
                                                      keep_start=shot.continues, **kw)
                if talking:
                    speech_from_clip(ctx, run, i, out)
                    spoken[str(i + 1)] = True
                used[str(i + 1)] = p.describe()
                sound[str(i + 1)] = p is primary and shot.kind != "dialogue"  # dialogue audio is in the voice track
                progress.finish(run)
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
