"""Films: writing the script: create a film run, the LLM script and movie outlines, narrator rules."""

from __future__ import annotations

import json
import re

from shorts.context import Context
from shorts.models import FilmScript, FilmShot, Idea, MusicSpec
from shorts.prompts import render
from shorts.providers.base import ProviderError
from shorts.run import Run

from shorts.film.core import (
    FORMATS, LOOKS, RETRIES, SHOT_SECONDS, _PROMO, add_promo, is_promo, log, one_take, promo_line, request,
    shot_need, take_groups, to_script, words_text,
)
from shorts.film.checks import _clean, outline_problems, problems


def create(ctx: Context, premise: str, fmt: str = "auto", look: str = "auto", promo: str = "",
           minutes: float | None = None) -> Run:
    """`promo`: the narrator's closing line instead of the season one, e.g. "The Mothman... Check your theater
    today!" (it must name the theater and a when: today, tonight, now, a season, soon). `minutes`: a movie's
    length (MOVIE_MINUTES when not given)."""
    if promo and not _PROMO.search(promo):
        raise ValueError("the promo line must name the theater and when (today, tonight, now, a season, soon)")
    if fmt not in ("auto", *FORMATS):
        raise ValueError(f"format must be auto, {', '.join(FORMATS)}")
    if look not in ("auto", *LOOKS):
        raise ValueError(f"look must be auto, {', '.join(LOOKS)}")
    idea = Idea(title=premise[:60], hook="", angle=premise, why_it_works="")
    # films: the date only (yyyymmdd), the user doesn't need the time in the folder name (2026-11-22)
    run = Run.create(ctx.app.runs_dir, "film", idea, ctx.new_seed(), stamp="%Y%m%d")
    run.manifest.kind = "film"
    run.save()
    run.write_json("film_request.json", {"premise": premise, "format": fmt, "look": look,
                                         **({"promo": promo} if promo else {}),
                                         **({"minutes": minutes or ctx.app.movie_minutes} if fmt == "movie" else {})})
    return run


def create_from(ctx: Context, script: FilmScript, premise: str = "") -> Run:
    """A film run from a hand-written script (film.json): the script stage is done, the rest runs as usual."""
    run = create(ctx, premise or script.film_title, script.format, script.look)
    _clean(script)
    run.write_json("film.json", script)
    run.write_json("script.json", to_script(script))
    run.finish("script", format=script.format, look=script.look, shots=len(script.shots), hand_written=True)
    if ctx.app.film_rename_to_title:
        from shorts import rename

        rename.rename(ctx.app, run)
    return run


# FILM_COLD_OPEN: viewers decide in the first second; the Mothman trailer, a face saying "It's an owl, for sure." at
# once, kept 64 % of them, the films opening on a still wide shot or a title over the face 50 % (2026-12-02)
COLD_OPEN = """- COLD OPEN: shot 1 is a 'dialogue' shot, a medium close-up of a character whose face is clearly visible, saying
  a short, tense line from the very first second (a denial, a fear, an urgent question) that makes the viewer
  wonder what is going on. No narrator and no wide establishing shot first: they come after it."""


# FILM_NARRATOR_END: YouTube retention graphs (2026-12-04) dropped at every narrator line (Mothman trailer 85 -> 55 %
# at "Something was watching them...", Row 13 at both its narrator lines) and held through characters' lines; so
# the characters tell it and the narrator speaks only at the very end
NARRATOR_RULES = {
    True: ("  * NO narrator before the end: the characters carry the whole trailer. The narrator speaks only in the\n"
           "    last shots: at most one short teaser fragment right before the promo, then the promo.",
           "the CHARACTERS tell it: one of them says the legend's rule on camera (a\n"
           "  warning, a mother's order, a scared friend's whisper), the others react and speak. The narrator speaks at\n"
           "  most once, in the last scene (the chilling end), or not at all; the title is shown as on-screen text,\n"
           "  nobody reads it."),
    False: ("  * The narrator only frames it, in 2-3 short fragments (\"Something is out there...\", \"No one believed\n"
            "    them...\") plus the promo; never narrate what happens next.",
            "the narrator tells it (the rule, what happened, the chilling end) and the\n"
            "  characters speak 1-3 short lines inside the scenes."),
}


