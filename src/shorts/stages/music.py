"""Music stage: a background track for the whole video (generated to fit, or picked from MUSIC_DIR)."""

from __future__ import annotations

from shorts.context import Context
from shorts.run import Run

MUSIC_BASENAME = "music"


def music_file(run: Run):
    """The run's music track, whatever its format, or None."""
    return next(iter(sorted(run.path.glob(f"{MUSIC_BASENAME}.*"))), None)


def make_music(ctx: Context, run: Run) -> None:
    for old in run.path.glob(f"{MUSIC_BASENAME}.*"):
        old.unlink()
    seconds = sum(t.slot for t in run.timings())
    if _act_cues(ctx, run):
        return
    spec = run.script().music
    got = ctx.music().generate(tags=spec.tags, bpm=spec.bpm, key=spec.key, seconds=seconds,
                               seed=run.manifest.seed, out_path=run.path / f"{MUSIC_BASENAME}.wav")
    run.stage("music").notes.update({"provider": ctx.app.music_provider, "file": got.name if got else None,
                                     "tags": spec.tags, "bpm": spec.bpm, "key": spec.key})


def act_spans(run: Run) -> list[tuple[int, float]]:
    """(act, seconds on the timeline) for a movie with 2+ acts, in film order; [] for everything else."""
    from shorts import film

    if not film.is_film(run) or not (run.path / "film.json").exists():
        return []
    f = film.load(run)
    if len(f.acts) < 2:
        return []
    act_of = {sc.scene: sc.act for sc in f.scenes}
    spans: list[list] = []
    for t in run.timings():
        a = act_of.get(f.shots[t.index].scene, 0) if t.index < len(f.shots) else 0
        if spans and spans[-1][0] == a:
            spans[-1][1] += t.slot
        else:
            spans.append([a, t.slot])
    return [(a, x) for a, x in spans] if len(spans) > 1 else []


def _act_cues(ctx: Context, run: Run) -> bool:
    """Movies: one cue per act in the act's own mood (one track for 4 minutes would keep a single mood), joined
    with MOVIE_CROSSFADE seconds of crossfade into music.wav. False when the run isn't a movie with acts."""
    from shorts import film
    from shorts.media import ffmpeg

    spans = act_spans(run)
    if not spans:
        return False
    acts = {a.act: a for a in film.load(run).acts}
    xf = max(0.0, ctx.app.movie_crossfade)
    cues, notes = [], []
    for k, (a, seconds) in enumerate(spans):
        spec = acts[a].music if a in acts else run.script().music
        extra = xf * (k > 0) + xf * (k + 1 < len(spans))  # each side of a crossfade overlaps by its length
        out = run.path / "music_cues" / f"act{k + 1:02d}.wav"
        out.parent.mkdir(parents=True, exist_ok=True)
        got = ctx.music().generate(tags=spec.tags, bpm=spec.bpm, key=spec.key, seconds=seconds + extra,
                                   seed=run.manifest.seed + 31 * (k + 1), out_path=out)
        if got is None:
            return False  # no generated music (e.g. a folder provider with nothing to pick): one track
        cues.append(got)
        notes.append({"act": a, "seconds": round(seconds, 1), "tags": spec.tags, "bpm": spec.bpm, "key": spec.key})
    final = run.path / f"{MUSIC_BASENAME}.wav"
    if len(cues) == 1:
        ffmpeg.run(["-i", cues[0], final])
    else:
        args: list = []
        for c in cues:
            args += ["-i", c]
        chain, last = [], "[0:a]"
        for k in range(1, len(cues)):
            tag = f"[x{k}]"
            chain.append(f"{last}[{k}:a]acrossfade=d={xf:.2f}:c1=tri:c2=tri{tag}")
            last = tag
        ffmpeg.run([*args, "-filter_complex", ";".join(chain), "-map", last, "-c:a", "pcm_s16le", final])
    run.stage("music").notes.update({"provider": ctx.app.music_provider, "file": final.name, "acts": notes})
    return True
