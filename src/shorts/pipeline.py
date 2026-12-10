"""Orchestration: run stages for one or many runs, stage by stage, unloading GPU models in between."""

from __future__ import annotations

import logging
import traceback
from collections.abc import Callable

from shorts import film, history, rename, storyboard
from shorts.context import Context
from shorts.media.assemble import assemble
from shorts.models import StoredIdea
from shorts.run import STAGES, Run
from shorts.stages import align, ideas, music, review, script, visuals, voice

log = logging.getLogger("shorts.pipeline")

# stages that run during `make`; upload is separate (review gate)
BUILD_STAGES = ["script", "review", "cast", "voice", "align", "music", "images", "approve", "motion", "assemble"]


def _provider_name(ctx: Context, stage: str) -> str:
    a = ctx.app
    return {
        "script": a.llm_for("script"), "review": a.llm_for("review"), "voice": a.tts_provider, "align": a.align_provider, "music": a.music_provider,
        "approve": "storyboard" if a.storyboard_approval else "auto", "cast": a.image_provider,
        "images": a.image_provider, "motion": f"{a.motion_provider}->{a.motion_fallback}",
        "assemble": "ffmpeg", "upload": a.uploader,
    }.get(stage, "")


def _script(ctx: Context, run: Run) -> None:
    if film.is_film(run):
        film.write_script(ctx, run)
        if ctx.app.film_rename_to_title:
            rename.rename(ctx.app, run)  # the folder carries the title from now on, not the premise
        return
    history.check_idea(ctx, run)  # before spending LLM time on the script
    script.write_script(ctx, run)
    try:
        history.check_script(ctx, run)
    finally:
        history.record(ctx, run, "script")  # recorded as draft; a similarity stop turns it into auto_rejected


def _runner(stage: str) -> Callable[[Context, Run, set[int] | None], object]:
    return {
        "script": lambda c, r, o: _script(c, r),
        "review": lambda c, r, o: None if film.is_film(r) else review.review_script(c, r),
        "cast": lambda c, r, o: film.make_cast(c, r) if film.is_film(r) else None,
        "voice": voice.synthesize,
        "align": lambda c, r, o: align.align(c, r),
        "music": lambda c, r, o: music.make_music(c, r),
        "approve": lambda c, r, o: storyboard.require_approval(c, r),
        "motion": lambda c, r, o: (film.generate_motion if film.is_film(r) else visuals.generate_motion)(c, r, o),
        "assemble": lambda c, r, o: assemble(film.app_for(c.app, r), r, [visuals.scene_file(r, "clips", t.index) for t in r.timings()]),
        "images": lambda c, r, o: film.make_shots(c, r, o),  # films only; fact videos use the batch below
    }[stage]


# stages that process all runs together (stage function gets the list of runs, returns {run_id: error})
_BATCH = {"images": visuals.generate_images_batch}  # fact videos; film runs go through _runner("images")

# stage -> provider kind to unload after the stage finishes for the whole batch
_UNLOAD_AFTER = {"review": "llm", "voice": "tts", "align": "align", "music": "music", "images": "image",
                 "motion": "motion"}
# the image stage may also have loaded the QA LLM
_UNLOAD_ALSO = {"images": "llm"}


def create_runs(ctx: Context, topic: str, picked: list[StoredIdea]) -> list[Run]:
    runs = []
    for idea in picked:
        run = Run.create(ctx.app.runs_dir, topic, idea, ctx.new_seed(), idea_id=idea.id,
                         style_profile=ctx.app.style_profile)
        ideas.mark_used(ctx.app, topic, idea.id, run.id)
        runs.append(run)
    return runs


def execute(ctx: Context, runs: list[Run], stages: list[str] | None = None, *, force: set[str] | None = None,
            only_scenes: set[int] | None = None) -> dict[str, str]:
    """Run the given stages over all runs, stage-major. Returns {run_id: 'ok' | error}."""
    stages = stages or BUILD_STAGES
    force = force or set()
    for s in sorted(force, key=STAGES.index):
        for r in runs:
            r.invalidate(s)
    # by the run object: a film run is renamed to its title during the script stage (shorts.rename)
    status: dict[int, str] = {id(r): "ok" for r in runs}
    for stage in stages:
        active = [r for r in runs if status[id(r)] == "ok" and (not r.is_done(stage) or only_scenes)]
        if not active:
            continue
        log.info("=== stage %s (%d run%s)", stage, len(active), "s" if len(active) > 1 else "")
        batch_runs = [r for r in active if not film.is_film(r)] if stage in _BATCH else []
        if batch_runs:
            active, batch_active = [r for r in active if film.is_film(r)], batch_runs
            for r in batch_active:
                r.start(stage, _provider_name(ctx, stage))
            try:
                errs = _BATCH[stage](ctx, batch_active, only_scenes)
            except Exception as e:  # noqa: BLE001
                log.debug(traceback.format_exc())
                errs = {r.id: f"{type(e).__name__}: {e}" for r in batch_active}
            for r in batch_active:
                if r.id in errs:
                    log.error("[%s] stage %s failed: %s", r.id, stage, errs[r.id])
                    r.fail(stage, errs[r.id])
                    status[id(r)] = f"{stage}: {errs[r.id]}"
                else:
                    r.finish(stage)
            for kind in (_UNLOAD_AFTER.get(stage), _UNLOAD_ALSO.get(stage)):
                if kind:
                    ctx.unload(kind)
            if not active:
                continue
        for r in active:
            r.start(stage, _provider_name(ctx, stage))
            try:
                _runner(stage)(ctx, r, only_scenes)
                r.finish(stage)
                if stage != "script" and not film.is_film(r):  # the script stage records itself
                    history.record(ctx, r, stage)
            except storyboard.AwaitingApproval as e:
                rec = r.stage(stage)
                rec.status, rec.error = storyboard.WAITING, None
                r.save()
                log.info("[%s] %s", r.id, e)
                status[id(r)] = f"waiting: {e}"
            except Exception as e:  # noqa: BLE001 - one bad run must not stop the batch
                log.error("[%s] stage %s failed: %s", r.id, stage, e)
                log.debug(traceback.format_exc())
                r.fail(stage, f"{type(e).__name__}: {e}")
                if not film.is_film(r):
                    history.record_failure(ctx, r, stage, e)
                status[id(r)] = f"{stage}: {e}"
        if stage in _UNLOAD_AFTER:
            ctx.unload(_UNLOAD_AFTER[stage])
    return {r.id: status[id(r)] for r in runs}
