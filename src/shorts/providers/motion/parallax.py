"""2.5D parallax ("motion comic"): the scene's subject is cut out and moves over its own background.

1. Cut-out: a subject mask from ComfyUI's built-in background removal (BiRefNet, `workflows/cutout_birefnet.json`).
2. Fill: the hole behind the subject is painted in with LaMa (ONNX, on this machine, ~1 GB RAM, ~3 s), so the
   background can move without showing a gap.
3. Render: background and subject get different zoom/pan (subject more), plus a slight bob, piped into ffmpeg.

Layers are cached per image in the run's `layers/` folder (re-rolled images get new layers).
Scenes without a clear subject (mask too small or covering most of the frame) raise ProviderError, so the
motion stage falls back to the next provider (Ken Burns).
"""

from __future__ import annotations

import hashlib
import json
import math
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from shorts.media import ffmpeg
from shorts.providers.base import MotionProvider, ProviderError, ProviderSettings


class ParallaxSettings(ProviderSettings):
    cutout: str = "comfyui"  # comfyui (BiRefNet on the GPU box) | mock (an ellipse, for tests)
    cutout_workflow: Path = Path("workflows/cutout_birefnet.json")
    fill: str = "lama"  # lama (ONNX model, best) | blur (no model: smeared surroundings)
    lama_model: Path = Path("models/lama.onnx")
    min_subject: float = 0.03  # mask share of the picture below this = no subject -> fallback
    max_subject: float = 0.85  # above this the subject is the whole picture -> fallback
    large_subject: float = 0.5  # above this: push-in only and gentler moves, so the filled area stays covered
    strength: float = 1.0  # scales all movement
    bob: float = 5.0  # subject bob amplitude in output pixels (0 = off)
    punch: float = 0.04  # extra subject zoom on the narration's accent word (0 = off)
    particles: int = 24  # drifting motes in front of the subject (0 = off)
    crf: int = 17
    preset: str = "veryfast"


def _ease(t: float) -> float:
    return 0.5 - 0.5 * math.cos(math.pi * t)


def _punch(d: float) -> float:
    """Beat envelope `d` seconds after an accent: fast rise (0.12 s), then settles at 45%."""
    if d < 0:
        return 0.0
    if d < 0.12:
        x = d / 0.12
        return 1 - (1 - x) ** 3
    return 0.45 + 0.55 * math.exp(-(d - 0.12) / 0.18)


class _Motes:
    """Soft light specks in front of everything, drifting up and moving more than the subject (closest layer)."""

    def __init__(self, n: int, W: int, H: int, seed: int, tint: tuple[int, int, int]):
        rng = np.random.default_rng(seed)
        k = W / 1080
        self.items = []
        for _ in range(n):
            r = float(rng.uniform(2, 7)) * k
            size = int(r * 6) + 2
            dot = Image.new("L", (size, size), 0)
            ImageDraw.Draw(dot).ellipse((size / 2 - r, size / 2 - r, size / 2 + r, size / 2 + r),
                                        fill=int(rng.uniform(70, 170)))
            dot = dot.filter(ImageFilter.GaussianBlur(r * float(rng.uniform(0.4, 1.2))))
            self.items.append({
                "mask": dot, "color": Image.new("RGB", (size, size), tint),
                "x": float(rng.uniform(0, W)), "y": float(rng.uniform(0, H)),
                "vy": -float(rng.uniform(12, 35)) * k, "sway": float(rng.uniform(4, 14)) * k,
                "phase": float(rng.uniform(0, 2 * math.pi)), "depth": float(rng.uniform(1.4, 2.4)),
            })
        self.W, self.H = W, H

    def draw(self, frame: Image.Image, sec: float, dx: float, dy: float) -> None:
        for m in self.items:
            size = m["mask"].width
            x = (m["x"] + dx * m["depth"] + m["sway"] * math.sin(sec * 0.9 + m["phase"])) % (self.W + size) - size
            y = (m["y"] + m["vy"] * sec + dy * m["depth"]) % (self.H + size) - size
            frame.paste(m["color"], (int(x), int(y)), m["mask"])


def _tint(img: Image.Image) -> tuple[int, int, int]:
    """A light colour from the picture's own palette (the brightest 3% of pixels, lifted towards white)."""
    a = np.asarray(img.resize((96, 168)), np.float32).reshape(-1, 3)
    lum = a @ np.float32([0.299, 0.587, 0.114])
    top = a[lum >= np.percentile(lum, 97)].mean(axis=0)
    return tuple(int(v) for v in (top * 0.6 + 255 * 0.4))


