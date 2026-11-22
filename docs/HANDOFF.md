# Handoff: where work stands

Updated 2026-11-22. Update this file at the end of a working session. Facts that don't change belong in `AGENTS.md`.

## Published

- **THEY CAME FROM THE SAND!** (giant ant trailer):
  `runs/2026-11-21_151941_a-giant-ant-attacks-a-small-desert-town-at-first/They-Came-From-The-Sand.mp4`.
  The user scheduled it on YouTube themselves (premiere 2 AM EET = 7 PM US Eastern) with the "altered or synthetic
  content" flag set. The uploaded file is probably the 13:03 mix. The louder-effects mix the user liked later is
  `scratch/film/trailer_G_louder_effects.mp4` (its levels are now the `.env` defaults). Ask how it performed.

## In progress: THE MOTHMAN trailer

Run: `runs/2026-11-22_141103_the-mothman-myth-or-true-1966-a-small-river-town` (technicolor, custom promo
"The Mothman... Check your theater today!"). The storyboard state is **draft**: the user is still editing it on the
storyboard page. They have **not approved** it yet, so don't approve it yourself.

- Cast: reporter (man_young), local (man_deep), witness (woman, old), photographer Ruth Dalton (woman, added on
  request: "two journalists talking to each other in the forest"). Shots 2, 4 and 6 are two-shots.
- Shot 7: the user re-rolled the Mothman figure and edited prompts themselves. Don't overwrite their prompts.
- Done 2026-11-22 evening: shot 1 line fixed ("It's an owl, for sure. [soft] Don't be ridiculous."), title/tag typo
  MOHTHMAN fixed, shot 8 accent "summer" -> "Mothman". `[pause N]` in character lines is now a silent beat in the
  LTX prompt (commit 4b870f4). Backup of the run files before these edits: `scratch/film/mothman_backup/`.
- Raised with the user, not changed: shot 5 keyframe shows the wings spread wide and the body in plain view (prompt
  says closed wings, half hidden by bushes); shots 2 and 4 keyframes have the speaker's mouth open.
- Approved and rendered 2026-11-22 20:05; fixed and re-assembled 20:11: `final.mp4` in the run (not uploaded).
  Shot 3's narrator take said "until it returned" twice (re-recorded; `voice.match` now penalises extra words).
  Clip 3 wiped to unrelated footage at 4.1 s: kept the first 4 s slowed to 5.3 s (original clip and first render in
  `scratch/film/mothman_render1/`). Waiting for the user's verdict: shot 2's pause came out ~3 s; shots 4 and 6 end
  with the camera drifting to empty forest.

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
