"""Mock motion: static image held for the duration (fast ffmpeg encode)."""

from __future__ import annotations

from pathlib import Path

from shorts.media import ffmpeg
from shorts.providers.base import MotionProvider, ProviderError, ProviderSettings


class MockMotionSettings(ProviderSettings):
    fail: bool = False  # simulate a failing provider to test fallback
    audio: bool = False  # add a tone track (like LTX's generated sound)
    speaks: bool = False  # act like a model that can speak the line (films)
    multishot: bool = False  # act like LTX-2.5: hard cuts where the prompt says 'A hard cut transitions'


class MockMotion(MotionProvider):
    name = "mock"
    env_prefix = "MOTION_MOCK_"
    Settings = MockMotionSettings
    settings: MockMotionSettings

    @property
    def speaks(self) -> bool:
        return self.settings.speaks

    @property
    def multishot(self) -> bool:
        return self.settings.multishot

    def animate(self, *, image: Path, prompt: str, camera: str, duration: float, seed: int, out_path: Path,
                accents: tuple[float, ...] = (), audio: Path | None = None, speech: bool = False) -> Path:
        if self.settings.fail:
            raise ProviderError("mock motion failure (MOTION_MOCK_FAIL=true)")
        cuts = prompt.count("A hard cut transitions")
        if self.settings.multishot and cuts:  # n flat-colour segments with hard cuts between them
            n = cuts + 1
            seg = duration / n
            colors = ["0x203040", "0xd0a020", "0x30a050", "0xa03030", "0x6040c0"]
            args = []
            for k in range(n):
                args += ["-f", "lavfi", "-i", f"color=c={colors[k % len(colors)]}:s=216x384:r=16:d={seg:.3f}"]
            args += ["-f", "lavfi", "-i", f"sine=frequency=220:duration={duration:.3f}"]
            chain = "".join(f"[{k}:v]" for k in range(n)) + f"concat=n={n}:v=1:a=0[v]"
            ffmpeg.run([*args, "-filter_complex", chain, "-map", "[v]", "-map", f"{n}:a", "-c:v", "libx264",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", out_path])
            return out_path
        tone = ["-f", "lavfi", "-i", f"sine=frequency=220:duration={duration:.3f}"] if self.settings.audio else []
        ffmpeg.run(["-loop", "1", "-i", image, *tone, "-t", f"{duration:.3f}", "-r", "16",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
                    *(["-c:a", "aac", "-shortest"] if tone else []), out_path])
        return out_path
