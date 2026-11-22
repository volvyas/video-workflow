# Handoff: where work stands

Updated 2026-11-22. Update this file at the end of a working session. Facts that don't change belong in `AGENTS.md`.

## Published

- **THEY CAME FROM THE SAND!** (giant ant trailer):
  `runs/2026-11-21_151941_a-giant-ant-attacks-a-small-desert-town-at-first/They-Came-From-The-Sand.mp4`.
  The user scheduled it on YouTube themselves (premiere 2 AM EET = 7 PM US Eastern) with the "altered or synthetic
  content" flag set. The uploaded file is probably the 13:03 mix. The louder-effects mix the user liked later is
  `scratch/film/trailer_G_louder_effects.mp4` (its levels are now the `.env` defaults). Ask how it performed.

## Done: THE MOTHMAN trailer

`runs/2026-11-22_141103_the-mothman-myth-or-true-1966-a-small-river-town/Mothman.mp4` (the user renamed final.mp4;
they like it "for now"). Fixes made after the render: shot 3 narrator take repeated words (re-recorded), clip 3 cut to
unrelated footage at 4.1 s (first 4 s slowed to 5.3 s), promo cards moved to the lower third (FILM_PROMO_Y), shot 5
re-rolled by the user with a quiet sound prompt, stings now land by their attack (FILM_STING_ATTACK_DB). Backups:
`scratch/film/mothman_render1/`.

## In progress: three new trailers (all at the approve gate, not approved; AI box off until 2026-11-23)

The user reviews and approves them on the storyboard. Don't approve yourself. Renders happen 2026-11-23.

- **THE LAKE BENEATH** `runs/2026-11-22_205854_something-in-the-lake-a-1950s-fishing-town-where` (technicolor,
  9 shots). Reworked with the user: shot 6 is now townspeople coming back out of the lake (premise "swimmers come back
  different", not a monster); the swimmer has a "drowned man" portrait, no voice effect; new shot 3 (inserted with
  `storyboard.insert_shot`): off-screen Old Fisherman (voice am_michael sample) says "Miss, you're wasting your time
  here." while the reporter turns her head right; lines fixed for spelling and 1950s authenticity (the user asked
  for this check on every film). Backups: `scratch/film/lake_backup/`.
- **THE DEAD FREQUENCY** `runs/2026-11-22_211740_the-signal-a-radio-operator-at-a-remote-1950s-ar` (black and white,
  7 shots, only 50 words). Shot 3 moved indoors (scene number was wrong). To raise: shot 6 shows two Bigfoot-like
  monsters fully in the windows (re-roll as a glimpse); lines use the copied examples ("folks", "Did you see it with
  your own eyes?"); check texts for 1950s authenticity.
- **THEY NEVER BLINK** `runs/20261122_the-new-neighbours-a-perfect-1950s-family-moves` (technicolor, 7 shots, 51
  words; first run with the date-only folder name). Weak script, made before the copied-examples fix: generic lines,
  only the father of the "perfect family" is cast, a farmer in a suburb, the reporter has a British voice, the father
  has the `robot` voice effect (the user dislikes robotic voices), shot 4 shows the farmer twice (he looks at the
  father, who isn't in `characters`). Suggest regenerating the script tomorrow (AI box on) rather than patching.

New since this morning: `[pause N]` works in character lines; date-only film folders; backticks become apostrophes in
narration edits; script LLM told shots' scene = the place shown, and not to copy the example lines (`problems()`
flags copies).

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
