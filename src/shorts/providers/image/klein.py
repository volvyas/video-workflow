"""FLUX.2 klein 4B in ComfyUI: text-to-image, or an edit that keeps the people/creatures of up to N reference
images (film shots built from the cast portraits). Apache-2.0 weights; the graph is built in code
(shorts.comfy.klein) because the number of references varies per shot."""

from __future__ import annotations

from pathlib import Path

from shorts.comfy.client import ComfyClient
from shorts.comfy.klein import klein_edit_graph
from shorts.providers.base import ImageProvider, ProviderError, ProviderSettings


class KleinSettings(ProviderSettings):
    unet: str = "flux-2-klein-4b-fp8.safetensors"
    clip: str = "qwen_3_4b.safetensors"
    vae: str = "flux2-vae.safetensors"
    steps: int = 4
    max_refs: int = 2  # three references merged faces in tests (2026-11-20); keep it at 2
    ref_megapixels: float = 1.0


class KleinImage(ImageProvider):
    name = "klein"
    env_prefix = "IMAGE_KLEIN_"
    Settings = KleinSettings
    settings: KleinSettings

    def __init__(self, settings, app):
        super().__init__(settings, app)
        self._client = ComfyClient(app.comfy_url, app.comfy_timeout, app.comfy_poll_interval)
        self._uploaded: dict[Path, str] = {}

    def describe(self) -> str:
        return f"klein:{self.settings.unet}"

    def _upload(self, p: Path) -> str:
        if p not in self._uploaded:
            self._uploaded[p] = self._client.upload_image(p)
        return self._uploaded[p]

    def generate(self, *, prompt: str, negative: str, width: int, height: int, seed: int, out_path: Path,
                 refs: tuple[Path, ...] = ()) -> Path:
        if len(refs) > self.settings.max_refs:
            raise ProviderError(f"{len(refs)} reference images (max {self.settings.max_refs})")
        s = self.settings
        wf = klein_edit_graph(refs=[self._upload(Path(r)) for r in refs], prompt=prompt, width=width // 16 * 16,
                              height=height // 16 * 16, seed=seed, steps=s.steps, unet=s.unet, clip=s.clip,
                              vae=s.vae, ref_megapixels=s.ref_megapixels, filename_prefix="shorts/shot")
        got = self._client.run(wf, out_path)
        if got != out_path:
            got.replace(out_path)
        return out_path

    def unload(self) -> None:
        self._client.free()
