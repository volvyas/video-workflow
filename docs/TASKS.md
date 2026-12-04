# Tasks

Status: ✅ done · 🔄 in progress · ⬜ todo

Each task ends in something runnable or testable. Tasks are in dependency order.

| #  | Task | Status | Done when |
|----|------|--------|-----------|
| 1  | **Scaffold & core**: pyproject, config loader, provider base classes, registry (incl. external `module:Class`), data models, run folder + manifest | ✅ | Unit tests for config/registry pass |
| 2  | **LLM providers**: `claude`, `ollama`, `openai_compat`, `mock` behind `generate_json` | ✅ ¹ | Mock tested; real providers smoke-testable with `shorts llm-test` |
| 3  | **Ideas & Script stages**: editable prompt templates, idea pool with dedupe, script with scenes | ✅ | `shorts ideas --topic …` and `shorts script` produce valid JSON |
| 4  | **TTS**: `f5` (voice cloning) and `mock`; per-scene synthesis and concatenation | ✅ ² | `voice` stage writes per-scene WAVs + `voice.wav` |
| 5  | **Alignment & captions**: `faster_whisper`, `proportional`; ASS generator with word-by-word highlight | ✅ ² | `captions.ass` renders correctly with mock audio |
| 6  | **ComfyUI client & templates**: queue/poll/download/upload/free; placeholder substitution; `comfy inspect` / `comfy mark` commands | ✅ ² | Template unit tests pass; client works against a live ComfyUI |
| 7  | **Images**: `comfyui` and `mock` image providers | ✅ ² | `images` stage produces PNGs |
| 8  | **Motion Mode A**: `kenburns` (Pillow-rendered smooth pan/zoom → ffmpeg) | ✅ | Clip per scene with the requested duration |
| 9  | **Motion Mode B**: `comfyui_i2v` (Wan 2.2 / LTX workflow), fallback provider, `MOTION_SCENES` policy | ✅ ² | Failing scenes fall back to Ken Burns; logged in manifest |
| 10 | **Assembly**: normalize clips, fit to scene length, concat, voice + ducked music, burn captions | ✅ | `final.mp4` 1080×1920 from the mock pipeline |
| 11 | **Pipeline & CLI**: batch stage-by-stage orchestration, unload between stages, resume/`--force`, `redo` single scene | ✅ | `shorts make --topic … --count 2` with mock providers end to end |
| 12 | **YouTube uploader**: OAuth flow, upload with metadata, privacy/schedule, synthetic-content flag | 🔄 ² | `shorts upload <run>` works with a real channel |
| 15 | **ComfyUI TTS provider**: `TTS_PROVIDER=comfyui`, generic workflow with `{{text}}`/`{{ref_audio}}`/`{{ref_text}}`, starter workflow for ComfyUI-F5-TTS | ✅ ² | Simulated-ComfyUI test passes; real node run on the GPU box |
| 16 | **Licenses**: LICENSES.md, `license_note` warnings in `shorts check`, Kokoro provider (Apache-2.0); Chatterbox via ComfyUI (pip pins torch 2.6 → no RTX 50xx) | ✅ | Kokoro verified on real GPU |
| 17 | **Quality gates**: `review` stage (web-search fact-check + critique + revision rounds, `accept`), image QA with re-rolls, vision input for all LLM providers | ✅ ¹ | Mock e2e tests pass; live Claude run pending |
| 18 | **Retention**: loop ending + pattern-interrupt rules, per-video `visual_style`, SFX on cuts | ✅ | Mock e2e tests pass |
| 19 | **Local LLM default** (2026-11-17): openai_compat → Qwen3.8-Flash-Next via llama.cpp/llama-swap, unload hook, `extra_body`; search providers (ddgs, searxng) + local fact-check research; image QA as batch rounds to limit model swaps | ✅ ² | Mock tests + live DDG search pass; run against your LLM server pending |
| 20 | **Script history** (2026-11-17): `history/scripts.json` with statuses draft / auto_rejected / rejected / created / uploaded / popular; repeat check via new `similarity` provider kind (`llm`, `embeddings`, `lexical`) for new ideas, before and after the script; history fed into the ideas prompt; `shorts history list/show/mark/similar/sync` | ✅ | 10 tests; live `llm` check against Qwen: paraphrased repeat 1.0, same subject 0.4–0.5, unrelated 0 |
| 21 | **Style profiles** (2026-11-17): `styles/*.env` (cinematic, comic, cartoon, animated3d), `STYLE_PROFILE` / `--style`, profile recorded per run, fixed channel style in the script prompt (`STYLE_GUIDE`), `CAPTION_BOLD`, `shorts styles` | ✅ | 6 tests; style grid + comic motion test on the AI box; fonts render |
| 22 | **Generated music** (2026-11-18): `music` provider kind (`comfyui` ACE-Step workflow, `folder`, `none`), `music` stage after `align`, `music` brief in the script schema; prompt fixes: concrete subject + detailed setting, comic = single full-bleed panel | ✅ | 5 tests; live ACE-Step run pending |
| 23 | **Storyboard approval** (2026-11-18): `approve` stage before motion (`STORYBOARD_APPROVAL`), `shorts storyboard` web page (stdlib server + one HTML page): re-roll/pick images, AI-motion/still per scene, regenerate music, animatic preview, approve & render, reject; `shorts approve/reject` | ✅ | 6 tests incl. the HTTP API |
| 24 | **Storyboard round 2** (2026-11-18): edit narration per scene (re-voice one scene, re-align, refit music), re-check facts, `IMAGE_CANDIDATES`, idea premise fact-check (`IDEAS_FACT_CHECK`, `premise.json`, `FalsePremise`), music tag dedupe, SFX spec | ✅ | 8 tests |
| 25 | **Search without servers** (2026-11-18): `wikipedia` provider (MediaWiki API), `multi` (merge + block content farms + relevance/reliability ranking), search cache, search stats per fact-check round with storyboard warning, judge told when search failed | ✅ | 6 tests; live Wikipedia + ddgs |
| 26 | **Sound effects aligned** (2026-11-18): each effect's loudest moment lands on the cut (`SFX_ALIGN=peak`), effects leveled to `SFX_LEVEL_DB`; false-premise ideas scripted from the correction (`IDEAS_FALSE_PREMISE`) | ✅ | 4 + 3 tests; real whoosh on the cats video |
| 27 | **Targeted claim fix** (2026-11-19): flagged claims in a decent script are fixed scene by scene (`REVIEW_FIX_MODE`, `REVIEW_FIX_MIN_SCORE`) | ✅ | 3 tests; mapping checked on 24 real review rounds |
| 28 | **Parallax motion** (2026-11-19): `MOTION_SECONDARY=parallax`, BiRefNet cut-out in ComfyUI + LaMa fill on the laptop, Ken Burns fallback without a clear subject, storyboard choice | ✅ | 4 tests; live on 6 scenes (4 parallax, 2 fallback), 1.3 GB peak |
| 29 | **Parallax round 2** (2026-11-19): punch-in on the narration's accent word (`Scene.accent`, word timings), drifting motes layer, big subjects (50–85%) push in gently instead of falling back | ✅ | 2 tests; live: 5 of 6 scenes parallax |
| 30 | **Films** (2026-11-20): `shorts film` with trailer / story / dialogue formats, cast stage (portraits + voice samples), per-character voices with effects, FLUX.2 klein reference shots (max 2 characters), LTX with sound, era grade | ✅ mock e2e; live run in progress | 9 tests |
| 31 | Film lip sync (official LTX-2.3 image+audio template), aged-print grade, practical effects only | ✅ | live: 54 s per dialogue shot |
| 32 | **Films round 3** (2026-11-20): arched title, promo ending, thriller tone and fear score, stable-pose keyframes, talking dialogue shots (LTX speaks the line, Chatterbox VC to the cast voice), subtitle fixes, scenes with settings, multishot + cut splitting, `comfy pull-ltx` | ✅ (multishot waits for LTX-2.5) | mock + live |
| 33 | **Films round 4** (2026-11-20/21): LTX-2.5 (`comfy pull-ltx`, INT8 models), retakes on burned-in text / fade to black / no motion (`textcheck`), background motion, stings, line leveling + whole-bed ducking, promo pause + flying title cards, trailers that tease (4+ character lines, no ending) | ✅ | live: ant trailers |
| 34 | **Films round 5** (2026-11-22): closed-mouth dialogue keyframes + action after the line, two-person talking shots (listener silent), editable motion prompts and a Cast panel in the storyboard, delivery marks (`[pause N] [loud] [soft] [slow] [joy] [fear]`), transcription check with re-record, women keep LTX's voice, fixed-gain loudness + natural shot-sound levels, custom `--promo`, mandatory two-shot in trailers | ✅ | 145 tests; THEY CAME FROM THE SAND! published |
| 35 | **Emotional narrator** (2026-11-22): IndexTTS-2.5 emotion vectors / Step Audio EditX paralinguistics via TTS Audio Suite | 🔄 | user picked joy = chuckle, fear = whisper (`docs/history/`) |
| 13 | **Real-hardware bring-up** on the 5070 Ti: install F5/ComfyUI models, export real workflows, tune defaults | ⬜ | First real Short produced |
| 14 | **Evaluation helpers**: `--env-file` A/B runs, per-run cost/time report in manifest | ⬜ | `shorts report` compares runs |

