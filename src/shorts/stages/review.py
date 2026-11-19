"""Review stage: fact-check (web search when available) + editorial critique, then a revised script.

Files: script.original.json (first LLM draft, kept), review.json (all rounds), script.json (final, used downstream).
"""

from __future__ import annotations

import logging
import re

from shorts.context import Context
from shorts.models import ClaimCheck, SceneFixes, Script, ScriptReview
from shorts.prompts import render
from shorts.run import Run
from shorts.stages.research import NO_WEB_NOTE, ResearchStats, research_report
from shorts.stages.script import generate_script, scene_plan, word_count, word_range

log = logging.getLogger("shorts.stage.review")


class NeedsHumanReview(RuntimeError):
    pass


def judge_script(ctx: Context, run: Run, script: Script, rnd: int = 1) -> tuple[ScriptReview, str]:
    """One fact-check + critique of `script` (web research first when enabled). Returns (review, research notes).
    What the web search achieved is in `judge_script.last_stats` (also stored per round in review.json)."""
    app = ctx.app
    topic = run.manifest.topic
    lo, _, hi = word_range(app.video_target_seconds)
    research, stats = "", ResearchStats(mode="off")
    if app.review_web_search:
        log.info("[%s] fact-check round %d: web research", run.id, rnd)
        research, stats = research_report(ctx, topic, script.narration)
    judge_script.last_stats = stats  # type: ignore[attr-defined]
    system = render("review_system", app.prompts_dir, channel_brief=app.channel_brief, words=f"{lo}-{hi}")
    notes = research or (NO_WEB_NOTE if app.review_web_search and stats.no_web else "(none)")
    prompt = render("review_user", app.prompts_dir, topic=topic, research=notes, script=script.model_dump_json())
    prompt += f"\n\nThe script has {word_count(script)} words of narration; the target is {lo}-{hi}."
    return ctx.llm("review").generate_json(system=system, prompt=prompt, schema=ScriptReview), research


def bad_claims(review: ScriptReview) -> list:
    return [c for c in review.claims if c.verdict in ("incorrect", "unverifiable")]


_WORD = re.compile(r"[a-z0-9]+")


def _words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if len(w) > 2 or w.isdigit()}


def claim_scenes(script: Script, claims: list[ClaimCheck]) -> dict[int, list[ClaimCheck]]:
    """Which scene each claim comes from (best word overlap). Claims that match no scene are left out."""
    found: dict[int, list[ClaimCheck]] = {}
    scene_words = [_words(sc.narration) for sc in script.scenes]
    for c in claims:
        cw = _words(c.claim)
        overlap = [len(cw & sw) / max(1, len(cw)) for sw in scene_words]
        best = max(range(len(overlap)), key=overlap.__getitem__) if overlap else -1
        if best >= 0 and overlap[best] >= 0.3:
            found.setdefault(best, []).append(c)
    return found


def fix_claims(ctx: Context, run: Run, script: Script, bad: list[ClaimCheck], research: str) -> Script | None:
    """Rewrite only the scenes that contain wrong/unverifiable claims; every other scene stays word for word.
    Returns None when no claim can be traced to a scene (the caller then rewrites the whole script)."""
    where = claim_scenes(script, bad)
    if not where:
        return None
    blocks = []
    for i, claims in sorted(where.items()):
        sc = script.scenes[i]
        lines = "\n".join(f"- [{c.verdict}] \"{c.claim}\" → {c.correction or 'replace it with a verified fact'}"
                          f"{f' ({c.source})' if c.source else ''}" for c in claims)
        blocks.append(f"SCENE {i + 1} TO FIX ({len(sc.narration.split())} words):\n{sc.narration}\n"
                      f"Picture shown: {sc.image_prompt}\nClaims to fix:\n{lines}")
    app = ctx.app
    system = render("fix_claims_system", app.prompts_dir)
    prompt = render("fix_claims_user", app.prompts_dir, topic=run.manifest.topic,
                    script=script.model_dump_json(include={"title", "scenes"}),
                    scenes="\n\n".join(blocks), research=research or "(none)")
    fixes = ctx.llm("review").generate_json(system=system, prompt=prompt, schema=SceneFixes)
    fixed = script.model_copy(deep=True)
    changed = []
    for f in fixes.scenes:
        i = f.scene - 1
        text = f.narration.strip()
        if i not in where or not text:
            continue
        n_old, n_new = len(script.scenes[i].narration.split()), len(text.split())
        if not 0.6 * n_old <= n_new <= 1.5 * n_old + 2:
            log.warning("[%s] fix for scene %d changes its length %d → %d words; ignored", run.id, i + 1, n_old, n_new)
            continue
        fixed.scenes[i].narration = text
        changed.append(i + 1)
    if not changed:
        return None
    log.info("[%s] fixed claim(s) in scene(s) %s; other scenes unchanged", run.id, ", ".join(map(str, changed)))
    return fixed


