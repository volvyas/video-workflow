"""Storyboard approval: a human looks at script, images, voice and music before the expensive motion stage.

The `approve` stage sits between `images` and `motion`. With STORYBOARD_APPROVAL=true it stops every run there
(status "waiting") until someone approves it, usually on the `shorts storyboard` page. Everything the page can do
lives here so it can also be scripted and tested: re-roll or pick scene images, choose AI motion or a still per
scene, regenerate music, build a cheap animatic preview, approve, reject.
"""

from __future__ import annotations

import json
import logging
import random
import re
import time
from pathlib import Path
from typing import Any

from shorts.context import Context
from shorts.run import Run
from shorts import tags as run_tags
from shorts import published

log = logging.getLogger("shorts.storyboard")

WAITING = "waiting"
# what changing an approved storyboard invalidates
_AFTER_APPROVAL = ["approve", "motion", "assemble", "upload"]


class AwaitingApproval(RuntimeError):
    pass


# ---------------------------------------------------------------- the pipeline gate
def require_approval(ctx: Context, run: Run) -> None:
    if not ctx.app.storyboard_approval:
        run.stage("approve").notes.update({"by": "auto"})
        return
    raise AwaitingApproval(f"storyboard ready, waiting for approval: shorts storyboard (or shorts approve {run.id})")


def approve(run: Run, by: str = "human", note: str = "") -> None:
    rec = run.stage("approve")
    rec.notes.update({"by": by, "note": note, "at": time.time()})
    run.finish("approve")


def reject(ctx: Context, run: Run, note: str = "") -> None:
    from shorts import history

    rec = run.stage("approve")
    rec.status, rec.error = "failed", f"rejected on the storyboard{': ' + note if note else ''}"
    rec.notes.update({"by": "human", "rejected": True, "note": note, "at": time.time()})
    run.save()
    try:
        history.upsert_from_run(ctx.app, run)
        history.set_status(ctx.app, run.id, "rejected", by="human", note=note or "rejected on the storyboard")
    except Exception as e:  # noqa: BLE001
        log.warning("history update failed for %s: %s", run.id, e)


def _reset_after_approval(run: Run) -> None:
    """An edit needs a new approval; keep the per-scene motion choices (they live in the approve notes)."""
    motion = dict(run.stage("approve").notes.get("motion", {}))
    # which provider made each kept clip, and which clips carry their own sound (films): still true for the clips
    # that stay, so it must survive the reset (else kept clips look unknown and lose their sound in the mix)
    kept = {k: run.stage("motion").notes[k] for k in ("providers", "sound") if k in run.stage("motion").notes}
    run.mark_pending(_AFTER_APPROVAL)
    # everything before the gate is still done, so the run is back AT the gate: "waiting", not "draft" (a reroll on
    # a run waiting for review showed it as DRAFT on the storyboard, 2026-11-27)
    before = list(run.manifest.stages)[:list(run.manifest.stages).index("approve")]
    if all(run.is_done(name) for name in before):
        run.stage("approve").status = WAITING
    if motion:
        run.stage("approve").notes["motion"] = motion
    if kept:
        run.stage("motion").notes.update(kept)
    run.save()


# ---------------------------------------------------------------- per-scene edits
def take_shots(run: Run, i: int) -> list[int]:
    """The 0-based shots made in one generation with shot i: its scene's take (legends), else just i."""
    from shorts import film

    if not film.is_film(run) or not (run.path / "film.json").exists():
        return [i]
    f = film.load(run)
    if not film.one_take(f):
        return [i]
    return next((g for g in film.take_groups(f) if i in g), [i])


def regenerate_clip(ctx: Context, run: Run, i: int) -> list[int]:
    """Make shot i's video clip again with another seed (the same seed, prompt and keyframe give the identical clip).
    Legends: the shot's whole scene take is made again, so the other shots of that take change too. A clip made
    after the final was built marks assemble pending: the final no longer matches the clips."""
    from shorts import film

    if not film.is_film(run):
        raise ValueError("clips can be regenerated only for films")
    film.refresh_take_lines(ctx, run, take_shots(run, i))  # the old take's line lengths would stretch the new one
    seed = run.manifest.seed
    run.manifest.seed = seed + random.randint(1, 999_999)  # in memory only: this generation's seed
    try:
        film.generate_motion(ctx, run, only={i}, strict=True)  # this shot's take only, never the whole film
    finally:
        run.manifest.seed = seed
    if run.is_done("assemble"):
        run.mark_pending(["assemble"])
    run.save()
    return take_shots(run, i)


def _scene_image(run: Run, i: int) -> Path:
    return run.scene_file("images", i, "png")


def candidates(run: Run, i: int) -> list[Path]:
    d = run.path / "images" / "candidates"
    return sorted(d.glob(f"scene_{i + 1:02d}_*.png"), key=lambda p: p.stat().st_mtime) if d.is_dir() else []


