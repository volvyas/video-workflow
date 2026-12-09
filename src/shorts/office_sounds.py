"""The office video's workshop sounds (the user, 2026-12-09: "we need to add mumbling, typewriter sounds, the voice
booth could play 5 seconds of recorded voices very fast, the painter a pencil on paper, the camera a projector, the
editor scissors").

Everything is made here with numpy, no sound files in the repo and no paid service: the typewriter, pencil,
projector and scissors are synthesized; the mumbling is the films' own recorded lines muffled through a wall (a low
pass); the voice booth plays a run's voice track at 2.2x speed. `track()` mixes the page's cues into one mono wav.
"""

from __future__ import annotations

import subprocess
import wave
from pathlib import Path
from typing import Any

import numpy as np

SR = 48000
# How loud each sound sits under the composer's score (1.0); the user hears the room, not a sound effects reel.
GAIN = {"typewriter": 0.75, "pencil": 0.55, "projector": 0.35, "scissors": 0.75, "mumble": 0.22, "booth": 0.5,
        "speech": 0.6}  # the director's megaphone speech: louder and clearer than the room's talk (2026-12-09)
LOOPED = {"typewriter", "pencil", "projector", "scissors"}  # played for as long as the desk works


def _band(x: np.ndarray, lo: float, hi: float) -> np.ndarray:
    """Keep only lo..hi Hz (an FFT mask: plenty for short sounds)."""
    f = np.fft.rfft(x)
    hz = np.fft.rfftfreq(len(x), 1 / SR)
    f[(hz < lo) | (hz > hi)] = 0
    return np.fft.irfft(f, len(x))


def _norm(x: np.ndarray, peak: float = 0.9) -> np.ndarray:
    m = float(np.max(np.abs(x))) if len(x) else 0.0
    return x * (peak / m) if m > 0 else x


def _ping(rng: np.random.Generator, ms: float, freqs: tuple[float, ...], decay: float, noise: float = 0.5) -> np.ndarray:
    """A short struck sound: damped sines plus a little noise."""
    n = int(SR * ms / 1000)
    t = np.arange(n) / SR
    env = np.exp(-t * decay)
    s = sum(np.sin(2 * np.pi * f * t + rng.uniform(0, 6.28)) / (i + 1) for i, f in enumerate(freqs))
    return (s + noise * rng.standard_normal(n)) * env


def _put(buf: np.ndarray, x: np.ndarray, at: int, gain: float = 1.0) -> None:
    if at < 0:  # starts before the buffer: keep the part inside
        x, at = x[-at:], 0
    if at >= len(buf) or not len(x):
        return
    x = x[: len(buf) - at]
    buf[at:at + len(x)] += gain * x


def _strike(rng: np.random.Generator, heavy: float = 1.0) -> np.ndarray:
    """One key of a typewriter: the type bar's sharp crack on the platen (noise, a few ms), the machine's dull body
    thump, and the key's softer tick coming back up. `heavy` > 1: the space bar or the carriage's last clunk."""
    n = int(0.08 * SR)
    t = np.arange(n) / SR
    crack = _band(rng.standard_normal(n), 900, 9000) * np.exp(-t * 900 / heavy)
    body = np.sin(2 * np.pi * rng.uniform(100, 160) / heavy * t) * np.exp(-t * 60 / heavy) * 0.35 * heavy
    mid = _band(rng.standard_normal(n), 250, 1400) * np.exp(-t * 200 / heavy) * 0.5
    x = crack + body + mid
    k = int(rng.uniform(0.016, 0.028) * SR)  # the key returns
    x[k:] += 0.25 * _band(rng.standard_normal(n - k), 1500, 7000) * np.exp(-t[: n - k] * 1400)
    return x


