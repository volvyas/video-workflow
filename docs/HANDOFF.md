# Handoff: where work stands

Updated 2026-11-24. Update this file at the end of a working session. Facts that don't change belong in `AGENTS.md`.

**2026-12-02: every run is in "done" status** (the user confirmed: They Never Blink, The Lake Beneath and the others
are finished). The "waiting for the user" notes in the sections below are history. Still open: the emotional
narrator test (blocked on protobuf, below) and the first new film with the cold open (see the last section).
Dropped 2026-12-03: Route 9 fixes; the 720x1280 shorts test (the user: no visible difference on phones); the
"Layout-to-Render" test (a note's name for the Blender -> LTX idea, postponed as too time-consuming).

Runs made 2026-11-27..12-01 that no session wrote down here (all `final.mp4`, done; details only in the runs):
URBAN LEGENDS: GOING DOWN, THE KNOCKING UNDER MILLER'S POND, THE THIRD CHAIR (11-27), THE STAIN (11-28), and
MEET THE MORTONS (12-01, a 1950s TV sitcom made with the legend format). Route 9 fixes: dropped by the user.
Resolution: shorts still render at 576x1024 (`MOTION_FILM_WIDTH`); the 720 test was for the 16:9 movies
(`MOVIE_LTX_HEIGHT=720`). Step Audio EditX (emotional narrator) works on the AI box since 2026-12-03 (the user upgraded protobuf to 7.36.2,
installed torchcodec + FFmpeg shared DLLs next to it). 9 variants of the Chatterbox narrator, 2025-11-28 model,
"Shared Runtime" mode: `scratch/film/voices/editx/` (`ALL_in_order.wav` = beep, original, then each variant; script
`editx_test.py`). Whisper: words intact in all (humour x2 slightly slurred "On now"). The user picked joy = `<chuckle>` (1)
and fear = whisper (10); wired in as `FILM_EMOTION_EDIT=editx` (narrator `[joy]`/`[fear]` in recorded lines). Not yet
heard in a real film render. The 2026-01-23 model was not retried after the fixes.

## Published

- **THEY CAME FROM THE SAND!** (giant ant trailer):
  `runs/2026-11-21_151941_a-giant-ant-attacks-a-small-desert-town-at-first/They-Came-From-The-Sand.mp4`.
  The user scheduled it on YouTube themselves (premiere 2 AM EET = 7 PM US Eastern) with the "altered or synthetic
  content" flag set. The uploaded file is probably the 13:03 mix. The louder-effects mix the user liked later is
  `scratch/film/trailer_G_louder_effects.mp4` (its levels are now the `.env` defaults). Result on 2026-11-23
  morning: 0 views (Shorts, public, not for kids, checks green, own view counts: no feed reach yet on the new
  channel). The user posted it to a horror film Facebook group and has another Short scheduled for 2026-11-23. Ask
  for Analytics → Reach → "Shown in feed" after 48 h: 0 = not tested yet (keep uploading); >0 with few views = rework
  the opening second (e.g. open on the scariest shot, title card a beat later).

## Done: THE MOTHMAN trailer

`runs/2026-11-22_141103_the-mothman-myth-or-true-1966-a-small-river-town/Mothman.mp4` (the user renamed final.mp4;
they like it "for now"). Fixes made after the render: shot 3 narrator take repeated words (re-recorded), clip 3 cut to
unrelated footage at 4.1 s (first 4 s slowed to 5.3 s), promo cards moved to the lower third (FILM_PROMO_Y), shot 5
re-rolled by the user with a quiet sound prompt, stings now land by their attack (FILM_STING_ATTACK_DB). Backups:
`scratch/film/mothman_render1/`.

## In progress: three new trailers (all at the approve gate, not approved; AI box off until 2026-11-23)

The user reviews and approves them on the storyboard. Don't approve yourself. Renders happen 2026-11-23.

- **THE LAKE BENEATH** `runs/2026-11-22_205854_something-in-the-lake-a-1950s-fishing-town-where`: rendered
  2026-11-23 (65.6 s, 10 shots, all lines verified by whisper), waiting for the user's verdict. Shots 3 and 6 are
  `continues` shots (first frame = previous clip's last frame, seamless); shot 2 was trimmed to 6.88 s to meet shot
  3; shot 6 is the fisherman answering the sheriff; shot 9 is a wake coming toward the camera. Backups:
  `scratch/film/lake_backup2/`, `lake_backup3/`, `lake_render3/`.
- **THEY NEVER BLINK** `runs/20261122_the-new-neighbours-a-perfect-1950s-family-moves`: rendered 2026-11-23 (39 s),
  then fixed after the user's review: shot 6 (Grant at the door) blinked in every take, so it's take seed 3 trimmed
  to 4.95 s with its blinks removed; shot 2 has a new picture (Grant in three-quarter view talking to Margaret, an
  apple pie instead of a pizza-looking one), trimmed to 4.3 s before both turned to the camera. The user said shot 2
  is good. **Waiting for the user to approve on the storyboard**, which re-assembles `final.mp4` (the old one is in
  `scratch/film/neighbours_render1/` with every take).
- **THE DEAD FREQUENCY** `runs/2026-11-22_211740_the-signal-a-radio-operator-at-a-remote-1950s-ar` and
  **THEY NEVER BLINK** `runs/20261122_the-new-neighbours-a-perfect-1950s-family-moves`: scripts **rewritten by hand**
  on 2026-11-22 evening (the LLM ones copied the instruction examples, had a reporter at an arctic station, a farmer
  in a suburb, a robot-voiced father, Bigfoots in full view). Signal: operator + young radioman Eddie (two-shot) +
  an off-screen child "Voice" with the `radio` effect counting down, the shape on the ice only a far shadow, 62 words.
  Neighbours: housewife Margaret, husband Frank (two-shot in the kitchen), Mr. Grant (two-shot at the fence, ends at
  her door at night: "We've seen you watching."), 67 words. Both pass `problems()`. Cast, voice, align, music and
  images were reset (pending): **next step with the AI box on: `uv run shorts resume <run>`** (stops at approve),
  then contact-sheet the keyframes and listen to the Voice. Old versions: `scratch/film/signal_script1/`,
  `scratch/film/neighbours_script1/`.

New since this morning: `[pause N]` works in character lines; date-only film folders; backticks become apostrophes in
narration edits; script LLM told shots' scene = the place shown, and not to copy the example lines (`problems()`
flags copies).

## New 2026-11-24: legend format (one continuous take per scene)

The user's review of the four legends: they were meant as **"Urban Legends: <Name>" story shorts, not trailers** (no
promo, no closing tagline). Car shots were bad (Row Thirteen's cars parked facing away from the screen, Route 9's
wipers/interiors, the Streetcar). Dead Frequency is OK in general; the user is regenerating its old narrations.
Long-take test in `scratch/film/longtake/` (`compare_ABC.mp4`, `compare_sync.mp4`): the user picked one 20 s
generation (A); best synced take is `A3_3.mp4` (mannequins turn behind Walter while he faces the camera).
New `-f legend` format (see SETUP "Legend format"). First remake: **URBAN LEGENDS: THE BLUE STREETCAR**
`runs/20261124_the-blue-streetcar-an-urban-legend-1950s-if-a-bl/final.mp4` (41.2 s, 3 takes, 7 shots, all lines
right by whisper, no slowed pieces). Script: `scratch/film/legend_streetcar.py`. The user liked the video but not the ending (Tom "came back"), so scene 3 was rewritten (`scratch/film/legend_streetcar_ending2.py`): a year later Jane boards to find her fiancé and no one ever saw either of them again (40.6 s; render 2 backed up in `scratch/film/legend_streetcar_render2/`). Then Jane stood still while the streetcar left with Tom: three new scene 2 takes all jumped to another picture, so the old take was kept and only the departure after "Get off!" re-made with 73 frames of video context (`scratch/film/legend_streetcar_depart.py`, dep_0 of `scratch/film/legend_streetcar_s2/compare_departure.mp4`; seamless). The user said the voices sound generated: A/B in `legend_streetcar_s2/` (A = Tom converted to his cast voice, as in the run; B = Tom in LTX's own voice). The user picked B ("much better"): it is the run's final.mp4 now and the default for legends (`FILM_TAKE_LTX_VOICE`); backup before this in `legend_streetcar_render3/`. First render (scene 2 went wrong:
Tom stepped off, a second Jane boarded) in `scratch/film/legend_streetcar_render1/`. Waiting for the user's review;
then Row Thirteen, Halloran's and Route 9 as legends (keep them out of car interiors).

## 2026-11-25: legends status

- **Blue Streetcar** legend: accepted ("still not great but acceptable").
- **Halloran's** legend `runs/20261124_the-window-at-hallorans-…` (the user renamed the final to "The window.mp4"): the user: "looks great", likes the natural movement. Scene 2 is A3_3 from the long-take test.
- **Route 9** legend `runs/20261124_the-girl-on-route-9-…/final.mp4` (32.5 s): scene 2's Mrs. Pruitt came out as a 40-year-old in a blue suit (not in the keyframe, LTX invented her), scene 3 has two Harolds, the narrator says "rainy night". Offered: new scene 2 keyframe with her in the doorway, re-roll scene 3, re-record line 1. Not started (AI box off).
- **Row Thirteen**: the legend version (`runs/20261124_row-thirteen-…`, no car) was rejected: a drive-in without a car makes no sense. Rewrite 2 approved by the user: `scratch/film/legend_row13_v2.py` (4 scenes: title from behind the car, windshield two-shot, behind the car with the screen changing, the empty car in the morning) with the new **props** (car seen from behind and from the front). Next with the AI box on: create the run (`--create`), run only the cast stage, show the user the two car pictures, then keyframes. Don't render before.
- **Row Thirteen v2** `runs/20261125_row-thirteen-…` (props: the car from behind/front): the user: "almost ideal". Fixes on the way: beams from the sky ("projector beam" in prompts, removed), a flying speaker and men walking in (actions named things not in the keyframe / people in an empty scene, fixed in take_prompt), shots 4-5 had an invented Bobby (no portrait: Judy + car used the 2 references; now Judy + Bobby, car in words) and Judy on the driver's side (fixed by mirroring the clips with hflip). Backups `scratch/film/row13v2_render1/`.
- Next: Route 9 fixes (Mrs. Pruitt's look, two Harolds, "rainy night"), the Layout-to-Render test (the user updates ComfyUI-LTXVideo first).
- New: storyboard **Cleanup and archive** (run context menu): only the run's .mp4s and archive.zip stay.

## 2026-11-25: Blender blockout -> LTX test (lab scene, for future 3-5 min landscape films)

The user: v3 "another level". Pipeline (all in `scratch/film/blender/`, not product code yet):
- `lab_scene2.py` (Blender 5.2.5 at `~/opt/blender-5.2.5-linux-x64/`): MPFB2 humans (user-installed extension +
  system assets: suits, shoes) on the `cmu_mb` rig, CMU mocap walk (`mocap/16_33.bvh`, retarget in
  `mocap/mocap_test.py`), Milds' poses keyed by hand, the user's set dressing copied from `lab_set.blend` (`set_*`
  collections). `--pass depth` renders the IC-LoRA guide. 1920x1152 (stage-1 latent must be even), crop to 1080.
- `ltx/lab_ltx.py`: LTX-2.3 + Union Control IC-LoRA (depth) on our film workflow; `render --nokey` first, then
  `restyle` (klein swaps the two portraits into that render's frame 1), then `render --key <frame>`. `SETTING`
  says what each blockout shape is. Runner: `ltx/run_v2.sh` / `run_v3_ltx.sh`.
- Results: `ltx/compare_v1_v2.mp4`, `ltx/compare_v2_v3.mp4`, `ltx/lab_v3_1080.mp4`.
- Next: dialogue in this shot (`render --dialogue --seconds 13` with a 13 s depth pass, `--frames 313`; started
  and stopped: the user had only minutes of AI box time; it takes ~15 min), then a design doc for a `shorts movie`
  entry point (user reviews before building).

## 2026-11-26/27: Blender -> LTX without people (car on a hill road): postponed

`scratch/film/blender/car/` (car_scene.py builds car_scene.blend, car_render.py, car_ltx.py; result car_movie.mp4,
compare_car.mp4). LTX made convincing footage from the depth passes (crash and hang shots best), but the user found
the trees unnatural, the car bad and the landscape poor. A better car needs a real model (no realistic CC0 one
without a login); the user postponed the Blender route as more time-consuming than plain LTX.

## 2026-11-29: `shorts movie` built (3-5 min 16:9 films), first film: the Mothman

Design and status: `docs/MOVIE.md`; usage: SETUP 7d. Commit 0762f3e, mock-tested only (AI box off). The user's
answers: any genre (set by the script), narrator up to the script, `.srt` subtitles only, length from the script
(4 min for the first). **Next with the AI box on:**
1. `uv run shorts movie "<Mothman premise, Point Pleasant 1966>" --minutes 4 --until script` (the LLM writes it).
2. Claude edits the script (`movie_draft.json` / `film.json`) and shows the user; the user agreed to this.
3. A one-scene landscape test: 1024x576 vs 1280x720 side by side, and the join between two takes.
4. Then `resume` to the approve gate; the user approves.

## Rendered 2026-11-24: four urban-legend trailers (waiting for the user's review)

Hand-written scripts (`scratch/film/rewrite_legends.py`, LLM versions in `scratch/film/legends_script1/`). The user
started Row Thirteen; the other three were approved and rendered by Claude with the user's permission. Each final was
checked: whisper transcript (every line right), contact sheet, length.
- **ROW THIRTEEN** `runs/20261123_row-thirteen-…/final.mp4` (40.3 s). Shot 6 (empty car) barely moves in every take;
  shot 3 pushes into the screen until it fills the frame.
- **THE WINDOW AT HALLORAN'S** `runs/20261123_the-window-at-hallorans-…/final.mp4` (41.5 s). Shot 2 keyframe re-made
  as a waist-up two-shot (full-body versions made Dottie tiny or lost her arms). In shot 5 Walter walks out past the
  camera and the window holds on the mannequins (not a cut).
- **THE BLUE STREETCAR** `runs/20261123_the-blue-streetcar-…/final.mp4` (40.4 s). Shots 4-6: every take cut to
  another picture at ~3.7 s, so they're trimmed and slowed to 5 s (may look slow-motion).
- **THE GIRL ON ROUTE 9** `runs/20261123_the-girl-on-route-9-…/final.mp4` (42.0 s). Shot 2 had a garbled burned-in
  subtitle that `textcheck` missed (0 text frames reported); re-rendered with another seed (clean) and re-assembled.
  The first render is in `scratch/film/route9_render1/`.

**THE DEAD FREQUENCY** (2026-11-23 night): shots 2 and 3 swapped at the user's request (the countdown now comes right
before Eddie's "Then who's counting?"; voice.wav and timings rebuilt from the swapped files; backup
`scratch/film/signal_before_swap/`), and shot 3's line is `[statics-1] Ten... nine... eight...` (new sound tags,
the user's static in `assets/sfx/tags/`). Test mix: `scratch/film/signal_statics_test.mp4`. Waiting for the user's
approve (re-assembles from the existing clips). The user finds the child/woman countdown voice doesn't match the big creature and is thinking
about new lines. Options offered: A) it counts in the operator's own voice (it learned to talk by listening), B) a
deep voice answering their call, C) keep the child and explain it. Wait for their decision.