def _drop_clip(run: Run, i: int) -> None:
    for p in (run.path / "clips").glob(f"scene_{i + 1:02d}.*"):
        p.unlink()


def _keep_as_candidate(run: Run, i: int) -> None:
    cur = _scene_image(run, i)
    if cur.exists():
        cur.replace(run.sub("images", "candidates", f"scene_{i + 1:02d}_{time.time_ns()}.png"))


def reroll(ctx: Context, run: Run, i: int, prompt: str | None = None, seed: int | None = None) -> Path:
    """New image for scene i (optionally with a new scene prompt). The old one is kept as a candidate."""
    from shorts import film
    from shorts.stages.visuals import image_prompt

    script = run.script()
    scene = script.scenes[i]
    if prompt is not None and prompt.strip() and prompt.strip() != scene.image_prompt:
        scene.image_prompt = prompt.strip()
        if film.is_film(run):
            film.set_shot_prompt(run, i, scene.image_prompt)
        else:
            run.write_json("script.json", script)
    seed = seed if seed is not None else random.randint(0, 2**31 - 1)
    tmp = run.sub("images", "candidates", f"scene_{i + 1:02d}_new.png")
    app = ctx.app
    if film.is_film(run):  # films: from the cast portraits
        film.render_shot(ctx, run, film.load(run), i, tmp, seed)
    else:
        ctx.image().generate(prompt=image_prompt(app, script, scene), negative=app.negative_prompt,
                             width=app.image_width, height=app.image_height, seed=seed, out_path=tmp)
    _keep_as_candidate(run, i)
    tmp.replace(_scene_image(run, i))
    _drop_clip(run, i)
    run.stage("images").notes.setdefault("rerolls", {}).setdefault(str(i + 1), []).append(
        {"seed": seed, "prompt": scene.image_prompt, "at": time.time()})
    _reset_after_approval(run)
    return _scene_image(run, i)


def pick(run: Run, i: int, candidate_name: str) -> None:
    """Make a kept candidate the scene image again (the current one becomes a candidate)."""
    cand = run.path / "images" / "candidates" / Path(candidate_name).name
    if not cand.exists() or not cand.name.startswith(f"scene_{i + 1:02d}_"):
        raise FileNotFoundError(f"no candidate {candidate_name} for scene {i + 1}")
    chosen = cand.with_name(f"scene_{i + 1:02d}_picking.png")
    cand.replace(chosen)
    _keep_as_candidate(run, i)
    chosen.replace(_scene_image(run, i))
    _drop_clip(run, i)
    _reset_after_approval(run)


def edit_narration(ctx: Context, run: Run, i: int, text: str) -> None:
    """Change what scene i says: re-record only that scene, re-time captions, refit music, drop its clips.

    Films: speaker tags in the text: "[narrator] ..." at the start gives the line to that speaker (a cast id or
    narrator); a tag later in the line splits the shot there, the rest becoming a new shot that continues the
    picture without a cut, spoken by the tagged speaker.

    The fact-check result is marked stale (re-check it with `recheck_facts`)."""
    from shorts import history
    from shorts.media import ffmpeg
    from shorts.stages import align, voice
    from shorts.stages.music import make_music, music_file

    from shorts import film

    text = " ".join(text.split()).replace("`", "'")  # a backtick typed for an apostrophe ("I`m", "don`t")
    parts: list = []
    if film.is_film(run):  # speaker tags: "[narrator] ..." changes who speaks, one mid-line splits the shot
        parts = film.speaker_parts(film.load(run), text)
        text = parts[0][1] if parts else ""
    if not text:
        raise ValueError("narration can't be empty")
    script = run.script()
    new_speaker = parts[0][0] if parts else None
    if script.scenes[i].narration.strip() == text and len(parts) < 2 and (
            new_speaker is None or film.load(run).shots[i].speaker == new_speaker):
        return
    script.scenes[i].narration = text
    run.write_json("script.json", script)

    if film.is_film(run):  # films: the line also lives in film.json (subtitles, what LTX speaks)
        f = film.load(run)
        f.shots[i].line = text
        if new_speaker:
            film.set_speaker(f.shots[i], new_speaker)
        run.write_json("film.json", f)
    voice.synthesize(ctx, run, only={i})
    align.align(ctx, run)
    total = sum(t.slot for t in run.timings())
    music = music_file(run)
    if ctx.app.music_provider == "comfyui" and (music is None or ffmpeg.duration(music) < total):
        make_music(ctx, run)  # generated music must cover the new length (folder music just loops)
    _drop_clip(run, i)
    for p in (run.path / "preview" / "clips").glob(f"scene_{i + 1:02d}.*"):
        p.unlink()
    rec = run.stage("review")
    rec.notes.setdefault("edited_scenes", []).append(i + 1)
    rec.notes["stale"] = True
    run.save()
    _reset_after_approval(run)
    for k, (who, rest) in enumerate(parts[1:]):  # the rest of the line: new shots, the same picture going on
        shot = film.load(run).shots[i + k].model_copy(deep=True)
        shot.line, shot.continues, shot.sting = rest, True, False
        words = film.plain(rest).split()
        shot.accent = words[-1].strip(".,!?;:…'\"").lower() if words else shot.accent
        film.set_speaker(shot, who)
        insert_shot(ctx, run, i + k, shot)
    try:
        history.upsert_from_run(ctx.app, run)
    except Exception as e:  # noqa: BLE001
        log.warning("history update failed for %s: %s", run.id, e)