¹ Claude provider verified offline (request shape accepted by the SDK, response parsing). Ollama / OpenAI-compatible
  are not yet run against a live server. First live checks: `shorts llm-test`.
² Code complete, but needs the GPU machine / real services for verification (task 13): F5-TTS, faster-whisper,
  ComfyUI client + the starter workflows `image_*.json` / `i2v_wan22.json`, YouTube OAuth.

Verified on the dev laptop with mock providers: `make` for 2 videos end to end (1080×1920, 30 fps, 48 kHz AAC, burned
captions, ducked music), motion fallback, `redo` of one scene, `resume --force`, `status`. 20 unit tests pass.

## Bring-up log

**2026-11-17: first real run (AI box <ai-box-ip>, laptop orchestrator)**
- LLM: llama-server b11370, Qwen3.8-Flash-Next **UD-IQ1_S** (72.5 GB, 1.56 bpw), ctx 32768, no vision (`--mmproj` not loaded).
  Speed ~9 tok/s generation, ~100–130 tok/s prompt. Thinking on burns 1500+ tokens per call → **off by default**.
- Full run with real LLM + DuckDuckGo search + Kokoro + faster-whisper (laptop GPU), mock images, Ken Burns: ✅ `final.mp4`.
  Timing: ideas 1 min, script 1.5 min, review 2 rounds ≈ 7 min, everything after the LLM stages ≈ 40 s.