## Open experiment: emotional narrator voice

Memory: `project-indextts-emotions`. Summary:
- The user installed **TTS Audio Suite** (ComfyUI Manager) on the AI box. There are no templates; workflows are built
  in API JSON from code. Node inputs come from `GET $COMFY_URL/object_info`.
- **IndexTTS-2.5** (IndexTTSEngineNode + IndexTTSEmotionOptionsNode + UnifiedTTSTextNode, ref voice via LoadAudio
  into `opt_narrator`): about 3 s per line. **Afraid 0.9 = good.** Happy (0.9, 1.2, +Surprised) didn't sound happy.
  Afraid+Sad sounded like laughing. Samples: `scratch/film/voices/idx_*.wav`.
- The user then clarified that **`[joy]` means speaking through laughter.** The next test is the **Step Audio EditX
  Audio Editor** node. It edits an existing (Chatterbox) recording: paralinguistic tags `<laugh>`, `<chuckle>`,
  `<giggle>`, `<Laughter>`, `<Sigh>`, `<breath>`… and emotion mode (happy, humour, fear…) with `n_edit_iterations`
  1-5. Test both on the Mothman narrator and let the user pick by ear. Avoid Higgs Audio v3: it's
  non-commercial only.
- Then wire the winner in as a `.env`-switchable step and remove the effect-based narrator `[joy]`/`[fear]` (vibrato /
  pitch). The user heard those as just "softened". For characters, `[joy]` in `speech.TONES` should become "says
  through laughter, chuckling between the words".