def _shift_shot_files(run: Run, first: int, by: int = 1) -> None:
    """Renumber every per-shot file and note from 0-based shot `first` on `by` places (+1: a shot is inserted
    there; -1: the shot before `first` was removed and its files are already gone)."""
    import re

    # scene_NN*: per-shot files; take_shotNN*: a movie's or legend's take, named by its first shot (they were left
    # behind once, and the render took the wrong take for the shot: the Mothman movie, 2026-11-30)
    pat = re.compile(r"^(scene_|take_shot)(\d{2})(.*)$")
    for d in ("images", "images/candidates", "audio", "clips", "preview/clips", "segments"):
        folder = run.path / d
        if not folder.is_dir():
            continue
        found = [(m.group(1), int(m.group(2)), m.group(3), p) for p in folder.iterdir()
                 if p.is_file() and (m := pat.match(p.name))]
        # from the far end in the direction of the move, so no name is taken yet
        for pre, n, rest, p in sorted(found, key=lambda x: -x[1] * by):
            if n - 1 >= first:
                p.rename(folder / f"{pre}{n + by:02d}{rest}")

    def shift(d: dict) -> dict:  # notes keyed by the 1-based shot number
        return {(str(int(k) + by) if k.isdigit() and int(k) - 1 >= first else k): v for k, v in d.items()}

    for stage, keys in (("images", ("rerolls",)), ("motion", ("providers", "sound", "text", "spoken")),
                        ("approve", ("motion",))):
        notes = run.stage(stage).notes
        for k in keys:
            if isinstance(notes.get(k), dict):
                notes[k] = shift(notes[k])
    run.save()


def remove_shot(ctx: Context, run: Run, i: int) -> None:
    """Films: take 0-based shot `i` out (the user shortening MORE TEA?, 2026-12-05). Its image, audio and clip go
    (kept in `removed/`), later shots move one place down with their files and notes, the timings are refitted.
    A take's clip stays as it is: the other shots' pieces are already cut from it. The approval stays; an approved
    run is assembled again by the caller (`shorts resume <run> --force assemble`)."""
    import re
    import shutil

    from shorts import film
    from shorts.stages import align, voice

    f = film.load(run)
    if not 0 <= i < len(f.shots) or len(f.shots) < 2:
        raise ValueError(f"no shot {i + 1} to remove")
    pat = re.compile(rf"^scene_{i + 1:02d}(\D.*)?$")
    kept = run.sub("removed", f"shot_{i + 1:02d}_{int(time.time())}")
    for d in ("images", "images/candidates", "audio", "clips", "preview/clips", "segments"):
        folder = run.path / d
        if folder.is_dir():
            for p in [p for p in folder.iterdir() if p.is_file() and pat.match(p.name)]:
                (kept / d).mkdir(parents=True, exist_ok=True)
                shutil.move(str(p), kept / d / p.name)
    for stage, keys in (("images", ("rerolls",)), ("motion", ("providers", "sound", "text", "spoken")),
                        ("approve", ("motion",))):
        notes = run.stage(stage).notes
        for k in keys:
            if isinstance(notes.get(k), dict):
                notes[k].pop(str(i + 1), None)
    _shift_shot_files(run, i + 1, by=-1)
    f.shots.pop(i)
    run.write_json("film.json", f)
    script = run.script()  # only that scene goes: the user's edits in the others stay as they are
    script.scenes.pop(i)
    run.write_json("script.json", script)
    voice.synthesize(ctx, run)  # the silent shots' audio follows their clips; spoken lines are kept
    align.align(ctx, run)
    run.stage("review").notes["stale"] = True
    run.save()


