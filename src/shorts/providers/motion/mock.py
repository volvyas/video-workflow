"""Mock motion: static image held for the duration (fast ffmpeg encode)."""

from __future__ import annotations

from pathlib import Path

from shorts.media import ffmpeg
from shorts.providers.base import MotionProvider, ProviderError, ProviderSettings


class MockMotionSettings(ProviderSettings):
    fail: bool = False  # simulate a failing provider to test fallback
    audio: bool = False  # add a tone track (like LTX's generated sound)
    speaks: bool = False  # act like a model that can speak the line (films)


class MockMotion(MotionProvider):
    name = "mock"
    env_prefix = "MOTION_MOCK_"
    Settings = MockMotionSettings
    settings: MockMotionSettings

    @property
    def speaks(self) -> bool:
        return self.settings.speaks

    def animate(self, *, image: Path, prompt: str, camera: str, duration: float, seed: int, out_path: Path,
                accents: tuple[float, ...] = (), audio: Path | None = None, speech: bool = False) -> Path:
        if self.settings.fail:
            raise ProviderError("mock motion failure (MOTION_MOCK_FAIL=true)")
        tone = ["-f", "lavfi", "-i", f"sine=frequency=220:duration={duration:.3f}"] if self.settings.audio else []
        ffmpeg.run(["-loop", "1", "-i", image, *tone, "-t", f"{duration:.3f}", "-r", "16",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
                    *(["-c:a", "aac", "-shortest"] if tone else []), out_path])
        return out_path