## Backlog / ideas

- `NEXT-IDEAS.md`: three film ideas (lake, radio signal, neighbours who never blink).
- The LTX-2.5 resolution test (720×1280 or 1080×1920 instead of 576×1024) was offered and never run.
- Untested so far: the script LLM placing delivery marks by itself (it did on the Mothman: `[pause 1.2]` on shot 3),
  and the two-shot rule on more films.
- `workflows/film_action_ltx23_hq.json` is untracked (an old experiment). Ask before deleting.

## 2026-11-30: Mothman movie, render 2

`runs/20261129_the-mothman-point-pleasant-west-virginia-novembe/final.mp4` (255.7 s, 40 shots, 1280x720 LTX).
Render 1 (`scratch/film/mothman_movie_render1_stale/`) had wrong takes in 18-32: Regenerate was clicked on a run
without clips while the forest shots were being inserted, so it rendered the whole film mid-renumbering, and
`take_shotNN` files weren't shifted by insert_shot. Fixed (89137cb: `generate_motion(strict=True)` for Regenerate,
`_shift_shot_files` moves take files); 18-32 re-rendered by `scratch/film/movie_mothman_fix_takes.py`.
Whisper: every scripted line right. Open issues offered to the user: LTX invents "It was a man." in silent shot 10
(~55 s); photographer missing in reporter shots 14-15 and 36-38 (2-reference limit: reporter + sheriff); shot 17 the
sheriff walks into the lens; 21 the creature barely moves (all takes); 22 glowing lights in the forest; 27-28 nearly
frozen; end of 30 Claire turns into another person. Waiting for the user's review.

