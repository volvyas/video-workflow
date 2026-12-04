# Handoff: where work stands now

Current state only. Keep it short: when something is finished, move its lines to `docs/history/` (one file per
period, the diary of what was done and why). The diary up to 2026-12-04: `docs/history/handoff-2026-11-21_to_12-04.md`.
Facts that don't change belong in `AGENTS.md`.

Updated 2026-12-04.

## In progress

- **Quick gags, batch 1** (`scratch/film/quick_batch1.py`, checks in `scratch/film/quick_batch1/`):
  - Rendered, waiting for the user's verdict: MORE TEA? `runs/20261204_a-1950s-household-robot-pours-tea-for-a-housewif`
    (reads well: the tea floods the table, "More tea?" 6.7 s, "Lovely." + sip) and BIG FELLA
    `runs/20261204_a-desert-sheriff-measures-a-huge-track-in-the-sa` (the "ant" came out a toothy lizard-like monster; the user doesn't get the joke either: it's a scare, no punchline. Rewrite offered).
  - At the approve gate: TAKE ME TO YOUR LEADER `runs/20261204_a-small-alien-steps-out-of-its-landed-saucer-on`
    (big saucer now, `quick_batch1_fix3.py`; Clem's "Talk to her." was unclear: the joke is that he means his wife and the alien takes the cow for her; now the user's "Talk to my old lady. She rules here..." with his thumb over his shoulder, the alien looks at the cow) and the user's two rewrites (2026-12-04):
    GRAVITY STILL WORKS `runs/20261204_a-scientist-walks-backwards-measuring-with-a-tap` (`scratch/film/quick_gravity2.py`:
    walks backwards measuring, falls out of the open window, Betty runs to it, his voice off screen; window
    keyframe redone, `quick_gravity2_fix1.py`) and THE FIRST WHEEL `runs/20261204_grog-rolls-a-big-round-stone-ugg-wait-i-have-an`
    (`scratch/film/quick_wheel2.py`: two takes; Grog rolls a boulder, Ugg "Wait! I have an idea!" runs off; cart on
    square wheels, "Not easy!"). Grog/Ugg and doctor/Betty portraits copied from the earlier runs.
  - Superseded, keep unpublished: the first GRAVITY (`..._dr-halvorsen-switches-on-...`) and WHEEL
    (`..._ugg-proudly-shows-grog-...`): the user "did not get" either.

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

- `NEXT-IDEAS.md`: film ideas.
- Quick films: the cut between the two takes feels rough (the user, 2026-12-04, Rock Beats Paper). Try one
  continuous take for quick gags, or a matching framing for take 2's keyframe.
- `textcheck` missed burned-in LTX text: GRAVITY STILL WORKS final at ~5.5 s shows "Gryealy wonk." (LTX writing Betty's line) in a sans font under the real subtitle. Find why `text_frames` passed it.
- Gaze check (MediaPipe head pose during a line, retake when frontal), offered, not started.
- `workflows/film_action_ltx23_hq.json` is untracked (an old experiment). Ask before deleting.
