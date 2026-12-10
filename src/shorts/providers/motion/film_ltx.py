"""LTX-2.3 for film shots (shorts film), in ComfyUI.

- with `audio` (a dialogue line): the lip-sync workflow (official "LTX-2.3: Image Audio to Video" template) makes
  the character speak that exact audio;
- without: the action workflow (official "LTX-2.3 image to video" template), which also generates the shot's
  sound effects and ambience from the prompt (kept in the mix for action shots).

If the lip-sync workflow file doesn't exist yet, dialogue shots use the action workflow with a "talking" prompt
(no lip sync); the dialogue audio comes from our own voice track either way.
"""

from __future__ import annotations

import math
import time
import uuid
from pathlib import Path

from shorts.comfy import template
from shorts.comfy.client import ComfyClient
from shorts.media import ffmpeg
from shorts.providers.base import MotionProvider, ProviderSettings


class FilmLTXSettings(ProviderSettings):
    action_workflow: Path = Path("workflows/film_action_ltx23.json")
    lipsync_workflow: Path = Path("workflows/film_lipsync_ltx23.json")
    # a speaking take with the speakers' film voices as references (MiniMax H3's ReferenceToVideo: H3 caught the
    # doctor's voice from 7 s of it, "very close", 2026-12-10); a missing file = no voice references (LTX has none)
    voice_workflow: Path = Path("workflows/none_voice.json")
    width: int = 576  # rendered at half this, then 2x latent upscale; 576x1024 keeps 10 s clips fast (~70 s) and
    height: int = 1024  # coherent on 16 GB; 720x1280 took 3.5x longer for 10 s and the character drifted
    fps: int = 25
    max_seconds: int = 10
    multishot: bool = False  # LTX-2.5: render a whole scene (2-4 shots with hard cuts) in one generation
    max_scene_seconds: int = 20
    enhance: bool = False  # LTX's prompt enhancer: tested 2026-11-20, it replaced the keyframe (new actor, new place)
    lead_in: float = 0.5  # LTX holds the first frame a moment before moving: render this much extra and cut it
    negative: str = ("pc game, console game, video game, cartoon, childish, ugly, text, subtitles, watermark, "
                     "modern clothes, smartphone, distorted face, morphing, glow, glowing lights, light beams, "
                     "laser, energy, lens flare, CGI, digital effects, neon, sparks, fireworks, glitter, "
                     "on-screen text, captions, names, title card, letters, words, subtitles, burned-in subtitles, "
                     "closed captions, lower third, typography")
    # Normalized Attention Guidance (ComfyUI core NAGuidance): the workflow samples at cfg 1.0 (the distilled LoRA), and
    # at cfg 1 the negative prompt above has no effect at all; NAG applies it inside attention instead. 0 = off (the
    # workflow as it is). Testing 2026-12-03 against faces turning to the camera and burned-in subtitles
    nag_scale: float = 0.0
    nag_alpha: float = 0.5
    nag_tau: float = 1.5
    style: str = "1950s science fiction film, photorealistic, 35mm film, practical effects, lit by ordinary film lights"