### Mothman movie, render 3 (2026-11-30 afternoon)

The user's show stoppers after render 2, fixed: A/V desync (frame rounding per segment, commit "picture stays in
step"); the creature looked different in every shot -> MOTHMAN prop = the trailer's creature (crop of trailer
shot 5 keyframe; the user: all references must come from the trailer), keyframes 3, 21, 31 redrawn (3 needs bunker +
mothman as the two references, the couple in words with "exactly two people"); shot 16 three palms (new keyframe +
simpler hand action); shot 13 the Visitor now walks out of the fog; shot 12 arguing townspeople: LTX walks them
away after ~2 s in every try (4 tries, backups in `scratch/film/mothman_movie_creature_before/`); "points up at the
rooftops" tilted the camera up to a garbled sign. Final 253.6 s, cuts within 0.04 s. Note: whisper timestamps drift
over long silences in the full mix; check line placement with an RMS envelope, not whisper times. Render 2 backup:
`scratch/film/mothman_movie_render2/`.
Then (same day): shot 31's creature re-drawn man-sized on the bridge; ending line now "No one in Point Pleasant saw
it again. Or the man in black. Not there." (the user's idea); shot 12 shortened to 3.3 s (try 2, before the group
walks off); a second sync fix (clips whose sound outlasts the picture ended a frame short). Final 249.9 s, every cut
on its frame. The user likes the bird flocks before the collapse.
Evening: the user changed lines 14 ("...And that man in black...") and 27 ("They have seen it near the bunker. Send
team two.") and re-rolled keyframe 31; takes re-rendered (whisper: both lines right). Shot 31's take swooped down
and landed at the camera with an owl-like face: trimmed to the first 3.6 s (take-off); the full clip is
`scratch/film/mothman_movie_dialogue_before/scene_31_full_swoop.mp4`. Final 253.2 s.
Then: shots with a character line start 0.7 s before the first word (`FILM_LINE_LEAD`): LTX waited ~2 s before
the first line of every take, and inside a take the cut stayed at the planned point when LTX spoke late. The 14
takes with lines were re-cut from the existing renders (`film.recut_takes`, `scratch/film/movie_mothman_linelead.py`):
final 236.5 s (was 253.2 s), picture and timeline both 7095 frames. Before/after: 
`scratch/film/linelead_compare/compare_line_lead.mp4`; backup `scratch/film/mothman_movie_linelead_before/`.
Found while checking: the sheriff's shot 6 line ("You kids been drinking out at the plant?") is not in take 5-6 at
all (LTX never said it; same before the re-cut). Fixing it needs a re-render of take 5 with the AI box on.
2026-12-01: take 5-6 re-rendered (`scratch/film/movie_mothman_take5.py`): the old take had been cut at 8.9 s where
LTX cut to another picture, before the sheriff's line planned at 8 s. All three new tries also cut away (7.6, 5.7,
13.0 s); the 13 s one is kept, shot 6 trimmed to 5.05 s (a smeared fast move at the very end). Whisper of the final:
"It was taller than a man. It had wings and red eyes. You kids been drinking out at the plant?". Final 241.3 s,
7241 frames. Backup `scratch/film/mothman_movie_take5_before/`.

