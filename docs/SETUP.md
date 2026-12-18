# Setup guide

Target machine: **RTX 5070 Ti 16 GB, 64 GB RAM, Linux**, ComfyUI installed.
The orchestrator (`shorts`) can run on the same machine (simplest) or on another machine that reaches ComfyUI over
the LAN. F5-TTS and faster-whisper run *where the orchestrator runs*, so put it on the GPU machine.

> Check model names and sizes on Hugging Face when you download. This field moves fast; the files below
> were current when this guide was written. Any model that ComfyUI can run works, because the workflow file
> defines the model (see §5.4).

---

## 0. Two-machine layout (current)

| Machine | Runs | Address |
|---|---|---|
| **AI box** (Windows, RTX 5070 Ti 16 GB, 64 GB RAM) | llama.cpp `llama-server` (Qwen3.8-Flash-Next), ComfyUI | `<ai-box-ip>` (LLM `:8080`, ComfyUI `:8188`) |
| **Laptop** (Linux, RTX 3050 4 GB) | `shorts` orchestrator, Kokoro/F5 TTS, faster-whisper, FFmpeg assembly | — |

Windows notes for the AI box:
- Allow inbound connections (PowerShell as Administrator):
  ```powershell
  netsh advfirewall firewall add rule name="llama-server" dir=in action=allow protocol=TCP localport=8080
  netsh advfirewall firewall add rule name="ComfyUI" dir=in action=allow protocol=TCP localport=8188
  ```
- Servers must listen on the network, not only localhost: `--host 0.0.0.0` (llama-server), `--listen 0.0.0.0` (ComfyUI).
- Windows paths work in the commands below (`-m e:\llama\models\…gguf`). llama-swap has Windows builds too.

## 1. System prerequisites

```bash
nvidia-smi                       # driver ≥ 570 for RTX 50xx (Blackwell), CUDA 12.8+
sudo apt install ffmpeg          # optional: `uv sync --extra ffmpeg` bundles a static ffmpeg instead
curl -LsSf https://astral.sh/uv/install.sh | sh   # uv package manager
```

## 2. Install the project

```bash
cd video-workflow
uv sync --extra f5 --extra whisper --extra search --extra youtube   # or --extra kokoro instead of f5; --extra claude only if you use the paid API
cp .env.example .env
uv run pytest -q                 # offline tests
uv run shorts providers          # shows available + selected providers
```

The `f5` extra installs PyTorch from the CUDA 12.8 index (configured in `pyproject.toml`), which RTX 50xx cards need. Verify:

```bash
uv run python -c "import torch; print(torch.__version__, torch.cuda.get_device_name())"
```

**Dry run without any models:** `shorts -e .env.mock make "test" -n 1` with a `.env.mock` containing
`LLM_PROVIDER=mock`, `TTS_PROVIDER=mock`, `ALIGN_PROVIDER=proportional`, `IMAGE_PROVIDER=mock`, `MOTION_PROVIDER=kenburns`.
It produces a real `final.mp4` with placeholder visuals.

---

## 3. LLM (default: local)

The pipeline talks to any **OpenAI-compatible** server (`LLM_PROVIDER=openai_compat`), so llama.cpp's `llama-server`,
llama-swap, LM Studio and vLLM all work. One model can do everything: ideas, scripts, review, and the image check
(if it has vision).

### 3.1 Qwen3.8-Flash-Next (125B MoE, ~6B active) on the GPU box
If you already run it, keep your setup and point `.env` at it. Requirements:
- OpenAI-compatible endpoint (`/v1/chat/completions`) reachable from the orchestrator machine (`--host 0.0.0.0`).
- `response_format: json_schema` support (llama-server converts it to a grammar). If your server lacks it, set
  `LLM_OPENAI_RESPONSE_FORMAT=json_object` or `none`. The pipeline validates and retries either way.
- **Vision for the image check:** load the model's vision projector (`--mmproj …` in llama.cpp). Without it, set
  `IMAGE_QA_ENABLED=false` or point `IMAGE_QA_LLM_PROVIDER` at a small vision model.
- Context ≥ 32k (`-c 32768`): the fact-check prompt carries search results.

#### Step 1: Start llama-server on the GPU box (manual, good for a first test)
```bash
llama-server \
  -m /path/to/Qwen3.8-Flash-Next-<your-quant>.gguf \
  --mmproj /path/to/mmproj-<…>.gguf \
  --alias qwen3.8-flash-next \
  -ngl 99 --n-cpu-moe 99 \
  -c 32768 --jinja \
  --host 0.0.0.0 --port 8080
```

| Flag | Why |
|---|---|
| `--mmproj` | The vision part the image check needs. It's a separate `mmproj-*.gguf` file, usually in the same Hugging Face repo as the model. Without it, drop the line and set `IMAGE_QA_ENABLED=false` |
| `--alias` | Model name the pipeline sends (`LLM_OPENAI_MODEL=qwen3.8-flash-next`) |
| `-ngl 99 --n-cpu-moe 99` | Shared layers on the GPU, experts in RAM. This is how the 125B MoE fits in 16 GB VRAM. If other offload flags worked for you before, keep yours |
| `-c 32768` | Context size: the fact-check prompt includes search results |
| `--jinja` | Use the model's own chat template (needed for correct chat/JSON output) |
| `--host 0.0.0.0` | Reachable from the laptop. Without it, llama-server only listens on the GPU box itself |

If a firewall is on: `sudo ufw allow 8080`. Get the box's IP with `hostname -I`.

#### Step 2: Check it from the orchestrator machine
```bash
curl http://<gpu-box-ip>:8080/health        # {"status":"ok"} once the model is loaded
curl http://<gpu-box-ip>:8080/v1/models     # lists qwen3.8-flash-next
```

#### Step 3: Point the pipeline at it (`.env`)
```
LLM_PROVIDER=openai_compat
LLM_OPENAI_BASE_URL=http://<gpu-box-ip>:8080/v1
LLM_OPENAI_MODEL=qwen3.8-flash-next
SEARCH_PROVIDER=ddgs
```
```bash
uv run shorts llm-test                                # prints 3 ideas as JSON
uv run shorts make "black holes" -n 1 --until review  # LLM-only stages; read runs/<run>/review.json
```
`--until review` stops before any ComfyUI stage, so plain llama-server can stay running without competing for VRAM.

#### Step 4: Automatic unloading with llama-swap (for full runs)
The LLM must leave VRAM (and RAM) before ComfyUI renders, and plain llama-server can't unload on request.
**llama-swap** is a small proxy that starts llama-server when a request arrives and stops it on
`POST /api/models/unload` (or after an idle `ttl`). It is a **separate program**, not part of llama.cpp or this repo;
the repo only ships its config, [`deploy/llama-swap.yaml`](../deploy/llama-swap.yaml).

On the Windows AI box:
1. Download `llama-swap_<version>_windows_amd64.zip` from https://github.com/mostlygeek/llama-swap/releases
   (or `winget install llama-swap`) and unzip it, e.g. to `C:\llama-swap\`.
2. Copy `deploy/llama-swap.yaml` from this repo next to `llama-swap.exe` and edit the three paths in `cmd`:
   `llama-server.exe`, the model `.gguf` (first part if split) and the `mmproj` file (or delete that line).
   Forward slashes (`C:/models/...`) are fine on Windows.
3. Stop the manual llama-server (llama-swap takes over port 8080, so the firewall rule stays valid) and run:
   ```powershell
   cd C:\llama-swap
   .\llama-swap.exe --config llama-swap.yaml --listen 0.0.0.0:8080
   ```
4. From the laptop: `curl http://<ai-box-ip>:8080/v1/models` lists `qwen3.8-flash-next`, and `uv run shorts llm-test`
   works (the first request waits while llama-swap starts llama-server and loads the model).

`.env` on the laptop keeps the same base URL and adds:
```
LLM_OPENAI_UNLOAD_URL=http://<ai-box-ip>:8080/api/models/unload
LLM_OPENAI_UNLOAD_METHOD=POST
```
The pipeline then unloads the LLM after the review stage and between image-check rounds. The first request after an
unload waits for the model to load again (from disk, or faster from the Windows file cache).
If your setup works without unloading, leave `LLM_OPENAI_UNLOAD_URL` empty.

#### Troubleshooting
- A flag is rejected: llama.cpp renames flags between builds, so check `llama-server --help`.
- `shorts llm-test` fails with a JSON/schema error: set `LLM_OPENAI_RESPONSE_FORMAT=json_object`.
- Answers are slow: thinking is on by default (see below). Turn it off for quick tests.

**Thinking:** Qwen models reason before answering by default. That's better for scripts and reviews, but slower. To turn it off:
`LLM_OPENAI_EXTRA_BODY={"chat_template_kwargs": {"enable_thinking": false}}`.

Test: `uv run shorts llm-test`. It should print 3 ideas as JSON.

### 3.2 LM Studio / Ollama
- **LM Studio:** enable the local server (default `http://<host>:1234/v1`), set `LLM_OPENAI_BASE_URL` and
  `LLM_OPENAI_MODEL` to the model identifier LM Studio shows. Use LM Studio's idle auto-unload (TTL) to free VRAM.
