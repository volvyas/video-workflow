"""Images and motion stages."""

from __future__ import annotations

import logging
import re
from pathlib import Path

from shorts.context import Context
from shorts.models import ImageVerdict, Scene
from shorts.prompts import render
from shorts.run import Run

log = logging.getLogger("shorts.stage.visuals")


def scene_file(run: Run, folder: str, index: int) -> Path | None:
    matches = sorted((run.path / folder).glob(f"scene_{index + 1:02d}.*"))
    return matches[0] if matches else None


def image_prompt(app, script, scene: Scene) -> str:
    parts = [scene.image_prompt.strip().rstrip(".")]
    if script.visual_style.strip():
        parts.append(script.visual_style.strip().rstrip("."))
    if app.style_prompt:
        parts.append(app.style_prompt)
    return ", ".join(parts)


def _check(ctx: Context, image: Path, prompt: str, scene: Scene) -> ImageVerdict:
    app = ctx.app
    llm = ctx.llm("image_qa")
    return llm.generate_json(
        system=render("image_qa_system", app.prompts_dir),
        prompt=render("image_qa_user", app.prompts_dir, prompt=prompt, narration=scene.narration),
        schema=ImageVerdict, images=[image],
    )


class _Item:
    """One scene image being produced (possibly over several QA rounds)."""

    def __init__(self, run: Run, index: int, scene: Scene, prompt: str):
        self.run, self.index, self.scene, self.prompt = run, index, scene, prompt
        self.out = run.scene_file("images", index, "png")
        self.best: tuple[int, Path] | None = None
        self.passed = False
        self.history: list[dict] = []
        self.checked = 0  # history entries already judged by QA

    def candidate(self, k: int) -> Path:
        return self.out if k == 0 else self.run.sub("images", "candidates", f"scene_{self.index + 1:02d}_try{k + 1}.png")


def generate_images_batch(ctx: Context, runs: list[Run], only: set[int] | None = None) -> dict[str, str]:
    """Generate (and QA) images for all runs in rounds, so GPU models swap once per round, not once per image.

    Round k: generate every pending image with ComfyUI → free ComfyUI → check all with the vision LLM →
    free the LLM → re-roll only the rejected ones. Returns {run_id: error} for runs that failed.
    """
    app = ctx.app
    errors: dict[str, str] = {}
    items: list[_Item] = []
    for run in runs:
        script = run.script()
        for i, scene in enumerate(script.scenes):
            if run.scene_file("images", i, "png").exists() and not (only and i in only):
                continue
            items.append(_Item(run, i, scene, image_prompt(app, script, scene)))

    qa = app.image_qa_enabled
    if qa and not ctx.llm("image_qa").supports_vision:
        log.warning("image QA disabled: %s has no vision support", ctx.llm("image_qa").describe())
        qa = False
    llm_remote = qa and ctx.llm("image_qa").remote
    rounds = 1 + (max(0, app.image_qa_max_retries) if qa else 0)
    todo = items
    for k in range(rounds):
        todo = [it for it in todo if it.run.id not in errors]
        if not todo:
            break
        provider = ctx.image()
        per_item = max(1, app.image_candidates) if k == 0 else 1  # extra candidates only in the first round
        for it in todo:
            for _ in range(per_item):
                if it.run.id in errors:
                    break
                t = len(it.history)  # try number (0-based); try 0 is the scene image itself
                seed = it.run.manifest.seed + it.index + 1000 * t
                log.info("[%s] image %d%s", it.run.id, it.index + 1,
                         f" (re-roll {k})" if k else (f" (candidate {t + 1}/{per_item})" if per_item > 1 else ""))
                try:
                    provider.generate(prompt=it.prompt, negative=app.negative_prompt, width=app.image_width,
                                      height=app.image_height, seed=seed, out_path=it.candidate(t))
                except Exception as e:  # noqa: BLE001 - isolate failures per run
                    errors[it.run.id] = f"image scene {it.index + 1}: {e}"
                    break
                it.history.append({"try": t + 1, "seed": seed})
                if not qa and it.best is None:
                    it.best, it.passed = (0, it.candidate(t)), True
        if not qa:
            break
        if not llm_remote:
            ctx.unload("image")  # free ComfyUI VRAM/RAM before the local LLM loads
        for it in todo:
            if it.run.id in errors:
                continue
            for h in it.history[it.checked:]:
                path = it.candidate(h["try"] - 1)
                verdict = _check(ctx, path, it.prompt, it.scene)
                h.update(verdict.model_dump())
                ok = verdict.acceptable(app.image_qa_min_score)
                # the best passing candidate wins; until one passes, keep the best-scoring one as a fallback
                if (ok and (not it.passed or verdict.score > it.best[0])) or \
                        (not it.passed and (it.best is None or verdict.score > it.best[0])):
                    it.best = (verdict.score, path)
                    it.passed = it.passed or ok
                if not ok:
                    log.info("[%s] image %d try %d rejected (score %d): %s", it.run.id, it.index + 1, h["try"],
                             verdict.score, "; ".join(verdict.problems) or "flags set")
            it.checked = len(it.history)
        todo = [it for it in todo if not it.passed]
        if todo and k + 1 < rounds and not llm_remote:
            ctx.unload("llm")  # free the LLM before ComfyUI loads again

    for it in items:
        if it.run.id in errors or it.best is None:
            continue
        if it.best[1] != it.out:  # keep the best candidate as the scene image; the first try moves to candidates/
            if it.out.exists():
                it.out.replace(it.run.sub("images", "candidates", f"scene_{it.index + 1:02d}_try1.png"))
            it.best[1].replace(it.out)
        if qa:
            it.run.stage("images").notes.setdefault("qa", {})[str(it.index + 1)] = it.history
            if not it.passed:
                log.warning("[%s] scene %d: no candidate passed QA; using the best (score %d)",
                            it.run.id, it.index + 1, it.best[0])
    return errors


