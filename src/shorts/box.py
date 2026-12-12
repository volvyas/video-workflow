"""Turn the AI box off from the laptop, through the shorts_power ComfyUI custom node (comfy_nodes/shorts_power)."""

from __future__ import annotations

import os
from pathlib import Path

import httpx

# `shorts <command>` processes that use the AI box while they run (renders, scripts, voices)
BUSY_COMMANDS = {"resume", "approve", "film", "movie", "make", "retake", "redo", "voiceprint", "ideas", "llm-test"}


class BoxError(RuntimeError):
    pass


def busy_processes(proc: Path = Path("/proc")) -> list[str]:
    """Command lines of this laptop's shorts processes that are using the AI box."""
    out = []
    for d in proc.glob("[0-9]*"):
        if d.name == str(os.getpid()):
            continue
        try:
            args = (d / "cmdline").read_bytes().decode(errors="replace").split("\0")
        except OSError:
            continue
        args = [a for a in args if a]
        i = next((k for k, a in enumerate(args) if a.endswith("/shorts") or a == "shorts.cli"), None)
        if i is None:
            continue
        rest, skip = [], False
        for a in args[i + 1:]:
            if skip:
                skip = False
            elif a in ("--env-file", "-e", "--style"):  # global options that take a value
                skip = True
            elif not a.startswith("-"):
                rest.append(a)
        if rest and rest[0] in BUSY_COMMANDS:
            out.append(" ".join(args[i:]))
    return out


def storyboard_jobs(url: str = "http://127.0.0.1:8765") -> list[dict]:
    """The storyboard's queued/running jobs (rerolls, renders); none when the page isn't running."""
    try:
        r = httpx.get(f"{url}/api/jobs", timeout=5)
        r.raise_for_status()
        return [j for j in r.json() if j.get("status") in ("queued", "running")]
    except (httpx.HTTPError, ValueError):
        return []


def _post(comfy_url: str, path: str, body: dict) -> dict:
    try:
        r = httpx.post(f"{comfy_url.rstrip('/')}{path}", json=body, timeout=15)
    except httpx.HTTPError as e:
        raise BoxError(f"AI box not reachable ({e.__class__.__name__}): is it on?") from e
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code == 404:
        raise BoxError("ComfyUI has no shorts_power node: install comfy_nodes/shorts_power (docs/SETUP.md)")
    if r.status_code >= 400:
        raise BoxError(data.get("error") or f"HTTP {r.status_code}")
    return data


def shutdown(comfy_url: str, token: str, delay: int = 60, force: bool = False) -> int:
    """Ask the box to shut down in `delay` seconds; returns the delay it accepted."""
    if not token:
        raise BoxError("BOX_POWER_TOKEN is not set in .env")
    return int(_post(comfy_url, "/shorts/power/shutdown", {"token": token, "delay": delay, "force": force})
               .get("delay", delay))


def cancel(comfy_url: str, token: str) -> None:
    if not token:
        raise BoxError("BOX_POWER_TOKEN is not set in .env")
    _post(comfy_url, "/shorts/power/cancel", {"token": token})