- **Ollama:** `LLM_PROVIDER=ollama`, `LLM_OLLAMA_MODEL=<tag>`. Unloading is built in (`keep_alive=0`).
  Check that the tag's size fits your RAM + VRAM.

### 3.3 Web search for the fact-check
`SEARCH_PROVIDER=multi` (default): **Wikipedia** (official MediaWiki API: no key, no install, returns the article's
relevant paragraphs) plus the open web through **ddgs** (DuckDuckGo & co., no key). Results are merged and ranked by
relevance with a bonus for reliable domains (Wikipedia, NASA, NOAA, NIH, journals, `.gov`, `.edu`, ...); content
farms and video sites (`SEARCH_MULTI_BLOCK`, e.g. `iere.org`, YouTube) are dropped. Results are cached for
`SEARCH_CACHE_DAYS` (30) in `history/search_cache.json`, so repeated fact-checks don't trip rate limits.
- ddgs is free but rate-limits heavy use; when it does, Wikipedia still answers. Self-hosted SearXNG
  (`SEARCH_PROVIDER=searxng`) is optional and not needed.
- **Failed searches are visible:** each fact-check round stores `search` stats in `review.json` (queries, failed,
  sources); the storyboard shows a red warning when the check had no web results, and the judge is told so (it
  then marks uncertain claims as unverifiable). Premise checks without web results say
  "[no web results: checked from model knowledge only]".

### 3.4 Claude (optional, paid)
The Claude API is billed **separately** from Claude.ai / Claude Code subscriptions: pay-as-you-go with its own API key
and credits at console.anthropic.com. To use it for some stages: `uv sync --extra claude`, set `ANTHROPIC_API_KEY`,
then e.g. `REVIEW_LLM_PROVIDER=claude` (it has native web search) and keep everything else local.

## 4. Voice

> **License:** the official F5-TTS weights are **non-commercial** (CC-BY-NC). For a monetized channel use
> **Kokoro** (below) or **Chatterbox via ComfyUI**. See [LICENSES.md](LICENSES.md).

### 4.0 Kokoro (`TTS_PROVIDER=kokoro`): Apache-2.0, simplest
```bash
uv sync --extra claude --extra kokoro --extra whisper
```
`.env`: `TTS_PROVIDER=kokoro`, `TTS_KOKORO_VOICE=am_michael` (voice list: `hexgrad/Kokoro-82M` → VOICES.md; the first letter
is the language, e.g. `a` American, `b` British, `e` Spanish, `f` French). You can blend voices: `af_heart,am_michael`.
The model (~330 MB) downloads on first use. Tested on an RTX 3050 laptop: ~0.1 s per sentence once loaded.
No reference recording needed, but it can't clone a voice.

### 4.0b F5-TTS (local)

The model (`F5TTS_v1_Base`, ~1.3 GB) downloads from Hugging Face (`SWivid/F5-TTS`) on first use. It needs ~3 GB VRAM.

**Reference voice** (this determines how your channel sounds):
- 6–12 seconds of clean speech: one speaker, no music or reverb, natural energetic delivery. Shorter than 12 s works best.
- Use your own voice or one you have explicit rights to. Don't clone real people without consent.
- Convert to mono WAV:
  ```bash
  ffmpeg -i my_recording.m4a -ac 1 -ar 24000 -t 12 assets/voices/narrator.wav
  ```
- Put the exact transcript in `TTS_F5_REF_TEXT=...`. If you leave it empty, F5 transcribes the clip with Whisper on every load (slower, sometimes wrong).

**Languages:** the base model is trained on English and Chinese. For other languages, search Hugging Face for
"F5-TTS <language>" finetunes and set `TTS_F5_CKPT_FILE` / `TTS_F5_VOCAB_FILE` (and `TTS_F5_MODEL` to the matching
architecture, usually `F5TTS_v1_Base` or `F5TTS_Base`). Set `CONTENT_LANGUAGE` and `ALIGN_WHISPER_LANGUAGE` to match.

Tuning: `TTS_F5_SPEED` (1.0–1.15 suits Shorts), `TTS_F5_NFE_STEP` (32 = quality, 16 = fast), and `TTS_F5_SEED` (fixes intonation between re-runs).

