"""Find burned-in subtitles in a generated clip.

Video models trained on subtitled films (LTX-2.3 and 2.5 do it in talking shots) sometimes print the spoken line
as white text in the lower part of the frame. Text shows up as a row of tiny bright blobs (letters) in that band,
which glare, sparkle and embers don't make; and letters are white, flames orange.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np

from shorts.media import ffmpeg


def _frames(path: Path, w: int = 288, h: int = 512) -> np.ndarray:
    """Per frame, the darkest of the three colour channels: high only where the picture is white (subtitles),
    not where it is merely bright and coloured (flames, sunlit sand)."""
    raw = subprocess.run([ffmpeg.ffmpeg_bin(), "-v", "error", "-i", str(path), "-vf", f"scale={w}:{h},format=rgb24",
                          "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3).min(axis=3)


def _row_of_letters(band: np.ndarray) -> int:
    """The most small bright blobs lying on one text line (14 px tall) and spread across at least a quarter of the
    width. Glare, sparkle and embers are scattered; a subtitle is a row."""
    from scipy import ndimage

    lab, n = ndimage.label(band)
    if not n:
        return 0
    sizes = np.bincount(lab.ravel())[1:]
    keep = np.where((sizes >= 2) & (sizes <= 40))[0] + 1
    if len(keep) < 6:
        return 0
    cy, cx = np.array(ndimage.center_of_mass(band, lab, keep)).T
    best = 0
    for y in np.unique(np.round(cy)):
        on = np.abs(cy - y) <= 7
        if on.sum() > best and np.ptp(cx[on]) >= band.shape[1] / 4:
            best = int(on.sum())
    return best


MIN_FRAMES = 12  # about half a second: subtitles stay up 1 s or more (65-117 frames seen); embers on a row flicker


def text_frames(path: Path) -> int:
    """How many frames carry burned-in text: at least 8 letter blobs on one line. Below MIN_FRAMES the clip counts
    as clean (0)."""
    n = sum(_row_of_letters(f[200:470] > 225) >= 8 for f in _frames(path))
    return n if n >= MIN_FRAMES else 0


def fades_out(path: Path) -> bool:
    """True when the clip fades to black at its end (LTX-2.5 does it on calm closing shots): the last frames are
    much darker than the clip's middle. A cut would then show black, then the next shot."""
    fr = _frames(path, 72, 128).reshape(-1, 72 * 128).mean(axis=1)
    if len(fr) < 10:
        return False
    return bool(fr[-3:].mean() < 0.35 * np.median(fr) and fr[-3:].mean() < 40)
