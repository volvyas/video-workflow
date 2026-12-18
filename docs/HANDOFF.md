# Handoff: where work stands now

Current state only. Keep it short: when something is finished, move its lines to `docs/history/` (one file per
period, the diary of what was done and why). The diary up to 2026-12-04: `docs/history/handoff-2026-11-21_to_12-04.md`.
Facts that don't change belong in `AGENTS.md`.

Updated 2026-12-09.

## In progress

- **Quick gags, batch 1 done** (2026-12-07): the diary has the story (`docs/history/handoff-2026-12-05_to_12-07.md`).
  Next batch: pitch one-liners with each gag's render risk marked (memory quick-gag-rules).
- Done 2026-12-05, live on the storyboard (server restarted): **run tags** (`src/shorts/tags.py`, `tags.json`:
  base tag = video type, custom tags, filter bar) and **render progress** (`src/shorts/progress.py`: percent and
  minutes left; learns the speed per second of film in `runs/.render_speed.json`, default 40 s/s until then).

- **MiniMax H3 test** (2026-12-09): H3 (33B, ComfyUI native nodes) downloaded on the AI box (fl2va int8_convrot,
  qwen3vl int8 text encoder, fp16 video VAE). Licence (MiniMax H3 Community): running in Ukraine is fine, but V.4
  forbids displaying Outputs outside the territory (US/EU/UK/KR excluded); the user got an exemption (2026-12-11):
  allowed when marked as AI content and as powered by MiniMax H3 (`YOUTUBE_H3_NOTE` in the YouTube draft). `scratch/film/h3test/h3_test.py` renders LTX's own take prompts and keyframes with H3
  (cart, alien two-shot, tea take 1 + take 2 glued from H3's last frame); `compare.py` makes the side-by-sides in
  `scratch/film/h3test/out/`.
  Results (notes.md): H3 wins on motion/physics (cart: the user "way better"; tea puddle real); glue by last frame is
  seamless; quirks: an unasked cut at 0.8 s (alien), "More tea?" said twice; take cost grows ~quadratically (8 s 23
  min, 13.7 s 57 min). torch.compile needs triton-windows (not on the box).   Side-by-side: `scratch/film/h3test/out/compare_all.mp4`.
  Early preview (built 2026-12-09): split at step 6, preview at ~1/3 of the render on the storyboard with Stop
  render; split final = unsplit (SSIM 0.988), `scratch/film/h3preview/compare_preview.mp4`. Not yet tried on a real film.
  Speed: comfy kitchen attention (ModelAttentionBackend, INT8) is 2.2x faster with no visible difference (the user
  checked `out/compare_kitchen.mp4`): the default for H3 from now on. More Tea? remade in H3 in its run (2026-12-09, the user chose take 2 A): take 1 = the H3 test take with its repeated "More tea?" replaced by room sound, take 2 A trimmed at H3's own cut (frame 12) so it is one clean cut to the bag; final 22.7 s. Backup of the LTX version `scratch/film/moretea_h3/backup/`, script `install.py`, side-by-side `scratch/film/moretea_h3/compare_old_new.mp4`. Waiting for the user's verdict. More Tea? is already uploaded: the H3 version is not for re-upload (memory no-duplicate-uploads).

- **Film voices for H3** (2026-12-10, committed fa01e48, storyboard restarted): H3 speaks a character's lines in
  their stored film voice (`cast/<id>_filmvoice.wav`, `shorts voiceprint`, SETUP "Film voices"). Test
  `scratch/film/h3voice/` (the user: "very close"). The doctor's voice is in the GRAVITY and Fascinating casts.
  Open: Grog, Ugg and Betty have only one or two short lines per film and may sound different across films; the
  user is to pick (`scratch/film/voiceprints/listen_who_is_who.wav`), then make 7 s+ samples (LTX/H3 lines from
  their keyframe, as for the doctor) before the three Cavemen runs are approved.

## Waiting for the user

- **Narrated classic book, long-form** (2026-12-18, the user's idea after seeing hour-long AI channels): The War of
  the Worlds (Wells 1898, public domain in UA/EU/US), 16:9, picture + readable text, picture swaps side at every new
  picture (fade between pages). Layout decided: picture full page, the text in a dimmed soft pool
  (`scratch/book/round2/pool_dark_left.png`), font DM Serif Display (no italics), ~14 words on screen, the phrase
  being read bright + gold underline, upcoming words dimmer; contrast measured (>= 7:1 / 4.5:1), the dimming adapts per
  picture. Mock-ups: `scratch/book/` (`variants/` = 24 fonts/blends, `round2.py`). "May change later" (the user).
  Channel: **Night Library** (new, 2026-12-18), **verified** the same day (no 15-min cap, custom thumbnails): every
  chapter is now one whole video, 27 videos of 6-38 min at 145 wpm (the cuts below are no longer needed). `scratch/book/wotw/split.py`
  (text: Gutenberg #36 in `wotw/src/`) -> `parts.json`: one chapter = one video (the user), a chapter over the limit cut
  at paragraph breaks into even parts: 42 videos at 145 wpm, 40 at 160 (chapter I fits whole from ~165 wpm); re-run with the real wpm once the
  narrator voice is chosen (the Shorts narrator reads 185-210 wpm). Channel art: `scratch/book/channel/`
  (`logo.png` 800x800, `banner.png` 2560x1440, `channel_art.py`). Title cards: `scratch/book/titles/` (6 designs,
  waiting for the user's pick). Later, when verified: one full-book video from
  the parts. Voice (2026-12-18/19): the user picked the film narrator cloned from a slowly spoken Kokoro am_onyx
  sample (`scratch/book/voices2/ref_am_onyx_0.8.wav`, Chatterbox exaggeration 0.35 cfg 0.3), time-stretched with
  rubberband to 132-135 wpm (129 was too slow), 0.8 s between sentences, 1.6 s between paragraphs; numbers as words.
  The user heard the middle turn "a little metallic" (an 18 s sentence): A/B with long sentences cut into phrases
  (`scratch/book/voices3.py`): the user disliked both, and noticed George cloned from the slow sample (127 wpm,
  `voices2/george_slowref.wav`, no stretch) has no metallic sound: the rubberband stretch is the likely cause.
  Next (2026-12-19): no stretching; the film narrator cloned from an even slower am_onyx sample (~0.65-0.7) to reach
  ~130 wpm on its own, on a page next to George slowref; the user picks.
  Review pages for scratch files: `scratch/pages/make_page.py` (opens in the browser).
  Next: a short moving demo (voice, words filling in, page swap), then chapter I when the box is on.

- **Wrong speaker in H3 takes** (2026-12-18; the first dog, the tax take 1: Ugg said Grog's "For what?"). The user
  wants a reliable fix in how we command the model (not detection) and a separate provider per model (no universal
  class with every model's rules). Research: H3 is trained on structured prompts (MiniMax runs a hosted rewriter,
  H3-Context-IR, first); its guide binds voices to people: `<Audio 1> is the voice-timbre reference for
  <Subject 1> (S1)`, lines as `<Subject 1> (S1) says: <d>[English] ...</d>`. We send LTX-style prose, and only the
  Ref2VA model takes reference audio while we feed voices to fl2va. Done: skill `.claude/skills/h3-prompts`
  (07c5f2d); the Ref2VA model (34 GB) being downloaded on the box by its Claude session over Remote Control (memory
  ai-box-remote-control). Test `scratch/film/h3speakers/test.py`: A = fl2va + current prompt, B = fl2va + official
  I2VA format, C = ref2va + official Ref2VA format, seeds 501/502, on the tax keyframe; A and B start when the fact
  renders end, C when the model is in. Then: a `film_h3` provider that writes the winning format (LTX keeps its own).
  The tax retake (16:13, `scratch/film/tax_fix2/take_retake.mp4`, now the run's final) failed the same way (the
  user): Ugg says "For what?", then "Roads" twice (once in Grog's voice) and a mumble. Don't upload the tax; redo it
  with the format that wins the test.

- **Storyboard** (2026-12-18, a50797f, server restarted): a take's early preview plays in the main player at the
  top (with Stop render while a storyboard render runs) until a newer final replaces it; the image prompt and
  Re-roll come right under the picture in each shot card. The user to try it.

- **Fact shorts again** (2026-12-18): the user says fact videos reach ~1.2k views more often than the films.
  `scratch/facts_go.sh` makes one per topic (the human body, cats, space, the deep ocean; style comic, next unused
  idea in `ideas/`) to the approve gate; log `scratch/facts_go.log`. First fact runs since 2026-11-18.
  All four at the approve gate 14:46. Fixed through the storyboard (narration re-voiced, images re-rolled; old
  images kept as candidates): `runs/2026-12-18_125442_the-silent-killer-in-your-throat` ("The Reflex That Can Crack
  Your Ribs", score 8, scene 4's vomit picture re-rolled to a man coughing at dinner);
  `runs/2026-12-18_134847_why-cats-have-6-toes` (score 6 / hook 4; the wrong "unlike humans" line reworded, scenes 1
  and 7 re-rolled, klein can't count toes); `runs/2026-12-18_140555_jupiters-moon-is-warmer-than-earth` (Europa;
  4 wrong claims: lines 2, 4-8 reworded, scene 3 showed Earth: re-rolled); `runs/2026-12-18_142518_aliens-are-already-here`
  (score 5: anglerfish + vampire squid jumbled, the last line cut off mid-sentence, ordinary fish and squid
  pictures): I suggest rejecting it.

- **H3 films on their way to the approve gate** (2026-12-09, style profile `h3`, rendered with MiniMax H3 once
  approved). Publishable since 2026-12-11: the user got a licence exemption, provided the video is marked as AI content and as powered by MiniMax H3 (YouTube draft adds YOUTUBE_H3_NOTE, SETUP/YOUTUBE_RULES).
  - GRAVITY STILL WORKS rebuilt from the user's v2 script (`scratch/film/quick_batch1/backup/gravity2_v2/film.json`:
    walks backwards, falls out of the window, Betty runs to it, "Gravity still works." from below), one 12 s take,
    the doctor and Betty from Fascinating: `runs/20261209_gravity-still-works`.
    v2 rendered (H3, 2026-12-10): he walks back and falls out, "I'm alright!" / "I guess gravity still works!".
    The user picked the fall at 3x (4.5-5.8 s sped up in the final); "I'm alright!" in the doctor's voice: VC and IndexTTS
    clones from his one word "Fascinating." didn't sound like him; LTX shouting the line from Fascinating's doctor
    keyframe did (the user picked seed 222, "from far below": thinner, -9 dB, light echo;
    `scratch/film/gravity_h3/v2/voice/ltx/`, backup `v2/backup_before_shout/`). Final 13.7 s in the run (made by hand: a
    re-assemble undoes the 3x; the steps and files are in `scratch/film/gravity_h3/v2/`). Waiting for the verdict.
  - The Cavemen, the user's picks: the first dog (`runs/20261209_the-cavemen-the-first-dog`),
    the dentist (`runs/20261209_the-cavemen-the-dentist`), the first haircut
    (`runs/20261209_the-cavemen-the-first-haircut`; risk: the bald side must appear when he turns
    his head, H3 doesn't conjure what the first frame hides). The haircut was approved and rendering in H3 on
    2026-12-10; the laptop restarted mid-render, resumed 19:34 (`scratch/haircut_resume.log`). Haircut and first dog rendered, but Ugg had no film voice
    (H3 invented one): the user picked H3 take 22, `cast/ugg_filmvoice.wav` (10.2 s, his First Wheel line + 
    `scratch/film/voiceprints/ugg_h3_22.wav`) now in all three Cavemen runs; re-rendered 2026-12-11 with Ugg's voice: the user
    accepted the haircut and the dentist. The first dog: Grog moved his lips with Ugg's "Good boy." (both were "the
    man on the left/right"); cast `who` added (880fbfa: "the big black-haired man" / "the small red-haired man", set
    in all three runs), shot 4 "jaw still", retake 16:03 (`scratch/firstdog_lips.log`, backup
    `scratch/film/firstdog_lips/`); done 16:24 on the first try (12.4 s, "Fetch! Good boy.", no cuts): Grog's jaw stays clamped on the
    stick, Ugg's mouth moves. It has the hook caption (its film.json hook). The user confirmed it (2026-12-11): all three Cavemen
    films accepted All three finals now carry the hook caption (haircut and dentist re-assembled
    2026-12-11; before-hook finals in `scratch/film/hook/backup_before_hook/`): the user tries it out on these. Scripts: `scratch/film/cavemen3.py`. 10-11 s each,
    ending on the punchline (the length check warns under 12 s: deliberate).

- **Hook caption** (2026-12-11, committed 856f6ae, storyboard restarted): the script's 3-5 word `hook` big and
  yellow over the first ~2 s (`FILM_HOOK*`, SETUP "Hook caption", storyboard panel *Hook caption*). Tried on the
  Cavemen films: hooks set in their film.json ("Caveman barber", "Stone age dog training", "Stone age dentist"),
  versions in `scratch/film/hook/` (`compare_haircut.mp4` = now vs with hook); the three Cavemen finals have it.
  The user will try it out (verdict on colour, font, words, how long, and on retention after upload).
- **Deployed to YouTube / TikTok** (2026-12-11, 4f77724, storyboard restarted): checkboxes on a run's page, a second
  status in the list ("Not deployed", "Deployed to YT", "Deployed to TT"), `published.json` per run. Nothing is ticked
  yet: the user ticks the uploaded ones.
- **Run folders renamed to titles** (2026-12-11, f9f1ada): all runs renamed (`runs/.renamed.json` maps old names,
  old paths still open; history backup `scratch/rename/scripts.json.bak`). New films are renamed after the script.
- **Walt's son: "Do It Again, Dad!"** (2026-12-12, the user's idea, a seamless loop): `runs/20261212_do-it-again-dad`,
  script `scratch/film/walts_son.py` (hand-written, one H3 take of ~14.6 s, style h3). Walt in dark welding goggles
  all film (portrait `scratch/friend/portraits/garden_like_82.png`, never in git), the kid (Bobby, propeller beanie,
  child voice) runs in laughing "Dad, do it again! Do it again!", Walt's long sigh lifts him off, "Daaaaaad!", Walt
  welds on in the opening pose. No hook caption (it would break the loop). Child safety: the kid laughs, never hurt
  (upload: kids appear = yes, made for kids = no, AI label). After render: make the seam by hand (trim where Walt is
  back in pose, blend the last ~0.3 s into the first frame, sound through the seam; check the music at the seam).
  Keyframe seed 202. Take 1 rendered 17:22 (backup `scratch/film/walts_son/take1/`): the user: the inhale shows,
  the blow doesn't; propeller 1/3 smaller and colourful. Take 2 (17:36, `scratch/dad_retake.log`): a clear O-lipped
  blow with the gust flattening the grass and flapping the sheets, propeller hand-sized with red/yellow/blue blades
  (`walts_son.py sync`). Take 1 also had a blue glow on the weld at the end (check take 2); "Daaaaaad!" started
  before the lift-off. Takes 2-5 (more detail on the blow, propeller, light-brown hair) all had H3 cuts and were stopped;
  take 6 (hand-written locked-off timed prompt, `scratch/film/walts_son_take.py`) still cuts at 1.9 s in all 3 tries
  (wide -> medium two-shot) and at 13.1/13.4 s (back to Walt welding), but the blow (puffed cheeks) and the laughing
  lift-off read; final 21:03 (15.4 s). The user (2026-12-12): end and start don't match, the loop is broken; parked, no more time on it. Files kept as they are. Uploaded anyway: 9 views after one day (2026-12-13), 80% engagement, 66% from notifications; no new views by 12-15 (buried). Lesson: no kids on screen. Wind symbol
  design agreed (`scratch/film/walts_son/wind.py gust`), not yet placed on a final take; loop seam not made yet.
- **Cavemen batch 2** (2026-12-17, for upload 12-18; the user picked from 10 pitches): the first tax ("Roads."),
  the first selfie ("Delete."), the first alarm clock ("Five more winters."), the first mirror ("He started it."), and the user's own first kitten (Grog: "It purrs! And warm!",
  then a sabre-toothed cat hisses, Ugg: "I found his mother."; two takes).
  Script `scratch/film/cavemen4.py` (hand-written, one H3 take of 9-12 s each, hook caption each, Grog/Ugg cast with
  film voices from the Dentist). Runs `runs/20261217_the-cavemen-the-first-{tax,selfie,alarm-clock,mirror,kitten}` at
  stage script. Next, with the box on: `scratch/film/cavemen4_go.sh` brings all five to the approve gate; the user
  approves. All five at the approve gate (2026-12-17 16:00); keyframes checked; the tax and the mirror re-made
  (`scratch/film/cavemen4_keys_fix1.py`, seed 313: two fish in Grog's hands; Grog on all fours over the puddle with
  his face reflected). Risk: the mirror's splash. The user approved all five (12-17); rendered: selfie 11.1 s (the user: "good"; heard
  "Ah, it's you. Delete."), alarm clock 11.8 s, mirror 9.7 s (small splash, he isn't soaked), kitten 14.7 s (cut at
  7.5 s between its two takes, as planned; the user: fine, then asked for a loud purr and Ugg wetting himself in
  fear: take 2 re-made 17:59, then again (the user: pee started with the hiss and was far too strong): v2 thin trickle came from the cat's mouth (the user), v3 from Ugg but red like blood
  (kept in `scratch/film/kitten_pee/take_v3_red/`, never use), v4 (water wording): came from his chest, a gush (the user); v5 (19:13, now in the
  final with the purr, `scratch/film/kitten_pee/take_v5.mp4`): he walks toward the camera with stiff steps leaving a trail
  of small wet spots, the cat roars behind him; waiting for the user (v1 in `scratch/film/kitten_pee/take_v1/`); `scratch/film/kitten_purr/mix.sh` re-assembles + purr, purr made in code `scratch/film/kitten_purr/purr.py`, mixed in by
  hand (`final_purr.mp4` = the run's final; a re-assemble or re-approve drops the purr; old final in
  `scratch/film/kitten_pee/backup/`; the run shows approve 'waiting' after the prompt edit)); no cuts inside takes. The kitten: the user "acceptable!" (12-18, v5 + purr); its stages set done by hand (manifest backup
  `scratch/film/kitten_purr/manifest_before_status.json`); don't re-approve it (the purr would be lost). The tax: stopped by the
  user; their notes (12-18): Grog held both arms up all film, and two fish didn't read as a tax (Ugg seemed to have
  his own fish). Remade by `scratch/film/cavemen4_tax_fix2.py`: one big roasted fish in Grog's lap, Ugg breaks it in
  two and keeps the tail half, Grog's arms go up only at "For what?"; keyframe seed 412 copied to all shots; old
  preview `scratch/film/tax_fix2/old_preview_two_fish.mp4`. The user approved it; rendered 13:00-13:40 (3 H3
  takes): take 1 flagged for "burned-in text" (none seen: false alarm), take 2 cut at 3.0 s and was kept, take 3
  flagged again. I installed take 1 instead (`scratch/film/tax_fix2/install_take1.py`, trimmed at 11.3 s: after
  "Roads!" it mumbled "Slack to lidars..."): final 11.5 s, no cuts, "What? Tax. For what? Aargh! Roads.". Ugg takes
  the whole fish (not half), Grog sits with the empty stick; arms low, one rage throw. Take 2's final in
  `scratch/film/tax_fix2/final_take2.mp4`. Waiting for the user's verdict.
- **The Cavemen: the first car** (2026-12-11, the user's idea "The wheel, part 2"): `runs/20261211_the-cavemen-the-first-car`,
  v1 script `scratch/film/cavemen_car.py`; v2 by the user's notes `scratch/film/car_v2.py`. The boar was dropped
  (klein put it beside the car); the user's sail is in. After "Does it drive?" the near front wheel drops off and
  rolls away (shot 2, 4.5 s), then "Yes. It drives me crazy." **Wheels** (the user: the far front wheel at 90 degrees
  to the near one, "happens very often"; side-only views rejected): tested 2026-12-12 in angled views. B (the axles
  described in words) was mixed; **D works: the prop picture made at the shot's own angle** (text only, `CAR_ANGLED`,
  picked by eye for parallel wheels), klein copies its geometry. `cast/car.png` = `anglesail_93.png` (angled cart with
  mast and hide sail), keyframe `key_9404`; `scratch/film/car_v2/compare_wheels.png` = before / B / D. Old cars and
  sails in `cast/candidates/` (`car_sail_61_wrong_wheels.png`), keyframes `images/candidates/scene_01_v2..v5_*`.
  3 references (grog, ugg, cart; klein's limit 2): a storyboard reroll of shot 1 fails unless
  `IMAGE_KLEIN_MAX_REFS=3`. Approved by the user, rendered in H3 2026-12-12 (final 12.3 s, "Does it drive? / Yes. It
  drives me crazy.", no cuts): the user: "perfect!". Done; move to the diary when uploaded.
- **AI box shutdown from the laptop** (2026-12-12): `comfy_nodes/shorts_power` installed on the box, `shorts box off`
  tested: the box went off ~60 s later. Wake-on-LAN works (magic packet from the laptop, 2026-12-12); ComfyUI does
  not start on boot and stays manual (the box is mainly a gaming PC, the user). `shorts box on` wakes it (BOX_MAC). `shorts box cancel` not tried yet.
- **Upload rules** (2026-12-09): `docs/YOUTUBE_RULES.md`, titles/descriptions/hashtags for new uploads (old videos
  stay as they are). Series: "The cavemen" playlist exists (the user, 2026-12-09), channel description set; other series names
  still open (proposed: Robot Butler, The Lab, Take Me To Your Leader).
  Storyboard **YouTube panel** (2026-12-09, server restarted): title + description drafted from the script by the
  rules, checked on save, copy buttons; edits in `runs/<run>/youtube.json`; `shorts upload` uses them. Waiting for
  the user to try it on the next upload.

- **A friend's cameo** (2026-12-08; portraits look like him now: klein with both his photos and his beard described
  as it is, he faces us in every shot; Walt is `own_voice`).
  Boat `runs/20261208_the-boat-in-the-living-room`: rendered with the user's go (final.mp4, 16.8 s;
  lines right, his hands checked by me). Office movie `scratch/office/office_20261208_boat_final.mp4` (script to render).
  Welder remade as a solo film by the user's script: `runs/20261208_grandpas-welder`
  (LLM version in `film_llm.json`; portrait `scratch/friend/portraits/welder_like_82.png`; prop WELDER, the old machine).
  Rendered after the user approved (final 20 s). Fixed 2026-12-09: scene 2's "scratches his head under his cap" made
  LTX take the cap off: now "scratches his temple with one finger" (`shorts retake --scene 2`); LTX ad-libbed
  "It's done." before his first line: muted the first 0.6 s of the voice (backup `scratch/film/welder_itsdone/`).
  Open: he says his lines facing the camera (keyframes face us for likeness). Waiting for the user's verdict.
- **Office video sounds** (2026-12-09, committed): typing, pencil, projector, scissors, muffled talk, the voice booth
  on fast-forward; workers sit at their desks while they work (2 s at least); the editor brings the film can to the
  director. Shown in `scratch/office/office_20261208_boat_final.mp4` (journal copy has the final handoff added by hand,
  it was recorded before the event existed). Waiting for the user's verdict on the sound balance.
- **Office movies** (FullHD, the composer's score heard; the title plate names the films):
  `scratch/office/office_20261208_friend_films.mp4` (both first films) and
  `scratch/office/office_20261208_boat_remake.mp4` (the remake). Journals: copies of
  `runs/.office/journal-20261208-2012.jsonl` with the premises replaced by the titles (a run made by `shorts film`
  is shown by its premise until the script is written). The recorder keeps running.
- Proposed: quick-gag rules (known premise, readable silent in 2 s, big visible payoff) into film_system.txt.
- The First Wheel (uploaded 2026-12-08 evening; 2026-12-09): 105 views, 47% engagement, most in the first 2 hours, then flat; 96% Shorts feed, average view 13 s of 13.1 s: the loss is the first-second swipe.
- The Cavemen: The First Car (2026-12-18): 177 views, 33% engagement.
- The Cavemen: The Dentist (2026-12-15): 219 views in 2 days, 53% engagement, with the hook caption.
- Grandpa's Welder (2026-12-12): 232 views (most on the channel after The First Wheel's wave), 50% stayed, average view 0:19 of 22.8 s: the friend cameo holds viewers like the gags.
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
