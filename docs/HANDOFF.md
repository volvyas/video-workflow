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
- Points to raise before rendering:
  - shot 1's line is "It's an owl, for sure.[soft] don`t be ridiculous". There's no space before `[soft]`, and the
    backtick should be an apostrophe ("don't").
  - shot 2 has `[pause 1.5]` in a character line. LTX speaks character lines, so `_clean`/`talk_prompt` drop
    `[pause]` there (only loud/soft/slow/joy/fear become acting directions). Tell the user, or add pause support to
    `talk_prompt` ("then, after a pause, …").
- When the user approves, it renders via the storyboard. Afterwards check every shot: motion, burned-in text, fades,
  the right speaker in two-shots, speech transcript, effects loud enough.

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
