"""shorts_power: lets the laptop shut the AI box down through ComfyUI (no extra server on the box).

Copy this folder to ComfyUI's custom_nodes and put a secret in token.txt next to this file (one line; the same value as
BOX_POWER_TOKEN in the laptop's .env). Without token.txt the endpoints answer 503 and do nothing.

  POST /shorts/power/shutdown  {"token": "...", "delay": 60, "force": false}
       refuses (409) while ComfyUI has jobs queued or running unless force; runs `shutdown /s /t <delay>`
  POST /shorts/power/cancel    {"token": "..."}   runs `shutdown /a` (aborts a pending shutdown)
  GET  /shorts/power/status    {"enabled": bool, "busy": int}
"""

from __future__ import annotations

import hmac
import logging
import os
import subprocess
import sys

from aiohttp import web
from server import PromptServer

NODE_CLASS_MAPPINGS: dict = {}
NODE_DISPLAY_NAME_MAPPINGS: dict = {}

log = logging.getLogger("shorts_power")
TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token.txt")
MIN_DELAY, MAX_DELAY = 10, 600  # seconds: always time to abort with /cancel or `shutdown /a`


def _token() -> str:
    try:
        with open(TOKEN_FILE, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def _busy() -> int:
    """Jobs ComfyUI has running or waiting."""
    q = PromptServer.instance.prompt_queue
    try:
        return int(q.get_tasks_remaining())
    except Exception:  # noqa: BLE001 - older/newer ComfyUI: fall back to the queue lists
        running, pending = q.get_current_queue()
        return len(running) + len(pending)


async def _body(request: web.Request) -> dict:
    try:
        data = await request.json()
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _authorized(data: dict) -> web.Response | None:
    token = _token()
    if not token:
        return web.json_response({"error": "disabled: no token.txt"}, status=503)
    if not hmac.compare_digest(str(data.get("token", "")), token):
        return web.json_response({"error": "wrong token"}, status=403)
    return None


def _run(args: list[str]) -> web.Response:
    if sys.platform != "win32":
        return web.json_response({"error": "not Windows"}, status=501)
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode != 0:
        return web.json_response({"error": (r.stderr or r.stdout).strip(), "code": r.returncode}, status=500)
    return web.json_response({"ok": True})


routes = PromptServer.instance.routes


@routes.get("/shorts/power/status")
async def status(request: web.Request) -> web.Response:
    return web.json_response({"enabled": bool(_token()), "busy": _busy()})


@routes.post("/shorts/power/shutdown")
async def shutdown(request: web.Request) -> web.Response:
    data = await _body(request)
    if (denied := _authorized(data)) is not None:
        return denied
    busy = _busy()
    if busy and not data.get("force"):
        return web.json_response({"error": f"ComfyUI is busy ({busy} jobs)", "busy": busy}, status=409)
    try:
        delay = min(MAX_DELAY, max(MIN_DELAY, int(data.get("delay", 60))))
    except (TypeError, ValueError):
        delay = 60
    log.warning("shorts_power: shutting down in %d s (asked from %s)", delay, request.remote)
    resp = _run(["shutdown", "/s", "/t", str(delay), "/c", "shorts: shutting down (shutdown /a to cancel)"])
    if resp.status == 200:
        return web.json_response({"ok": True, "delay": delay})
    return resp


@routes.post("/shorts/power/cancel")
async def cancel(request: web.Request) -> web.Response:
    data = await _body(request)
    if (denied := _authorized(data)) is not None:
        return denied
    log.warning("shorts_power: shutdown cancelled (asked from %s)", request.remote)
    return _run(["shutdown", "/a"])
