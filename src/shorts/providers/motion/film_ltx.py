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
from pathlib import Path

from shorts.comfy import template
from shorts.comfy.client import ComfyClient
from shorts.providers.base import MotionProvider, ProviderSettings


class FilmLTXSettings(ProviderSettings):
    action_workflow: Path = Path("workflows/film_action_ltx23.json")
    lipsync_workflow: Path = Path("workflows/film_lipsync_ltx23.json")
    width: int = 720
    height: int = 1280
    fps: int = 25
    max_seconds: int = 7
    negative: str = ("pc game, console game, video game, cartoon, childish, ugly, text, subtitles, watermark, "
                     "modern clothes, smartphone, distorted face, morphing, glow, glowing lights, light beams, "
                     "laser, energy, lens flare, CGI, digital effects, neon")
    style: str = ("1950s science fiction film, photorealistic, 35mm film, practical special effects only (miniature "
                  "models on wires, smoke, sparks, rubber suits), lit by ordinary film lights")


class FilmLTX(MotionProvider):
    name = "film_ltx"
    env_prefix = "MOTION_FILM_"
    Settings = FilmLTXSettings
    settings: FilmLTXSettings

    def __init__(self, settings, app):
        super().__init__(settings, app)
        self._client = ComfyClient(app.comfy_url, app.comfy_timeout, app.comfy_poll_interval)

    def describe(self) -> str:
        return "film_ltx"

    @property
    def lipsync_available(self) -> bool:
        return self.settings.lipsync_workflow.exists()

    def animate(self, *, image: Path, prompt: str, camera: str, duration: float, seed: int, out_path: Path,
                accents: tuple[float, ...] = (), audio: Path | None = None) -> Path:
        s = self.settings
        seconds = max(1, min(s.max_seconds, math.ceil(duration)))
        values = {"image": self._client.upload_image(image), "seed": seed, "width": s.width, "height": s.height,
                  "fps": s.fps, "seconds": seconds, "negative": s.negative, "filename_prefix": "shorts/film"}
        if audio is not None and self.lipsync_available:
            wf = template.load(s.lipsync_workflow)
            values["audio"] = self._client.upload_image(audio)
            values["seconds"] = round(min(duration, s.max_seconds), 2)  # exact shot length (a float input)
            values["prompt"] = f"{s.style}. {prompt} The person speaks the words, lip sync, natural facial expression."
        else:
            wf = template.load(s.action_workflow)
            talk = " The person talks, mouth moving." if audio is not None else ""
            values["prompt"] = f"{s.style}. {prompt}{talk} No speech, no dialogue, no voices."
        need = template.placeholders(wf)
        self.log.info("film shot %s: %ds%s", image.name, seconds,
                      " (lip sync)" if "audio" in need and audio is not None else "")
        return self._client.run(template.fill(wf, {k: v for k, v in values.items() if k in need}), out_path,
                                kind="video")

    def unload(self) -> None:
        self._client.free()
