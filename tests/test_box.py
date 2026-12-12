"""`shorts box off/cancel` (laptop side) and the shorts_power ComfyUI node (box side, with aiohttp/ComfyUI stubbed)."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
import types
from pathlib import Path

import httpx
import pytest

from shorts import box

NODE = Path(__file__).resolve().parents[1] / "comfy_nodes" / "shorts_power" / "__init__.py"


# ---------------------------------------------------------------- laptop side
def _proc(tmp_path: Path, pid: int, *args: str) -> None:
    d = tmp_path / str(pid)
    d.mkdir()
    (d / "cmdline").write_bytes(b"\0".join(a.encode() for a in args) + b"\0")


def test_busy_processes_finds_renders_not_the_storyboard(tmp_path):
    _proc(tmp_path, 11, "/repo/.venv/bin/python3", "/repo/.venv/bin/shorts", "resume", "runs/x")
    _proc(tmp_path, 12, "/usr/bin/python3", "-m", "shorts.cli", "--env-file", ".env", "resume", "x")
    _proc(tmp_path, 13, "/repo/.venv/bin/python3", "/repo/.venv/bin/shorts", "storyboard")
    _proc(tmp_path, 14, "bash", "-c", "echo resume")
    _proc(tmp_path, 15, "/repo/.venv/bin/shorts", "look", "runs/x")
    busy = box.busy_processes(tmp_path)
    assert len(busy) == 2 and all("resume" in b for b in busy)


def test_shutdown_posts_token_and_reports_errors(monkeypatch):
    sent = {}

    def post(url, json, timeout):
        sent.update(url=url, body=json)
        return httpx.Response(200, json={"ok": True, "delay": 30})

    monkeypatch.setattr(box.httpx, "post", post)
    assert box.shutdown("http://box:8188/", "s3cret", 30) == 30
    assert sent["url"] == "http://box:8188/shorts/power/shutdown"
    assert sent["body"] == {"token": "s3cret", "delay": 30, "force": False}

    with pytest.raises(box.BoxError, match="BOX_POWER_TOKEN"):
        box.shutdown("http://box:8188", "", 30)
    monkeypatch.setattr(box.httpx, "post", lambda *a, **k: httpx.Response(409, json={"error": "ComfyUI is busy (2 jobs)"}))
    with pytest.raises(box.BoxError, match="busy"):
        box.shutdown("http://box:8188", "s3cret")
    monkeypatch.setattr(box.httpx, "post", lambda *a, **k: httpx.Response(404, text="Not Found"))
    with pytest.raises(box.BoxError, match="shorts_power"):
        box.cancel("http://box:8188", "s3cret")

    def down(*a, **k):
        raise httpx.ConnectError("no route")

    monkeypatch.setattr(box.httpx, "post", down)
    with pytest.raises(box.BoxError, match="is it on"):
        box.shutdown("http://box:8188", "s3cret")


# ---------------------------------------------------------------- box side
class _Resp:
    def __init__(self, data, status=200):
        self.data, self.status = data, status


class _Request:
    remote = "10.0.0.2"

    def __init__(self, body):
        self._body = body

    async def json(self):
        return self._body


@pytest.fixture
def node(monkeypatch, tmp_path):
    handlers: dict[str, object] = {}
    queue = types.SimpleNamespace(tasks=0)
    queue.get_tasks_remaining = lambda: queue.tasks

    def route(method):
        return lambda path: (lambda f: handlers.setdefault(f"{method} {path}", f))

    routes = types.SimpleNamespace(get=route("GET"), post=route("POST"))
    server = types.ModuleType("server")
    server.PromptServer = types.SimpleNamespace(instance=types.SimpleNamespace(routes=routes, prompt_queue=queue))
    web = types.ModuleType("aiohttp.web")
    web.Request, web.Response = _Request, _Resp
    web.json_response = lambda data, status=200: _Resp(data, status)
    aiohttp = types.ModuleType("aiohttp")
    aiohttp.web = web
    monkeypatch.setitem(sys.modules, "server", server)
    monkeypatch.setitem(sys.modules, "aiohttp", aiohttp)
    monkeypatch.setitem(sys.modules, "aiohttp.web", web)
    spec = importlib.util.spec_from_file_location("shorts_power_test", NODE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.TOKEN_FILE = str(tmp_path / "token.txt")
    calls = []
    monkeypatch.setattr(mod.sys, "platform", "win32")
    monkeypatch.setattr(mod.subprocess, "run",
                        lambda args, **k: calls.append(args) or types.SimpleNamespace(returncode=0, stdout="", stderr=""))
    return types.SimpleNamespace(mod=mod, h=handlers, queue=queue, calls=calls, token=tmp_path / "token.txt")


def _call(node, key, body=None):
    return asyncio.run(node.h[key](_Request(body or {})))


def test_node_needs_its_token(node):
    assert _call(node, "POST /shorts/power/shutdown", {"token": ""}).status == 503  # no token.txt: disabled
    node.token.write_text("s3cret\n")
    assert _call(node, "POST /shorts/power/shutdown", {"token": "wrong"}).status == 403
    assert _call(node, "POST /shorts/power/cancel", {"token": "nope"}).status == 403
    assert node.calls == []
    assert _call(node, "GET /shorts/power/status").data == {"enabled": True, "busy": 0}


def test_node_shuts_down_with_delay_and_refuses_while_busy(node):
    node.token.write_text("s3cret")
    node.queue.tasks = 2
    r = _call(node, "POST /shorts/power/shutdown", {"token": "s3cret"})
    assert r.status == 409 and node.calls == []
    r = _call(node, "POST /shorts/power/shutdown", {"token": "s3cret", "force": True, "delay": 1})
    assert r.status == 200 and r.data["delay"] == node.mod.MIN_DELAY  # never instant: time to cancel
    assert node.calls[-1][:4] == ["shutdown", "/s", "/t", str(node.mod.MIN_DELAY)]
    node.queue.tasks = 0
    assert _call(node, "POST /shorts/power/shutdown", {"token": "s3cret", "delay": 9999}).data["delay"] == node.mod.MAX_DELAY
    assert _call(node, "POST /shorts/power/cancel", {"token": "s3cret"}).status == 200
    assert node.calls[-1] == ["shutdown", "/a"]


def test_wake_sends_the_magic_packet(monkeypatch):
    sent = []

    class Sock:
        def __init__(self, *a):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def setsockopt(self, *a):
            pass

        def sendto(self, data, addr):
            sent.append((data, addr))

    monkeypatch.setattr(box.socket, "socket", Sock)
    box.wake("9C:6B:00:00:00:01", "192.168.0.255")
    assert [a for _, a in sent] == [("192.168.0.255", 9), ("192.168.0.255", 7)]
    data = sent[0][0]
    assert len(data) == 102 and data[:6] == b"\xff" * 6 and data[6:12] == bytes.fromhex("9c6b00000001")
    with pytest.raises(box.BoxError, match="BOX_MAC is not set"):
        box.wake("")
    with pytest.raises(box.BoxError, match="not a MAC"):
        box.magic_packet("12:34")
    assert box.host("http://10.0.0.5:8188") == "10.0.0.5"
