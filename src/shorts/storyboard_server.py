"""`shorts storyboard`: a local web page for approving runs before the expensive motion stage.

Standard library only (http.server + one HTML page). GPU work (image re-rolls, music) and previews run in a
background worker, one job at a time; "Approve & render" starts `shorts resume <run>` as a separate process
(queued: one render at a time) and logs it to runs/<run>/render.log.
"""

from __future__ import annotations

import json
import logging
import mimetypes
import queue
import subprocess
import sys
import threading
import time
import traceback
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from typing import Any, Callable
from urllib.parse import unquote, urlparse

from shorts import storyboard
from shorts import office, progress
from shorts import tags as run_tags
from shorts import published, youtube
from shorts.config import Env
from shorts.context import Context
from shorts.run import Run

log = logging.getLogger("shorts.storyboard.server")


def reveal(path: Path) -> None:
    """Open the system file manager with `path` selected (or at least its folder)."""
    path = path.resolve()
    if sys.platform.startswith("win"):
        subprocess.Popen(["explorer", f"/select,{path}"])
        return
    if sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(path)])
        return
    # Linux: the freedesktop FileManager1 D-Bus call selects the file in Nautilus, Dolphin, Nemo, Thunar, ...
    try:
        r = subprocess.run(["dbus-send", "--session", "--print-reply", "--dest=org.freedesktop.FileManager1",
                            "--type=method_call", "/org/freedesktop/FileManager1",
                            "org.freedesktop.FileManager1.ShowItems", f"array:string:{path.as_uri()}", "string:"],
                           capture_output=True, timeout=5)
        if r.returncode == 0:
            return
    except (OSError, subprocess.TimeoutExpired):
        pass
    subprocess.Popen(["xdg-open", str(path.parent)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def open_folder(path: Path) -> None:
    """Open the folder itself in the system file manager (the run list's right-click menu)."""
    path = path.resolve()
    cmd = ["explorer", str(path)] if sys.platform.startswith("win") else \
        ["open", str(path)] if sys.platform == "darwin" else ["xdg-open", str(path)]
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Jobs:
    """Two FIFO workers: 'gpu' for quick edits (re-roll, music, preview), 'render' for approved runs."""

    def __init__(self):
        self.jobs: dict[str, dict[str, Any]] = {}
        self._queues = {"gpu": queue.Queue(), "render": queue.Queue()}
        self._lock = threading.Lock()
        for name, q in self._queues.items():
            threading.Thread(target=self._work, args=(q,), daemon=True, name=f"storyboard-{name}").start()

    def submit(self, lane: str, run_id: str, kind: str, fn: Callable[[], Any], scene: int | None = None) -> dict:
        job = {"id": uuid.uuid4().hex[:10], "lane": lane, "run": run_id, "kind": kind, "scene": scene,
               "status": "queued", "error": None, "created": time.time(), "started": None, "finished": None}
        with self._lock:
            self.jobs[job["id"]] = job
        self._queues[lane].put((job, fn))
        return job

    def _work(self, q: queue.Queue) -> None:
        while True:
            job, fn = q.get()
            job["status"], job["started"] = "running", time.time()
            try:
                fn()
                job["status"] = "done"
            except Exception as e:  # noqa: BLE001 - report to the page
                log.error("job %s %s failed: %s", job["kind"], job["run"], e)
                log.debug(traceback.format_exc())
                job["status"], job["error"] = "failed", f"{type(e).__name__}: {e}"
            job["finished"] = time.time()

    def active(self) -> list[dict]:
        cutoff = time.time() - 600
        with self._lock:
            return [j for j in self.jobs.values() if j["status"] in ("queued", "running") or
                    (j["finished"] or 0) > cutoff]


class Storyboard:
    def __init__(self, env_file: Path | None = None, project_dir: Path | None = None):
        self.env_file = env_file
        self.project_dir = Path(project_dir or Path.cwd())
        self.base = Context(Env.load(env_file))
        self.runs_dir = Path(self.base.app.runs_dir)
        self._contexts: dict[str | None, Context] = {self.base.app.style_profile: self.base}
        self._ctx_lock = threading.Lock()
        self.jobs = Jobs()
        app = self.base.app
        llm = self.base.env.get("LLM_OPENAI_BASE_URL") if "openai_compat" in (
            app.llm_provider, app.script_llm_provider) else None
        self.box = office.BoxProbe(app.comfy_url, llm) if app.office_box_probe else None

    # ------------------------------------------------------------ helpers
    def ctx_for(self, run: Run) -> Context:
        """A context with the run's own style profile (image re-rolls must keep the run's look)."""
        style = run.manifest.style_profile
        with self._ctx_lock:
            if style not in self._contexts:
                self._contexts[style] = Context(Env.load(self.env_file, style))
            return self._contexts[style]

    def run(self, run_id: str) -> Run:
        p = (self.runs_dir / run_id).resolve()
        if p.parent != self.runs_dir.resolve() or not (p / "manifest.json").exists():
            raise FileNotFoundError(f"no run {run_id}")
        return Run.open(p)

    def list_runs(self) -> list[dict]:
        out = []
        for p in sorted(self.runs_dir.glob("*/manifest.json"), reverse=True):
            try:
                r = Run.open(p.parent)
                title = r.script().title if (r.path / "script.json").exists() else r.idea().title
                thumb = r.scene_file("images", 0, "png")
                out.append({"id": r.id, "title": title, "topic": r.manifest.topic, "style": r.manifest.style_profile,
                            "state": storyboard.state(r), "created_at": r.manifest.created_at,
                            "thumb": "images/scene_01.png" if thumb.exists() else None,
                            "archived": (r.path / "archive.zip").exists(), "tags": run_tags.get(r),
                            "published": published.get(r),
                            "progress": progress.estimate(r),  # a render under way, also one started from the CLI
                            "rendering": any(j["run"] == r.id and j["kind"] == "render" and
                                             j["status"] in ("queued", "running") for j in self.jobs.active())})
            except Exception as e:  # noqa: BLE001 - a broken run folder must not break the list
                log.warning("skipping %s: %s", p.parent.name, e)
        order = {"waiting": 0, "approved": 1, "draft": 2, "failed": 3, "done": 4, "rejected": 5}
        return sorted(out, key=lambda r: (order.get(r["state"], 9), -r["created_at"]))

    def render(self, run: Run) -> None:
        log_file = run.path / "render.log"
        cmd = [sys.executable, "-m", "shorts.cli"]
        if self.env_file:
            cmd += ["--env-file", str(self.env_file)]
        cmd += ["resume", run.id]
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} {' '.join(cmd)}\n")
            f.flush()
            rc = subprocess.run(cmd, cwd=self.project_dir, stdout=f, stderr=subprocess.STDOUT).returncode
        if rc != 0:
            raise RuntimeError(f"render failed (exit {rc}), see {log_file}")

    # ------------------------------------------------------------ API
    def handle(self, method: str, parts: list[str], body: dict, local: bool = True) -> tuple[int, Any]:
        if method == "GET" and parts == ["runs"]:
            return 200, self.list_runs()
        if method == "GET" and parts == ["jobs"]:
            out = []
            for j in self.jobs.active():
                j = dict(j)
                if j["kind"] == "render" and j["status"] == "running":
                    try:
                        j["progress"] = progress.estimate(self.run(j["run"]))
                    except Exception:  # noqa: BLE001 - an estimate must never break the job list
                        j["progress"] = None
                out.append(j)
            return 200, out
        if method == "GET" and parts == ["office"]:
            return 200, office.snapshot(office.runs(self.runs_dir), self.jobs.active(),
                                        self.box.get() if self.box else None)
        if method == "GET" and parts[:1] == ["office"] and len(parts) == 3 and parts[1] == "timeline":
            return 200, office.timeline(self.run(parts[2]))
        if len(parts) < 2 or parts[0] != "run":
            return 404, {"error": "unknown endpoint"}
        run = self.run(parts[1])
        rest = parts[2:]
        if method == "GET" and not rest:
            return 200, {**storyboard.summary(run), "youtube": youtube.get(run, self.ctx_for(run).app)}
        if method != "POST":
            return 405, {"error": "use POST"}
        ctx = self.ctx_for(run)
        submit = self.jobs.submit
        if rest == ["stop_render"]:  # the AI box's running job (a take whose preview looks wrong)
            from shorts.comfy.client import ComfyClient

            ComfyClient(ctx.app.comfy_url).interrupt()
            return 200, {"ok": True}
        if rest[:1] == ["scene"] and len(rest) == 3:
            i = int(rest[1]) - 1
            if not 0 <= i < len(run.script().scenes):
                return 400, {"error": "bad scene number"}
            action = rest[2]
            if action == "reroll":
                prompt = body.get("prompt")
                return 202, submit("gpu", run.id, "reroll", lambda: storyboard.reroll(ctx, self.run(run.id), i, prompt),
                                   scene=i + 1)
            if action == "narration":
                text = body["text"]
                return 202, submit("gpu", run.id, "narration",
                                   lambda: storyboard.edit_narration(ctx, self.run(run.id), i, text), scene=i + 1)
            if action == "pick":
                storyboard.pick(run, i, body["candidate"])
                return 200, {"ok": True}
            if action == "motion_prompt":
                storyboard.edit_motion_prompt(run, i, body["text"])
                return 200, {"ok": True}
            if action == "motion":
                storyboard.set_motion(run, i, body["mode"])
                return 200, {"ok": True}
            if action == "clip":  # films: a new video clip for this shot (legends: its whole scene take)
                if not body.get("confirmed"):  # a long render; a page loaded before the confirm question existed
                    # started two H3 takes by a click meant for Re-roll (the user, 2026-12-09)
                    return 409, {"error": "reload the page (Ctrl+F5): a video render must be confirmed"}
                def clip_job() -> None:
                    storyboard.regenerate_clip(ctx, self.run(run.id), i)
                    again = self.run(run.id)
                    if again.is_done("approve") and not again.is_done("assemble"):
                        self.render(again)  # the final was built from the old clip: build it again
                return 202, submit("gpu", run.id, "clip", clip_job, scene=i + 1)
            return 404, {"error": f"unknown scene action {action}"}
        if rest[:1] == ["cast"]:  # films: the characters (portrait, look, voice)
            if rest[1:] == ["add_prop"]:
                name, look = body["name"], body["look"]
                return 202, submit("gpu", run.id, "add prop",
                                   lambda: storyboard.add_prop(ctx, self.run(run.id), name=name, look=look))
            if rest[1:] == ["add"]:
                name, look, voice = body["name"], body["look"], body.get("voice", "man_deep")
                return 202, submit("gpu", run.id, "add character",
                                   lambda: storyboard.add_cast(ctx, self.run(run.id), name=name, look=look, voice=voice))
            if len(rest) != 3:
                return 404, {"error": "unknown cast action"}
            cid, act = rest[1], rest[2]
            if act == "edit":
                name, look, voice = body.get("name"), body.get("look"), body.get("voice")
                again = bool(body.get("new_portrait"))
                return 202, submit("gpu", run.id, f"cast:{cid}", lambda: storyboard.edit_cast(
                    ctx, self.run(run.id), cid, name=name, look=look, voice=voice, new_portrait=again))
            if act == "pick":
                storyboard.pick_portrait(run, cid, body["candidate"])
                return 200, {"ok": True}
            if act == "reroll_shots":
                shots = [int(n) - 1 for n in body.get("shots") or [i + 1 for i in storyboard.cast_shots(run, cid)]]
                for i in shots:
                    submit("gpu", run.id, "reroll", (lambda i=i: storyboard.reroll(ctx, self.run(run.id), i)),
                           scene=i + 1)
                return 202, {"ok": True, "shots": [i + 1 for i in shots]}
            return 404, {"error": f"unknown cast action {act}"}
        action = rest[0] if rest else ""
        if action == "tags":  # {"add": "funny"} or {"remove": "gag"}; answers the run's tags
            try:
                if body.get("add") is not None:
                    return 200, {"tags": run_tags.add(run, body["add"])}
                if body.get("remove") is not None:
                    return 200, {"tags": run_tags.remove(run, body["remove"])}
            except ValueError as e:
                return 400, {"error": str(e)}
            return 400, {"error": "give add or remove"}
        if action == "published":  # {"platform": "youtube" | "tiktok", "on": true}: the user's own checkbox
            try:
                return 200, {"published": published.set_(run, str(body.get("platform")), bool(body.get("on")))}
            except ValueError as e:
                return 400, {"error": str(e)}
        if action == "youtube":  # {"title", "description"} saves; {"reset": true} goes back to the draft
            app = ctx.app
            if body.get("reset"):
                return 200, youtube.reset(run, app)
            return 200, youtube.save(run, app, str(body.get("title") or ""), str(body.get("description") or ""))
        if action == "hook":  # films: {"text": "CAVEMAN BARBER"}, the caption over the first second
            return 200, {"hook": storyboard.edit_hook(run, str(body.get("text") or ""))}
        if action == "music":
            tags, bpm, key = body.get("tags"), body.get("bpm"), body.get("key")
            return 202, submit("gpu", run.id, "music",
                               lambda: storyboard.regenerate_music(ctx, self.run(run.id), tags, bpm, key))
        if action == "reveal":
            if not local:
                return 403, {"error": "Show in folder only works when the page is opened on the computer running "
                                      "`shorts storyboard`; use Download instead"}
            if body.get("folder"):
                open_folder(run.path)
            else:
                reveal(self.file(run.id, body.get("file") or "final.mp4"))
            return 200, {"ok": True}
        if action == "screenshot":  # {"file": "final.mp4", "t": 12.34} -> <Title>-sample.png in the run folder
            out = storyboard.screenshot(run, body.get("file") or "final.mp4", float(body.get("t", 0)))
            try:  # and the title card alone, transparent, to paste anywhere (the user, 2026-11-30)
                title = storyboard.title_png(run, ctx.app.caption_fonts_dir)
            except Exception as e:  # noqa: BLE001 - the frame is saved either way
                log.warning("[%s] title picture: %s", run.id, e)
                title = None
            return 200, {"ok": True, "file": out.name, "title": title.name if title else None}
        if action == "archive":  # context menu "Cleanup and archive": {"dry": true} only reports what it would do
            from shorts import archive

            if body.get("dry"):
                return 200, archive.summary(run.path)
            if any(j["run"] == run.id and j["status"] in ("queued", "running") for j in self.jobs.active()):
                return 409, {"error": "this run has jobs queued or running; wait for them to finish"}
            return 200, archive.cleanup(run.path)
        if action == "recheck":
            return 202, submit("gpu", run.id, "recheck", lambda: storyboard.recheck_facts(ctx, self.run(run.id)))
        if action == "preview":
            return 202, submit("gpu", run.id, "preview", lambda: storyboard.build_preview(ctx, self.run(run.id)))
        if action == "approve":
            storyboard.approve(run, note=body.get("note", ""))
            if body.get("render", True):
                return 202, submit("render", run.id, "render", lambda: self.render(self.run(run.id)))
            return 200, {"ok": True}
        if action == "reject":
            storyboard.reject(ctx, run, body.get("note", ""))
            return 200, {"ok": True}
        return 404, {"error": f"unknown action {action}"}

    def file(self, run_id: str, rel: str) -> Path:
        run = self.run(run_id)
        p = (run.path / rel).resolve()
        if run.path.resolve() not in p.parents or not p.is_file():
            raise FileNotFoundError(rel)
        return p


def make_handler(sb: Storyboard) -> type[BaseHTTPRequestHandler]:
    page = resources.files("shorts").joinpath("storyboard.html").read_bytes()
    office_page = resources.files("shorts").joinpath("office.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        server_version = "shorts-storyboard"

        def log_message(self, fmt, *args):  # quiet: only errors go to the log
            pass

        def _send(self, code: int, data: bytes, ctype: str, extra: dict | None = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def _json(self, code: int, obj: Any) -> None:
            self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def _route(self, method: str) -> None:
            path = unquote(urlparse(self.path).path)
            try:
                if method == "GET" and path in ("/", "/index.html"):
                    return self._send(200, page, "text/html; charset=utf-8")
                if method == "GET" and path in ("/office", "/office/"):
                    return self._send(200, office_page, "text/html; charset=utf-8")
                if path.startswith("/api/"):
                    body = {}
                    if method == "POST":
                        n = int(self.headers.get("Content-Length") or 0)
                        body = json.loads(self.rfile.read(n) or b"{}") if n else {}
                    local = self.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1")
                    code, obj = sb.handle(method, [p for p in path[5:].split("/") if p], body, local)
                    return self._json(code, obj)
                if method == "GET" and path.startswith("/files/"):
                    run_id, _, rel = path[7:].partition("/")
                    download = "download=1" in (urlparse(self.path).query or "")
                    return self._file(sb.file(run_id, rel), download_as=f"{run_id}.mp4" if download else None)
                self._json(404, {"error": "not found"})
            except ConnectionError:  # the browser dropped the connection (seeking, switching scenes): normal
                self.close_connection = True
                return
            except FileNotFoundError as e:
                self._json(404, {"error": str(e)})
            except (ValueError, KeyError) as e:
                self._json(400, {"error": f"{type(e).__name__}: {e}"})
            except Exception as e:  # noqa: BLE001
                log.error("%s %s: %s", method, path, traceback.format_exc())
                try:
                    self._json(500, {"error": f"{type(e).__name__}: {e}"})
                except ConnectionError:
                    self.close_connection = True

        def _file(self, p: Path, download_as: str | None = None) -> None:
            """Serve a file in chunks, with byte ranges (browsers seek audio/video with range requests)."""
            size = p.stat().st_size
            ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
            start, end, code = 0, size - 1, 200
            rng = (self.headers.get("Range") or "").strip()
            if rng.startswith("bytes=") and "," not in rng:
                a, _, b = rng[6:].partition("-")
                try:
                    if a:
                        start, end = int(a), min(int(b), size - 1) if b else size - 1
                    else:
                        start = max(0, size - int(b))
                except ValueError:
                    start, end = 0, size - 1
                if start >= size or start > end:
                    self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                code = HTTPStatus.PARTIAL_CONTENT
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-store")
            if code == HTTPStatus.PARTIAL_CONTENT:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            if download_as:
                self.send_header("Content-Disposition", f'attachment; filename="{download_as}"')
            self.end_headers()
            if self.command == "HEAD":
                return
            with open(p, "rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = f.read(min(256 * 1024, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)

        def do_GET(self):  # noqa: N802
            self._route("GET")

        def do_HEAD(self):  # noqa: N802
            self._route("GET")

        def do_POST(self):  # noqa: N802
            self._route("POST")

    return Handler


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], ConnectionError):  # client went away: nothing to report
            return
        super().handle_error(request, client_address)


def serve(host: str = "127.0.0.1", port: int = 8765, env_file: Path | None = None) -> ThreadingHTTPServer:
    sb = Storyboard(env_file)
    httpd = _Server((host, port), make_handler(sb))
    httpd.storyboard = sb  # type: ignore[attr-defined]
    return httpd