def typewriter(seconds: float, rng: np.random.Generator) -> np.ndarray:
    """A typist: words of key strikes, the space bar, now and then the bell, the carriage return's ratchet and its
    clunk (2026-12-09: the first version's tonal pings "sounded weird": a real key is a noisy mechanical crack)."""
    buf = np.zeros(int(SR * seconds))
    t, next_return = 0.2, rng.uniform(3.5, 6.0)
    while t < seconds:
        for _ in range(rng.integers(2, 8)):  # one word
            _put(buf, _strike(rng), int(t * SR), rng.uniform(0.55, 1.0))
            t += rng.uniform(0.09, 0.2)
        _put(buf, _strike(rng, 1.6), int(t * SR), 0.6)  # the space bar
        t += rng.uniform(0.15, 0.4)
        if t > next_return:
            bell = _ping(rng, 900, (2350, 2350 * 2.76, 2350 * 5.4), 5, noise=0.0)
            _put(buf, bell, int(t * SR), 0.18)
            for k in range(18):  # the ratchet as the carriage slides back
                _put(buf, _band(rng.standard_normal(400), 1500, 6000) * np.exp(-np.arange(400) / 60),
                     int((t + 0.3 + k * 0.022) * SR), 0.35)
            _put(buf, _strike(rng, 2.2), int((t + 0.3 + 18 * 0.022) * SR), 0.9)  # the carriage stops
            t += 1.1
            next_return = t + rng.uniform(3.5, 6.0)
    return _norm(buf)


def pencil(seconds: float, rng: np.random.Generator) -> np.ndarray:
    """Strokes of graphite on paper: scratchy band-passed noise, each stroke rising and falling."""
    buf = np.zeros(int(SR * seconds))
    t = 0.1
    while t < seconds:
        d = rng.uniform(0.12, 0.45)
        n = int(d * SR)
        x = np.arange(n) / n
        env = np.sin(np.pi * x) ** 0.7 * (0.7 + 0.3 * np.sin(2 * np.pi * x * rng.uniform(3, 8)))
        _put(buf, _band(rng.standard_normal(n), 1800, 7000) * env, int(t * SR), rng.uniform(0.5, 1.0))
        t += d + rng.uniform(0.04, 0.35)
    return _norm(buf)


def projector(seconds: float, rng: np.random.Generator) -> np.ndarray:
    """A film projector: the gate's clatter 24 times a second over the motor's whir and hum."""
    n = int(SR * seconds)
    t = np.arange(n) / SR
    buf = 0.25 * _band(rng.standard_normal(n), 120, 900) + 0.12 * np.sin(2 * np.pi * 50 * t)
    click = _ping(rng, 12, (1100, 2600), 350, noise=1.0)
    for k in range(int(seconds * 24)):
        _put(buf, click, int((k / 24 + rng.uniform(-0.002, 0.002)) * SR), 0.6 + 0.4 * (k % 2))
    return _norm(buf)


def scissors(seconds: float, rng: np.random.Generator) -> np.ndarray:
    """An editor at work: a snip (two blades meeting) every second or so, with the swish of the film."""
    buf = np.zeros(int(SR * seconds))
    t = 0.3
    while t < seconds:
        swish = _band(rng.standard_normal(int(0.18 * SR)), 2500, 9000) * np.hanning(int(0.18 * SR))
        _put(buf, swish, int(t * SR), 0.25)
        for k in range(2):
            _put(buf, _ping(rng, 60, (4200, 6100, 7500), 90, noise=0.6), int((t + 0.15 + k * 0.045) * SR), 1.0 - 0.3 * k)
        t += rng.uniform(0.7, 1.6)
    return _norm(buf)