def insert_shot(ctx: Context, run: Run, after: int, shot: Any) -> int:
    """Films: a new shot right after 0-based shot `after` (e.g. an off-screen character answering, cut to the
    listener). Later shots move one place up with their images, audio and clips; the new shot gets its line
    recorded, the timings and music refitted, and its first frame made. Returns the new shot's 0-based index."""
    from shorts import film
    from shorts.media import ffmpeg
    from shorts.models import FilmShot
    from shorts.stages import align, voice
    from shorts.stages.music import make_music, music_file

    new = after + 1
    f = film.load(run)
    shot = FilmShot.model_validate(shot if isinstance(shot, dict) else shot.model_dump())
    _shift_shot_files(run, new)
    cont, take = shot.continues, shot.new_take
    film._clean(f.model_copy(update={"shots": [shot]}))  # repair only the new shot (the user's lines stay as written)
    shot.continues = cont and f.shots[after].scene == shot.scene  # (alone in that copy it had nothing to continue)
    shot.new_take = take  # (alone in that copy a movie's shot always starts a take)
    f.shots.insert(new, shot)
    run.write_json("film.json", f)
    script = run.script()  # only the new scene is added: the user's edits in the others stay as they are
    script.scenes.insert(new, film.to_script(f).scenes[new])
    run.write_json("script.json", script)
    voice.synthesize(ctx, run, only={new})
    align.align(ctx, run)
    total = sum(t.slot for t in run.timings())
    music = music_file(run)
    if ctx.app.music_provider == "comfyui" and (music is None or ffmpeg.duration(music) < total):
        make_music(ctx, run)
    film.make_shots(ctx, run, only={new})
    run.stage("review").notes["stale"] = True
    run.save()
    _reset_after_approval(run)
    return new


def recheck_facts(ctx: Context, run: Run) -> dict:
    """Fact-check the current script again (no rewrite). Appended to review.json as a 'recheck' round."""
    from shorts.stages.review import bad_claims, judge_script
    from shorts.stages.script import word_count

    script = run.script()
    path = run.path / "review.json"
    rounds = json.loads(path.read_text()) if path.exists() else []
    n = (rounds[-1]["round"] + 1) if rounds else 1
    review, research = judge_script(ctx, run, script, n)
    stats = judge_script.last_stats  # type: ignore[attr-defined]
    rounds.append({"round": n, "recheck": True, "words": word_count(script), "research": research,
                   "search": stats.model_dump() | {"warning": stats.warning()},
                   "script": script.model_dump(), "review": review.model_dump()})
    path.write_text(json.dumps(rounds, indent=2, ensure_ascii=False))
    rec = run.stage("review")
    rec.notes.update({"score": review.score, "hook_score": review.hook_score, "kept_round": n, "stale": False,
                      "rounds": len(rounds)})
    run.save()
    return {"score": review.score, "bad_claims": len(bad_claims(review))}


def set_motion(run: Run, i: int, mode: str) -> None:
    """'ai' = primary motion provider (e.g. LTX), 'parallax' = MOTION_SECONDARY (subject moves over its background),
    'still' = the fallback (Ken Burns pan/zoom, no GPU)."""
    if mode not in ("ai", "parallax", "still"):
        raise ValueError("mode must be 'ai', 'parallax' or 'still'")
    choices = run.stage("approve").notes.setdefault("motion", {})
    if choices.get(str(i + 1)) != mode:
        choices[str(i + 1)] = mode
        _drop_clip(run, i)
        _reset_after_approval(run)
    run.save()


def edit_hook(run: Run, text: str) -> str:
    """Films: the hook caption over the first second (film.json `hook`, FILM_HOOK). Only that field changes; it shows
    in the next preview and render (a finished film keeps its final.mp4 until it is assembled again)."""
    from shorts import film

    f = film.load(run)
    f.hook = " ".join(text.split())
    run.write_json("film.json", f)
    return f.hook


def edit_motion_prompt(run: Run, i: int, text: str) -> None:
    """Change what happens in scene i's video (films: the shot's action). Its clip is dropped and made again."""
    from shorts import film

    text = text.strip()
    script = run.script()
    if not text or text == script.scenes[i].motion_prompt:
        return
    script.scenes[i].motion_prompt = text
    run.write_json("script.json", script)
    if film.is_film(run):
        f = film.load(run)
        f.shots[i].action = text
        run.write_json("film.json", f)
    _drop_clip(run, i)
    _reset_after_approval(run)


# ------------------------------------------------------------ film cast
def cast_candidates(run: Run, cid: str) -> list[Path]:
    d = run.path / "cast" / "candidates"
    return sorted(d.glob(f"{cid}_*.png"), key=lambda p: p.stat().st_mtime) if d.is_dir() else []


def cast_shots(run: Run, cid: str) -> list[int]:
    """0-based shots that show the character (drawn from their portrait)."""
    from shorts import film

    return [i for i, s in enumerate(film.load(run).shots) if cid in s.characters or cid in s.props]


def _keep_portrait(run: Run, cid: str) -> None:
    from shorts import film

    cur = film.portrait(run, cid)
    if cur.exists():
        cur.replace(run.sub("cast", "candidates", f"{cid}_{time.time_ns()}.png"))


