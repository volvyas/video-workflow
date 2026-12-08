# Handoff: where work stands now

Current state only. Keep it short: when something is finished, move its lines to `docs/history/` (one file per
period, the diary of what was done and why). The diary up to 2026-12-04: `docs/history/handoff-2026-11-21_to_12-04.md`.
Facts that don't change belong in `AGENTS.md`.

Updated 2026-12-08.

## In progress

- **Quick gags, batch 1 done** (2026-12-07): the diary has the story (`docs/history/handoff-2026-12-05_to_12-07.md`).
  Next batch: pitch one-liners with each gag's render risk marked (memory quick-gag-rules).
- Done 2026-12-05, live on the storyboard (server restarted): **run tags** (`src/shorts/tags.py`, `tags.json`:
  base tag = video type, custom tags, filter bar) and **render progress** (`src/shorts/progress.py`: percent and
  minutes left; learns the speed per second of film in `runs/.render_speed.json`, default 40 s/s until then).

## Waiting for the user

- **A friend's cameo: two quick gags done, waiting for the user's verdict** (2026-12-08, consent given; his photos,
  voice and portraits stay in `scratch/friend/`, not in git). He is "Walt", marked `own_voice` in film.json: his
  lines are converted to his own voice (`cast/walt_voice.wav` = `scratch/friend/friend_voice.wav`).
  - GRANDPA'S WELDER `runs/20261208_a-handyman-welds-a-leaking-pipe-in-his-basement/final.mp4` (20 s), Walt's line
    re-voiced from the same take (no new render). A/B of LTX's voice vs his: `scratch/film/welder_voice_AB.mp4`;
    the LTX-voice version is backed up in `scratch/film/welder_backup_ltxvoice/`.
  - THE BOAT IN THE LIVING ROOM, remade with Ruth the photographer from Mothman (the user: the Sheriff version had
    the lines swapped between the two men, LTX mixed "the man on the left/right"):
    `runs/20261208_a-press-photographer-visits-a-man-who-built-a-sa/final.mp4` (18.2 s). Ruth: "Darling, how are you
    gonna get this baby through that door?" Walt: "...I'll make a bigger door." and he marches to the door and
    hammers at it (retake 1 of scene 2; the first take was 4.7 s and ended before the payoff). Ruth's planned photo
    didn't happen. The Sheriff version (`runs/20261208_a-man-builds-a-sailboat-in-his-living-room-and-t`) is
    superseded.
- **Office movies** (FullHD, the composer's score heard; the title plate names the films):
  `scratch/office/office_20261208_friend_films.mp4` (both first films) and
  `scratch/office/office_20261208_boat_remake.mp4` (the remake). Journals: copies of
  `runs/.office/journal-20261208-2012.jsonl` with the premises replaced by the titles (a run made by `shorts film`
  is shown by its premise until the script is written). The recorder keeps running.
- Proposed: quick-gag rules (known premise, readable silent in 2 s, big visible payoff) into film_system.txt.
- More Tea? (2026-12-08): 204 views (most on the channel), 36.7% engagement (lowest of the gags; calm first 4 s, payoff at ~10 s). Average view 0:15 of 16.6 s: viewers who stay watch it all; the loss is the swipe in the first 1-2 s.
- Rock Beats Paper: 154 views, 51.5% engagement (2026-12-07; 90 / 49% on 12-04); Fascinating (20 s) 89 views, 43%, the best film so far and still growing: quick gags are the format to push. Batch 1 (THE FIRST WHEEL, MORE TEA?, TAKE ME TO YOUR LEADER) is ready to upload.

- **The January Truck** (uploaded 2026-12-03, title "If the ice cream truck comes in January... | Urban Legends"):
  ask for viewed-vs-swiped % and the retention graph around 2026-12-06. First film with the cold open; compare with
  the Mothman trailer (58 % stayed, 44 s) and Row 13 (50 %, 35 s).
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
