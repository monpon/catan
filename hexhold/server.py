"""HTTP server: static pages, JSON actions, and Server-Sent Events state pushes."""
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .engine import Game, IllegalAction

STATIC = Path(__file__).parent / "static"
LOOPBACK = {"127.0.0.1", "::1", "::ffff:127.0.0.1"}
HOST_ONLY = {"/api/start", "/api/reset", "/api/settings", "/api/reshuffle"}
MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}


class GameRoom:
    """Holds the single game, player tokens and a change counter guarded by one lock."""

    def __init__(self, seed=None, debug=False, join_url=""):
        self.seed, self.debug, self.join_url = seed, debug, join_url
        self.cond = threading.Condition()
        self.game = Game(seed=seed, debug=debug)
        self.tokens = {}  # token -> pid
        self.version = 0

    def _changed(self):
        self.version += 1
        self.cond.notify_all()

    def join(self, name, tribe=None):
        with self.cond:
            pid = self.game.add_player(name, tribe)
            token = secrets.token_urlsafe(16)
            self.tokens[token] = pid
            self._changed()
            return token, pid

    def start(self):
        with self.cond:
            self.game.start()
            self._changed()

    def act(self, token, action):
        with self.cond:
            pid = self.tokens.get(token)
            if pid is None:
                raise IllegalAction("Unknown player, please rejoin")
            self.game.apply(pid, action)
            self._changed()

    def configure(self, changes):
        with self.cond:
            self.game.configure(changes)
            self._changed()

    def reshuffle(self):
        with self.cond:
            self.game.reshuffle()
            self._changed()

    def reset(self):
        """New board, same players, tokens and settings, back to the lobby."""
        with self.cond:
            players = [(p["name"], p["tribe"]) for p in self.game.players]
            self.game = Game(seed=None, debug=self.debug, settings=self.game.settings)
            for name, tribe in players:
                self.game.add_player(name, tribe)
            self._changed()

    def snapshot(self, token):
        pid = self.tokens.get(token) if token else None
        state = self.game.view(pid)
        state["join_url"] = self.join_url
        state["version"] = self.version
        return state


def make_handler(room):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # keep the console quiet
            pass

        def _json(self, code, obj):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _file(self, name):
            path = (STATIC / name).resolve()
            if STATIC.resolve() not in path.parents or not path.is_file():
                self.send_error(404)
                return
            body = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", MIME.get(path.suffix, "application/octet-stream"))
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            url = urlparse(self.path)
            if url.path == "/":
                self._file("board.html")
            elif url.path == "/play":
                self._file("play.html")
            elif url.path.startswith("/static/"):
                self._file(url.path[len("/static/"):])
            elif url.path == "/api/events":
                self._events(parse_qs(url.query).get("token", [None])[0])
            else:
                self.send_error(404)

        def do_POST(self):
            try:
                length = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(data, dict):
                    raise ValueError
            except ValueError:
                return self._json(400, {"error": "Bad JSON"})
            path = urlparse(self.path).path
            if path in HOST_ONLY and self.client_address[0] not in LOOPBACK:
                return self._json(403, {"error": "Only the host screen can do that"})
            try:
                if path == "/api/join":
                    token, pid = room.join(data.get("name", ""), data.get("tribe"))
                    return self._json(200, {"token": token, "id": pid})
                if path == "/api/start":
                    room.start()
                elif path == "/api/reset":
                    room.reset()
                elif path == "/api/settings":
                    room.configure(data)
                elif path == "/api/reshuffle":
                    room.reshuffle()
                elif path == "/api/action":
                    room.act(data.get("token"), data.get("action"))
                else:
                    return self._json(404, {"error": "Not found"})
                self._json(200, {"ok": True})
            except IllegalAction as e:
                self._json(400, {"error": str(e)})

        def _events(self, token):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            last = -1
            try:
                if token and token not in room.tokens:
                    self.wfile.write(b"event: invalid\ndata: {}\n\n")
                    self.wfile.flush()
                    return
                while True:
                    with room.cond:
                        room.cond.wait_for(lambda: room.version != last, timeout=15)
                        changed = room.version != last
                        if changed:
                            last = room.version
                            payload = json.dumps(room.snapshot(token))
                    msg = f"data: {payload}\n\n" if changed else ": ping\n\n"
                    self.wfile.write(msg.encode())
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                return

    return Handler


def serve(room, host, port):
    server = ThreadingHTTPServer((host, port), make_handler(room))
    server.daemon_threads = True
    return server