## 2026-12-02: YouTube numbers -> cold open

The user's stats ("viewed vs swiped away"): Mothman trailer 64 % (30 views), Row Thirteen 50 % (47 views), Dead
Frequency 50 % (uploaded 2026-12-01, no Shorts-feed test yet), 4-min Mothman movie 0 views; other channel "Your bone
will crush" 425 views (96 % Shorts feed, all from the Philippines = YouTube's test market), 44 %. The Mothman trailer
opens on a face saying "It's an owl, for sure."; the 50 % ones on a still wide shot or a title over the face. So short
films now open cold (`FILM_COLD_OPEN`) and the title lands after the opening line (`FILM_TITLE_AT`). The user won't
re-upload re-cuts (reused-content risk): the next new film is the test; compare its viewed % with 64/50.

## 2026-12-03: URBAN LEGENDS: THE JANUARY TRUCK (first cold-open film), script only

`runs/20261203_the-january-truck-an-urban-legend-1950s-if-you-h` (hand-written, `scratch/film/legend_january_truck.py`;
the user picked the premise). 4 scenes, 6 shots, 54 words, ~34 s, `problems()` clean with the cold open. Opens on
Tommy (9) at the frosted window: "Mom! The ice cream truck is outside!", mother Ellen: "In January?..."; the
truck (prop) under a streetlamp at night, Tommy walks out to it; morning, Ellen in the doorway; the boot prints stop
in the middle of the street. The last narrator line uses `[fear]` (EditX whisper, first real use). Script stage done,
AI box was off. Next with the box on: `uv run shorts resume <run>` (cast portraits + truck picture, voice, keyframes;
stops at approve), contact-sheet the keyframes, check the truck has no lettering.
2026-12-03 afternoon: at the approve gate (cast, truck prop, voices, keyframes in 4 min). Keyframe 5 re-made (Ellen in
a dress at the door), keyframe 6 re-rolled 3 times (paw prints and a hammer-like stick, then two sticks; the third is
right: boot prints stop mid-street, one stick). Old pictures in `scratch/film/january_truck_keys1/` and as storyboard
candidates. Tommy wears jeans, not pajama pants (klein). Waiting for the user's approval; scratch/ cleaned (12 GB ->
582 MB: scripts, .md notes, blender/, cbnode/, voices/editx/, promo/ and compare_ABC.mp4 kept).
Rendered 2026-12-03 14:16 (approved by the user after they changed the truck prop and re-rolled its shots): `final.mp4`
32.9 s, render took 12 min. Opens on Tommy's face, "Mom!" at ~0.5 s, title after his line (cold open works). Whisper:
every line right except the last whispered sentence ("And every January" heard as "in Hifery, January"). Scene 2
pushes in until the truck's window fills the frame, so Tommy walking to it is lost; the truck's pink band looks like
garbled lettering up close. Shot 6 barely moves (all 3 takes). Waiting for the user's review.
Fix 1 (14:27, `scratch/film/january_truck_fix1.py`, backup `scratch/film/january_truck_render1/`): scene 2 re-taken
with a static camera (Tommy walks to the truck in view, no invented lettering), last line re-recorded whispered as a
whole phrase (code fix: marks carry over "...", EditX lines checked plain then edited). The user: shot 6's stillness
is good. Waiting for the user's review of the new final.
Fix 2: the user re-rolled keyframe 1 (Tommy and Ellen look at each other: new rule, nobody in a conversation looks
into the camera) - that reset the approve gate and removed final.mp4. The first re-take kept a take with garbled
burned-in subtitles that textcheck missed ("The che ise cremurtick is outadde!"); re-taken with fresh seeds
(manifest seed + 104729 in memory), clean, 10.8 s, both lines right. Bad takes in
`scratch/film/january_truck_take1_text/`, previous final in `scratch/film/january_truck_render2/`. Waiting for the
user to approve again (assembles from the existing clips).
Approved again 14:45: final.mp4 32.9 s, checked (whisper: every line right; contact sheet clean). Done unless the user
wants the last ~1 s of scene 1 trimmed (Ellen walks into the lens). Upload: ask for its viewed-vs-swiped % after a
few days; compare with 64 % (Mothman trailer) and 50 % (Row 13, Dead Frequency).
Fix 4 (14:57): Tommy still looked into the camera in the clip (LTX turns speakers to the lens). Take/multishot prompts
now say who a line is said to, "looking at ..., not at the camera", listeners look at the speaker. Scene 1 re-taken:
better (he looks up at Ellen from ~3 s) but still glances at the lens during his line. final.mp4 31.4 s; previous in
`scratch/film/january_truck_render3/` with `compare_scene1.mp4`. Offered: more seeds, or a keyframe with Tommy more in
profile. Waiting for the user.
Fix 5 (15:15): the user preferred take A (restored, recut tighter: 31.4 s, Ellen no longer walks into the lens) but
Tommy still faced the lens. Keyframe 1 re-made with both in profile (klein put Tommy's pajama pants on Ellen twice:
her portrait shows no legs; naming her dress in the shot prompt fixed it; her cardigan/apron are missing in that
frame). New take: Tommy looks up at Ellen for his whole line; Ellen glances at the lens for ~1 s while listening.
Takes A/B and finals in `scratch/film/january_truck_take_B/`, keyframes in `scratch/film/january_truck_keys1/`.
Waiting for the user to approve (the re-roll reset the gate); approving assembles from the clips.
Lesson: a portrait without legs lets klein borrow another character's trousers in a full-body two-shot.