- The fact-check worked: round 1 caught a false hook claim and a wrong number (fixed using a PNAS source), round 2 scored 8/10.
- Bugs found and fixed: `strict_schema` dropped fields named `title`; faster-whisper + PyAV 19 decode error;
  ctranslate2 couldn't find cuBLAS (now preloaded from torch's wheels, CPU fallback); narration too short (55 words for 40 s)
  → word-range enforcement.
- Review redesign after real runs: the reviewer only judges; rewrites go through the script writer with corrections,
  sources and length enforcement. Length is now requested as structure (8 scenes × 10–16 words for 40 s) → first draft
  92 words in range on the first try. Remaining quality limit: the IQ1_S model's factual accuracy in rewrites
  (see RECOMMENDATIONS 8a–8c). The quality gate stopped the bad script as intended.
- Open: ComfyUI not installed yet; load `--mmproj` to enable the image check; F5 voice clip not recorded (Kokoro meanwhile).

## Next up (task 13: bring-up on the 5070 Ti)
1. `uv sync --extra claude --extra f5 --extra whisper`, `cp .env.example .env`, add API key → `shorts llm-test`
2. Record the reference voice → `shorts check`
3. Download Flux + Wan 2.2 files (SETUP §6) → `shorts comfy test-image …`, `shorts comfy test-motion …`
4. `shorts make "<topic>" -n 1 --until script`, review, `shorts resume`
5. Tune: STYLE_PROMPT, caption look, MOTION_SCENES, TTS speed

## Notes / decisions log

- Python 3.12, `uv`. Heavy dependencies (torch via f5-tts, faster-whisper) are optional extras, so the orchestrator
  installs on a machine without a GPU.
- Claude default model `claude-opus-5-5` with server-side refusal fallback (`fallbacks: "default"`) enabled; set
  `CLAUDE_FALLBACKS=off` to disable.
- TTS runs per scene: scene audio length drives visual timing.
- Ken Burns renders frames with Pillow (sub-pixel smooth) instead of ffmpeg `zoompan` (which jitters).
  ~2.5 s per second of video at 1080×1920 with bicubic on the laptop CPU; `MOTION_KENBURNS_RESAMPLE=bilinear` halves it.
- Provider env prefixes start with the kind (`LLM_CLAUDE_`, `TTS_F5_`, …) so they never clash with other tools' variables.
- torch is pulled from the CUDA 12.8 index (pyproject `tool.uv.sources`) for RTX 50xx support.
- Starter ComfyUI workflows are hand-written API JSON based on the official templates. If ComfyUI rejects one,
  load the official template, Export (API), and run `shorts comfy mark` (SETUP §6.4).
