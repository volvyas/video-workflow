"""Looking at a finished film the same way every time (the user, 2026-12-09: "sure" to turning the hand checks into
commands): `shorts look` makes a contact sheet, transcribes the sound without a hint, finds the hard cuts and says
which ones fall inside a shot (H3 cut on its own inside More Tea?'s take 2, the alien test cut at 0.8 s), which
script lines are heard twice (H3 said "More tea?" twice) and which words aren't in the script (LTX ad-libbed
"It's done." before the welder's line). `shorts compare` is the labelled side-by-side the user likes for takes and
methods (one sound track, short versions hold their last frame)."""
from __future__ import annotations

import math
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from shorts.media import ffmpeg

CUT_FPS = 25
CUT_RATIO = 4.0  # a cut: this many times the usual change; film grain gives finals ~3x peaks, real cuts 8-50x
CUT_MIN_GAP = 0.3  # seconds between two reported cuts (a flash or a title card's fly-in counts once)
CUT_TILES = 0.25  # ...and at least this share of the frame's 8x8 tiles changed: cuts 0.38-0.81, the welder's
CUT_TILE_LEVELS = 10  # fast moves and arc light <= 0.10 (measured 2026-12-09); a tile changed = mean moved 10 levels
FLASH_FRAMES = 4  # a change that is gone again within this many frames is a flash
CUT_NEAR = 0.25  # a cut this close to a planned shot boundary is that boundary


@dataclass
class Report:
    video: Path
    seconds: float
    sheet: Path | None = None
    transcript: str | None = None
    cuts: list[float] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    def text(self) -> str:
        out = [f"video: {self.video} ({self.seconds:.2f} s)"]
        if self.sheet:
            out.append(f"contact sheet: {self.sheet}")
        out.append(f"heard: {self.transcript!r}" if self.transcript is not None else "heard: (this aligner can't "
                                                                                      "transcribe)")
        out.append("hard cuts at: " + (", ".join(f"{t:.2f}" for t in self.cuts) or "none"))
        out += [f"! {p}" for p in self.problems] or ["no problems found"]
        return "\n".join(out)


def contact_sheet(video: Path, out: Path, every: float = 1.0, width: int = 200, cols: int = 0) -> Path:
    """One frame every `every` seconds, tiled (cols 0: about square, at most 12 across)."""
    n = max(1, math.ceil(ffmpeg.duration(video) / every))
    cols = cols or min(12, max(1, math.ceil(math.sqrt(n * 1.8))))
    rows = math.ceil(n / cols)
    out.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg.run(["-y", "-i", video, "-vf", f"fps=1/{every},scale={width}:-2,tile={cols}x{rows}", "-frames:v", "1",
                out])
    return out


def cut_times(video: Path, ratio: float = CUT_RATIO, min_gap: float = CUT_MIN_GAP) -> list[float]:
    """Times of hard cuts: frame-difference peaks well above the video's usual change."""
    raw = subprocess.run([ffmpeg.ffmpeg_bin(), "-v", "error", "-i", str(video), "-vf",
                          f"fps={CUT_FPS},scale=64:112", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                         capture_output=True).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, 112, 64).astype(np.float32)
    if len(f) < 3:
        return []
    d = np.abs(np.diff(f, axis=0)).mean(axis=(1, 2))
    base = float(np.median(d)) + 0.5  # +0.5: a still clip's tiny changes don't make every flicker a cut
    out: list[float] = []
    for k in np.flatnonzero(d > ratio * base):
        later = min(len(f) - 1, k + 1 + FLASH_FRAMES)
        if float(np.abs(f[later] - f[k]).mean()) < ratio * base:
            continue  # the picture comes back: a flash (a sting's flicker), not a cut
        tiles = np.abs(f[k].reshape(14, 8, 8, 8).mean(axis=(1, 3)) - f[k + 1].reshape(14, 8, 8, 8).mean(axis=(1, 3)))
        if float((tiles > CUT_TILE_LEVELS).mean()) < CUT_TILES:
            continue  # only part of the picture changed: fast motion or a light coming on (the welder's arc)
        t = round(float(k + 1) / CUT_FPS, 2)
        if out and t - out[-1] < min_gap:
            continue
        out.append(t)
    return out


_SAME = {"alright": "all right", "okay": "ok", "o.k.": "ok"}  # one word, two spellings (whisper wrote "all right")


def _words(text: str) -> list[str]:
    text = re.sub(r"\[[^\]]*\]", " ", text.lower())
    for a, b in _SAME.items():
        text = re.sub(rf"\b{re.escape(a)}\b", b, text)
    return re.findall(r"[a-z0-9']+", text)


