"""One loopback server and one disposable browser profile per run."""
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from board import SKILL
from profiles import MARKER, retire


def desktop_env():
    env = os.environ.copy()
    if not (env.get("DISPLAY") or env.get("WAYLAND_DISPLAY")) and sys.platform == "linux":
        env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        try:
            result = subprocess.run(["systemctl", "--user", "show-environment"], env=env,
                                    capture_output=True, text=True, timeout=3)
            for line in result.stdout.splitlines():
                key, _, value = line.partition("=")
                if key in {"DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR"}:
                    env[key] = value
        except (OSError, subprocess.TimeoutExpired):
            pass
    return env


class Dashboard:
    def __init__(self, board, options):
        if options["host"] != "127.0.0.1":
            raise ValueError("看板只允许绑定 127.0.0.1")
        token = secrets.token_urlsafe(32)
        self.board = board
        self.browser = None
        self.profile = None
        self.proc = None
        files = {"/": ("text/html", "index.html"), "/style.css": ("text/css", "style.css"),
                 "/app.js": ("text/javascript", "app.js"),
                 "/hive.js": ("text/javascript", "hive.js")}

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, body, mime="application/json", code=200):
                if not isinstance(body, bytes):
                    body = json.dumps(body, ensure_ascii=False).encode()
                self.send_response(code)
                self.send_header("Content-Type", mime + "; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (ConnectionResetError, BrokenPipeError):
                    pass

            def allowed(self):
                return self.headers.get("Host") == address and secrets.compare_digest(
                    self.headers.get("X-Swarm", "").encode(), token.encode())

            def do_GET(self):
                if self.headers.get("Host") == address and self.path in files:
                    mime, name = files[self.path]
                    return self.reply((SKILL / "assets" / name).read_bytes(), mime)
                query = re.fullmatch(r"/state(?:\?since=([0-9]{1,12}))?", self.path)
                if query and self.allowed():
                    data = board.read(int(query[1] or 0))
                    data.pop("pid", None)
                    if not data["events"] and self.headers.get("X-Swarm-Updated") == str(data["updated"]):
                        return self.reply({"unchanged": True})
                    return self.reply(data)
                self.reply({}, code=403)

            def do_POST(self):
                if self.path != "/command" or not self.allowed() or self.headers.get("Origin") != origin:
                    return self.reply({}, code=403)
                try:
                    size = int(self.headers.get("Content-Length", "0"))
                    if not 0 < size < 10000:
                        raise ValueError("请求长度无效")
                    data = json.loads(self.rfile.read(size))
                    if data["action"] not in ("pause", "resume", "stop", "send", "scale"):
                        raise ValueError("无效指令")
                    payload = data.get("payload")
                    if data["action"] == "send":
                        payload = {"to": payload["to"], "text": payload["text"]}
                    board.command(data["action"], payload)
                except (ValueError, TypeError, KeyError) as exc:
                    return self.reply({"error": str(exc)}, code=400)
                self.reply({"queued": True})

        self.http = ThreadingHTTPServer(("127.0.0.1", options["port"]), Handler)
        address = "127.0.0.1:" + str(self.http.server_port)
        origin = "http://" + address
        self.url = origin + "/#" + token
        threading.Thread(target=self.http.serve_forever, args=(0.15,), daemon=True).start()

    def show(self):
        if self.proc and self.proc.poll() is None:
            return
        self.browser = next((shutil.which(name) for name in
                             ("google-chrome", "chromium", "chromium-browser", "microsoft-edge")
                             if shutil.which(name)), None)
        env = desktop_env()
        if not self.browser or not (env.get("DISPLAY") or env.get("WAYLAND_DISPLAY")):
            print("本机看板（仅本次有效） " + self.url, file=sys.stderr, flush=True)
            return
        if not self.profile:
            self.profile = Path(tempfile.mkdtemp(prefix="browser-", dir=self.board.path))
            (self.profile / MARKER).write_text(self.board.path.name)
        cmd = [self.browser, "--user-data-dir=" + str(self.profile), "--no-first-run",
               "--no-default-browser-check", "--disable-sync", "--disable-background-networking",
               "--disable-extensions", "--disable-session-crashed-bubble", "--disable-component-update",
               "--window-size=1340,860", "--class=swarm-dashboard", "--app=" + self.url]
        self.proc = subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, start_new_session=True)
        time.sleep(.35)
        if self.proc.poll() is not None:
            print("请在本机浏览器打开 " + self.url, file=sys.stderr, flush=True)

    def close(self):
        try:
            self.http.shutdown()
            self.http.server_close()
        finally:
            if self.proc and self.proc.poll() is None:
                self.proc.terminate()
                try:
                    self.proc.wait(4)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(self.proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    self.proc.wait(2)
            if self.profile and not retire(self.profile):
                self.board.post("coordinator", "浏览器目录仍在使用或不可访问，下次启动时再检查。")
