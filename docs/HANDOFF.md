# Handoff: where work stands

Updated 2026-11-22. Update this file at the end of a working session. Facts that don't change belong in `AGENTS.md`.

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

## New: four urban-legend trailers (at the approve gate, 2026-11-23)

From the user's urban-legend ideas (`NEXT-IDEAS.md`). The LLM scripts had generic names, "No signs or text" in every
picture prompt, glowing eyes and few two-shots, so all four were **rewritten by hand**
(`scratch/film/rewrite_legends.py`; the LLM versions are in `scratch/film/legends_script1/`). Each has a two-shot, 60-63
words, and passes `problems()`. Cast, voices, music and keyframes are done. Keyframes were checked on contact sheets,
and bad ones were re-made (the old ones are candidates on the storyboard). **The user edits and approves them one by
one.**
- **ROW THIRTEEN** `runs/20261123_row-thirteen-…` (Bobby and Judy at a drive-in): shot 5 re-made (two Bobbys), the
  figure behind him is fairly clear rather than a silhouette; shot 6 re-made (their car).
- **THE WINDOW AT HALLORAN'S** `runs/20261123_the-window-at-hallorans-…` (Walter the window-dresser, Dottie): shot 6
  (the reveal: a mannequin of Walter) re-made; it has a garbled store sign at the top edge.
- **THE GIRL ON ROUTE 9** `runs/20261123_the-girl-on-route-9-…` (Harold, Mary, Mrs. Pruitt): shots 4, 5 and 7
  re-made; shot 7 has no characters, so the far girl doesn't come out twice.
- **THE BLUE STREETCAR** `runs/20261123_the-blue-streetcar-…` (Tom and Jane): shot 6 re-made (Jane was inside the
  streetcar).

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