def heard_problems(heard: str, lines: list[str]) -> list[str]:
    """Script lines heard more often than written, lines not heard at all, and words that are in no line."""
    said = " ".join(_words(heard))
    out = []
    for line in dict.fromkeys(x for x in lines if _words(x)):
        want, got = lines.count(line), len(re.findall(rf"\b{re.escape(' '.join(_words(line)))}\b", said))
        if got > want:
            out.append(f"line heard {got} times, written {want}: {line!r}")
        elif got == 0:
            out.append(f"line not heard as written: {line!r}")
    known = {w for x in lines for w in _words(x)}
    extra = [w for w in _words(heard) if w not in known]
    if extra:
        out.append(f"words in no line (ad-libs or garbled): {' '.join(extra)}")
    return out


def _film_plan(run) -> tuple[list[str], list[tuple[float, float, int]]]:
    """A film run's spoken lines and its shots' places on the timeline (start, end, 1-based shot)."""
    from shorts import film as F

    lines, spans = [], []
    if F.is_film(run) and (run.path / "film.json").exists():
        f = F.load(run)
        lines = [s.line for s in f.shots if s.line.strip()]
    for t in run.timings() if (run.path / "timings.json").exists() else []:
        spans.append((t.start, t.start + t.slot, t.index + 1))
    return lines, spans


def look(ctx, target: Path, out_dir: Path) -> Report:
    """Contact sheet, transcript, cuts and problems of a run's final.mp4 (target = the run folder) or of any video."""
    from shorts.run import Run

    run = Run.open(target) if target.is_dir() else None
    video = run.final_video if run else target
    if not video.exists():
        raise FileNotFoundError(f"{video} doesn't exist (not assembled yet?)")
    rep = Report(video=video, seconds=ffmpeg.duration(video))
    out_dir.mkdir(parents=True, exist_ok=True)
    rep.sheet = contact_sheet(video, out_dir / "sheet.png")
    wav = out_dir / "sound.wav"
    if ffmpeg.has_audio(video):
        ffmpeg.run(["-y", "-i", video, "-vn", "-ac", "1", "-ar", "16000", wav])
        rep.transcript = ctx.aligner().transcribe(wav)
    rep.cuts = cut_times(video)
    if run is not None:
        lines, spans = _film_plan(run)
        if rep.transcript is not None and lines:
            rep.problems += heard_problems(rep.transcript, lines)
        bounds = [a for a, _, _ in spans[1:]]
        for t in rep.cuts:
            if bounds and not any(abs(t - b) < CUT_NEAR for b in bounds):
                shot = next((n for a, b, n in spans if a <= t < b), None)
                if shot is not None:
                    rep.problems.append(f"cut at {t:.2f} s inside shot {shot} (not a planned shot boundary)")
    (out_dir / "report.txt").write_text(rep.text() + "\n")
    return rep


def compare(videos: list[Path], out: Path, labels: list[str] | None = None, audio: int = 0,
            height: int = 960) -> Path:
    """The videos side by side at one height, each labelled, the short ones holding their last frame; the sound of
    videos[audio]."""
    if len(videos) < 2:
        raise ValueError("compare needs at least two videos")
    labels = labels or [v.stem for v in videos]
    if len(labels) != len(videos):
        raise ValueError("one label per video")
    longest = max(ffmpeg.duration(v) for v in videos)
    parts = []
    for k, (v, name) in enumerate(zip(videos, labels)):
        text = name.replace("\\", "\\\\").replace(":", "\\:").replace("'", "’")
        parts.append(f"[{k}:v]scale=-2:{height},setsar=1,fps=25,tpad=stop_mode=clone:stop_duration={longest:.2f},"
                     f"drawtext=text='{text}':x=20:y=20:fontsize={height // 24}:fontcolor=white:box=1:"
                     f"boxcolor=black@0.55:boxborderw=8[v{k}]")
    graph = ";".join(parts) + ";" + "".join(f"[v{k}]" for k in range(len(videos))) + \
        f"hstack=inputs={len(videos)},trim=duration={longest:.2f}[v]"
    args = ["-y"] + [a for v in videos for a in ("-i", v)] + ["-filter_complex", graph, "-map", "[v]"]
    if ffmpeg.has_audio(videos[audio]):
        args += ["-map", f"{audio}:a", "-c:a", "aac", "-b:a", "192k"]
    out.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg.run(args + ["-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-t", f"{longest:.2f}", out])
    return out