def _view(img: Image.Image, W: int, H: int, zoom: float, cx: float, cy: float, dx: float, dy: float) -> Image.Image:
    """Camera view: `img` scaled to cover W×H, times `zoom` around source point (cx, cy), shifted by (dx, dy) px."""
    base = max(W / img.width, H / img.height)
    s = base * zoom
    ox = img.width / 2 + (cx - img.width / 2) * (1 - base / s)
    oy = img.height / 2 + (cy - img.height / 2) * (1 - base / s)
    return img.transform((W, H), Image.Transform.AFFINE,
                         (1 / s, 0, ox - (W / 2 + dx) / s, 0, 1 / s, oy - (H / 2 + dy) / s),
                         resample=Image.Resampling.BICUBIC)


# camera -> (background pan, subject pan) direction in output pixels per unit of movement, and subject zoom gain
_PANS = {"pan_left": (1, 0), "pan_right": (-1, 0), "pan_up": (0, 1), "pan_down": (0, -1)}


class Parallax(MotionProvider):
    name = "parallax"
    env_prefix = "MOTION_PARALLAX_"
    Settings = ParallaxSettings
    settings: ParallaxSettings

    def __init__(self, settings, app):
        super().__init__(settings, app)
        self._client = None
        self._lama = None

    def describe(self) -> str:
        return f"parallax:{self.settings.cutout}+{self.settings.fill}"

    def verify(self) -> None:
        if self.settings.cutout == "comfyui" and not self.settings.cutout_workflow.exists():
            raise ProviderError(f"cut-out workflow not found: {self.settings.cutout_workflow}")
        if self.settings.fill == "lama":
            if not self.settings.lama_model.exists():
                raise ProviderError(f"LaMa model not found: {self.settings.lama_model} (download lama_fp32.onnx, "
                                    f"see SETUP; or MOTION_PARALLAX_FILL=blur)")
            try:
                import onnxruntime  # noqa: F401
            except ImportError as e:
                raise ProviderError("onnxruntime is not installed (uv sync --extra parallax)") from e

    # ------------------------------------------------------------ layers
    def _mask(self, image: Path, dest: Path) -> np.ndarray:
        img = Image.open(image)
        if self.settings.cutout == "mock":
            m = Image.new("L", img.size, 0)
            w, h = img.size
            ImageDraw.Draw(m).ellipse((w * 0.3, h * 0.3, w * 0.7, h * 0.7), fill=255)
            m.save(dest)
        elif self.settings.cutout == "comfyui":
            from shorts.comfy import template
            from shorts.comfy.client import ComfyClient

            if self._client is None:
                self._client = ComfyClient(self.app.comfy_url, self.app.comfy_timeout, self.app.comfy_poll_interval)
            wf = template.fill(template.load(self.settings.cutout_workflow),
                               {"image": self._client.upload_image(image), "filename_prefix": "shorts/cutout"})
            got = self._client.run(wf, dest, kind="image")
            if got != dest:
                Image.open(got).convert("L").save(dest)
                got.unlink()
        else:
            raise ProviderError(f"unknown MOTION_PARALLAX_CUTOUT '{self.settings.cutout}' (comfyui | mock)")
        m = Image.open(dest).convert("L")
        if m.size != img.size:
            m = m.resize(img.size, Image.Resampling.BILINEAR)
        return np.asarray(m, np.float32) / 255

    def _fill(self, img: Image.Image, hole: Image.Image) -> Image.Image:
        """Paint the background in where `hole` (L, 255 = subject + margin) is."""
        if self.settings.fill == "blur":
            filled = img.filter(ImageFilter.GaussianBlur(40))
        elif self.settings.fill == "lama":
            if self._lama is None:
                import onnxruntime as ort

                so = ort.SessionOptions()
                so.enable_cpu_mem_arena = False
                so.enable_mem_pattern = False
                so.intra_op_num_threads = 2
                self._lama = ort.InferenceSession(str(self.settings.lama_model), so,
                                                  providers=["CPUExecutionProvider"])
            x = np.asarray(img.resize((512, 512), Image.Resampling.BICUBIC), np.float32) / 255
            m = (np.asarray(hole.resize((512, 512), Image.Resampling.BILINEAR), np.float32) > 127).astype(np.float32)
            y = self._lama.run(None, {"image": x.transpose(2, 0, 1)[None], "mask": m[None, None]})[0][0]
            y = y.transpose(1, 2, 0)
            y = y / 255 if y.max() > 1.5 else y
            filled = Image.fromarray((y.clip(0, 1) * 255).astype(np.uint8)).resize(img.size,
                                                                                    Image.Resampling.BICUBIC)
        else:
            raise ProviderError(f"unknown MOTION_PARALLAX_FILL '{self.settings.fill}' (lama | blur)")
        soft = hole.filter(ImageFilter.GaussianBlur(6))
        return Image.composite(filled, img, soft)

    def layers(self, image: Path, cache_dir: Path) -> tuple[Image.Image, Image.Image, float, tuple[float, float]]:
        """(background RGB, subject RGBA, subject share of the picture, subject centre) for `image`, cached."""
        cache_dir.mkdir(parents=True, exist_ok=True)
        key = hashlib.sha1(image.read_bytes()).hexdigest()[:12]
        info_p, mask_p, bg_p = (cache_dir / f"{key}.json", cache_dir / f"{key}_mask.png", cache_dir / f"{key}_bg.png")
        img = Image.open(image).convert("RGB")
        if info_p.exists() and mask_p.exists():
            info = json.loads(info_p.read_text())
            alpha = np.asarray(Image.open(mask_p).convert("L"), np.float32) / 255
        else:
            alpha = self._mask(image, mask_p)
            sel = alpha > 0.5
            ys, xs = np.nonzero(sel)
            centre = [float(xs.mean()), float(ys.mean())] if len(xs) else [img.width / 2, img.height / 2]
            info = {"image": image.name, "subject": round(float(sel.mean()), 4), "centre": centre}
            info_p.write_text(json.dumps(info))
        share, centre = info["subject"], tuple(info["centre"])
        if not self.settings.min_subject <= share <= self.settings.max_subject:
            raise ProviderError(f"subject covers {share:.0%} of the picture (parallax needs "
                                f"{self.settings.min_subject:.0%}-{self.settings.max_subject:.0%})")
        if bg_p.exists():
            bg = Image.open(bg_p).convert("RGB")
        else:
            hole = Image.fromarray(((alpha > 0.3) * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(31))
            bg = self._fill(img, hole)
            bg.save(bg_p)
        fg = img.copy()
        fg.putalpha(Image.fromarray((alpha * 255).astype(np.uint8)))
        return bg, fg, share, centre

    # ------------------------------------------------------------ render
    def animate(self, *, image: Path, prompt: str, camera: str, duration: float, seed: int, out_path: Path,
                accents: tuple[float, ...] = (), audio: Path | None = None) -> Path:
        W, H, fps = self.app.video_width, self.app.video_height, self.app.video_fps
        bg, fg, share, (cx, cy) = self.layers(image, out_path.parent.parent / "layers")
        large = share > self.settings.large_subject
        k = self.settings.strength * (0.6 if large else 1.0)
        A = 0.025 * W * k  # base movement in output pixels
        pan = None if large else _PANS.get(camera)  # a big subject only pushes in, so it keeps covering the fill
        zoom_out = camera == "zoom_out" and not large
        motes = _Motes(self.settings.particles, W, H, seed, _tint(bg)) if self.settings.particles > 0 else None
        n = max(1, round(duration * fps))
        cmd = [ffmpeg.ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y",
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
               "-c:v", "libx264", "-preset", self.settings.preset, "-crf", str(self.settings.crf),
               "-pix_fmt", "yuv420p", str(out_path)]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            for i in range(n):
                sec = i / fps
                e = _ease(i / max(1, n - 1))
                e = 1 - e if zoom_out else e
                if pan:  # background drifts one way, the subject (closer) the other way and further
                    bdx, bdy = pan[0] * A * 0.6 * e, pan[1] * A * 0.6 * e
                    fdx, fdy = -pan[0] * A * e, -pan[1] * A * e
                    bz, fz = 1.08, 1.08 + 0.04 * k * e
                else:  # push in (or pull out): the subject grows faster than the background
                    bdx, bdy, fdx, fdy = A * e, 0.0, -A * 0.8 * e, -A * 0.4 * e
                    bz, fz = 1.06 + 0.03 * k * e, 1.06 + 0.12 * k * e
                beat = max((_punch(sec - a) for a in accents), default=0.0)
                fz += self.settings.punch * beat
                bz += self.settings.punch * 0.25 * beat
                bob = self.settings.bob * math.sin(2 * math.pi * 0.25 * sec)
                frame = _view(bg, W, H, bz, bg.width / 2, bg.height / 2, bdx, bdy)
                front = _view(fg, W, H, fz, cx, cy, fdx, fdy + bob)
                frame.paste(front, (0, 0), front)
                if motes:
                    motes.draw(frame, sec, fdx, fdy)
                proc.stdin.write(frame.tobytes())
        except BrokenPipeError:
            pass
        finally:
            proc.stdin.close()
            err = proc.stderr.read().decode(errors="replace")
            proc.wait()
        if proc.returncode != 0:
            raise ProviderError(f"parallax encode failed: {err[-1000:]}")
        return out_path

    def unload(self) -> None:
        self._lama = None
        if self._client is not None:
            self._client.free()