def edit_cast(ctx: Context, run: Run, cid: str, *, name: str | None = None, look: str | None = None,
              voice: str | None = None, new_portrait: bool = False, seed: int | None = None) -> None:
    """Change a character. A new look (or `new_portrait`) makes a new portrait, the old one kept as a candidate;
    a new voice type makes a new voice sample. The shots that show the character are not re-rolled here (pick which
    with `reroll_cast_shots`)."""
    from shorts import film
    from shorts.models import CastMember

    f = film.load(run)
    c = next((m for m in f.cast if m.id == cid), None) or next((p for p in f.props if p.id == cid), None)
    if c is None:
        raise KeyError(f"no character or prop {cid}")
    is_prop = not isinstance(c, CastMember)
    named = name is not None and name.strip() and name.strip() != c.name
    if named:
        c.name = name.strip()
    looked = look is not None and look.strip() and " ".join(look.split()) != " ".join(c.look.split())
    if looked:
        c.look = look.strip()
    voiced = not is_prop and voice is not None and voice and voice != c.voice
    if voiced:
        c.voice = CastMember.model_validate({**c.model_dump(), "voice": voice}).voice
    run.write_json("film.json", f)
    if looked or new_portrait:
        tmp = run.sub("cast", "candidates", f"{cid}_new.png")
        make = film.make_prop if is_prop else film.make_portrait
        make(ctx, c, tmp, seed if seed is not None else random.randint(0, 2**31 - 1), f)
        ctx.unload("image")
        _keep_portrait(run, cid)
        tmp.replace(film.portrait(run, cid))
    if voiced:
        film.voice_sample(run, cid).unlink(missing_ok=True)
        film.make_cast(ctx, run)
    if named or looked or voiced or new_portrait:  # nothing changed: a finished film stays finished
        _reset_after_approval(run)


def add_cast(ctx: Context, run: Run, *, name: str, look: str, voice: str, cid: str | None = None) -> str:
    """A new character (portrait and voice sample made now); put them into shots by editing the shots."""
    import re as _re

    from shorts import film
    from shorts.models import CastMember

    f = film.load(run)
    cid = _re.sub(r"[^a-z0-9]+", "_", (cid or name).lower()).strip("_") or "character"
    base, k = cid, 2
    while any(m.id == cid for m in f.cast) or cid == "narrator":
        cid, k = f"{base}{k}", k + 1
    f.cast.append(CastMember(id=cid, name=name.strip(), look=look.strip(), voice=voice, voice_effect="none"))
    run.write_json("film.json", f)
    film.make_cast(ctx, run)
    _reset_after_approval(run)
    return cid


def add_prop(ctx: Context, run: Run, *, name: str, look: str, pid: str | None = None) -> str:
    """A new prop (its reference picture is made now); put it into shots by listing its id in their props and
    naming it in CAPITALS in the shot prompt, then re-roll them."""
    import re as _re

    from shorts import film
    from shorts.models import Prop

    f = film.load(run)
    pid = _re.sub(r"[^a-z0-9]+", "_", (pid or name).lower()).strip("_") or "prop"
    base, k = pid, 2
    while any(m.id == pid for m in [*f.cast, *f.props]) or pid == "narrator":
        pid, k = f"{base}{k}", k + 1
    f.props.append(Prop(id=pid, name=name.strip(), look=look.strip()))
    run.write_json("film.json", f)
    film.make_cast(ctx, run)
    _reset_after_approval(run)
    return pid


def pick_portrait(run: Run, cid: str, candidate_name: str) -> None:
    from shorts import film

    cand = run.path / "cast" / "candidates" / Path(candidate_name).name
    if not cand.exists() or not cand.name.startswith(f"{cid}_"):
        raise FileNotFoundError(f"no portrait candidate {candidate_name} for {cid}")
    chosen = cand.with_name(f"{cid}_picking.png")
    cand.replace(chosen)
    _keep_portrait(run, cid)
    chosen.replace(film.portrait(run, cid))
    _reset_after_approval(run)


def reroll_cast_shots(ctx: Context, run: Run, shots: list[int]) -> None:
    """New first frames for these 0-based shots (e.g. after a character's new portrait)."""
    for i in shots:
        reroll(ctx, run, i)


def motion_choice(run: Run, i: int) -> str | None:
    return run.stage("approve").notes.get("motion", {}).get(str(i + 1))


def regenerate_music(ctx: Context, run: Run, tags: str | None = None, bpm: int | None = None,
                     key: str | None = None) -> Path | None:
    from shorts.stages.music import make_music

    script = run.script()
    m = script.music
    if tags is not None:
        m.tags = tags.strip()
    if bpm is not None:
        m.bpm = int(bpm)
    if key:
        m.key = key  # type: ignore[assignment]  # validated by the model on the next load
    run.write_json("script.json", script.model_validate(script.model_dump()))
    make_music(ctx, run)
    run.finish("music")
    run.mark_pending(["assemble", "upload"])
    from shorts.stages.music import music_file

    return music_file(run)


