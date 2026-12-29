"""HTTP server: static pages, JSON actions, and Server-Sent Events state pushes."""
import json
import random
import re
import secrets
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .bots import LEVELS, NAMES, Bot, pending_bot_move
from .engine import Game, IllegalAction

STATIC = Path(__file__).parent / "static"
LOOPBACK = {"127.0.0.1", "::1", "::ffff:127.0.0.1"}
HOST_ONLY = {"/api/start", "/api/reset", "/api/settings", "/api/reshuffle", "/api/add_bot", "/api/remove_bot", "/api/bot_level"}
BOT_DELAY = {"slow": 2.2, "normal": 1.2, "fast": 0.45}  # seconds a bot "thinks" before each move
MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}


SPRITES = STATIC / "sprites"


def sprite_sheet():
    """All sprite files in one hidden SVG: each becomes <g id="spr-NAME" data-vb="viewBox">.
    Built per request, so an edited sprite shows up on the next page load."""
    parts, seen = [], set()
    for f in sorted(SPRITES.rglob("*.svg")):
        name = f.stem
        if name in seen:
            raise ValueError(f"two sprites named {name}")
        seen.add(name)
        text = f.read_text(encoding="utf-8")
        m = re.search(r"<svg\b([^>]*)>(.*)</svg>", text, re.S)
        if not m:
            continue
        vb = re.search(r'viewBox="([^"]+)"', m.group(1))
        body = re.sub(r"<!--.*?-->", "", m.group(2), flags=re.S).strip()
        parts.append(f'<g id="spr-{name}" data-vb="{vb.group(1) if vb else "-50 -50 100 100"}">{body}</g>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="0" height="0" style="position:absolute" aria-hidden="true">'
            "<defs>" + "".join(parts) + "</defs></svg>")


class GameRoom:
    """Holds the single game, player tokens and a change counter guarded by one lock."""

    def __init__(self, seed=None, debug=False, join_url=""):
        self.seed, self.debug, self.join_url = seed, debug, join_url
        self.cond = threading.Condition()
        self.game = Game(seed=seed, debug=debug)
        self.tokens = {}  # token -> pid
        self.bots = {}    # pid -> Bot
        self.version = 0
        self._bot_thread = None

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

    # ---------- computer players ----------
    def add_bot(self, level="normal"):
        if level not in LEVELS:
            raise IllegalAction("Unknown difficulty")
        with self.cond:
            taken = {p["name"] for p in self.game.players}
            name = next((n for n in NAMES if n not in taken), f"Bot {len(self.game.players) + 1}")
            pid = self.game.add_player(name)
            self.bots[pid] = Bot(level)
            self._changed()
            if self._bot_thread is None:
                self._bot_thread = threading.Thread(target=self._bot_loop, daemon=True)
                self._bot_thread.start()
            return pid

    def remove_bot(self, pid):
        with self.cond:
            if pid not in self.bots:
                raise IllegalAction("Only bots can be removed")
            self.game.remove_player(pid)
            shift = lambda p: p - 1 if p > pid else p
            self.bots = {shift(p): b for p, b in self.bots.items() if p != pid}
            self.tokens = {t: shift(p) for t, p in self.tokens.items() if p != pid}
            self._changed()

    def set_bot_level(self, pid, level):
        with self.cond:
            if pid not in self.bots or level not in LEVELS:
                raise IllegalAction("Unknown bot or difficulty")
            self.bots[pid].level = level
            self._changed()

    def _bot_loop(self):
        """One background thread plays for every bot: find a move, think a moment, play it."""
        while True:
            with self.cond:
                self.cond.wait(timeout=0.4)
                try:
                    move = pending_bot_move(self.game, self.bots, time.monotonic()) if self.bots else None
                except Exception:
                    traceback.print_exc()
                    move = None
                if move is None:
                    continue
                version, game = self.version, self.game
                delay = BOT_DELAY.get(game.settings.get("bot_speed"), 1.2)
            time.sleep(delay * random.uniform(0.7, 1.3))
            with self.cond:
                if self.version != version or self.game is not game:
                    continue  # someone else moved meanwhile: think again
                pid, action = move
                bot = self.bots.get(pid)
                if bot is None:
                    continue
                try:
                    game.apply(pid, action)
                except IllegalAction:
                    bot.rejected(action)
                    continue
                except Exception:
                    traceback.print_exc()
                    bot.rejected(action)
                    continue
                bot.done(action, time.monotonic())
                self._changed()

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
        for p in state["players"]:
            if p["id"] in self.bots:
                p["bot"] = self.bots[p["id"]].level
        state["bot_levels"] = list(LEVELS)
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
            elif url.path == "/sprites.svg":
                body = sprite_sheet().encode()
                self.send_response(200)
                self.send_header("Content-Type", "image/svg+xml")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(body)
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
                elif path == "/api/add_bot":
                    room.add_bot(data.get("level", "normal"))
                elif path == "/api/remove_bot":
                    room.remove_bot(data.get("id"))
                elif path == "/api/bot_level":
                    room.set_bot_level(data.get("id"), data.get("level"))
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