class FilmLTX(MotionProvider):
    name = "film_ltx"
    env_prefix = "MOTION_FILM_"
    Settings = FilmLTXSettings
    settings: FilmLTXSettings

    def __init__(self, settings, app):
        super().__init__(settings, app)
        self._client = ComfyClient(app.comfy_url, app.comfy_timeout, app.comfy_poll_interval)

    speaks = True  # can generate a shot where the character speaks the line (prompt with the quoted line)

    @property
    def multishot(self) -> bool:
        return self.settings.multishot

    def describe(self) -> str:
        return "film_ltx"

    @property
    def lipsync_available(self) -> bool:
        return self.settings.lipsync_workflow.exists()

    @property
    def voice_refs(self) -> bool:
        """Takes can speak in the characters' own recorded voices (cast/<id>_filmvoice.wav)."""
        return self.settings.voice_workflow.exists()

    def animate(self, *, image: Path, prompt: str, camera: str, duration: float, seed: int, out_path: Path,
                accents: tuple[float, ...] = (), audio: Path | None = None, speech: bool = False,
                voices: tuple[Path, ...] | list[Path] = ()) -> Path:
        """`voices`: the speakers' film voices, <Audio 1>.. in the prompt (with the voice workflow only)."""
        s = self.settings
        want = duration + s.lead_in
        cap = s.max_scene_seconds if "A hard cut transitions" in prompt else s.max_seconds
        seconds = max(1, min(cap, math.ceil(want)))
        values = {"image": self._client.upload_image(image), "seed": seed, "width": s.width, "height": s.height,
                  "fps": s.fps, "seconds": seconds, "negative": s.negative, "filename_prefix": "shorts/film",
                  "enhance": s.enhance}
        if audio is not None and self.lipsync_available:
            wf = template.load(s.lipsync_workflow)
            padded = out_path.with_name(out_path.stem + "_line.wav")  # the line starts after the lead-in we cut
            ffmpeg.run(["-i", audio, "-af", f"adelay=delays={round(s.lead_in * 1000)}:all=1", padded])
            values["audio"] = self._client.upload_image(padded)
            padded.unlink(missing_ok=True)
            values["seconds"] = round(min(want, s.max_seconds), 2)  # exact shot length (a float input)
            values["prompt"] = f"{s.style}. {prompt} The person speaks the words, lip sync, natural facial expression."
        elif speech and voices and self.voice_refs:  # H3 speaks the lines in the voices of the references
            wf = template.load(s.voice_workflow)
            values["prompt"] = f"{s.style}. {prompt}"
            values["voice_1"] = self._client.upload_image(Path(voices[0]))
            add_voices(wf, [self._client.upload_image(Path(v)) for v in voices[1:]])
        elif speech:  # the prompt quotes the line: LTX acts and speaks it
            wf = template.load(s.action_workflow)
            values["prompt"] = f"{s.style}. {prompt}"
        else:
            wf = template.load(s.action_workflow)
            talk = " The person talks, mouth moving." if audio is not None else ""
            values["prompt"] = f"{s.style}. {prompt}{talk} No speech, no dialogue, no voices."
        need = template.placeholders(wf)
        self.log.info("film shot %s: %ds%s", image.name, seconds,
                      " (lip sync)" if "audio" in need and audio is not None else "")
        raw = out_path.with_name(out_path.stem + "_raw" + out_path.suffix)
        tick = None
        if "preview_prefix" in need:  # H3: an early look at the take (its guess after 6 of 20 steps, ~1/3 of the
            # time) saved next to the clip while the render goes on, so a bad take can be stopped (2026-12-09)
            tag = f"preview_{uuid.uuid4().hex[:12]}"
            values["preview_prefix"] = f"shorts/{tag}"
            preview = preview_path(out_path)
            preview.unlink(missing_ok=True)
            last = [0.0]

            def tick() -> None:
                if preview.exists() or time.monotonic() - last[0] < 10:
                    return
                last[0] = time.monotonic()
                try:
                    if self._client.fetch(f"{tag}_00001_.mp4", "shorts", preview):
                        self.log.info("film shot %s: preview ready: %s", image.name, preview.name)
                except Exception as e:  # noqa: BLE001 - a missing preview never stops the render
                    self.log.debug("preview not fetched: %s", e)
        filled = template.fill(wf, {k: v for k, v in values.items() if k in need})
        if s.nag_scale > 0:
            add_nag(filled, s.nag_scale, s.nag_alpha, s.nag_tau)
        got = self._client.run(filled, raw, kind="video", tick=tick)
        cut = s.lead_in
        if speech and cut > 0:  # LTX sometimes speaks from the first frame: the cut took the reporter's "I"
            # (the lake's shot 2, 2026-11-23), so stop it just before the voice starts
            start = speech_onset(got)
            if start is not None and start < cut + 0.1:
                cut = max(0.0, start - 0.12)
                self.log.info("film shot %s: the line starts at %.2f s, cutting %.2f s", image.name, start, cut)
        if cut > 0:  # cut the still lead-in (video and audio together, so lip sync stays aligned)
            ffmpeg.run(["-ss", f"{cut:.3f}", "-i", got, "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", out_path])
            got.unlink(missing_ok=True)
            return out_path
        got.replace(out_path)
        return out_path

    def unload(self) -> None:
        self._client.free()


VOICE_NODE = "50"  # the voice workflow's LoadAudio for <Audio 1>; its reference node is wired by "ref_audio_1"


def add_voices(wf: dict, names: list[str]) -> None:
    """More reference voices for the voice workflow (<Audio 2>, <Audio 3>): a LoadAudio each, wired into the node
    that takes ref_audios.ref_audio_1."""
    ref = next(k for k, n in wf.items() if "ref_audios.ref_audio_1" in n.get("inputs", {}))
    for k, name in enumerate(names, start=2):
        node = str(int(VOICE_NODE) + k - 1)
        wf[node] = {"class_type": "LoadAudio", "inputs": {"audio": name}}
        wf[ref]["inputs"][f"ref_audios.ref_audio_{k}"] = [node, 0]


def preview_path(clip: Path) -> Path:
    """Where the early preview of a clip being rendered is kept (next to it)."""
    return clip.with_name(clip.stem + "_preview.mp4")


def speech_onset(clip: Path) -> float | None:
    """When the voice starts in a clip's sound (seconds), from the speech band's loudness; None = no sound."""
    import subprocess

    import numpy as np

    raw = subprocess.run([ffmpeg.ffmpeg_bin(), "-v", "error", "-i", str(clip), "-vn", "-ac", "1", "-ar", "16000",
                          "-af", "highpass=f=250,lowpass=f=3500", "-f", "f32le", "-"], capture_output=True).stdout
    return onset(np.frombuffer(raw, np.float32), 16000)


def onset(samples, rate: int, win: float = 0.02, rel_db: float = -14.0) -> float | None:
    """The first moment the level comes within rel_db of the loudest stretch (speech is the loudest part of a
    talking shot; a quieter ambience before it doesn't count)."""
    import numpy as np

    n = int(rate * win)
    if len(samples) < n:
        return None
    frames = samples[: len(samples) // n * n].reshape(-1, n)
    rms = np.sqrt((frames.astype(np.float64) ** 2).mean(axis=1))
    loud = np.percentile(rms, 95)
    if loud <= 1e-5:
        return None
    above = np.nonzero(rms >= loud * 10 ** (rel_db / 20))[0]
    return float(above[0] * win) if len(above) else None


def add_nag(wf: dict, scale: float, alpha: float, tau: float) -> int:
    """Put one NAGuidance node between the model and every CFGGuider of an API workflow; returns how many guiders."""
    guiders = [n for n in wf.values() if n.get("class_type") == "CFGGuider"]
    nag_ids: dict[tuple, str] = {}  # one NAG node per distinct model source
    for g in guiders:
        src = tuple(g["inputs"]["model"])
        if src not in nag_ids:
            nid = f"nag_{len(nag_ids) + 1}"
            wf[nid] = {"class_type": "NAGuidance", "inputs": {"model": list(src), "nag_scale": scale,
                                                              "nag_alpha": alpha, "nag_tau": tau}}
            nag_ids[src] = nid
        g["inputs"]["model"] = [nag_ids[src], 0]
    return len(guiders)