def narrator_rules(end: bool) -> dict[str, str]:
    trailer, legend = NARRATOR_RULES[end]
    return {"trailer_narrator": trailer, "legend_telling": legend}


def write_script(ctx: Context, run: Run) -> FilmScript:
    req = request(run)
    if req["format"] == "movie":
        return write_movie(ctx, run, req)
    seconds = ctx.app.film_target_seconds
    shots = max(4, round(seconds / SHOT_SECONDS))  # 25 s films: 3-5 shots (min was 6 for 55 s)
    words = words_text(req["format"], seconds)
    system = render("film_system", ctx.app.prompts_dir, seconds=seconds, words=words, shots=f"{shots - 1}-{shots + 1}",
                    cold_open=COLD_OPEN if ctx.app.film_cold_open and req["format"] != "quick" else "",
                    **narrator_rules(ctx.app.film_narrator_end))
    base = render("film_user", ctx.app.prompts_dir, premise=req["premise"], format=req["format"], look=req["look"],
                  history="")
    llm = ctx.llm("script")
    best, best_n, feedback = None, 10**6, ""
    for attempt in range(RETRIES + 1):
        film = llm.generate_json(system=system, prompt=base + feedback, schema=FilmScript)
        if req["format"] != "quick":  # quick films are mostly silent action beats
            film.shots = [s for s in film.shots if s.line.strip()]
        if req["format"] != "auto":
            film.format = req["format"]
        if req["look"] != "auto":
            film.look = req["look"]
        issues = problems(film, seconds, cold_open=ctx.app.film_cold_open, narrator_end=ctx.app.film_narrator_end)
        if len(issues) < best_n:
            best, best_n = film, len(issues)
        if not issues:
            break
        log.info("[%s] film script attempt %d: %s", run.id, attempt + 1, "; ".join(issues[:4]))
        feedback = "\n\nYour previous answer had these problems, fix them all:\n- " + "\n- ".join(issues)
    if best is None or not best.shots:
        raise ProviderError("the film script has no shots")
    _clean(best)
    if one_take(best):  # a legend ends on its story, without a promo or a closing tagline
        best.tagline = ""
        if best.format == "quick":  # the action starts in the first frame; the title is only on YouTube
            best.film_title = ""
        best.shots = [s for s in best.shots if not is_promo(s)] or best.shots
    else:
        add_promo(best, req.get("promo", ""))
        best.shots[-1].line = req.get("promo") or promo_line()  # the user's promo, or the coming season
    if _PROMO.search(best.tagline) or re.search(r"coming soon", best.tagline, re.IGNORECASE):
        best.tagline = ""  # the promo cards say it; the same words twice on the closing image
    run.write_json("film.json", best)
    run.write_json("script.json", to_script(best))
    run.stage("script").notes.update({"format": best.format, "look": best.look, "shots": len(best.shots),
                                      "cast": [c.id for c in best.cast],
                                      "problems": problems(best, seconds, cold_open=ctx.app.film_cold_open,
                                                           narrator_end=ctx.app.film_narrator_end)})
    return best


MOVIE_DRAFT = "movie_draft.json"


def _best_json(llm, system: str, prompt: str, schema, check, label: str):
    """The LLM's answer with the fewest problems, retried with the problems as feedback."""
    best, best_n, feedback = None, 10**6, ""
    for attempt in range(RETRIES + 1):
        got = llm.generate_json(system=system, prompt=prompt + feedback, schema=schema)
        issues = check(got)
        if len(issues) < best_n:
            best, best_n = got, len(issues)
        if not issues:
            break
        log.info("%s attempt %d: %s", label, attempt + 1, "; ".join(issues[:4]))
        feedback = "\n\nYour previous answer had these problems, fix them all:\n- " + "\n- ".join(issues)
    return best, check(best) if best is not None else ["no answer"]


def _outline_film(o, shots: list[FilmShot]) -> FilmScript:
    return FilmScript(title=o.title, description=o.description, tags=o.tags, format="movie", look=o.look,
                      film_title=o.film_title, tagline=o.tagline, cast=o.cast, props=o.props, scenes=o.scenes,
                      shots=shots, music=o.acts[0].music if o.acts else MusicSpec(), aspect="landscape",
                      style=o.style, aged=o.aged, acts=o.acts)