def decode(path: Path, ffmpeg: str, seconds: float | None = None) -> np.ndarray:
    """A sound file as mono float samples at SR (empty if ffmpeg can't read it)."""
    args = [ffmpeg, "-loglevel", "error", "-i", str(path)] + (["-t", f"{seconds:.2f}"] if seconds else [])
    r = subprocess.run(args + ["-ac", "1", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True)
    return np.frombuffer(r.stdout, np.float32).astype(np.float64) if r.returncode == 0 else np.zeros(0)


def murmur(lines: list[np.ndarray], seconds: float, rng: np.random.Generator, top: float = 650) -> np.ndarray:
    """Speech heard through a wall: pieces of recorded lines, muffled (nothing above `top` Hz) so no word comes
    through; the pieces play backwards for a higher `top`, so the louder director still says nothing readable."""
    n = int(SR * seconds)
    buf = np.zeros(n)
    usable = [x for x in lines if len(x) > SR // 2]
    if not usable:
        return buf
    pos = 0
    while pos < n:
        x = usable[rng.integers(len(usable))]
        a = int(rng.integers(0, max(1, len(x) - SR // 2)))
        piece = x[a:a + int(rng.uniform(0.8, 2.0) * SR)]
        if top > 900:
            piece = piece[::-1]
        _put(buf, piece * np.hanning(len(piece)), pos)
        pos += max(1, len(piece) - SR // 5)
    return _norm(_band(buf, 90, top))


def booth(voice: np.ndarray, seconds: float = 5.0, speed: float = 2.2) -> np.ndarray:
    """A run's recorded lines played back fast, like a tape on fast-forward (pitch goes up with the speed)."""
    need = int(seconds * speed * SR)
    v = voice[:need]
    if len(v) < SR // 2:
        return np.zeros(0)
    out = np.interp(np.arange(0, len(v) - 1, speed), np.arange(len(v)), v)
    fade = min(len(out) // 4, int(0.3 * SR))
    out[:fade] *= np.linspace(0, 1, fade)
    out[-fade:] *= np.linspace(1, 0, fade)
    return _norm(_band(out, 250, 5000))


def voice_lines(runs_dir: Path, ffmpeg: str, limit: int = 12) -> list[np.ndarray]:
    """Recorded lines of the newest runs, the material for the mumbling."""
    files = sorted(Path(runs_dir).glob("*/audio/scene_*.wav"), key=lambda p: p.stat().st_mtime, reverse=True)
    files = [f for f in files if not f.stem.endswith("_lvl")][:limit]
    return [_voiced(decode(f, ffmpeg, 6)) for f in files]


def _voiced(x: np.ndarray, frame: int = SR // 50) -> np.ndarray:
    """Only the voiced parts of a line: its silent start, end and pauses would leave holes in the murmur."""
    n = len(x) // frame
    if not n:
        return x
    f = x[: n * frame].reshape(n, frame)
    rms = np.sqrt(np.mean(f ** 2, axis=1))
    keep = rms > 0.1 * float(rms.max()) if rms.max() > 0 else rms > 0
    return f[keep].reshape(-1)


def track(cues: list[dict[str, Any]], runs_dir: Path, length: float, ffmpeg: str, out: Path, seed: int = 7) -> Path | None:
    """Mix the page's sound cues ({t, sound, seconds, run}) into one mono wav `length` s long. None when no cue
    makes a sound."""
    rng = np.random.default_rng(seed)
    buf = np.zeros(int(SR * length) + 1)
    lines: list[np.ndarray] | None = None
    made = {"typewriter": typewriter, "pencil": pencil, "projector": projector, "scissors": scissors}
    loops: dict[str, np.ndarray] = {}
    any_sound = False
    for c in cues:
        kind, at = c.get("sound"), max(0.0, float(c.get("t", 0)))
        dur = min(float(c.get("seconds", 3)), length - at)
        if kind not in GAIN or dur <= 0.05:
            continue
        if kind in LOOPED:
            loop = loops.setdefault(kind, made[kind](12.0, rng))  # one 12 s take per sound, started at a random point
            start = int(rng.integers(0, len(loop)))
            x = np.resize(np.roll(loop, -start), int(dur * SR))
        elif kind in ("mumble", "speech"):
            if lines is None:
                lines = voice_lines(runs_dir, ffmpeg)
            x = murmur(lines, dur, rng, top=650 if kind == "mumble" else 1400)
        else:  # booth
            f = Path(runs_dir) / str(c.get("run", "")) / "audio" / "voice.wav"
            x = booth(decode(f, ffmpeg, 15)) if f.is_file() else np.zeros(0)
        if not len(x) or not np.any(x):
            continue
        fade = min(len(x) // 3, int(0.25 * SR))
        if fade:
            x = x.copy()
            x[:fade] *= np.linspace(0, 1, fade)
            x[-fade:] *= np.linspace(1, 0, fade)
        _put(buf, x, int(at * SR), GAIN[kind])
        any_sound = True
    if not any_sound:
        return None
    buf = np.tanh(buf * 1.2) / 1.2  # many sounds at once stay below clipping
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(buf, -1, 1) * 32767).astype("<i2").tobytes())
    return out