# ---------------------------------------------------------------- animatic preview
def sample_name(title: str) -> str:
    """"The Girl on Route 9" -> "The-Girl-on-Route-9-sample.png" (the user's own naming: They-Came-From-The-Sand.mp4)."""
    words = re.findall(r"[A-Za-z0-9]+", title.replace("'", "").replace("’", ""))
    return "-".join(words or ["frame"]) + "-sample.png"


def screenshot(run: Run, rel: str, t: float) -> Path:
    """Save one frame of a run's video at full size (the user pauses the preview on the storyboard and clicks
    Screenshot, 2026-11-27): <Title>-sample.png in the run folder, -2, -3... when that name is taken."""
    import subprocess

    from shorts.media.ffmpeg import ffmpeg_bin

    video = (run.path / rel).resolve()
    if run.path.resolve() not in video.parents or not video.is_file():
        raise FileNotFoundError(rel)
    title = run.script().title if (run.path / "script.json").exists() else run.id
    out = run.path / sample_name(title)
    k = 2
    while out.exists():
        out = run.path / sample_name(title).replace("-sample.png", f"-sample-{k}.png")
        k += 1
    subprocess.run([ffmpeg_bin(), "-y", "-loglevel", "error", "-ss", f"{max(0.0, float(t)):.3f}", "-i", str(video),
                    "-frames:v", "1", "-update", "1", str(out)], check=True)
    if not out.exists():  # past the end: ffmpeg writes nothing
        raise ValueError(f"no frame at {t:.2f} s in {rel}")
    return out


def title_png(run: Run, fonts_dir: str | None = None) -> Path | None:
    """The film's title card alone on a transparent background, cropped to it, full size: <Title>-title.png next to
    the Screenshot frames, to paste the title anywhere (the user, 2026-11-30). Drawn from the run's captions.ass
    with the fade and the slow zoom taken out, once on black and once on white: the difference gives the alpha,
    so the soft shadow stays. None when the run has no title card."""
    import subprocess

    import numpy as np
    from PIL import Image

    from shorts.media.ffmpeg import ffmpeg_bin
    from shorts.media.assemble import _filter_escape

    ass = run.path / "captions.ass"
    if not ass.exists():
        return None
    head, title = [], []
    for line in ass.read_text(encoding="utf-8").splitlines():
        if not line.startswith("Dialogue:"):
            head.append(line)
        elif line.split(",", 4)[3] == "Title":
            f = line.split(",", 9)
            f[1], f[2] = "0:00:00.00", "0:00:05.00"
            text = re.sub(r"\\fad\([^)]*\)|\\t\([^()]*(\([^)]*\)[^()]*)*\)", "", f[9])
            f[9] = re.sub(r"\\fsc([xy])\d+(\.\d+)?", r"\\fsc\g<1>100", text)
            title.append(",".join(f))
    if not title:
        return None
    w = int(next(x for x in head if x.startswith("PlayResX:")).split(":")[1])
    h = int(next(x for x in head if x.startswith("PlayResY:")).split(":")[1])
    tmp = run.path / "title_only.ass"
    tmp.write_text("\n".join(head + title) + "\n", encoding="utf-8")
    sub = f"subtitles='{_filter_escape(tmp.resolve())}'"
    if fonts_dir and Path(fonts_dir).is_dir():
        sub += f":fontsdir='{_filter_escape(Path(fonts_dir).resolve())}'"
    shots = []
    try:
        for bg in ("black", "white"):
            png = run.path / f"title_on_{bg}.png"
            subprocess.run([ffmpeg_bin(), "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c={bg}:s={w}x{h}:d=2",
                            "-vf", sub, "-ss", "1", "-frames:v", "1", "-update", "1", str(png)], check=True)
            shots.append(png)
        b, wh = (np.asarray(Image.open(p).convert("RGB"), dtype=np.float32) for p in shots)
    finally:
        for p in [tmp, *shots]:
            p.unlink(missing_ok=True)
    alpha = np.clip(1 - (wh - b).mean(axis=2) / 255, 0, 1)
    rgb = np.where(alpha[..., None] > 0.004, b / np.maximum(alpha[..., None], 0.004), 0)
    rgba = np.dstack([np.clip(rgb, 0, 255), alpha * 255]).astype(np.uint8)
    ys, xs = np.nonzero(alpha > 0.02)
    if not len(xs):
        return None
    m = round(min(w, h) * 0.03)
    box = (max(0, xs.min() - m), max(0, ys.min() - m), min(w, xs.max() + m + 1), min(h, ys.max() + m + 1))
    title_name = run.script().title if (run.path / "script.json").exists() else run.id
    out = run.path / sample_name(title_name).replace("-sample.png", "-title.png")
    Image.fromarray(rgba, "RGBA").crop(box).save(out)
    return out


