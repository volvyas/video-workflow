# Handoff: where work stands now

Current state only. Keep it short: when something is finished, move its lines to `docs/history/` (one file per
period, the diary of what was done and why). The diary up to 2026-12-04: `docs/history/handoff-2026-11-21_to_12-04.md`.
Facts that don't change belong in `AGENTS.md`.

Updated 2026-12-04.

## In progress

- **Quick action format, first two films** (`-f quick`, SETUP "Quick action format"). Both approved by the user,
  then re-taken because the first render padded every beat to 5 s (fixed in bb38c2f; backups
  `scratch/film/quick_render1/`):
  - ROCK BEATS PAPER `runs/20261204_two-cavemen-play-rock-paper-scissors-for-a-roast` (`scratch/film/quick_cavemen.py`).
    Re-take: take 1 had "Paper wins!" burned in as a subtitle in all tries; take 2 flagged too. Some text flags may be
    false (a hillside of small stones). Next: `scratch/film/quick_cavemen_take1.py` (line re-recorded at its TTS
    length, fresh seeds), check every take by eye.
  - FASCINATING. `runs/20261204_a-1950s-scientist-pours-a-chemical-into-a-tall-g` (`scratch/film/quick_foam.py`): the
    foam now swells in every direction (the user: "looks better"). First render: the two walked out of the frame in
    take 1 (the padding). Check the re-take.
  - Known gap: a re-take keeps the old take's line audio (speech_from_clip), so the slot stays long; re-record the
    line first (`voice.synthesize(only=...)`). To be fixed in the planned `shorts retake` command.

## Waiting for the user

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
3. `shorts retake <run> --scene N`: re-record the scene's lines, fresh seeds, render, check, assemble (the scratch
   fix needed four times: January Truck fixes, quick re-time, cavemen take 1).
4. Split `src/shorts/film.py` (~1900 lines) into a package (prompts, takes, audio/effects, cast, checks) that keeps
   the same `film.<name>` API. Only when no render is running.

## Defaults changed recently (see SETUP)

- Films are 25 s (`FILM_TARGET_SECONDS`), the characters tell trailers and legends, the narrator at most once at the
  end (`FILM_NARRATOR_END`): YouTube retention dropped at every narrator line.
- Gaze is said positively ("eyes on the woman's face"); NAG (`MOTION_FILM_NAG_SCALE`) stays 0: it barely changed LTX.
- `[fear]` whispers a whole phrase in one EditX edit with 3 passes.

## Backlog

- `NEXT-IDEAS.md`: film ideas.
- Gaze check (MediaPipe head pose during a line, retake when frontal), offered, not started.
- `workflows/film_action_ltx23_hq.json` is untracked (an old experiment). Ask before deleting.
