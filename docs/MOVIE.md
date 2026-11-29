# Design: `shorts movie`, 3-5 minute landscape films from LTX keyframes

Status: **phase 1 built 2026-11-29** (mock-tested, AI box off). The user's answers: any genre (set by the script),
the narrator is up to the script, subtitles as `.srt` only, length set by the script (4 minutes for the first),
first film: the Mothman, written by the LLM and then edited by Claude. Usage: SETUP section 7d.

Built differently from the draft below: the outline's scene seconds must add up to the asked length; takes inside
a scene are split at `new_take` shots; a take continues from the previous take's last FRAME (`continues`), not yet
from 73 frames of video context. Not built yet: "approve scene" in the
storyboard, `resume --scene N` (the storyboard's per-shot regenerate covers a take).

## Goal

A separate command makes a **3-5 minute, 16:9 Full HD film** (YouTube video, not a Short) in the same 1950s-60s
photoreal look, built the way the shorts are: cast portraits, then klein keyframes, then LTX long takes with LTX's
own sound and voices, then grade, titles and music. There's no Blender: the Blender route is postponed (2026-11-27).

```bash
uv run shorts movie "<premise>" --minutes 4 -l black_and_white   # LLM writes the script, stops at approve
uv run shorts movie --create scratch/film/movie_lab.py           # a hand-written script (like the legends)
uv run shorts resume runs/<run>                                  # same as now
```

## Reuse: a movie is a film run with `format: "movie"`

The run is `kind="film"` and `film.json` has `format="movie"` plus a new `aspect="landscape"`. Then everything
gated on `film.is_film()` works unchanged: the stages, `resume`/`redo`/`approve`, the storyboard, the cast and props
panel, the reroll/pick/edit helpers, archive/cleanup, line checks, text/fade/motion checks, deblink, stings, tag
sounds, grade and damage. The new code is small and sits next to it:

| Part | Reused as is | New / changed |
|---|---|---|
| CLI | `pipeline.execute`, stages, `resume`, `approve` | `shorts movie` command (`cli.py`), `film.create(..., fmt="movie")` |
| Script | `FilmScript`/`FilmShot`/`FilmScene`, `problems()`, `_clean()` | Two-step writing for 40-70 shots (below), `prompts/movie_*.txt` |
| Cast / props | `make_cast`, portraits, props, 2-reference limit | nothing |
| Keyframes | `shot_prompt`, `render_shot`, klein workflow | Size from the run: 1344×768 instead of 768×1344 |
| Motion | the legend long takes: `take_prompt`, `_render_take`, `take_cuts`, `_animate_clean`, retries | A scene longer than 20 s is split into takes. A take that `continues` starts from the previous take's last 73 frames as video context (worked in the Blue Streetcar departure). LTX size 1024×576 |
| Voices | narrator TTS + marks, LTX's own character voices (`FILM_TAKE_LTX_VOICE`), line check | Narrator optional: a movie may have none |
| Music | ACE-Step provider, ducking | One cue per **act** (2-4 cues, crossfaded) instead of one track for the whole film |
| Assembly | `assemble()`, mix levels, static loudness, grade, damage (already scales with width) | Sizes from the run (1920×1080), landscape title card, end card "THE END", subtitles as `.srt` (below) |
| Storyboard | the page and its API | Shots grouped by scene and folded (60 cards is too long), "approve scene" so renders can start before the whole film is reviewed |

### Size per run, not per `.env`

The sizes now come from global settings (`VIDEO_WIDTH/HEIGHT`, `IMAGE_WIDTH/HEIGHT`, `MOTION_FILM_WIDTH/HEIGHT`).
One helper, `film.sizes(app, film)`, gives the keyframe, LTX and output sizes for a run. Shorts keep today's values,
and landscape runs read new settings:

```
MOVIE_VIDEO_WIDTH=1920   MOVIE_VIDEO_HEIGHT=1080   # final.mp4
MOVIE_IMAGE_WIDTH=1344   MOVIE_IMAGE_HEIGHT=768    # klein keyframes
MOVIE_LTX_WIDTH=1024     MOVIE_LTX_HEIGHT=576      # same pixel count as today's 576x1024: same speed and VRAM
MOVIE_MINUTES=4
MOVIE_NARRATOR=sparse    # none | sparse (opening + act breaks) | full
MOVIE_SUBTITLES=srt      # srt (YouTube captions file) | burned | both
```

`assemble()` gets the run's sizes through `app.model_copy(update=...)` (that's already how A/B mixes work), so
`captions.py` and `damage_overlay` need no changes beyond the landscape title layout.

## Script: outline first, then scenes

The local 27B can't write 60 shots as one JSON object reliably. (The short scripts already needed retries and copied
the examples.) So it runs in two steps, both checked by `problems()`-style rules and retried with feedback:

1. **Outline** (`MovieOutline`): title, logline, cast, props, look, then **acts → scenes**. Each scene has its
   setting, who is there, what happens (2-3 sentences), its length (15-60 s) and the act's music mood. Rules: a
   beginning, middle and end (unlike a trailer, a movie has an ending), the monster only in glimpses until late,
   at least one two-shot, practical effects only, at most 6 settings (each new place costs keyframes and drifts).
2. **Scene by scene** (`FilmShot`s for one scene at a time): each request gets the outline, the previous scene's
   shots and the cast. Shots are beats of ≤20 s takes, like the legends: timed beats, everyone keeps doing
   something, nothing named that the keyframe doesn't show.

Saved to `film.json` as now (`scenes` gets `act`, `summary`, `seconds`). The storyboard can then
**regenerate one scene** without touching the rest.

Hand-written scripts stay first-class: most good results so far came from scripts written by hand
(`scratch/film/legend_*.py`). `--create <file>` loads a `FilmScript` from a .py/.json file.

## Rendering budget

A 4-minute film is about 12-16 takes of up to 20 s, plus retries. At today's speed (a 20 s take takes a few
minutes at 576×1024; 1024×576 has the same pixel count), that's roughly 1.5-3 hours of AI-box time for a
render, plus about 60 keyframes. Every take and keyframe is its own file, so a stopped render resumes where it
stopped. `resume --scene N` re-renders one scene.

## Phases

1. **With the AI box off (now): build and test with mock providers.** Add `format=movie`, the per-run sizes, the
   `movie` command, outline + scene writing (mock LLM), take splitting for long scenes, act music cues, the
   landscape title/end card and the `.srt`, and the storyboard scene folding. A test renders a mock 3-minute movie at
   1920×1080 end to end. No shorts behaviour changes (the shorts tests stay green).
2. **AI box on: a landscape test** of one scene (two people, 40 s = 2 takes with video context). Compare
   1024×576 and 1280×720 side by side, and check the join. Then a pilot of about 90 s (one act) before a full film.
3. A full 4-minute film, the user's review, then fixes.

## Questions for the user

1. **Genre:** keep the same 1950s-60s sci-fi/thriller world (like a full version of one of the trailers or
   legends), or should movies be open to other genres and eras?
2. **Narrator:** none (characters carry it), sparse (the opening and act breaks), or narrated like the legends?
3. **Subtitles:** a `.srt` for YouTube captions only, or also burned into the picture like the shorts?
4. **First film:** grow an existing short into a full film (The Lake Beneath, Dead Frequency, Halloran's...), or a
   new premise? Written by the LLM, or by hand by Claude for you to review (that worked best so far)?
5. **Length:** is 4 minutes a good default?
