# AGENTS.md: briefing for AI assistants working on this repo

Read this first, then `docs/HANDOFF.md` (what's in progress right now). Deeper docs: `docs/SETUP.md` (install,
models, every film setting), `docs/ARCHITECTURE.md` (design), `docs/TASKS.md` (history of work).

## What this is

`shorts` is an automated YouTube Shorts pipeline (Python 3.12, `uv`, CLI `uv run shorts …`). Two products:

- **Fact videos** (`shorts make "<topic>"`): ideas → script → web fact-check/review → voice → captions → images →
  motion (Ken Burns / parallax / LTX) → `final.mp4`.
- **Films** (`shorts film "<premise>"`): 1950s-60s photorealistic sci-fi **trailers** (also `story`, `dialogue`
  formats). Cast portraits → keyframes (FLUX.2 klein with portrait references) → LTX-2.5 video with its own sound →
  aged-print grade, title card, subtitles, music, stings → `final.mp4`. **This is where current work happens.**

Stages: `script, review, cast, voice, align, music, images, approve, motion, assemble, upload`
(`src/shorts/run.py`). Each run is a folder in `runs/<date>_<slug>/` with `manifest.json`, `film.json` (films: the
source of truth for shots, cast, lines), `script.json` (per-scene view used by the generic stages), `audio/`,
`images/`, `clips/`, `cast/`, `timings.json`, `words.json`, `final.mp4`.

## Machines

- **Laptop (Linux, this repo)**: the orchestrator. ffmpeg from `imageio_ffmpeg` (there's no system ffmpeg; use
  `shorts.media.ffmpeg.ffmpeg_bin()`), faster-whisper on the 4 GB laptop GPU, Kokoro for voice samples.
- **AI box (Windows, RTX 5070 Ti 16 GB)**: llama-swap serving Qwen3.8-27B (the LLM) and ComfyUI portable at
  `E:\ComfyUI`. It handles images, LTX video, Chatterbox TTS + voice conversion, ACE-Step music and TTS Audio Suite
  (IndexTTS-2.5, Step Audio EditX). The user turns it on and off, so check it before GPU/LLM work:
  `curl $COMFY_URL/system_stats` and the LLM URL's `/models`. Its IP lives only in `.env`.

## Working rules (from the user, durable)