def wants_primary(policy: str, index: int) -> bool:
    policy = policy.strip().lower()
    if policy == "all":
        return True
    if policy == "none":
        return False
    kind, _, n = policy.partition(":")
    if kind == "first":
        return index < int(n)
    if kind == "every":
        return index % int(n) == 0
    raise ValueError(f"bad MOTION_SCENES value '{policy}' (all | none | first:N | every:N)")


_STOP = set("""a an the and or but so of to in on at by for with from into onto over under than then that this these
those it its it's is are was were be been being am you your you're yours we our they their them he she his her i me
my mine not no yes do does did done have has had can could will would should may might must just very really
there here what which who whom whose when where why how all any some more most less few many much one because
right now every just still already also even only about within while""".split())


def _norm(w: str) -> str:
    return re.sub(r"[^\w']", "", w.lower())


def pick_accent(narration: str) -> str:
    """A fallback accent word when the script has none: the first number, else the longest content word."""
    words = [_norm(w) for w in narration.split()]
    for w in words:
        if any(ch.isdigit() for ch in w):
            return w
    content = [w for w in words if w and w not in _STOP and not w.endswith("ly")]
    return max(content, key=len) if content else ""


def scene_accents(run: Run, scene: Scene, start: float, duration: float) -> tuple[float, ...]:
    """When the scene's accent word is spoken, in seconds from the scene start (empty if not found)."""
    target = _norm(scene.accent) or pick_accent(scene.narration)
    if not target or not (run.path / "words.json").exists():
        return ()
    for w in run.words():
        if start - 0.05 <= w.start < start + duration and _norm(w.word) == target:
            return (round(w.start - start, 3),)
    return ()


def generate_motion(ctx: Context, run: Run, only: set[int] | None = None) -> dict[str, str]:
    """Returns {scene_number: provider_used}. Falls back per scene if the primary provider fails."""
    script, timings = run.script(), run.timings()
    used: dict[str, str] = {}
    errors: dict[str, str] = {}
    primary, secondary, fallback = ctx.motion(), ctx.motion(secondary=True), ctx.motion(fallback=True)
    for i, (scene, t) in enumerate(zip(script.scenes, timings)):
        existing = scene_file(run, "clips", i)
        if existing and not (only and i in only):
            used[str(i + 1)] = run.stage("motion").notes.get("providers", {}).get(str(i + 1), "existing")
            continue
        if existing:
            existing.unlink()
        image = run.scene_file("images", i, "png")
        out = run.scene_file("clips", i, "mp4")
        choice = run.stage("approve").notes.get("motion", {}).get(str(i + 1))  # set on the storyboard page
        if choice is None:
            choice = "ai" if wants_primary(ctx.app.motion_scenes, i) else "parallax"
        chain = [p for p in {"ai": [primary, secondary], "parallax": [secondary]}.get(choice, []) + [fallback] if p]
        if not chain:
            raise RuntimeError("no motion provider configured (MOTION_PROVIDER / MOTION_FALLBACK)")
        for p in dict.fromkeys(chain):  # dedupe, keep order
            try:
                log.info("[%s] motion %d/%d via %s", run.id, i + 1, len(script.scenes), p.describe())
                p.animate(image=image, prompt=scene.motion_prompt, camera=scene.camera, duration=t.slot,
                          seed=run.manifest.seed + i, out_path=out,
                          accents=scene_accents(run, scene, t.start, t.duration))
                used[str(i + 1)] = p.describe()
                break
            except Exception as e:  # noqa: BLE001 - try the next provider
                log.warning("motion scene %d failed with %s: %s", i + 1, p.describe(), e)
                errors[str(i + 1)] = f"{p.describe()}: {e}"
        else:
            raise RuntimeError(f"all motion providers failed for scene {i + 1}: {errors.get(str(i + 1))}")
    run.stage("motion").notes.update({"providers": used, "errors": errors})
    return used
