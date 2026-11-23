"""Remove blinks from a generated clip (characters who never blink).

LTX blinks in every take whatever the prompt says (Mr. Grant in THEY NEVER BLINK, 2026-11-23: five takes, all
blinked, one only half-blinked for three frames). So the blinks are taken out afterwards: a face landmark model
(MediaPipe Face Landmarker, local, CPU) measures how open each eye is in every frame; a blink is a short dip in that
opening against the face's own recent level (a slow change, e.g. eyes going wide, is an expression and stays).
The eyes in the blink frames are replaced by the open eyes of the frames just before and after (cross-faded),
warped onto the face's position in that frame by landmarks a blink doesn't move (nose bridge, forehead, temples),
colour-matched and pasted with soft edges.
"""

from __future__ import annotations

import logging
import re
import subprocess
import urllib.request
from pathlib import Path

import numpy as np

from shorts.media.ffmpeg import ffmpeg_bin

log = logging.getLogger("shorts.media.blinks")

MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/"
             "face_landmarker.task")
EYES = (  # (corner, corner, upper lid, lower lid) per eye, MediaPipe face mesh indices
    (33, 133, (160, 159, 158), (144, 145, 153)),
    (362, 263, (385, 386, 387), (380, 374, 373)),
)
EYE_AREA = (7, 33, 144, 145, 153, 154, 155, 157, 158, 159, 160, 161, 163, 173, 246,  # right eye contour
            249, 263, 373, 374, 380, 381, 382, 384, 385, 386, 387, 388, 390, 398, 466)  # left eye contour
STABLE = (168, 6, 197, 195, 5, 4, 10, 151, 9, 8, 127, 356, 234, 454, 1, 2)  # don't move when the eyes close


def find_blinks(opening: np.ndarray, core: float = 0.93, edge: float = 0.985, window: int = 25,
                max_len: int = 18) -> list[tuple[int, int]]:
    """Frame ranges (first, last) where the eye opening dips: below `core` × its rolling median somewhere, and
    widened to the frames below `edge` around that (the lids closing and opening). NaN = no face (never a blink).
    A dip longer than max_len frames is a held expression (a squint), not a blink."""
    n = len(opening)
    half = window // 2
    med = np.array([np.nanmedian(opening[max(0, i - half):i + half + 1]) if np.isfinite(
        opening[max(0, i - half):i + half + 1]).any() else np.nan for i in range(n)])
    with np.errstate(invalid="ignore", divide="ignore"):
        rel = opening / med
    out: list[tuple[int, int]] = []
    i = 0
    while i < n:
        if np.isfinite(rel[i]) and rel[i] < core:
            a = b = i
            while a > 0 and np.isfinite(rel[a - 1]) and rel[a - 1] < edge and i - a < 8:  # from the last fully open frame:
                a -= 1
            while b + 1 < n and np.isfinite(rel[b + 1]) and rel[b + 1] < edge and b - i < 8:
                b += 1  # the patch takes its eyes from the frames just outside, so they must be open (Mr. Grant's
                # lids closed slowly over 4 frames: a patch from half-closed frames still looked like a squint)
            if b - a + 1 <= max_len:
                if out and a - out[-1][1] <= 2:
                    out[-1] = (out[-1][0], b)
                else:
                    out.append((a, b))
            i = b + 1
        else:
            i += 1
    return out


def _model(path: Path) -> Path:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        log.info("downloading the face landmark model to %s", path)
        urllib.request.urlretrieve(MODEL_URL, path)
    return path


def _frames(clip: Path) -> tuple[np.ndarray, str]:
    probe = subprocess.run([ffmpeg_bin(), "-i", str(clip)], capture_output=True, text=True).stderr
    w, h = map(int, re.search(r"Video:.*?, (\d{2,5})x(\d{2,5})", probe).groups())
    fps = re.search(r"([\d.]+) fps", probe).group(1)
    raw = subprocess.run([ffmpeg_bin(), "-v", "error", "-i", str(clip), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3).copy(), fps


def landmarks(frames: np.ndarray, model: Path, faces: int = 6) -> list[list[np.ndarray]]:
    """Per frame: the faces' landmarks (pixels), sorted left to right."""
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision

    h, w = frames.shape[1:3]
    opts = vision.FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(_model(model))),
                                        running_mode=vision.RunningMode.VIDEO, num_faces=faces,
                                        min_face_detection_confidence=0.3)
    out = []
    with vision.FaceLandmarker.create_from_options(opts) as lm:
        for i, f in enumerate(frames):
            r = lm.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=f), i * 40)
            pts = [np.array([[q.x * w, q.y * h] for q in face]) for face in r.face_landmarks]
            out.append(sorted(pts, key=lambda p: p[1, 0]))
    return out