## 2026-12-03: research, faces turning to the camera (LTX)

LTX's guides say nothing on gaze; the only lever they name is spelling out where a person looks. Found: our LTX-2.5
workflow runs both CFGGuiders at cfg 1.0, so the `negative` prompt in `film_ltx.py` (incl. "subtitles", "text") has
**no effect at all** - likely also why LTX still burns in subtitles. ComfyUI core has `NAGuidance` (Normalized
Attention Guidance: negative prompts for distilled models at cfg 1) and `APG`. Plan offered to the user, needs the AI
box: (1) A/B scene 1 of The January Truck with NAG + negative "looking at the camera, eye contact with the viewer,
subtitles, text" vs without (compare video); (2) a gaze check like textcheck: MediaPipe head pose of the speaker
during the line in shots with 2+ people, retake when frontal; (3) keyframes staged in profile already work.
New rule: script LLM research twice a month (`docs/LLM_CHECKS.md`).

The January Truck, final approved by the user 15:33 (profile scene 1). Then the user found shot 3: when the truck's
side door opens, the brass bell appears on the streetlamp (the lamp post stood in front of the truck, and the action
animated the bell). Fix prepared, needs the AI box: `scratch/film/january_truck_fix6.py keyframe` (backup + new
keyframe 3 with the truck clear of the lamp post; look at it), then `... take` (scene 2 take + assemble). The keyframe
re-roll resets the approve gate: the user approves again.
Fix 6 done 16:43: new keyframe 3 (truck clear of the lamp post), scene 2 re-taken (10.3 s): Tommy walks to the truck,
its side door opens by itself near the end, no bell on the lamp. Backup `scratch/film/january_truck_render4/`.
Waiting for the user's approval (assembles).
Fix 6 try 1 was wrong (the user): the truck drove away while Tommy walked to it, and a driver sat inside. Retake 19:15
(`january_truck_fix6.py retake`: "TRUCK stays parked..., wheels never turn", the door opens onto darkness, the seat
empty): truck stays put, door opens by itself, Tommy steps up into the empty doorway at the end. final.mp4 34.2 s.
Try 1 in `scratch/film/january_truck_render4/take_scene2_fix6_try1.mp4`. Waiting for the user's verdict.
NAG (negative prompt at cfg 1) added as `MOTION_FILM_NAG_SCALE` (0 = off); A/B on scene 1: `scratch/film/nag_test.py`.
19:40: the last line had lost "And every January" (EditX cut a sentence ending in "..."; fixed in code 79183aa,
line re-recorded, final 34.2 s; backup `scratch/film/january_truck_render5/`). Waiting for the user's verdict.
NAG test (`scratch/film/nag/`, `compare_*.mp4` and `front_compare_*.mp4`, same seed): NAG 5 and 10 change the take
only slightly; with the old frontal keyframe Tommy and Ellen look at the lens just as often as without it, and all
three cut to another picture at ~7 s. Verdict: NAG doesn't fix gaze; left off (`MOTION_FILM_NAG_SCALE=0`). Profile
keyframes remain the working fix; the MediaPipe gaze check is still an option.
Gaze, the user's find: no negations in prompts. take_prompt now says "turned toward the woman, eyes on the woman's
face" instead of "looking at the woman, not at the camera". Same frontal keyframe and seed: Ellen turns to Tommy
~1 s sooner and faces the lens less (`scratch/film/nag/compare_positive_gaze.mp4`); a modest gain, one seed.
The user compared the gaze wording: "new is better" (positive gaze, no camera). Kept as the default.
20:30: the user: only "And" was whispered. EditX whispers short pieces in part; now the [fear] phrase is one
recording with 3 EditX passes (b56311c). Line 6 re-recorded: "And every January, the truck comes back" all
whispered, whisper hears every word. final.mp4 34.2 s; backup `scratch/film/january_truck_render6/`. Tests in
`scratch/film/editx_diag/`. Waiting for the user's verdict.
The user likes this final (whole phrase whispered): **The January Truck is done**
(`runs/20261203_the-january-truck-an-urban-legend-1950s-if-you-h/final.mp4`). After upload, ask for its
viewed-vs-swiped % (the first cold-open film; compare with 64 % Mothman trailer, 50 % Row 13 / Dead Frequency).
Uploaded 2026-12-03. The user changed its YouTube title to "If the ice cream truck comes in January... | Urban
Legends" (hook first; "Urban Legends: ..." ranked below big channels in search, the video was findable by "January
Truck", so no shadowban). Ask for viewed-vs-swiped % around 2026-12-06 (first cold open + hook title).