def preview_path(run: Run) -> Path:
    return run.path / "preview" / "preview.mp4"


def build_preview(ctx: Context, run: Run) -> Path:
    """Stills with pan/zoom + voice + music + captions: the final timing for a few CPU-minutes, no GPU.

    Preview clips are cached per scene and only re-rendered when the scene image changed.
    """
    from shorts import film
    from shorts.media.assemble import assemble

    kb = ctx.provider("motion", "kenburns")
    script, timings = run.script(), run.timings()
    clips = []
    for i, (scene, t) in enumerate(zip(script.scenes, timings)):
        img = _scene_image(run, i)
        clip = run.sub("preview", "clips", f"scene_{i + 1:02d}.mp4")
        if not clip.exists() or clip.stat().st_mtime < img.stat().st_mtime:
            kb.animate(image=img, prompt=scene.motion_prompt, camera=scene.camera, duration=t.slot,
                       seed=run.manifest.seed + i, out_path=clip)
        clips.append(clip)
    return assemble(film.app_for(ctx.app, run), run, clips, out=preview_path(run), work_dir=run.path / "preview" / "segments",
                    preset="veryfast", crf=26)


# ---------------------------------------------------------------- what the page shows
def _cast_summary(run: Run) -> list[dict]:
    from typing import get_args

    from shorts import film
    from shorts.models import VoiceType

    if not film.is_film(run) or not (run.path / "film.json").exists():
        return []
    f = film.load(run)
    out = []
    for c in f.cast:
        p = film.portrait(run, c.id)
        out.append({"id": c.id, "name": c.name, "look": c.look, "voice": c.voice, "voices": list(get_args(VoiceType)),
                    "portrait": _rel(run, p) if p.exists() else None, "mtime": p.stat().st_mtime if p.exists() else 0,
                    "candidates": [_rel(run, x) for x in cast_candidates(run, c.id)],
                    "shots": [i + 1 for i, s in enumerate(f.shots) if c.id in s.characters]})
    for p in f.props:  # props: a reference picture and a look, no voice
        pic = film.portrait(run, p.id)
        out.append({"id": p.id, "name": p.name, "look": p.look, "prop": True, "voice": None, "voices": [],
                    "portrait": _rel(run, pic) if pic.exists() else None,
                    "mtime": pic.stat().st_mtime if pic.exists() else 0,
                    "candidates": [_rel(run, x) for x in cast_candidates(run, p.id)],
                    "shots": [i + 1 for i, s in enumerate(f.shots) if p.id in s.props]})
    return out


def _clip_summary(run: Run, i: int, f) -> dict[str, Any]:
    """Films: the shot's generated video clip, and the shots made in the same take (they regenerate together)."""
    if f is None:
        return {"film": False}
    clip = run.scene_file("clips", i, "mp4")
    take = take_shots(run, i)
    return {"film": True, "clip": _rel(run, clip) if clip.exists() else None,
            "clip_mtime": clip.stat().st_mtime if clip.exists() else 0,
            "take": [k + 1 for k in take], "preview": _preview(run, i, f, take, clip)}


def _preview(run: Run, i: int, f, take: list[int], clip: Path) -> str | None:
    """The early look at a clip being rendered (H3 saves its guess after 6 of 20 steps), shown on the take's first
    card until the clip is newer than it (2026-12-09)."""
    from shorts import film

    if i != take[0]:
        return None
    stem = Path(film.take_file(f, take)).stem if len(take) > 1 or film.one_take(f) else clip.stem
    found = sorted((run.path / "clips").glob(f"{stem}*_preview.mp4"), key=lambda p: p.stat().st_mtime)
    if not found or (clip.exists() and clip.stat().st_mtime > found[-1].stat().st_mtime):
        return None
    return _rel(run, found[-1])