def opening(p: np.ndarray) -> float:
    """How open the eyes are: lid distance over eye width, both eyes averaged."""
    return float(np.mean([np.mean([np.linalg.norm(p[u] - p[d]) for u, d in zip(up, lo)]) / np.linalg.norm(p[a] - p[b])
                          for a, b, up, lo in EYES]))


def _patch(frames: np.ndarray, lms: list[list[np.ndarray]], face: int, a: int, b: int) -> bool:
    """Replace the eyes of `face` in frames a..b with those of the open frames around them. False = no source."""
    import cv2

    n = len(frames)
    srcs = [s for s in (a - 1, b + 1) if 0 <= s < n and len(lms[s]) > face]
    if not srcs:
        return False
    h, w = frames.shape[1:3]
    for i in range(a, b + 1):
        if len(lms[i]) <= face:
            continue
        dst = lms[i][face]
        t = (i - (a - 1)) / (b + 2 - a)  # 0 near the frame before, 1 near the frame after
        weights = {a - 1: 1 - t, b + 1: t}
        acc = np.zeros(frames.shape[1:], np.float32)
        total = 0.0
        for s in srcs:
            m, _ = cv2.estimateAffinePartial2D(lms[s][face][list(STABLE)], dst[list(STABLE)])
            if m is None:
                continue
            acc += weights[s] * cv2.warpAffine(frames[s], m, (w, h), flags=cv2.INTER_LINEAR,
                                               borderMode=cv2.BORDER_REFLECT).astype(np.float32)
            total += weights[s]
        if not total:
            continue
        warped = acc / total
        eye_w = np.linalg.norm(dst[33] - dst[133])
        mask = np.zeros((h, w), np.float32)
        for pts in (dst[list(EYE_AREA[:15])], dst[list(EYE_AREA[15:])]):
            c = pts.mean(0)
            hull = cv2.convexHull(((pts - c) * [1.35, 1.0] + c).astype(np.int32))
            cv2.fillConvexPoly(mask, hull, 1.0)
        pad = max(3, int(eye_w * 0.35))
        mask = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (pad * 2 + 1, pad + 1)))
        blur = max(3, int(eye_w * 0.25)) | 1
        mask = cv2.GaussianBlur(mask, (blur, blur), 0)[..., None]
        ring = (cv2.dilate(mask[..., 0], np.ones((pad, pad), np.uint8)) > 0.01) & (mask[..., 0] < 0.01)
        if ring.any():  # the light on the face changes a little between frames: match it
            gain = frames[i][ring].reshape(-1, 3).mean(0) / np.maximum(1.0, warped[ring].reshape(-1, 3).mean(0))
            warped *= np.clip(gain, 0.85, 1.15)
        frames[i] = np.clip(mask * warped + (1 - mask) * frames[i], 0, 255).astype(np.uint8)
    return True


def remove_blinks(clip: Path, model: Path, faces: list[int] | None = None, out: Path | None = None,
                  people: int | None = None) -> int:
    """Remove the blinks of the given faces (indices left to right; None = every face) from the clip, in place
    (or into `out`). `people`: how many faces the shot should show; when another number is found, picked faces
    can't be told apart and nothing is changed. Returns how many blinks were removed (0 = clip untouched)."""
    frames, fps = _frames(clip)
    lms = landmarks(frames, model)
    found = [len(x) for x in lms if x]
    count = max(set(found), key=found.count) if found else 0  # the usual number of faces in the clip
    if not count:
        return 0
    picked = range(count)
    if faces is not None:  # the k-th of `people` people stands in the k-th part of the frame (left to right)
        w = frames.shape[2]
        steady = next(x for x in lms if len(x) == count)
        n = people or count
        slot = [k if count == n else min(n - 1, int(p[1, 0] / w * n)) for k, p in enumerate(steady)]
        picked = [k for k in range(count) if slot[k] in faces]
        if count != n:
            log.info("%s: %d of %d faces found; fixing face(s) %s by position", clip.name, count, n,
                     [k + 1 for k in picked])
    removed = 0
    for face in picked:
        op = np.array([opening(x[face]) if len(x) == count else np.nan for x in lms])
        for a, b in find_blinks(op):
            if _patch(frames, lms, face, a, b):
                removed += 1
                log.info("%s: blink of face %d removed (frames %d-%d)", clip.name, face + 1, a, b)
    if not removed:
        return 0
    h, w = frames.shape[1:3]
    target = out or clip
    tmp = target.with_name(target.stem + "_noblink" + target.suffix)
    subprocess.run([ffmpeg_bin(), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
                    "-r", fps, "-i", "-", "-i", str(clip), "-map", "0:v", "-map", "1:a?", "-c:v", "libx264",
                    "-crf", "14", "-preset", "slow", "-pix_fmt", "yuv420p", "-c:a", "copy", str(tmp)],
                   input=frames.tobytes(), check=True)
    tmp.replace(target)
    return removed