- **Never put the AI box IP, the user's email or personal details in the repo** or in any external request.
- **No paid / separately billed APIs.** Local models only (Claude provider exists but isn't the default).
- **No Docker or extra servers on the AI box.** Solve things in project code or as ComfyUI custom nodes.
- **A new or switched model never works like the old ones** (the user, 2026-12-18, after H3 got LTX-style prompts
  and put lines in the wrong mouth). Before using a model: read its official documentation (model card, prompt
  guide, ComfyUI notes), and download its official skill if the makers publish one, else write one in
  `.claude/skills/<model>-prompts/` (example: `h3-prompts`). Each model gets its own provider class with its own
  prompt format and rules; no shared class carrying every model's business rules.
- **Every provider must stay swappable via `.env`.** New behaviour gets a setting in `src/shorts/config.py` with the
  reason in a comment, plus a line in `.env` and `docs/SETUP.md` when it's user-facing.
- **Quality over speed.** Slow renders are fine.
- **Don't approve storyboards yourself.** The user reviews on the storyboard page and approves. Bring runs to the
  `approve` gate and stop.
- **Commit code only after green tests**, gated on pytest's exit code (a `| tail` once hid a failure):
  `uv run pytest -q 2>&1 | tail -1; rc=${PIPESTATUS[0]}; [ $rc -eq 0 ] && git commit …`. The full suite (~2 min)
  is needed only when the commit changes code (`src/`, `tests/`, `workflows/`). While working, run just the related
  tests (`-k …`). Commits of only docs, notes or assets (`AGENTS.md`, `docs/`, `NEXT-IDEAS.md`) need no tests.
  Commit messages say what changed for the films and why, and end with the Co-Authored-By line the session asks for.
  Don't commit `.env`.
- **Restart the storyboard server after any change to `src/shorts`**: an old server mixed old config with new code
  and lost the user's edits. Use `kill $(pgrep -f "[b]in/shorts storyboard")` then
  `nohup uv run shorts storyboard > scratch/storyboard.log 2>&1 &`. The `[b]` stops pgrep from matching your own
  shell, which kills the command (exit 144).
- **Don't rewrite a run's `script.json`/`film.json` while the user is editing it** on the storyboard page
  (http://localhost:8765/). Re-read both files and change only the fields you mean to change. Never rebuild
  `script.json` wholesale with `film.to_script()` during their session.
  The page shows each scene's prompts from `script.json` (`motion_prompt` = the shot's `action`, `image_prompt`):
  when you change those in `film.json` by script, copy them into `script.json` too, or the user sees the old text
  (the first car's wheel beat, 2026-12-11). `storyboard.edit_motion_prompt` does both.
- **Look before reporting.** `shorts look <run or video>` makes the contact sheet (Read it), transcribes without a
  hint and flags cuts inside a shot, lines said twice or missing, and words in no line. For keyframes/clips, tile them (ffmpeg `xstack`/`tile`) and Read the image.
  Transcribe final audio with whisper. Measure motion/text with `shorts.media.textcheck`. The user notices continuity
  slips, stray text, wrong props, frozen shots.
- **Comparing takes or methods: make one side-by-side video** (the user loves it): `shorts compare`. Scale each version to the same
  size, label it with `drawtext`, pad short ones with `tpad=stop_mode=clone`, `hstack` them, keep one sound track, and
  give the user that single file plus the separate versions. Example: `scratch/film/longtake/compare_ABC.mp4`.
- **Update `docs/HANDOFF.md` as you go, not only at the end of a session**: after every new run, render, user
  verdict or decision, update it (run path, what was done, what's waiting) and commit it (docs-only commits need no
  tests). Sessions that ended early or ran from Telegram left five films out of it (2026-11-27..12-01). HANDOFF holds
  the **current state only**: when something is finished, move its lines to the diary in `docs/history/` (the user's
  reviewer, 2026-12-04: the diary had buried what's open).
- **A scratch fix becomes code on its third use.** One-off fixes live in `scratch/film/<film>_fixN.py`. When the same
  kind of fix is needed a third time, turn it into a command or function with tests (e.g. re-taking a scene with
  fresh seeds -> `shorts retake`), and point the old scripts' users to it.
- **Script LLM check, twice a month** (the user, 2026-12-03): around the 1st and the 15th (or whenever the last check in
  `docs/LLM_CHECKS.md` is more than ~2 weeks old), research newer local LLMs that could write better film scripts
  than the current one (`.env` LLM settings, today Qwen3.8-27B on llama-swap). Limits: runs on the AI box (RTX 5070 Ti
  16 GB, quantized GGUF via llama-swap), local and free (no paid or billed APIs), licence fine for a YouTube channel.
  Write the date, the candidates, why they would be better and a verdict in `docs/LLM_CHECKS.md`, tell the user, and
  propose a side-by-side script test before any switch.
- Keep backups before destructive edits to a finished run (`scratch/film/…`). Give the user full paths.
- The user writes in English and is not a native speaker. Sometimes Ukrainian words come in. Answer in English.

## When driven from Telegram (telegram-agent gateway, `claude -p`)

The user may send tasks from Telegram through `~/IdeaProjects/telegram-agent` (project `video-workflow`): mostly
fixing scripts/lines and re-rendering. There it runs without permission prompts: commands outside the gateway's
allowlist (`projects.json`) are silently refused, so don't retry those. Use `uv run …` for everything Python/ffmpeg.
- A task is stopped after 15 minutes. Start renders detached and return:
  `setsid nohup uv run shorts resume runs/<run> > scratch/tg_<run-id>.log 2>&1 &`, then report the log path. In a
  later task, read the log tail and say how far it got.
- Replies go to Telegram: short, plain text, no AI-box address or personal details. The user can't see pictures
  there, so describe what you checked (contact sheet, whisper transcript) in words.
- `shorts approve <run>` only when the user's message explicitly says to approve/render that run. Never upload.

## The user's taste (films): see memory/`shorts-film-preferences` for detail

Thriller tone, trailers that **tease**: characters carry it, the narrator only frames, no ending, the monster in
glimpses, and at least one **two-shot** (their favourite: one speaks, the other reacts silently), Anyone in a conversation
(two or more) starts the scene facing each other in three-quarter view, never all looking into the camera, unless
the script says otherwise. Practical effects
only: nothing glows, no beams or sparks. Eyes may *reflect* light. Aged print look. Plain white text. A deep 1950s
announcer narrator. Real motion in every shot. Fear score without drums. Stings ("bwong") on scary shots. The promo
line at the end ("This winter... [1 s] at a theater near you." or a custom `--promo`) as flying title cards, no echo.
Women's lines keep LTX's own voice (voice conversion made them robotic). They liked `[pause 1.2] [loud] Fools!`
narrator delivery. `[emotion N]` and effect-based joy/fear sounded fake.

## Hard-won technical knowledge (films)

LTX-2.5 (`workflows/film_action_ltx25.json`, 576×1024 then 2× latent upscale, ≤20 s per shot):
- Mentioning "subtitles"/"text" in the prompt **causes** burned-in text. Same for the camera: say where people look ("eyes on the woman's
  face"), never "not at the camera". LTX follows what a prompt names, not its negations. The negative prompt does
  nothing (cfg 1); NAG (`MOTION_FILM_NAG_SCALE`) made it apply but changed almost nothing (2026-12-03). `textcheck.text_frames` detects it and
  `_animate_clean` re-renders (`FILM_TEXT_RETRIES`).
- It obeys "fade to black" literally (fades are stripped, and `fades_out` is checked).
- It animates only what the prompt names. Background motion comes from `ambient_motion()`. A camera-only action means
  a frozen picture. Mid-action keyframes freeze. `motion_amount` < `FILM_MIN_MOTION` triggers a retake.
- A character line spoken off-screen keeps the face frozen, so an on-screen speaker's shot is always `dialogue`
  (LTX speaks the line, then `speech_from_clip`).
- After the line, LTX snaps back to the keyframe's expression. So dialogue keyframes have the mouth closed, and the
  shot's action follows the line in `talk_prompt`.
- Two people in a talking shot: the listener is told "only listens, mouth closed". This only works when `_who()` nouns
  differ ("the man" / "the woman"). Two of the same kind: give each cast member a `who` ("the small red-haired man"); "the man on
  the left/right" made H3 move Grog's lips with Ugg's line (the first dog, 2026-12-11).
- People face the way they move: "walks backwards toward the window" became turning round, walking to it and
  climbing out like a jump (Gravity Still Works, twice, 2026-12-05). Start the keyframe where the move ends (his back
  against the sill) and keep the action short (he leans back and topples). A pushed cart "jolting on square wheels"
  got round wheels and flipped over: keep objects LTX would have to deform still. Even "lurches a hand's width and thuds back" flipped, rolled or warped the cart in 4 of 4
  takes (2026-12-07): big objects stay still; show effort with the person, sound and cutting instead.
- It acts out every object a gesture names: "scratches his head under his cap" took the cap off (welder, 2026-12-09).
  Name only the body part ("scratches his temple with one finger"). It may also ad-lib words before a line
  ("It's done."): transcribe the voice track and mute them.
- It invents things it can't see (a hidden truck got wheels too close together). Long takes drift: the camera
  wanders off. Trim with ffmpeg if needed.
- Same seed + prompt + keyframe gives an identical clip.
- It blinks in every take, whatever the prompt says. Characters who "never blink" get the blinks removed afterwards
  (`media/blinks.py`, MediaPipe landmarks, `FILM_DEBLINK`). It needs a fairly large, front or three-quarter face: small
  side-on faces aren't found, so check those by eye. Words like "the camera close" in a shot make LTX push in.

Long takes (the legend format, `take_prompt`/`_render_take`): one generation of up to 20 s keeps the place and
the people best. Timed beats keep two things in sync (Walter speaks, then the mannequins turn behind him). A face
that turns away comes back as a slightly different person. A person whose beat is done walks out of the frame
unless told to keep doing something. Without times in the prompt, characters speak their lines too early.

Checked in text by `film.prompt_problems()` (part of `problems()`): light beams, naming text/subtitles, "nobody"
in an empty shot, a person named without their portrait, "camera" in a gaze. The rules below that can't be
checked in text stay as notes.

Keyframes (klein): every shot copies face/hair/**clothes** from the cast portrait. Fix props (badges, hats) in the
**portrait/look**, not in the shot prompt (two sheriff stars came from the portrait). The style line `PRACTICAL` must
not name smoke/fire/suits: they then appear everywhere. Big camera moves reveal garbled signs.
Wheels: klein draws each wheel as a disc facing the camera, so in angled views the far wheels turn 90 degrees (the first car, 2026-12-11). Never solve it by side-only framing (the user). What works: make the prop picture at the shot's own angle, check its wheels are parallel, and klein copies them; describing the axles in words helps little. Crop and check the wheels of every keyframe with a vehicle. Objects that must stay the same (the car) are **props**: a reference picture per view (`props` in film.json, cast panel), named in CAPITALS in the shot prompt. At most 2 references per keyframe (characters + props). A drive-in without cars "makes no sense" (the user): keep the setting's key objects, fix them with props instead.
Don't write "projector beam" (or any light beam) into settings or prompts: klein draws it as a searchlight from the
sky and LTX keeps it. Keep a thing that moves clear of other objects: with the lamp post in front of the truck, the "swinging" bell
moved onto the lamp post when the truck's door opened (The January Truck). Never animate a thing the keyframe doesn't show ("the hanging speaker sways" with no speaker
made one fly in from the sky). An empty scene's prompt must not mention people at all. A character without a reference in the shot gets invented (an "Asian" Bobby): every visible person needs their portrait, props come second. People on the wrong side of a symmetric shot: mirror the clip (`hflip`).

Audio (`src/shorts/media/assemble.py`, films):
- Voices: TTS lines are leveled to `FILM_LINE_LUFS`. The music ducks hard under the voice. Effects (stings + shot
  sounds) duck lightly (`FILM_FX_DUCK_RATIO`). Shot sounds keep their natural loudness differences
  (`FILM_CLIP_AUDIO_NATURAL`).
- The final loudness is one **fixed gain + limiter** (`FILM_STATIC_LOUDNESS`). The old single-pass `loudnorm` rode
  the volume and flattened every stomp and sting.
- Narrator lines are recorded sentence by sentence with pauses. Delivery marks live in `src/shorts/media/speech.py`:
  `[pause N] [loud] [soft] [slow] [joy] [fear] [sad] [emotion N]`. They're stripped from captions/alignment. In character
  lines they become LTX acting directions.
- Every recorded line is transcribed **without** a text hint and re-recorded on mismatch (`FILM_LINE_CHECK`).
  Chatterbox once returned a cached mix of an older version of a line.
- Chatterbox VC caches by input length: pad sources with unique samples (done in `speech_from_clip`).

## Commands you'll use

```bash
uv run pytest -q                                   # ~145 tests, ~2 min, all mock providers
uv run shorts film "<premise>" -f trailer -l technicolor --promo "The X... Check your theater today!"
uv run shorts storyboard                           # review page on :8765
uv run shorts resume runs/<run> [--force assemble] # run path FIRST, then --force
uv run shorts approve <run-id>
uv run shorts retake runs/<run> --scene N         # films: a scene's take again, fresh seeds, lines re-recorded
uv run shorts look runs/<run>                      # contact sheet, transcript, cuts inside shots, lines said twice
uv run shorts compare a.mp4 b.mp4 -l A -l B -o x.mp4  # the labelled side-by-side (sound of the first, --audio N)
uv run shorts comfy pull-ltx                       # refresh the LTX workflow from ComfyUI
```

Python helpers: `film.load(run)`, `film.make_shots(ctx, run, only={i})`, `film.generate_motion(ctx, run, only={i})`,
`storyboard.reroll/pick/edit_narration/edit_motion_prompt/edit_cast/add_cast`, `voice.synthesize(ctx, run, only=…)`
+ `align.align(ctx, run)`, `assemble(app, run, clips, out=…)` for A/B mixes (`app.model_copy(update={...})`).
Context: `Context(Env.load(Path(".env")))`, `Run.open(Path(run_dir))`. Shot indices in code are 0-based. The user
counts from 1.

## Where things are

- `src/shorts/film/`: everything film, one package re-exported as `film.<name>`: `core` (formats, looks, loading,
  take groups), `checks` (`problems`, `prompt_problems`, `_clean`), `script` (creating a film, LLM script, movie
  outlines), `cast` (portraits, props, voices), `prompts` (`shot_prompt`, `motion_prompt`, `talk_prompt`,
  `take_prompt`), `takes` (LTX rendering, cuts, retries, `retake_scene`, `speech_from_clip`, deblink), `effects`
  (stings, shot sounds, grade). To monkeypatch a function, patch it in its submodule (`film.takes.generate_motion`).
- `src/shorts/prompts/film_system.txt`: the script LLM's instructions (formats, trailer rules, marks, two-shot).
- `src/shorts/storyboard*.py`, `storyboard.html`: review page and API (scenes, cast panel, music, approve).
- `src/shorts/office.py`, `office.html`: the office page (`/office`): pipeline as a 2D office of workers, live from
  manifests, storyboard jobs and the AI box, plus a replay of a finished run.
- `src/shorts/office_video.py`: `shorts office record` (journal of the office) and `shorts office video` (FullHD
  video of a journal, headless Firefox over Marionette, frames stepped by the page's `officeVideoFrames`).
- `src/shorts/media/`: `assemble.py` (mix + render), `captions.py` (title/promo cards), `speech.py` (delivery marks),
  `textcheck.py` (burned-in text, fades, motion).
- `workflows/`: ComfyUI API workflows with `{{placeholders}}`.
- `docs/YOUTUBE_RULES.md`: rules for new uploads' titles, descriptions, hashtags, series (2026-12-09).
- `assets/sfx/bwong/`: stings. `NEXT-IDEAS.md`: film ideas backlog. `scratch/`: experiments and backups (not product).