def summary(run: Run) -> dict[str, Any]:
    from shorts.stages.music import music_file

    m = run.manifest
    script = run.script() if (run.path / "script.json").exists() else None
    timings = run.timings() if (run.path / "timings.json").exists() else []
    review: dict[str, Any] = {}
    if (run.path / "review.json").exists():
        rounds = json.loads((run.path / "review.json").read_text())
        notes = run.stage("review").notes
        kept = notes.get("kept_round") or (rounds[-1]["round"] if rounds else None)
        r = next((x for x in rounds if x["round"] == kept), rounds[-1] if rounds else None)
        if r:
            review = {"score": r["review"]["score"], "hook_score": r["review"]["hook_score"], "round": r["round"],
                      "rounds": len(rounds), "claims": r["review"]["claims"], "problems": r["review"]["problems"],
                      "stale": bool(notes.get("stale")), "edited_scenes": notes.get("edited_scenes", []),
                      "search_warning": (r.get("search") or {}).get("warning", ""),
                      "search": r.get("search")}
    qa = run.stage("images").notes.get("qa", {})
    from shorts import film as _film

    f = _film.load(run) if _film.is_film(run) and (run.path / "film.json").exists() else None
    speakers = ["narrator", *(c.id for c in f.cast)] if f else []
    # movies: 40-70 shots, so each card says which scene and take it belongs to
    where: dict[int, str] = {}
    if f is not None and _film.is_movie(f):
        takes: dict[int, int] = {}
        for g in _film.take_groups(f):
            n = f.shots[g[0]].scene
            takes[n] = takes.get(n, 0) + 1
            for i in g:
                where[i] = f"scene {n} · take {takes[n]}"
    elif f is not None and _film.one_take(f):
        # legends and quick gags: a take's later shots start from its first keyframe until the take is rendered, so
        # every card showed the same picture and looked broken (the user, 2026-12-09)
        for g in _film.take_groups(f):
            for i in g[1:]:
                if not run.scene_file("clips", i, "mp4").exists():
                    where[i] = f"same take as shot {g[0] + 1}: its own picture comes from the render"
    scenes = []
    for i, sc in enumerate(script.scenes if script else []):
        img = _scene_image(run, i)
        audio = run.scene_file("audio", i, "wav")
        scenes.append({
            "n": i + 1, "narration": sc.narration, "image_prompt": sc.image_prompt, "motion_prompt": sc.motion_prompt,
            "on_screen_text": sc.on_screen_text, "camera": sc.camera,
            "seconds": round(timings[i].slot, 2) if i < len(timings) else None,
            "image": _rel(run, img) if img.exists() else None, "image_mtime": img.stat().st_mtime if img.exists() else 0,
            "candidates": [_rel(run, p) for p in candidates(run, i)],
            "audio": _rel(run, audio) if audio.exists() else None,
            "motion": motion_choice(run, i) or "ai", "qa": (qa.get(str(i + 1)) or [None])[-1],
            "speaker": f.shots[i].speaker if f and i < len(f.shots) else None,
            "on_screen": bool(f and i < len(f.shots) and f.shots[i].kind == "dialogue"),
            "speakers": speakers, "where": where.get(i, ""),
            **_clip_summary(run, i, f),
        })
    music = music_file(run)
    # the page's main player shows a take's early preview while it renders, until a newer final replaces it (the
    # user, 2026-12-18: the preview sat deep in the shot card)
    final_mtime = run.final_video.stat().st_mtime if run.final_video.exists() else 0
    takes_seen = [(run.path / s["preview"], s["n"]) for s in scenes if s.get("preview")]
    takes_seen = [(p, n) for p, n in takes_seen if p.exists() and p.stat().st_mtime > final_mtime]
    newest = max(takes_seen, key=lambda t: t[0].stat().st_mtime, default=None)
    take_preview = ({"file": _rel(run, newest[0]), "mtime": newest[0].stat().st_mtime, "shot": newest[1]}
                    if newest else None)
    return {
        "id": run.id, "topic": m.topic, "style": m.style_profile, "created_at": m.created_at,
        "stages": {k: {"status": v.status, "error": v.error} for k, v in m.stages.items()},
        "state": state(run), "tags": run_tags.get(run), "published": published.get(run),
        "title": script.title if script else "", "description": script.description if script else "",
        "narration": script.narration if script else "", "visual_style": script.visual_style if script else "",
        "music": {"file": _rel(run, music) if music else None, "mtime": music.stat().st_mtime if music else 0,
                  **(script.music.model_dump() if script else {})},
        "review": review, "scenes": scenes, "cast": _cast_summary(run),
        "hook": f.hook if f is not None else None,  # films: the caption over the first second
        "wide": bool(f is not None and _film.landscape(f)),  # movies: 16:9 pictures and video
        "preview": _rel(run, preview_path(run)) if preview_path(run).exists() else None,
        "preview_mtime": preview_path(run).stat().st_mtime if preview_path(run).exists() else 0,
        "take_preview": take_preview,
        "final": _rel(run, run.final_video) if run.final_video.exists() and run.is_done("assemble") else None,
        "final_mtime": run.final_video.stat().st_mtime if run.final_video.exists() else 0,
        "seconds": round(sum(t.slot for t in timings), 1) if timings else None,
    }


def state(run: Run) -> str:
    """One word for the run list: draft | waiting | approved | rendering-ready | done | rejected | failed."""
    if run.is_done("assemble") and run.is_done("approve"):
        return "done"
    a = run.stage("approve")
    if a.notes.get("rejected"):
        return "rejected"
    if a.status == WAITING:
        return "waiting"
    if a.status == "done":
        return "approved"
    if any(r.status == "failed" for r in run.manifest.stages.values()):
        return "failed"
    if run.is_done("assemble"):
        return "done"
    return "draft"


def _rel(run: Run, p: Path) -> str:
    return str(p.relative_to(run.path))