### 4.0c Chatterbox inside ComfyUI (`TTS_PROVIDER=comfyui`), MIT license, verified 2026-11-18
Custom node **ComfyUI-Chatterbox** (by wildminder; only adds `s3tokenizer`, doesn't touch PyTorch). Install it from
ComfyUI Manager, restart ComfyUI; the model downloads on the first run (`models/tts/chatterbox/`).
- **Always use `workflows/tts_chatterbox_clone.json` with a reference file.** Found 2026-11-18: with no reference
  connected (`tts_chatterbox.json`), the node keeps speaking in the **last cloned voice**, and ComfyUI's unload doesn't
  reset it. The built-in voice only comes back after a ComfyUI restart.
- Stock voice: `TTS_COMFY_REF_AUDIO=assets/voices/chatterbox_stock.wav`, a 25 s sample of the built-in voice, made
  before any cloning. To make one: restart ComfyUI, render any text with `tts_chatterbox.json`, and save the result.
- Your voice: `TTS_COMFY_WORKFLOW=workflows/tts_chatterbox_clone.json` + `TTS_COMFY_REF_AUDIO=assets/voices/narrator.wav`
  (20–30 s of clean speech, any phone mic in a quiet, soft room).
- `TTS_COMFY_EXAGGERATION` (0.5 calm, ~0.8 lively) and `TTS_COMFY_CFG_WEIGHT` (0.5; lower = faster, punchier here).
- Measured speaking rate: about 2.9 words/s (calm) and 3.4 (lively), vs. Kokoro 2.2.

### 4.1 Alternative: F5-TTS inside ComfyUI (`TTS_PROVIDER=comfyui`)

Use this when the orchestrator runs on a weak machine (e.g. a laptop) and ComfyUI runs on the GPU box. The voice model then runs there.

1. On the ComfyUI machine, install the **ComfyUI-F5-TTS** custom node (niknah) with ComfyUI-Manager, or
   `git clone https://github.com/niknah/ComfyUI-F5-TTS` into `custom_nodes/` and install its requirements. Restart ComfyUI.
   The model downloads on first use.
2. On the orchestrator machine, in `.env`:
   ```
   TTS_PROVIDER=comfyui
   TTS_COMFY_REF_AUDIO=assets/voices/narrator.wav      # stays local, uploaded automatically
   TTS_COMFY_REF_TEXT=exact words spoken in the clip
   ```
   You don't need the `f5` extra (or torch) on this machine.
3. `uv run shorts check`. Then try `uv run shorts make "test" -n 1 --until voice` and listen to `runs/<run>/audio/voice.wav`.

The starter `workflows/tts_f5_comfy.json` is `LoadAudio → F5-TTS Audio from inputs → SaveAudio`, with
`model=F5v1`, `model_type=F5TTS_v1_Base`, `vocoder=auto`. If ComfyUI says a value is "not in list", pick the
right one in the node's dropdown in the UI and re-export. Other languages: the node ships `F5-DE`, `F5-ES`, `F5-FR`,
`F5-IT`, `F5-JP`, … models.

**Any other TTS node works too** (Chatterbox, IndexTTS, …). Build `LoadAudio → <TTS node> → SaveAudio`, export (API),
mark it (`shorts comfy mark wf.json 1.audio=ref_audio 2.text=text …`), and set `TTS_COMFY_WORKFLOW`. Placeholders:
`text`, `ref_audio`, `ref_text`, `seed`, `speed`, `filename_prefix`.

## 5. Captions alignment: faster-whisper

Installed by the `whisper` extra. `ALIGN_WHISPER_MODEL=large-v3-turbo` (~1.6 GB, downloads on first use) is accurate and fast.
On a CPU-only machine use `small` + `ALIGN_WHISPER_COMPUTE_TYPE=int8`. The captions keep your script's spelling; Whisper only supplies the timing.

---

## 6. ComfyUI

### 6.1 Prepare ComfyUI

**On Windows (the AI box):** use the *ComfyUI portable* build for NVIDIA from the ComfyUI GitHub releases (or
ComfyUI Desktop). With the portable build, edit `run_nvidia_gpu.bat` and add the listen flags to the python line:
```bat
.\python_embeded\python.exe -s ComfyUI\main.py --windows-standalone-build --listen 0.0.0.0 --port 8188
```
Models go into `ComfyUI_windows_portable\ComfyUI\models\<folder>\` (same folder names as below). Install
**ComfyUI-Manager** if your build doesn't include it; you'll use it for custom nodes (GGUF loader, TTS nodes).
Check from the laptop: `curl http://<ai-box-ip>:8188/system_stats` should show the RTX 5070 Ti.

- Update to a recent version. Wan 2.2 nodes and `CreateVideo`/`SaveVideo` need it.
  ComfyUI's PyTorch must also be a CUDA 12.8+ build for RTX 50xx.
- If the orchestrator runs on another machine, start ComfyUI with `python main.py --listen 0.0.0.0` and set `COMFY_URL`.
- Useful launch flags on 16 GB: the defaults are fine. Add `--reserve-vram 1` if you also have a desktop/browser on that GPU.

Download files with the Hugging Face CLI (`uv tool install huggingface_hub`), e.g.:
```bash
hf download Comfy-Org/Wan_2.2_ComfyUI_Repackaged \
  split_files/diffusion_models/wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors --local-dir /tmp/hf
mv /tmp/hf/split_files/diffusion_models/*.safetensors ~/ComfyUI/models/diffusion_models/
```

### 6.2 Image models (keyframes). Pick one.

| Option | Files → `ComfyUI/models/…` | Workflow in this repo | Notes |
|---|---|---|---|
| **FLUX.1 dev fp8** (default) | `Comfy-Org/flux1-dev` → `flux1-dev-fp8.safetensors` → `checkpoints/` (~17 GB, includes text encoders + VAE) | `workflows/image_flux_dev_fp8.json` | Best prompt following of the three. ~20–40 s per 768×1344 image. Read the FLUX.1-dev license before monetizing. |
| **FLUX.1 schnell fp8** | `Comfy-Org/flux1-schnell` → `flux1-schnell-fp8.safetensors` → `checkpoints/` | copy the dev workflow, set `ckpt_name`, `steps` 4 | Apache-2.0, ~4× faster, a bit lower quality |
| **SDXL finetune** (e.g. Juggernaut XL) | `.safetensors` from Civitai/HF → `checkpoints/` | `workflows/image_sdxl.json` (edit `ckpt_name` to your file) | ~6–10 s per image, needs stronger prompting |

Newer image models (Qwen-Image, FLUX.2, HiDream, Z-Image…) work the same way. Open ComfyUI's
*Workflow → Browse Templates*, run it once, then convert it with §6.4.

`IMAGE_WIDTH`/`IMAGE_HEIGHT`: 768×1344 for Flux and SDXL (both ~1 MP, 9:16).

### 6.3 Image-to-video (mode B): Wan 2.2 14B I2V

From `Comfy-Org/Wan_2.2_ComfyUI_Repackaged` (split_files/…):

| File | Folder | Size |
|---|---|---|
| `diffusion_models/wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors` | `models/diffusion_models/` | ~14 GB |
| `diffusion_models/wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors` | `models/diffusion_models/` | ~14 GB |
| `loras/wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors` | `models/loras/` | speed LoRA, 4 steps |
| `loras/wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors` | `models/loras/` | |

From `Comfy-Org/Wan_2.1_ComfyUI_repackaged`:

| File | Folder |
|---|---|
| `split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors` | `models/text_encoders/` |
| `split_files/vae/wan_2.1_vae.safetensors` | `models/vae/` |

`workflows/i2v_wan22.json` uses exactly these names. Wan 2.2 swaps two 14 B experts per clip. With 16 GB VRAM ComfyUI
offloads to system RAM, and your 64 GB is what makes that work. Expect roughly **1–3 min per 5 s clip at 480×832**
with the 4-step LoRA. 720×1280 is ~2.5× slower.

**If you run out of memory or want it faster:**
- **GGUF quantized experts:** install the *ComfyUI-GGUF* custom node (city96) and download Q4_K_M/Q5_K_M files from
  `QuantStack/Wan2.2-I2V-A14B-GGUF` into `models/unet/`. In ComfyUI, replace the two `UNETLoader`s with `Unet Loader (GGUF)`
  and re-export (§6.4).
- **Wan 2.2 TI2V 5B** (`wan2.2_ti2v_5B_fp16.safetensors` + `wan2.2_vae.safetensors`): fits in VRAM, 720p/24 fps,
  lower motion quality. Use its ComfyUI template, set `MOTION_FPS=24`.
- **LTX-2.3 (verified 2026-11-17, now the default):** `workflows/i2v_ltx23.json` from ComfyUI's *LTX-2.3 Image to Video*
  template (models: `ltx-2.3-22b-dev-fp8`, distilled LoRA, `gemma_3_12B_it_fp4_mixed`, spatial upscaler x2).
  ~80 s per 5 s clip at 720×1280 on the 5070 Ti. Settings: `MOTION_WIDTH=720 MOTION_HEIGHT=1280 MOTION_FPS=25
  MOTION_I2V_FRAME_STEP=8 MOTION_I2V_MAX_FRAMES=153`. The template's "Duration" node now takes the frame count.
- `MOTION_SCENES=first:2` gives real motion only to the hook scenes and uses Ken Burns for the rest. This cuts render time a lot.

**Images, verified 2026-11-17:** `workflows/image_zimage_turbo.json` from the *Z-Image-Turbo* template
(`z_image_turbo_bf16` in `diffusion_models/`, `qwen_3_4b` in `text_encoders/`, `ae.safetensors` in `vae/`), 8 steps,
~12 s per 768×1344 image. The template ships with the fast preview decoder `taef1`; the pipeline copy uses the full `ae`.

### 6.3a Parallax motion (`MOTION_SECONDARY=parallax`), the cheap alternative to AI motion
The scene's subject is cut out and moves over its own background, which is filled in behind it ("motion comic").
Scenes that don't get the primary provider (LTX) use it; scenes without a clear subject fall back to Ken Burns.
1. **AI box:** download [birefnet.safetensors](https://huggingface.co/Comfy-Org/BiRefNet/resolve/main/background_removal/birefnet.safetensors)
   (445 MB, MIT) into `ComfyUI/models/background_removal/`. ComfyUI's built-in *Remove Background* nodes use it,
   so no custom node is needed (`workflows/cutout_birefnet.json`, ~1.2 s per image).
2. **Laptop:** `uv sync --extra parallax` (onnxruntime), and put
   [lama_fp32.onnx](https://huggingface.co/Carve/LaMa-ONNX/resolve/main/lama_fp32.onnx) (208 MB, Apache-2.0) at
   `models/lama.onnx`. LaMa fills the background on the CPU: ~3 s per image, ~1 GB RAM.
   (`MOTION_PARALLAX_FILL=blur` works without it, but looks smeared.)
3. `.env`: `MOTION_SECONDARY=parallax`; `MOTION_SCENES` decides which scenes still get LTX (e.g. `first:1` for the hook).
   On the storyboard each scene can be set to AI motion / Parallax / Still.
- **Big subjects:** above `MOTION_PARALLAX_LARGE_SUBJECT` (0.5 of the picture) the subject only pushes in, gently,
  so it keeps covering the filled-in area. Above `MOTION_PARALLAX_MAX_SUBJECT` (0.85) the subject is the whole
  picture, so Ken Burns is used. Layers are cached in `runs/<run>/layers/`.
- **Beat on the accent word:** the subject punches in (`MOTION_PARALLAX_PUNCH`, 0.04 = +4% zoom) when the narrator
  says the scene's `accent` word. The script writer picks it (a number or the key noun); older scripts get one
  picked automatically (the first number, else the longest content word). The timing comes from `words.json`.
- **Motes:** `MOTION_PARALLAX_PARTICLES` (24) soft specks drift in front of the subject, tinted from the picture's
  brightest colours, as the closest depth layer. `0` turns them off.
- Rendering takes ~6–7 s per second of video on the laptop CPU (Ken Burns ~2.5 s).
- Don't run BiRefNet on the laptop: the full-resolution model needs ~6.5 GB RAM on the CPU (it crashed the laptop once).

### 6.3b Turning the AI box off from the laptop (`shorts box off`, 2026-12-12)

The ComfyUI custom node `comfy_nodes/shorts_power` adds a shutdown endpoint to the ComfyUI that already runs (no
extra server). Install once on the box: copy the folder to `E:\ComfyUI\ComfyUI\custom_nodes\shorts_power`
(beside the other custom nodes), put the secret from the laptop's `BOX_POWER_TOKEN` into `token.txt` in that folder
(one line), restart ComfyUI. Without `token.txt` the node does nothing.

- `uv run shorts box off` checks that nothing is using the box (laptop renders and scripts, storyboard jobs, the
  ComfyUI queue), then Windows shuts down after `BOX_SHUTDOWN_DELAY` seconds (default 60, 10..600).
  `--force` skips the checks, `--delay N` overrides the delay.
- `uv run shorts box cancel` (or `shutdown /a` on the box) stops a pending shutdown.
- `.env`: `BOX_POWER_TOKEN` (the shared secret; empty = refused), `BOX_SHUTDOWN_DELAY`.
- `uv run shorts box on` wakes the box by Wake-on-LAN (works on it, tested 2026-12-12) and waits until it answers
  ping (`--no-wait` to skip). ComfyUI doesn't start on boot (the box is mainly a gaming PC): start it by hand.
  `.env`: `BOX_MAC` (the box's network card), `BOX_WOL_BROADCAST` (default 255.255.255.255).

### 6.4 Using any ComfyUI workflow

1. Build or open the workflow in ComfyUI (e.g. *Workflow → Browse Templates*) and run it once in the browser.
2. Pull that job from the laptop, no export needed (ComfyUI keeps every job in API format):
   ```bash
   uv run shorts comfy pull                                  # lists recent jobs
   uv run shorts comfy pull workflows/my.json --job 1        # saves one
   ```
   (Or *Workflow → Export (API)* in ComfyUI and copy the file into `workflows/`.)
3. List the nodes: `uv run shorts comfy inspect workflows/my.json`
4. Mark the inputs the pipeline should fill:
   ```bash
   uv run shorts comfy mark workflows/my.json 6.text=prompt 7.text=negative 3.seed=seed \
       5.width=width 5.height=height 9.filename_prefix=filename_prefix
   ```
5. Point `.env` at it: `IMAGE_COMFY_WORKFLOW=workflows/my.json` (or `MOTION_I2V_WORKFLOW=…`).

| Placeholder | Image workflows | I2V workflows |
|---|---|---|
| `prompt`, `negative`, `seed` | ✔ | ✔ |
| `width`, `height` | ✔ (`IMAGE_*`) | ✔ (`MOTION_*`) |
| `image` | | ✔ (`LoadImage.image`) |
| `frames`, `fps` | | ✔ (length / fps inputs) |
| `filename_prefix` | optional | optional |

Unused placeholders are fine. A placeholder without a value fails with a clear error. The output must come from a `SaveImage` /
`SaveVideo` (or VHS `Video Combine`) node.

Test each part on its own:
```bash
uv run shorts check                                      # providers, ComfyUI connection, ffmpeg
uv run shorts comfy test-image "a lighthouse in a storm at night"
uv run shorts comfy test-motion comfy_test.png --prompt "waves crash, light beam sweeps"
```

---

## 7. Fonts, music & sound effects

- **Caption font:** download *Montserrat* from Google Fonts and put `Montserrat-ExtraBold.ttf` in `assets/fonts/`.
  Any bold sans works; set `CAPTION_FONT` to the font's family name.
- **Music:** put royalty-free tracks (e.g. from the YouTube Audio Library) in `assets/music/`. One is chosen per video
  and ducked under the voice automatically. Leave the folder empty for no music.
- **Sound effects:** put a few short whoosh/swish/hit sounds (0.2–0.8 s, royalty-free, e.g. from freesound.org with CC0
  or Pixabay) in `assets/sfx/`. One plays on every scene cut (`SFX_VOLUME`, `SFX_LEAD`). Empty folder = none.

**Sound effects:** see [`assets/sfx/README.md`](../assets/sfx/README.md) for the list of effects to add
(descriptions, lengths, sources and generation prompts).

## 7a. Generated music (ACE-Step 1.5)

`MUSIC_PROVIDER=comfyui` generates an instrumental track per video on the ComfyUI machine, exactly as long as the
narration. The script LLM writes the music brief (`music.tags`, `bpm`, `key` in `script.json`) to fit the topic.
- Models (from ComfyUI's *ACE-Step 1.5 XL Turbo* template): `acestep_v1.5_xl_turbo_bf16` (diffusion_models),
  `qwen_0.6b_ace15` + `qwen_4b_ace15` (text_encoders), `ace_1.5_vae` (vae). License: MIT.
- Workflow: `workflows/music_acestep15_turbo.json`, placeholders `tags lyrics bpm key seconds seed filename_prefix`.
  Lyrics are `[Instrumental]` so nothing sings over the narration.
- `MUSIC_PROVIDER=folder` picks a random track from `MUSIC_DIR` instead; `none` disables music.
- Regenerate only the music of a run: `shorts resume <run> --force music` (re-assembles too).

## 7b. Style profiles

A profile is a small env file in `styles/` that sets the channel look: `STYLE_PROMPT` and `NEGATIVE_PROMPT` for the image
model, `STYLE_GUIDE` (visual rules for the script writer), the caption font and colors, and the motion prompt suffix.

| Profile | Look | Caption font |
|---|---|---|
| `cinematic` | photographic realism | Montserrat ExtraBold |
| `comic` | inked comic panels, halftone shading (verified with Z-Image + LTX-2.3: line art stays crisp in motion) | Bangers |
| `cartoon` | flat 2D cartoon, bold outlines | Luckiest Guy |
| `animated3d` | stylized 3D animated film | Lilita One |

```bash
uv run shorts styles                          # list, → marks the active one
uv run shorts --style cartoon make "cats"     # one-off
```
Pick the default with `STYLE_PROFILE=comic` in `.env`. Precedence: real environment variables > profile > `.env`.
A run records its profile in `manifest.json`, and `resume` / `redo` / `accept` use it even if `.env` changed since
(`--style` overrides). New look: copy a file in `styles/`, edit it, and test with `shorts comfy test-image`.

Fonts: put the `.ttf` files into `assets/fonts/` (git-ignored). The four above are free (OFL / Apache-2.0): Montserrat
(github.com/JulietaUla/Montserrat), Bangers, Luckiest Guy and Lilita One (github.com/google/fonts). Films also use Ultra (`apache/ultra/Ultra-Regular.ttf`) for title cards and Libre Baskerville (`ofl/librebaskerville`, regular and italic, saved as `LibreBaskerville-Regular.ttf` / `-Italic.ttf`) for subtitles. If a font is
missing, ffmpeg silently falls back to a default font.

## 7c. Films: photorealistic 1950s-60s sci-fi shorts (`shorts film`)
```bash
uv run shorts film "a giant ant attacks a desert town" --format trailer --look black_and_white
uv run shorts film "an alien asks for coffee" -f dialogue          # format/look: auto lets the LLM choose
```
Formats: **trailer** (the characters' lines, the narrator only for the promo), **story** (narrator tells a tiny
story), **dialogue** (characters talk on camera), **legend** (below). About 25 s (`FILM_TARGET_SECONDS`, 55 until
2026-12-04: retention fell through the 35-45 s films). With `FILM_NARRATOR_END=true` the characters tell trailers
and legends and the narrator speaks at most once, at the very end (viewers swiped away at narrator lines).

How a film is made (a film run is a normal run with `kind: film`):
1. **script**: `film.json` with format, look (technicolor / black_and_white), cast (1-3 characters with a look
   and a voice type), and 8-14 shots (speaker, line, visible characters (max 2), kind, first-frame prompt, action,
   sound). `script.json` is derived from it. No fact-check.
2. **cast**: `cast/<id>.png`, a photoreal portrait per character (Z-Image), and `cast/<id>_voice.wav`, a voice
   sample made with a Kokoro preset (`FILM_VOICES` maps voice types to presets).
3. **voice**: each line in its speaker's voice (Chatterbox clones the character's sample; the narrator uses
   `TTS_COMFY_REF_AUDIO`), then the character's effect (alien, robot, radio).
4. **images**: each shot's first frame from FLUX.2 klein with the portraits of the characters in it as reference
   images, so faces and clothes stay the same. **At most 2 characters per shot**: with 3, faces merged in tests.
5. **storyboard**: approve or edit as usual.
6. **motion**: dialogue shots lip-sync to the line (`MOTION_FILM_LIPSYNC_WORKFLOW`), action shots get LTX motion
   with generated sound effects (`MOTION_FILM_ACTION_WORKFLOW`), quiet shots use parallax.
7. **assemble**: the action shots' sound under the voices (`FILM_CLIP_AUDIO_DB`), the era grade (`FILM_GRADE`:
   B&W or Technicolor, grain, vignette, gate weave), the film title on the first shot and the tagline on the last.

**AI box models** (all in ComfyUI): Z-Image-Turbo (portraits), FLUX.2 klein 4B
([flux-2-klein-4b-fp8.safetensors](https://huggingface.co/black-forest-labs/FLUX.2-klein-4b-fp8/resolve/main/flux-2-klein-4b-fp8.safetensors)
in `diffusion_models`, [flux2-vae.safetensors](https://huggingface.co/Comfy-Org/flux2-dev/resolve/main/split_files/vae/flux2-vae.safetensors)
in `vae`; it shares `qwen_3_4b.safetensors` with Z-Image), LTX-2.3 22B dev fp8 + distilled LoRA + spatial
upscaler + Gemma 3 12B fp4 (the official LTX-2.3 templates), Chatterbox. Laptop: Kokoro for the voice samples.

Workflows: `workflows/film_action_ltx23.json` (official "LTX-2.3 image to video" template, with sound) and
`workflows/film_lipsync_ltx23.json` (official "LTX-2.3: Image Audio to Video"; run it once in ComfyUI, then
`shorts comfy pull`, marked with `{{image}} {{audio}} {{seconds}} {{prompt}}` etc.; its prompt enhancer is
switched off so our prompt goes in as written). ~55 s per 4 s dialogue shot.
- **Narrator**: a deep 1950s trailer voice: Kokoro's deepest preset (`FILM_NARRATOR_VOICE=am_onyx`) is cloned by
  Chatterbox, then `FILM_NARRATOR_EFFECT=announcer` lowers it ~10% at the same pace, warms it and narrows it to
  period bandwidth (median pitch 124 Hz -> 87 Hz in a test).
- **Titles and subtitles**: all lettering is plain white with a black outline (period films had no coloured titles); a big poster-style title card (`FILM_TITLE_FONT`, Ultra) over the opening shot
  (`FILM_TITLE_SECONDS`), the tagline over the last shot, and plain white serif subtitles (`FILM_SUB_FONT`),
  narrator in italics, no karaoke highlighting. The promo line's flying title cards sit in the lower third
  (`FILM_PROMO_Y`, the card's centre as a share of the height) so the last shot stays visible.
- **Hook caption** (`FILM_HOOK=true`, 2026-12-11): the script's `hook` (3-5 words, written by the LLM, edited in
  the storyboard's *Hook caption* panel) is shown big over the first second, yellow (`FILM_HOOK_COLOR`) in Luckiest
  Guy (`FILM_HOOK_FONT`) with a thick black outline, popping in at the top (`FILM_HOOK_Y`), gone after
  `FILM_HOOK_SECONDS` or when the title card comes. Why: 96 % of our views come from the Shorts feed, which shows no
  thumbnail, and viewers swipe in the first 1-2 s; the first frame is also the cover. It must never give away the
  payoff. A film without a hook has none. Trial: `scratch/film/hook/` (the Cavemen films, `compare_haircut.mp4`).
- **Run folders named by title** (`FILM_RENAME_TO_TITLE=true`, 2026-12-10): a film run starts as
  `runs/<date>_<premise>` and is renamed to `runs/<date>_<title>` once the script is written (the title card, else
  the YouTube title before ` | `). Rename by hand with `uv run shorts rename runs/<run> ["Title"]`. Old names are
  kept in `runs/.renamed.json`: a path with an old name still opens, and `history/scripts.json` follows.
- **Cold open** (`FILM_COLD_OPEN=true`, short films): shot 1 is a character in a medium close-up saying a short,
  tense line from the first second; the script LLM is told so and `problems()` flags other openings. The title card
  then lands after that line (`FILM_TITLE_AT=after_line`, may run into shot 2; `start` = over the opening shot from
  its first frame), so the face and the first words come uncovered. Why: on YouTube the Mothman trailer (a face and
  "It's an owl, for sure." at once) kept 64 % of viewers past the first second, Row Thirteen (still wide shot) and
  Dead Frequency (title over the face) 50 % (2026-12-02).
- **Era look**: practical effects only (matte unlit miniature saucers, rubber suits, smoke and fire where the scene
  needs them; no glow, beams, lasers or lens flares) in the image, video and negative prompts; the final grade ages
  the print (faded colour or B&W, very slight softness, heavy grain, flicker, vignette, gate weave).

Timing on the 5070 Ti: portrait ~9 s, shot keyframe 4-9 s, LTX shot ~70 s for a 10 s clip at 576x1024
(`MOTION_FILM_WIDTH/HEIGHT`; 720x1280 took 250 s for 10 s and the character drifted). Every clip is rendered
`MOTION_FILM_LEAD_IN` (0.5 s) longer and that start is cut, because LTX holds the first frame a moment
before moving; lip-sync audio is delayed by the same amount so it stays in sync. Shots are long takes of
5-9 s (`FILM_MIN_SHOT_SECONDS=5`), every one with LTX motion and its own sound.
The LTX workflow samples at cfg 1 (the distilled LoRA), where its negative prompt (`MOTION_FILM_NEGATIVE`) does
nothing. `MOTION_FILM_NAG_SCALE` (0 = off; try 5-10, with `_NAG_ALPHA` 0.5, `_NAG_TAU` 1.5) inserts ComfyUI's
`NAGuidance` before the guiders so the negative applies. Under test (faces turning to the camera, subtitles).

**Re-taking a scene: `shorts retake runs/<run> --scene N`** (repeatable `--scene`). Renders the scene's take(s)
again with seeds no earlier try used, after recording its LTX-spoken lines from the TTS again (the old take's line
lengths would stretch the new take). Backs up final.mp4, the clips and the audio to `scratch/film/retake/<run>/`,
then assembles if the run was approved. The storyboard's Regenerate also re-records the lines now.

**Quick action format (`-f quick`, 2026-12-04).** A 15-20 s action gag: two characters doing something together,
a setup and a payoff (cavemen playing rock-paper-scissors for the meat; blue foam bursting into a scientist's face).
No narrator, no title card, no promo; at most 12 words (short exclamations), most shots silent beats with their
`seconds`. 1-2 scenes, each one continuous LTX take (like legends); the take prompt lets people grunt, gasp and laugh.
Any era: the script writes `style` and `aged` (old print or a clean modern picture). Music fits the gag, drums allowed.
First one, hand-written: `scratch/film/quick_cavemen.py`.

**Legend format (`-f legend`): one continuous take per scene.** "Urban Legends" shorts that tell a legend (not
trailers): the opening title is `film_title` "URBAN LEGENDS: THE BLUE STREETCAR" (the part before the colon goes on
the arch, the name straight under it), there is no promo shot and no closing tagline. Each scene is ONE LTX
generation of up to 20 s (`TAKE_SECONDS` in `film/core.py`) started from the scene's first keyframe; its shots are the
beats of that take. The prompt (`take_prompt`) gives the beats times ("From 0 to 6 seconds, nobody speaks: ...",
"At 6 seconds: the woman says ..."), so characters don't speak over the narrator's part. Whisper finds each
character line in the take and the take is cut into the shots around them (`take_cuts`); a shot cut from a take
keeps its piece's length on the timeline. A shot with a character line starts `FILM_LINE_LEAD` (0.7 s) before its first word: at a take's start the silent head is cut off (LTX waits ~2 s before the first line), inside a take the cut moves to the line (0 = the planned cuts). Re-cut finished takes without the AI box: `film.recut_takes(ctx, run)`, then `voice.synthesize`, `align`, assemble. When a narrator's piece comes out shorter than its line, the take is
rendered again with another seed (`FILM_TAKE_RETRIES=2`). Later shots' keyframes become the take's frames where they
start. Long-take test (2026-11-24, `scratch/film/longtake/`): one 20 s generation beat chaining 7 s clips from the last
frame (a stall at each join, faces changing) and chaining with 1-3 s of video context (seamless joins, but the same
face changes when a person turns away); the user picked the single generation. LTX walks a person out of the frame
once their beat is done, so every person is told to keep doing something until the end. Character lines keep LTX's own voice (`FILM_TAKE_LTX_VOICE=true`): the user found the converted voice sounded generated next to it (Blue Streetcar A/B). If one part of a take goes wrong (the streetcar wouldn't leave), keep the take and re-make only the end with its last 73 frames as video context (`scratch/film/legend_streetcar_depart.py`): the join doesn't show.

**Props (reference pictures of objects).** A film can list `props` (id, name, look) next to its cast, e.g. the car seen from behind and from the front. Each gets a reference picture at the cast stage (`FILM_PROP_WIDTH`/`FILM_PROP_HEIGHT`, landscape 1216×832), shown in the storyboard's cast panel (edit the look, *New picture*, *Add a prop*). A shot lists the props it shows in `props` and names them in CAPITALS in its image prompt (`CAR_REAR`); the keyframe is drawn from that picture ("the car from image 2") and the video prompts say "the car". A keyframe takes at most 2 reference pictures (characters + props; 3 merged faces), so plan who and what each shot needs. Made for Row Thirteen (2026-11-25), where cars came out facing the wrong way: a reference from the side the camera sees should keep the car the same and the right way round. Legends may have up to 4 scenes.

**Scenes and multishot.** Scripts group shots into 2-3 scenes; each scene has one setting (place, time of day,
lighting) that is written into every keyframe prompt of the scene, so the place and light match across cuts.
With `MOTION_FILM_MULTISHOT=true` (for LTX-2.5, whose "native multishot" keeps characters, place, lighting and
voice across cuts), each scene is rendered in ONE generation: the first keyframe, and the scene as one paragraph
with "A hard cut transitions to ..." between shots (the LTX-2.5 prompt format). The clip is split back into the
shots at its hard cuts (frame-difference peaks); if the cuts aren't clear, that scene falls back to shot by shot.

**LTX-2.5** (in use since 2026-11-20): license accepted on huggingface.co/Lightricks/LTX-2.5, the 6 INT8 files of
the official "LTX-2.5: Image to Video" template downloaded, the template run once, then
`uv run shorts comfy pull-ltx workflows/film_action_ltx25.json` (marks image, prompt, seconds, size, fps, seed,
negative, enhancer) and `MOTION_FILM_ACTION_WORKFLOW=workflows/film_action_ltx25.json`. Back to 2.3: point it at
`workflows/film_action_ltx23.json`. `MOTION_FILM_MULTISHOT=true` renders each scene in one generation.

**Burned-in subtitles**: LTX (2.3 and 2.5) sometimes prints the spoken line as subtitles, more often when the prompt
*mentions* subtitles or text ("no subtitles" made it worse), so prompts never name them. Each LTX clip is also
checked (`shorts.media.textcheck`: a row of letter-sized bright blobs low in the frame for at least half a second)
and re-rendered with another seed up to `FILM_TEXT_RETRIES` times; the cleanest take is kept and its count is in
the motion notes (`text`). `FILM_TEXT_CHECK=false` skips the text check (the `h3` style profile does: MiniMax H3
never wrote text, and the check took a white tape measure for letters); the fade, cut and stillness checks stay. A
"cut" counts only when most of the picture changes, so a fast move or a light coming on is not one.

**Characters who never blink**: LTX blinks in every take whatever the prompt says. When a character's look or a
shot's action/picture says "never blinks" / "unblinking", the talking prompt asks for wide, staring eyes, and with
`FILM_DEBLINK=true` (default) the blinks are taken out of the clip afterwards (`shorts.media.blinks`): MediaPipe
face landmarks (`FILM_FACE_MODEL`, downloaded to `models/` on first use, CPU) measure how open the eyes are in every
frame; a short dip is a blink, and those frames get the open eyes of the frames around them, warped to the face and
blended in. In a shot with several people only the never-blinking ones are fixed (by their left-to-right order in
the shot's characters), unless the action says they all stare.

**Stings**: shots the script marks `sting` (where something frightening starts; 2-4 per film) get a low orchestral
hit from `FILM_STING_DIR` (`assets/sfx/bwong/`, 6 hits split from one recording) with its attack (the first moment within
`FILM_STING_ATTACK_DB` dB of its loudest; 0 = the loudest moment) on the shot's first frame and at most `FILM_STING_LEAD` s of build-up before it; each hit is used once before any repeats. Only the formats in `FILM_STING_FORMATS` get them (trailers, legends, movies, stories,
dialogues): a quick gag gets none, even when a shot is marked `sting` (the user, 2026-12-09).

**Pauses and emotion in narrator lines**: each sentence is recorded on its own and joined with a pause:
`FILM_SENTENCE_PAUSE` (0.35 s) after . ! ?, `FILM_ELLIPSIS_PAUSE` (0.8 s) after "...". Marks typed into the line (in
the storyboard's narration box or `script.json`) change it; they're never shown or spoken:

    No one believed it... [pause 1.2] [loud] Fools! You need to be prepared.

- `[pause]` / `[pause 1.5]`: the silence after the sentence before it (0.8 s / exactly 1.5 s);
- `[loud]`: the next sentence stronger and louder (Chatterbox exaggeration 0.85, +4 dB); `[soft]`: calmer and
  quieter; `[slow]`: slower; `[sad]`: quiet and slow, grieving; `[emotion 0.9]`: Chatterbox exaggeration set
  directly (0.25 flat, 0.5 normal, 1+ wild).
- `[joy]`: a chuckle, then the sentence (speaking through laughter); `[fear]`: the sentence whispered. Both are
  edits of the plain recording by Step Audio EditX (TTS Audio Suite on ComfyUI, `FILM_EMOTION_EDIT=editx`,
  `workflows/edit_stepaudio_editx.json`, `FILM_EDITX_MODEL`). `FILM_EMOTION_EDIT=none` = the old effects (pitch up /
  vibrato), which only sounded "softened". Example: `And now... [joy] Meet the Mortons!`

Characters' lines are spoken by LTX: there the marks become acting directions in the video prompt (`TONES` in
`speech.py`), e.g. `[sad]` = "in a broken, grieving voice, holding back tears, the face full of sorrow, no smile"
(without it Mrs. Pruitt smiled while telling of her daughter's death). A mark covers only the next sentence.

**Speaker tags** (storyboard line box): each shot card shows who speaks it ("Speaks: operator (on screen)") and the
tags you can use: `[narrator]` and the cast ids. A tag at the start gives the whole line to that speaker (on screen =
LTX speaks it, otherwise a voice-over). A tag later in the line splits the shot there:
`We have to send help! [narrator] But they needed help for themselves.` keeps the first sentence in this shot and
makes the rest a new shot right after it, spoken by the narrator, that continues the same picture without a cut (its
first frame is this clip's last frame). The tags themselves are removed from the line when saved.

**Sound tags**: any other `[name]` in a line plays the sound `assets/sfx/tags/<name>.mp3` (or .wav,
`FILM_TAG_SOUND_DIR`), starting at the word right after the tag and cut off (with a short fade) where the shot ends.
A tag before the first word starts at the shot's first frame. Nobody speaks it, and it isn't shown. Each sound is
levelled to `FILM_TAG_SOUND_DB` and ducks lightly under the voices like the other effects. Example:
`[statics-1] Ten... nine... eight...` (radio static under the countdown). A number after the name scales that sound's volume:
`[statics-1 0.5]` half as loud, `[statics-1 0.25]` a quarter, `[statics-1 2]` twice as loud (no number = 1). Add more sounds by dropping files into the
folder: `statics-2.wav` is used as `[statics-2]`. A tag without a file is ignored (with a warning in the log).

**YouTube**: realistic people and events made with AI need the "altered or synthetic content" label. The script
writer is told never to depict real or famous people.

### 7c.1 Films with MiniMax H3 instead of LTX (`--style h3`, 2026-12-09)

H3 (33B, ComfyUI native nodes since 0.30) moved and obeyed physics far better than LTX-2.5 on our hardest shots
(the cart push, the tea puddle; side-by-side `scratch/film/h3test/out/compare_all.mp4`). It speaks quoted lines and
makes its own sound, like LTX.

Models, from `Comfy-Org/MiniMax-H3` (the repo's folders match ComfyUI's `models/`), run in that folder:
```
hf download Comfy-Org/MiniMax-H3 diffusion_models/minimax_h3_fl2va_int8_convrot.safetensors text_encoders/qwen3vl_32b_minimax_h3_int8_convrot.safetensors vae/minimax_h3_video_vae_fp16.safetensors vae/minimax_h3_audio_vae_fp32.safetensors --local-dir .
```
Use per film: `uv run shorts --style h3 film "..."`, or `"style_profile": "h3"` in a run's `manifest.json`
(resume, retake and the storyboard then render that run with H3). `styles/h3.env` sets
`MOTION_FILM_ACTION_WORKFLOW=workflows/film_action_h3.json`, 768x1344 at 24 fps, at most 15 s a take, no lead-in.
The workflow uses ComfyUI's "comfy kitchen attention" (INT8): 2.2x faster, no visible difference.

- Speed on the 5070 Ti: an 8 s take ~10 min, 15 s ~25 min; the cost grows faster than the length, so keep takes
  short and glue them by the last frame (seamless in the test).
- H3 animates what the first frame shows: the previous take must end with the props the next one needs.
- It may cut to a closer framing by itself (trained on multi-shot video) and may repeat a line: check the transcript.
- **Licence (MiniMax H3 Community):** running it in Ukraine is allowed; the licence forbids displaying outputs outside
  its territory (the US, EU, UK and South Korea are excluded), but the user got an exemption (2026-12-11): H3 films
  may be published there when marked as AI content and as powered by MiniMax H3. The storyboard's YouTube draft of
  an H3 run adds `YOUTUBE_H3_NOTE` ("Video powered by MiniMax H3.") and its check flags a description without it;
  tick YouTube's "Altered or synthetic content" and TikTok's "AI-generated content" label on upload.

The `h3` profile also sets `FILM_MIN_MOTION=0.4`: wide H3 takes with small people scored 0.79-0.87 while
clearly moving and were thrown away at the LTX limit 0.9.

**Early preview** (2026-12-09): the H3 workflow splits its 20 steps after step 6, saves the model's guess of the
finished take as `clips/<take>_preview.mp4` (about a third of the way through the render) and finishes the remaining
steps from the same point; the final matched an unsplit render (SSIM 0.988, `scratch/film/h3preview/`). The storyboard
shows the preview on the take's first card with **Stop render** (stops the AI box's running job), so a bad take
costs ~8 minutes instead of 25. The split step is node 30 (`SplitSigmas`, step 6) in `workflows/film_action_h3.json`.

**Film voices** (2026-12-10): in our films the video model makes the voices, so `cast/<id>_voice.wav` (the TTS
sample) is not what viewers heard. `cast/<id>_filmvoice.wav` is: 5-15 s of the character's voice from a finished
film. With `MOTION_FILM_VOICE_WORKFLOW` set (the `h3` profile sets `workflows/film_action_h3_voice.json`), every
speaking take whose speakers have one uses `MiniMaxH3ReferenceToVideo` with those voices (up to 3, `<Audio 1>`.. in
the prompt instead of "in a deep, calm voice") and pins the keyframe as frame 0 with `MiniMaxH3AddGuide`. Test: the
doctor from 7 s of his voice, "very close" (the user), the first frame the keyframe, no extra render time
(`scratch/film/h3voice/`). Make one from a character's lines in a finished run (plus any recordings):

```bash
uv run shorts voiceprint runs/<run> doctor [--from extra.wav ...]
```

When a character comes back in a new run, copy the file into its `cast/` with the portrait. One word is too little:
cloning tools failed on the doctor's single "Fascinating."; aim for 5 s or more.

## 7d. Movies: 3-5 minute 16:9 films (`shorts movie`)

```bash
uv run shorts movie "The Mothman: Point Pleasant, 1966 ..." --minutes 4 --until script   # write, then review
uv run shorts resume runs/<run>                                                          # on to the approve gate
uv run shorts movie --script my_film.json                                                # a hand-written script
```

A movie is a film run with `format: "movie"`, `aspect: "landscape"`. Everything from section 7c applies (cast,
props, keyframes, LTX long takes with their own voices, line checks, stings, grade, mix, storyboard). What differs:

- **Any genre and era.** The script's `style` line ("1966 color film, small-town horror, 35mm, natural light")
  replaces the 1950s sci-fi look in portraits, keyframes and LTX prompts. `aged: false` drops the grade, grain and
  scratches (a clean modern picture). The narrator is up to the script: none, a few lines, or all through.
- **Script in two steps** (`prompts/movie_outline.txt`, `prompts/movie_scene.txt`): an outline (acts, scenes
  with setting, summary, seconds, characters), then each scene's shots with the outline and the previous scene in
  view. Progress is kept in `movie_draft.json`: a stopped script stage goes on where it was; edit the draft and
  re-run the script stage to rebuild `film.json` from it. Delete the draft to write everything again.
- **Takes.** A scene is one or more continuous LTX takes of at most 19 s. A shot with `new_take: true` starts a
  new take (a cut to a new angle, with its own klein keyframe); the other shots are beats of the take, cut out at
  the lines as in legends. A take's first shot with `continues: true` starts from the previous take's last frame.
  Raw takes are `clips/take_shotNN.mp4`.
- **Silent beats.** A shot may have no line: it lasts its `seconds` (its piece of the take once rendered).
- **Sizes** come from `MOVIE_*` (keyframes 1344×768, LTX 1024×576, final 1920×1080); the shorts' settings are
  untouched.
- **Music per act**: one ACE-Step cue per act in the act's mood (`acts[].music`), crossfaded by
  `MOVIE_CROSSFADE` seconds into `music.wav` (cues in `music_cues/`).
- **Subtitles** are not burned in: `final.srt` next to `final.mp4`, for YouTube's captions. The title card and a
  centred closing card (`tagline`, usually "THE END") are drawn on the picture.
- The storyboard shows 16:9 cards, each labelled "scene N · take M".

## 8. Quality gates

**Script review** (stage `review`, after `script`): the LLM fact-checks every claim against **web search** results (§3.3), then scores
the script and returns a revised version. Up to `REVIEW_MAX_ROUNDS` rounds until the score is ≥ `REVIEW_MIN_SCORE`
with no incorrect claims.
- Results: `runs/<run>/review.json` (claims, verdicts, sources, problems), `script.original.json` (first draft).
- **How a flagged script is fixed** (`REVIEW_FIX_MODE`, default `auto`): with a score of at least
  `REVIEW_FIX_MIN_SCORE` (6), only the scenes containing wrong or unverifiable claims are rewritten, and every other
  scene stays word for word. Below that score, the whole script is rewritten from the editor's notes. `targeted` and
  `rewrite` force one or the other. The reason: full rewrites of scripts that scored 6–7 made them worse 3 times out
  of 4, while rewrites of scripts that scored 4 helped. `review.json` records each round's next step (`"next"`).
- If the score stays low, the run stops with a message. Read `review.json`, optionally edit `script.json`, then
  `shorts accept <run>` and `shorts resume <run>`. Or set `REVIEW_ON_LOW_SCORE=continue`.
- With `SEARCH_PROVIDER=none` the reviewer checks facts from its own knowledge only (the log warns).

**Idea premise check** (`IDEAS_FACT_CHECK=true`): each new idea's central claim is checked with web search
before any script is written. `false` → with `IDEAS_FALSE_PREMISE=correct` (default) the script is built on the
corrected premise and debunks the myth; without a correction, or with `skip`, the idea is never picked and a run
started from it stops before the script (`auto_rejected`); `misleading` → the script writer gets the corrected
premise; `unverifiable` → the writer is told to state only what is well established. Result per run:
`premise.json`.

**Image QA** (inside `images`): a vision model checks each keyframe for text/watermarks, artifacts and prompt match.
Bad ones are re-rolled up to `IMAGE_QA_MAX_RETRIES` times, and the best candidate is kept (others in `images/candidates/`).
- Runs in batch rounds: generate all images → free ComfyUI → check all → free the LLM → re-roll the rejected ones.
  So a local model swaps in/out once per round, not once per image.
- Needs a vision-capable LLM (Qwen3.8-Flash-Next with `--mmproj`, or a small one such as Qwen-VL via
  `IMAGE_QA_LLM_PROVIDER`).

**Repeat check / script history** (§6a in ARCHITECTURE.md): every run is recorded in `history/scripts.json`.
```bash
uv run shorts history sync                      # once: add runs made before the history existed
uv run shorts history list [-s popular] [--topic "the deep ocean"]
uv run shorts history mark <run> -s popular     # or rejected; --note "why"
uv run shorts history similar "an idea text"    # or a run id; --field script compares narrations
```
- `SIMILARITY_PROVIDER=llm` (default in `.env.example`) asks your LLM, about 5–15 s per check with Qwen. Checks run
  for every new idea, and twice per run. Empty history means no LLM call.
- `SIMILARITY_PROVIDER=embeddings` is faster and needs an embeddings server, e.g. on the AI box:
  `llama-server -m nomic-embed-text-v1.5.Q8_0.gguf --embeddings --port 8081 --host 0.0.0.0` (~150 MB, runs on CPU),
  then `SIMILARITY_EMBEDDINGS_BASE_URL=http://<ai-box-ip>:8081/v1`. Tune `SIMILARITY_EMBEDDINGS_THRESHOLD`
  with `shorts history similar`.
- `SIMILARITY_PROVIDER=lexical`: no model, instant, but only catches shared words.
- `HISTORY_ON_SIMILAR=warn` notes it (`shorts status`, ⚠ in `list-ideas`); `fail` stops the run.

**Storyboard approval** (`STORYBOARD_APPROVAL=true`): every run stops after images and music, before AI motion
(~85% of the GPU time). Review it on a local web page:
```bash
uv run shorts storyboard                    # http://localhost:8765/
uv run shorts storyboard --host 0.0.0.0     # also from your phone on the home network (no password!)
```
Per run: title, script, fact-check claims with sources, music player (edit tags/bpm/key → regenerate), and one
card per scene: image with earlier candidates (click to use one; `IMAGE_CANDIDATES=2` makes extra ones up
front), the scene's voice, editable **narration** (Save & re-voice re-records only that scene and re-times
captions and music), editable image prompt + **Re-roll**, and **AI motion / Still** (still = pan/zoom, no GPU).
**Re-check facts** runs the fact-check again on the edited script. **Build preview** renders an animatic (stills +
pan/zoom + voice + music + captions) on the laptop CPU. **Approve & render** runs motion + assembly (one render
at a time, log in `runs/<run>/render.log`); **Reject** marks it rejected in the history with your note.
Terminal equivalents: `shorts approve RUN`, `shorts reject RUN --note "..."`. Any edit after approval resets it.

**The office** (http://localhost:8765/office, same server): the pipeline drawn as a 2D office, one desk per job
(Writer = script, Fact-checker = review, Casting, Voice booth = voice + align, Composer = music, Painter = images and
re-rolls, Director = the approve gate, Camera crew = LTX motion, Editor = assemble), drawn as a 1950s studio: no
computers (typewriter, bookshelf, phone, tape recorder, piano, drawing board, a camera on a dolly the operator rides,
an editing machine). When a new run appears, the director walks out with a megaphone and shouts one of ten lines
with its title ("Places, everybody! ... goes before the cameras today!"); the crew answers. He opens every replay
the same way, carries approved storyboards to the camera crew, and a click on his desk (or `/office?announce=Title`)
makes him do it again. The crew gathers around him to listen. Workers talk: on finishing a stage each
may brag (a chance per desk, e.g. the writer 50%: "Haha, I'm a darn genius! <the film's last line>"), a failure
is always spoken, and the fact-checker always complains ("Who wrote this baloney? Larry, you again?") when the script needed rewrites. The
lines are in the `SAY` table at the top of `office.html`. When casting finishes, a screen test shows the cast's portraits one by one on a quarter of the screen; when the
composer finishes a score, he plays its first 10 s (the browser plays sound only after the page has been clicked
once; the office video mixes the same 10 s in at those moments). The AI box is a 1950s fortune-teller booth (asleep when
the box is off, the magician at work when ComfyUI or the LLM is busy). A desk works while its
stage runs in any run's manifest or a storyboard job runs (re-roll, music, clip); the camera crew shows the render
progress. Finished stages of the last 24 h become handoffs: the worker carries a folder to the next desk. Idle
workers wander to the coffee machine, the sofa and the windows and chat. Storyboards waiting for approval pile up on
the director's desk; a failed stage shows a red "!" and its error. The AI box rack lights up and draws a cable to
the desks using it: it asks ComfyUI (`/queue`, `/system_stats`: what kind of workflow runs, VRAM) and llama-swap
(`/running`: the loaded model) every 5 s at most, and GPU work no run explains (a scratch script) still shows at
the right desk. `OFFICE_BOX_PROBE=false` stops those requests. **Replay a run** plays a finished run's day in
about a minute (each stage's time compressed; the real time is in the header); `/office?replay=<run id>` links to
one. Hover a desk for its tasks.

**A video of the office** (FullHD 1920x1080, not a Short; 2026-12-08). Start the recorder before a film and leave
it running: `nohup uv run shorts office record > scratch/office_rec.log &`. It polls the office every
`OFFICE_RECORD_EVERY` seconds (3) and writes each change to `runs/.office/journal-<time>.jsonl` (stop it with
`kill`). Afterwards `uv run shorts office video [journal] [-o out.mp4] [--minutes 3] [--start 2026-12-09T14:00]
[--end ...]` plays the journal back in the office page (`/office?video=1`) inside a headless Firefox
(`OFFICE_FIREFOX`, driven over Marionette, no extra packages) and encodes it at `OFFICE_VIDEO_FPS` (30). Busy
moments play near real speed; long waits shrink to seconds with a "▶▶ ×N" marker and a spinning wall clock. It opens
with a "Behind the scenes" title plate, the director announces a run created up to 15 min before the journal starts,
and a caption shows the date and time, the film and what the office is doing. 94 min of a film day became 2 min of
video in under 2 min of rendering.

The room is heard too (`OFFICE_VIDEO_SOUNDS`, on): the composer plays 5 s of each new score, the writer and
fact-checker type, the painter's pencil scratches, the camera crew's projector clatters and the editor's scissors snip
while their desk works; every speech bubble comes with muffled talk (the films' own lines through a wall), and the
voice booth plays 5 s of the run's recorded lines on fast-forward when it hands them over. The sounds are made in
`src/shorts/office_sounds.py` with numpy (no sound files). At the end the editor carries the film can to the
director: "It's finally done, boss!". The camera crew's shooting takes at most 5 s of video.

**Cleanup and archive** (right-click a run in the list): frees the disk once a film is finished. It first shows what it will do and asks. Afterwards the run folder holds only its own `.mp4` files (`final.mp4` or whatever you renamed it to) and `archive.zip`. Deleted: every other sound and video (clips, takes, segments, voice tracks, music) and the image versions you didn't pick (`images/candidates/`, `cast/candidates/`, `try_*.png`). Moved into `archive.zip`: everything else: every `.json`, the chosen `images/scene_NN.png`, the cast portraits and voice samples (`cast/<id>.png`, `cast/<id>_voice.wav`, so a re-make keeps the faces and voices), logs, captions, parallax layers. The run then leaves the storyboard list; unzip `archive.zip` into its folder to bring it back (re-rendering then needs voice, clips and music made again: `shorts resume RUN --force voice`). It can't run while the run has storyboard jobs.

## 9. YouTube upload

**Current practice (2026-11-18): manual upload in YouTube Studio.** It takes about a minute per video, and API uploads
need a Google audit first (see 9.2).

### 9.1 Manual upload (current)
For each approved, finished run:
1. **Get the video:** storyboard page → *Download* (or *Show in folder*): `runs/<run>/final.mp4`.
2. **Get the text:** the storyboard's **YouTube** panel (2026-12-09) drafts the title and the description from the
   script by [YOUTUBE_RULES.md](YOUTUBE_RULES.md): hashtags `#shorts`, the genre, `#1950s #retro`, the subject, and
   the AI note (`YOUTUBE_AI_NOTE`, empty by default: uploads carry YouTube's AI flag; H3 runs also `YOUTUBE_H3_NOTE`). Edit them, *Save & check* lists what breaks a rule (title over
   `YOUTUBE_TITLE_MAX_CHARS`, hashtags or quotes in it, no question for the comments, `#50s`...), then *Copy title* /
   *Copy description*. Edits are kept in `runs/<run>/youtube.json`; *Back to draft* drops them. The YouTube tags
   field: `tags` in `runs/<run>/script.json`.
3. **YouTube Studio → Create → Upload videos**, pick `final.mp4`:
   - **Title** and **Description**: paste. Keep the hashtags at the end of the description (e.g. `#shorts`).
   - **Audience: "No, it's not made for kids".** That matters for comments and ads.
   - *Show more* → **Altered content: "Yes"** when the visuals look realistic. YouTube's synthetic-content
     disclosure; comic/cartoon styles are usually clearly not real, but saying yes is the safe default.
   - *Show more* → **Tags**: paste the tag list. **Language**: the video's language. **Category**: e.g. Education.
   - Visibility: **Public**, or **Schedule** (1–2 per day at a steady time, see [PROMOTION.md](PROMOTION.md)).
4. **Pin a comment** with the source of the main fact (`runs/<run>/review.json` → the claims' `source` URLs).
5. **Record it:** `shorts history mark <run> -s uploaded --note "<youtube url>"`. Later, mark winners with
   `-s popular` (the idea writer learns from them).

A YouTube Short must be vertical and at most 3 minutes; all pipeline videos are 1080×1920 and well under that.

### 9.2 Automated upload via the YouTube Data API (later)
The code exists (`UPLOADER=youtube`, `shorts upload <run> [--publish-at ...]`): it sets title, description, tags,
category, language, made-for-kids, `containsSyntheticMedia` and scheduled publishing. Not yet tested against a real
channel.

Setup:
1. <https://console.cloud.google.com> → new project → *APIs & Services* → enable **YouTube Data API v3**.
2. *OAuth consent screen*: External, add your Google account as a **test user**.
3. *Credentials → Create credentials → OAuth client ID → Desktop app*. Download the JSON to `secrets/client_secret.json`.
4. `.env`: `UPLOADER=youtube`.
5. `uv run shorts upload runs/<run>`. The first time, a browser opens for consent and the token is cached in `secrets/`.
   With two channels on one Google account, pick the **right channel** on the consent screen.

Caveats:
- **Videos uploaded by an unverified API project are locked to _private_.** As far as we know they can't be made
  public afterwards (verify in Google's current YouTube API docs). Lifting it needs Google's **API compliance
  audit** (free; a form describing the app). Apply before switching to automated uploads.
- The default quota (10,000 units/day) allows about 6 uploads per day.
- First automated upload: upload one video **privately** to check the technical side (right channel, recognized
  as a Short, metadata, synthetic-content flag, scheduling, quality after YouTube's re-encode), then delete it.

---

## 10. First real run

```bash
uv run shorts ideas "black holes" -n 10            # brainstorm; review ideas/black-holes.json
uv run shorts make "black holes" -n 1 --until review   # draft + fact-check; read review.json
uv run shorts resume runs/<run>                     # continue: voice → … → final.mp4
uv run shorts redo runs/<run> --stage images --scene 3  # re-roll one bad scene
uv run shorts make "black holes" -n 5               # batch (stage by stage, models load once)
uv run shorts status
uv run shorts upload runs/<run>
```

Compare providers by keeping several env files (`.env.claude`, `.env.ollama`, …) and running `shorts -e .env.ollama make …`.

## 11. Troubleshooting

| Symptom | Fix |
|---|---|
| `invalid settings … extra inputs are not permitted` | Typo in a provider env var (e.g. `LLM_OLLAMA_MODLE`) |
| `cannot import provider module` | Install the extra: `uv sync --extra f5` / `whisper` / `youtube` / `claude` |
| `ComfyUI rejected the workflow … value not in list` | The model filename in the workflow doesn't match your `models/` folder; fix it in ComfyUI and re-export, or edit the JSON |
| `is a UI-format workflow` | Use *Export (API)*, not *Save* |
| I2V out of memory | Lower `MOTION_WIDTH/HEIGHT`, use GGUF experts, or `MOTION_SCENES=first:2`; failed scenes fall back to Ken Burns automatically |
| Captions in the wrong font | The font isn't in `assets/fonts/` or `CAPTION_FONT` isn't the exact family name |
| Run stopped at `review` | Script scored below `REVIEW_MIN_SCORE`: read `review.json`, then `shorts accept <run>` + `shorts resume <run>`, or `--force script` |
| `image QA disabled: … no vision support` | Load the model's `--mmproj`, or point `IMAGE_QA_LLM_PROVIDER` at a vision model |
| `no search results … ` | The network blocks some backends: reorder `SEARCH_DDGS_BACKENDS`, or use SearXNG |
| ComfyUI out of memory right after LLM stages | The LLM still holds VRAM: set `LLM_OPENAI_UNLOAD_URL` (llama-swap) or stop the server between stages |
| Voice sounds off / wrong words | Better reference clip with an exact `TTS_F5_REF_TEXT`; spell numbers out in the script prompt |