def write_movie(ctx: Context, run: Run, req: dict) -> FilmScript:
    """A movie script in two steps: the outline (acts and scenes), then each scene's shots with the outline and
    the previous scene in view. Progress is kept in movie_draft.json, so a stopped run goes on where it was."""
    from shorts.models import MovieOutline, MovieSceneShots

    seconds = float(req.get("minutes") or ctx.app.movie_minutes) * 60
    llm = ctx.llm("script")
    draft = run.path / MOVIE_DRAFT
    state = json.loads(draft.read_text()) if draft.exists() else {}
    if "outline" not in state:
        system = render("movie_outline", ctx.app.prompts_dir, seconds=f"{seconds:.0f}",
                        minutes=f"{seconds / 60:g}", scenes=f"{max(3, round(seconds / 25))}-{max(4, round(seconds / 15))}")
        prompt = f"Premise: {req['premise']}\nLook: {req.get('look', 'auto')}"
        o, issues = _best_json(llm, system, prompt, MovieOutline, lambda x: outline_problems(x, seconds),
                               f"[{run.id}] movie outline")
        if o is None or not o.scenes:
            raise ProviderError("the movie outline has no scenes")
        state = {"outline": o.model_dump(), "outline_problems": issues, "scenes": {}}
        draft.write_text(json.dumps(state, indent=2, ensure_ascii=False))
    o = MovieOutline.model_validate(state["outline"])
    if req.get("look", "auto") != "auto":
        o.look = req["look"]
    cast = json.dumps({"cast": [c.model_dump() for c in o.cast], "props": [p.model_dump() for p in o.props]},
                      ensure_ascii=False)
    plan = json.dumps({"film_title": o.film_title, "style": o.style,
                       "acts": [{"act": a.act, "summary": a.summary} for a in o.acts],
                       "scenes": [{k: v for k, v in sc.model_dump().items()} for sc in o.scenes]}, ensure_ascii=False)
    prev: list[dict] = []
    for sc in o.scenes:
        key = str(sc.scene)
        if key not in state["scenes"]:
            system = render("movie_scene", ctx.app.prompts_dir, scene_seconds=f"{sc.seconds:.0f}")
            prompt = (f"FILM OUTLINE:\n{plan}\n\nCAST AND PROPS:\n{cast}\n\nPREVIOUS SCENE'S SHOTS:\n"
                      f"{json.dumps(prev, ensure_ascii=False) if prev else '(this is the first scene)'}\n\n"
                      f"WRITE THE SHOTS OF SCENE {sc.scene}: {sc.setting}\n{sc.summary}\n"
                      f"Characters in this scene: {', '.join(sc.characters) or 'none'}. About {sc.seconds:.0f} s.")

            def check(x, sc=sc):
                for s in x.shots:
                    s.scene = sc.scene
                    if not s.speaker.strip():  # a silent beat or the narrator: _clean makes it 'narrator' anyway,
                        s.speaker = "narrator"  # not worth an LLM retry (the Mothman, 2026-11-29)
                if x.shots:
                    x.shots[0].new_take = True
                f = _outline_film(o, x.shots)
                f.scenes = [sc]
                return problems(f, sc.seconds, whole=False)

            got, issues = _best_json(llm, system, prompt, MovieSceneShots, check, f"[{run.id}] movie scene {sc.scene}")
            if got is None or not got.shots:
                raise ProviderError(f"movie scene {sc.scene} has no shots")
            check(got)
            state["scenes"][key] = {"shots": [s.model_dump() for s in got.shots], "problems": issues}
            draft.write_text(json.dumps(state, indent=2, ensure_ascii=False))
        prev = state["scenes"][key]["shots"]
    shots = [FilmShot.model_validate(s) for sc in o.scenes for s in state["scenes"][str(sc.scene)]["shots"]]
    film = _outline_film(o, shots)
    _clean(film)
    if film.shots:
        film.shots[0].sting = False
    run.write_json("film.json", film)
    run.write_json("script.json", to_script(film))
    run.stage("script").notes.update({"format": "movie", "look": film.look, "shots": len(film.shots),
                                      "scenes": len(film.scenes), "takes": len(take_groups(film)),
                                      "seconds": round(sum(shot_need(s) for s in film.shots)),
                                      "cast": [c.id for c in film.cast], "problems": problems(film, seconds)})
    return film