## 2026-12-04: retention graphs -> shorter films, no narrator; new "quick" format

The user's YouTube Studio graphs: the Mothman trailer (44 s, 58 % stayed) dropped from ~85 % to ~55 % at its second
narrator line (0:24); Row 13 (35 s, 50 %) dropped at both narrator lines (0:04, 0:15); character lines held.
Changed (6c17c59): `FILM_TARGET_SECONDS` 55 -> 25, `FILM_NARRATOR_END` (characters tell trailers and legends, the
narrator at most once at the end; a character says a legend's rule), legends 2-3 scenes.
New `-f quick` (the user's idea: quick actions, no narrator, maybe no dialogue). The user's choices: look per film,
15-20 s in two takes, LTX sound + music, no title. First film hand-written: **ROCK BEATS PAPER**
`runs/20261204_two-cavemen-play-rock-paper-scissors-for-a-roast` (`scratch/film/quick_cavemen.py`): take 1 they
shake fists, Grog rock, Ugg paper, "Paper wins!"; take 2 Grog sets a real stone on Ugg's flat hand, "Rock.", takes
the meat. 16 s, 3 words. Script stage only (AI box off). Next with the box on: `uv run shorts resume <run>`
(stops at approve), contact-sheet the keyframes. Second idea waiting: the scientist and the blue foam.Second quick film, hand-written: **FASCINATING.** `runs/20261204_a-1950s-scientist-pours-a-chemical-into-a-tall-g`
(`scratch/film/quick_foam.py`): he pours, matte blue foam rises, "Fascinating."; take 2 the foam bursts into his
face, Betty holding back a laugh: "Fascinating?". 15 s, 2 words. Script stage only.Both quick films at the approve gate 12:50 (cast + keyframes in ~2 min each). Continuity fixes by re-roll: cavemen
keyframe 4 (the meat was a thin drumstick in take 2, now the same ham-like haunch as take 1), foam keyframe 1 (a small
bench cylinder in take 1, a chest-tall one on a white cabinet in take 2: take 1 now matches). Old ones in
`scratch/film/quick_keys1/` and as candidates. Waiting for the user's approval (approve renders both takes).

