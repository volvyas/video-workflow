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
    After `shorts retake --scene 1 --scene 2` (15:02, first real use): 17.2 s, take 1 clean (no burned-in
    subtitle), take 2 has the gag: Grog leaps up and slams the stone onto Ugg's open hand, takes the meat, eats.
    LTX says "Rock beats you!" instead of "Rock." and the counting grunts sound like "free, free". textcheck
    flagged take 2's tries (68-154 frames) but the raw take has no text: rocky hillsides are false positives.
    Backups `scratch/film/retake/<run>/`. The user: "looks good", but 3 waves are enough: take 1 re-cut from the
    same render to its last three waves (`scratch/film/quick_cavemen_waves.py`, beats now planned 1 s each): 13.9 s.
    Backup `scratch/film/quick_render1/cavemen_waves_before/`. The user: the loser (Grog, left) laughed after
    "Paper wins!" (he must look grim, that's why he takes the rock) and he turned around to fetch the stone.
    The quick prompt's "grunt, gasp and laugh" removed (f5e12c3); beat 3 says Grog scowls, beat 4 he picks the
    stone up from by his knee facing Ugg. Re-taking both scenes (log `scratch/cavemen_retake2.log`).
  - FASCINATING. `runs/20261204_a-1950s-scientist-pours-a-chemical-into-a-tall-g` (`scratch/film/quick_foam.py`):
    the user: the foam shot out of the tube at 6-7 s, then was back inside in take 2; it must stay in until he looks
    in. Three `shorts retake --scene 1` (Betty walked out twice; now "BETTY stands still ... eyes on the cylinder",
    foam "fills only its lower half"). Retake 3 (15:15, 19.5 s): both stay, the foam stays inside, "Fascinating." at
    4.9 s, at 6.5-8 s he bends over and peers into the tube, then take 2: the eruption. Backups
    `scratch/film/retake/<run>/scene1_retake1..3`. The user: he bends over too much while the foam is
    in the tube, and Betty starts laughing too early (only once the foam is on his face). Beats 2-3: he stays upright
    and only leans his head in; Betty serious and curious. Retake 4 queued after the cavemen
    (log `scratch/foam_retake4.log`).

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
3. Done: `shorts retake <run> --scene N` (film.retake_scene): backup, lines re-recorded, fresh seeds, assemble if
   approved. The storyboard's Regenerate re-records the lines too (`film.refresh_take_lines`).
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
