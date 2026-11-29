"""Cleanup and archive a finished run (storyboard context menu, 2026-11-24).

Afterwards the run folder holds only its own .mp4 files (final.mp4 or whatever the user renamed it to), the
Screenshot frames (<Title>-sample*.png) and archive.zip. Deleted: all other sounds and videos (clips, takes,
segments, voice tracks, music) and the image versions that weren't chosen (images/candidates/, cast/candidates/, try_*.png). Everything else goes into archive.zip and is
removed from the folder: every .json, the chosen scene images, the cast portraits and voice samples (unzipped, the
run can be re-made with the same faces and voices), logs, captions, layers... Without manifest.json the run drops
out of the storyboard list until it's unzipped."""

from __future__ import annotations

import re
import time
import zipfile
from pathlib import Path

SOUND = {".wav", ".mp3", ".flac", ".m4a", ".aac", ".ogg", ".opus"}
VIDEO = {".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v"}
IMAGE = {".png", ".jpg", ".jpeg", ".webp"}
ZIP = "archive.zip"


def kind(rel: Path) -> str:
    """keep | delete | zip for one file (path relative to the run folder)."""
    parts, ext = rel.parts, rel.suffix.lower()
    top = len(parts) == 1
    if top and rel.name == ZIP:
        return "keep"
    if top and ext == ".mp4":
        return "keep"
    if top and rel.name.endswith(".png") and ("-sample" in rel.name or rel.name.endswith("-title.png")):  # Screenshot
        return "keep"
    if ext == ".json":
        return "zip"
    if len(parts) == 2 and parts[0] == "images" and re.fullmatch(r"scene_\d+\.png", parts[1]):
        return "zip"
    if len(parts) == 2 and parts[0] == "cast" and (ext == ".png" or rel.name.endswith("_voice.wav")):
        return "zip"
    if ext in SOUND or ext in VIDEO:
        return "delete"
    if parts[0] in ("images", "cast") and ext in IMAGE:  # versions that weren't chosen
        return "delete"
    return "zip"


def plan(run_dir: Path) -> dict[str, list[Path]]:
    out: dict[str, list[Path]] = {"keep": [], "delete": [], "zip": []}
    for p in sorted(run_dir.rglob("*")):
        if p.is_file() and not p.is_symlink():
            out[kind(p.relative_to(run_dir))].append(p)
    return out


def summary(run_dir: Path) -> dict:
    """What a cleanup would do: counts and sizes (MB) per action, and the kept videos."""
    p = plan(run_dir)
    mb = {k: round(sum(f.stat().st_size for f in v) / 1e6, 1) for k, v in p.items()}
    return {"counts": {k: len(v) for k, v in p.items()}, "mb": mb,
            "videos": [f.name for f in p["keep"] if f.parent == run_dir and f.suffix.lower() == ".mp4"],
            "archived": (run_dir / ZIP).exists()}


def cleanup(run_dir: Path) -> dict:
    """Delete, zip and remove as planned. A second cleanup adds the new leftovers to the same archive.zip."""
    before = summary(run_dir)
    p = plan(run_dir)
    if p["zip"]:
        with zipfile.ZipFile(run_dir / ZIP, "a", zipfile.ZIP_DEFLATED) as z:
            names = set(z.namelist())
            for f in p["zip"]:
                name = f.relative_to(run_dir).as_posix()
                if name in names:  # an earlier cleanup already stored a file by this name: keep both
                    name = f"{name}.{time.strftime('%Y%m%d-%H%M%S')}"
                z.write(f, name)
                names.add(name)
    for f in p["delete"] + p["zip"]:
        f.unlink()
    for d in sorted((d for d in run_dir.rglob("*") if d.is_dir()), key=lambda d: len(d.parts), reverse=True):
        if not any(d.iterdir()):
            d.rmdir()
    return before
