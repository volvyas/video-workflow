# Handoff: where work stands now

Current state only. Keep it short: when something is finished, move its lines to `docs/history/` (one file per
period, the diary of what was done and why). The diary up to 2026-12-04: `docs/history/handoff-2026-11-21_to_12-04.md`.
Facts that don't change belong in `AGENTS.md`.

Updated 2026-12-05.

## In progress

- **Quick gags, batch 1** (`scratch/film/quick_batch1.py`, checks in `scratch/film/quick_batch1/`). Next session,
  when the AI box is on:
  - GRAVITY STILL WORKS dropped by the user (2026-12-05) after three renders: LTX can't do a backwards fall out of a
    window (it turns people to face where they go). Only known way: a Blender blockout driving LTX with depth (see
    memory blender-to-ltx-pipeline), too much work for a gag. Run `runs/20261204_a-scientist-walks-backwards-measuring-with-a-tap`
    and backups `scratch/film/quick_batch1/backup/gravity2_v*/` can be deleted when the user says so.
  - THE FIRST WHEEL `runs/20261204_grog-rolls-a-big-round-stone-ugg-wait-i-have-an`: take 2 with the CART prop
    (`cast/cart.png`; klein draws round wheels whenever it hears "wheel": a klein *edit* of a round-wheeled cart
    worked) rendered 2026-12-05, but the cart rocked too hard (a wheel came loose) and LTX burned a yellow
    "Not easy!" into the picture. Two retakes with a gentler push rendering (`scratch/film/wheel_take2_retake.py`,
    results in `scratch/film/quick_batch1/wheel_take2_{1,2}/`): compare side by side, the user picks, then approves
    (editing the action reset the approval). Backups `scratch/film/quick_batch1/backup/wheel*/`.
  - Accepted by the user (2026-12-05), finished as they are: TAKE ME TO YOUR LEADER
    `runs/20261204_a-small-alien-steps-out-of-its-landed-saucer-on` ("acceptable by my taste") and MORE TEA?
    `runs/20261204_a-1950s-household-robot-pours-tea-for-a-housewif` ("silly", but no better idea for now).
  - MORE TEA? with the sugar ending, shortened to 16.6 s at the user's request (shot 2 removed with the new
    `storyboard.remove_shot`, the sugar pour cut to 3 s, `scratch/film/tea_shorten.py`). Rendered; waiting for the
    user's verdict. 21 s version: `scratch/film/quick_batch1/backup/tea_sugar_21s/`.
  - The user deleted the old GRAVITY, the old WHEEL and BIG FELLA (2026-12-05: doesn't keep what they don't want).
- Done 2026-12-05, live on the storyboard (server restarted): **run tags** (`src/shorts/tags.py`, `tags.json`:
  base tag = video type, custom tags, filter bar) and **render progress** (`src/shorts/progress.py`: percent and
  minutes left; learns the speed per second of film in `runs/.render_speed.json`, default 40 s/s until then).

## Waiting for the user

- Proposed: quick-gag rules (known premise, readable silent in 2 s, big visible payoff) into film_system.txt.
- Rock Beats Paper: 90 views, 49% stayed, 86% from the Shorts feed (2026-12-04 evening), the best film so far: quick gags are the format to push.

- **The January Truck** (uploaded 2026-12-03, title "If the ice cream truck comes in January... | Urban Legends"):
  ask for viewed-vs-swiped % and the retention graph around 2026-12-06. First film with the cold open; compare with
  the Mothman trailer (58 % stayed, 44 s) and Row 13 (50 %, 35 s).
- **Qwen4-35B-A3B** script test: the user downloads it into llama-swap later (32K context, experts in RAM, thinking
  off). Then `scratch/llm_compare/compare.py qwen4-35b-a3b qwen3.8-27b` (trailer, legend and quick premises) and an
  entry in `docs/LLM_CHECKS.md`. Don't load it while ComfyUI renders.

## Planned (agreed with the user 2026-12-04, from outside feedback)

1. Done: this file cut down to the current state, the diary in `docs/history/`.
2. Done: `film.prompt_problems()` (in `problems()`) checks light beams, naming text, "nobody" in an empty shot, a
   person named without a portrait, "camera" in a gaze. Over the old films it found Row 13's projector beams, the
   Mothman movie's CLAIRE and DAVE without portraits, and The January Truck's "neither of them looks at the camera".
3. Done: `shorts retake <run> --scene N` (film.retake_scene): backup, lines re-recorded, fresh seeds, assemble if
   approved. The storyboard's Regenerate re-records the lines too (`film.refresh_take_lines`).
4. Done: `src/shorts/film.py` split into the package `src/shorts/film/` (core, checks, script, cast, prompts,
   takes, effects); `film.<name>` works as before. Patch functions in their submodule.

## Defaults changed recently (see SETUP)

- Films are 25 s (`FILM_TARGET_SECONDS`), the characters tell trailers and legends, the narrator at most once at the
  end (`FILM_NARRATOR_END`): YouTube retention dropped at every narrator line.
- Gaze is said positively ("eyes on the woman's face"); NAG (`MOTION_FILM_NAG_SCALE`) stays 0: it barely changed LTX.
- `[fear]` whispers a whole phrase in one EditX edit with 3 passes.

## Backlog

- **Burned-in text check is weak** (2026-12-05): `textcheck.text_frames` only sees white letters (min of RGB), so
  LTX's yellow "Not easy!" (wheel take 2) and GRAVITY's "Gryealy wonk." passed; it also flags many clean clips
  (tea takes) above MIN_FRAMES. Over all 236 clips, a red+green variant caught the yellow but was just as noisy.
  Needs a real method (a small OCR model on the laptop, run on the lower band), tested on these clips.
- Subtitles lost before 2026-12-05 in every legend and quick gag (zero-length chunk bug, fixed): uploaded films
  keep them missing; never re-upload (memory no-duplicate-uploads).

- `NEXT-IDEAS.md`: film ideas.
- Quick films: the cut between the two takes feels rough (the user, 2026-12-04, Rock Beats Paper). Try one
  continuous take for quick gags, or a matching framing for take 2's keyframe.
- `textcheck` missed burned-in LTX text: GRAVITY STILL WORKS final at ~5.5 s shows "Gryealy wonk." (LTX writing Betty's line) in a sans font under the real subtitle. Find why `text_frames` passed it.
- Gaze check (MediaPipe head pose during a line, retake when frontal), offered, not started.
- `workflows/film_action_ltx23_hq.json` is untracked (an old experiment). Ask before deleting.