def review_script(ctx: Context, run: Run) -> ScriptReview | None:
    """Judge → (if not good enough) rewrite with the script writer → judge again, up to REVIEW_MAX_ROUNDS reviews.

    script.json ends up as the best *judged* round (fewest bad claims, then score), so the stored score matches it.
    """
    app = ctx.app
    if not app.review_enabled:
        return None
    original = run.path / "script.original.json"
    if original.exists():  # re-review always starts from the first draft
        current = Script.model_validate_json(original.read_text())
    else:
        current = run.script()
        original.write_text(current.model_dump_json(indent=2))

    topic = run.manifest.topic
    lo, _, hi = word_range(app.video_target_seconds)
    rounds: list[dict] = []
    review: ScriptReview | None = None
    max_rounds = max(1, app.review_max_rounds)
    for rnd in range(1, max_rounds + 1):
        review, research = judge_script(ctx, run, current, rnd)
        bad = bad_claims(review)
        log.info("[%s] review round %d: score %d, hook %d, %d bad claim(s), %d words", run.id, rnd, review.score,
                 review.hook_score, len(bad), word_count(current))
        stats = judge_script.last_stats  # type: ignore[attr-defined]
        rounds.append({"round": rnd, "words": word_count(current), "research": research,
                       "search": stats.model_dump() | {"warning": stats.warning()},
                       "script": current.model_dump(), "review": review.model_dump()})
        if review.score >= app.review_min_score and not bad:
            break
        if rnd == max_rounds:
            break
        mode = app.review_fix_mode.strip().lower()
        if bad and (mode == "targeted" or (mode == "auto" and review.score >= app.review_fix_min_score)):
            fixed = fix_claims(ctx, run, current, bad, research)
            if fixed is not None:
                rounds[-1]["next"] = "targeted fix"
                current = fixed
                continue
            log.info("[%s] no flagged claim found in a scene; rewriting the whole script instead", run.id)
        rounds[-1]["next"] = "rewrite"
        log.info("[%s] rewriting script with the editor's notes", run.id)
        corrections = "\n".join(f"- [{c.verdict}] \"{c.claim}\" → {c.correction or 'remove it'} ({c.source})"
                                for c in bad) or "(none)"
        problems = "\n".join(f"- {p}" for p in review.problems) or "(none)"
        rewrite = render("rewrite_user", app.prompts_dir, topic=topic, script=current.model_dump_json(),
                         corrections=corrections, problems=problems, research=research or "(none)",
                         words=f"{lo}-{hi}", scene_rule="exactly {} scenes of {}-{} words".format(
                             *scene_plan(app.video_target_seconds)))
        current = generate_script(ctx, run, rewrite)

    # A rewrite can come out worse than the version before it: keep the best judged round
    # (fewest wrong/unverifiable claims, then highest score, then hook score; earlier round wins ties).
    def rank(r: dict) -> tuple:
        rv = r["review"]
        nbad = sum(c["verdict"] in ("incorrect", "unverifiable") for c in rv["claims"])
        return (nbad, -rv["score"], -rv["hook_score"], r["round"])

    best = min(rounds, key=rank)
    if best["round"] != rounds[-1]["round"]:
        log.info("[%s] keeping round %d (better than the last rewrite)", run.id, best["round"])
    current = Script.model_validate(best["script"])
    review = ScriptReview.model_validate(best["review"])
    run.write_json("review.json", rounds)
    run.write_json("script.json", current)
    run.stage("review").notes.update({"score": review.score, "hook_score": review.hook_score, "rounds": len(rounds),
                                      "kept_round": best["round"]})
    if (review.score < app.review_min_score or any(c.verdict in ("incorrect", "unverifiable") for c in review.claims)) \
            and app.review_on_low_score == "fail":
        raise NeedsHumanReview(
            f"script scored {review.score} (min {app.review_min_score}) with "
            f"{sum(c.verdict in ('incorrect', 'unverifiable') for c in review.claims)} unresolved claim(s) after "
            f"{len(rounds)} review(s). Read review.json and script.json (edit it if you like), then "
            f"`shorts accept {run.id}` and `shorts resume {run.id}`; or `shorts resume {run.id} --force script`."
        )
    return review


def accept(run: Run) -> None:
    """Mark the review stage done without re-running it (after a human looked at the script)."""
    run.finish("review", accepted_by="human")
