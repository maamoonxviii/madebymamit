"""The lab's public door: the only lab service the internet can reach.

The website's nginx sends /api/lab/* here and nothing else. This service is
deliberately poor: it has no database login, no model key and no passwords.
It can do two things:

  GET  /api/lab/<meta|events|scorecard|staff|docs>   hand out the public data files, read-only
  GET  /api/lab/session                              start a visitor session (a signed token, no cookie)
  POST /api/lab/ticket {token, text, sv, website}    pass one visitor ticket on to the sandbox service

Every check that costs nothing happens here, before anything is passed on:
same-site requests only, a field only programs fill in, a minimum time on the
form, a size limit, and a per-address rate limit held in memory.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

FILES = ("meta", "events", "scorecard", "staff", "docs")
MIN_SECONDS_ON_FORM = 4
MAX_SESSION_SECONDS = 3600
MAX_BODY = 2048
PER_ADDRESS_PER_HOUR = 8


class Door:
    def __init__(self, feed_dir: str, forward, now=time.time):
        self.feed, self.forward, self.now = Path(feed_dir), forward, now
        self.key = secrets.token_bytes(32)          # sessions end when the service restarts
        self.cache: dict[str, tuple[float, bytes]] = {}
        self.recent: dict[str, list[float]] = {}
        self.lock = threading.Lock()

    # -- data files -----------------------------------------------------------
    def file(self, name: str) -> bytes | None:
        if name not in FILES:
            return None
        hit = self.cache.get(name)
        if hit and self.now() - hit[0] < 20:
            return hit[1]
        try:
            body = (self.feed / f"{name}.json").read_bytes()
            json.loads(body)                        # never pass on a half-written or broken file
        except (OSError, ValueError):
            return hit[1] if hit else None
        self.cache[name] = (self.now(), body)
        return body

    # -- sessions ---------------------------------------------------------------
    def _sign(self, text: str) -> str:
        return hmac.new(self.key, text.encode(), hashlib.sha256).hexdigest()[:40]

    def new_session(self) -> str:
        body = f"{int(self.now())}.{secrets.token_urlsafe(12)}"
        return f"{body}.{self._sign(body)}"

    def session_age(self, token) -> float:
        """Seconds since the session started, or -1 if the token is not one of ours."""
        parts = token.split(".") if isinstance(token, str) else []
        if len(parts) != 3 or not parts[0].isdigit():
            return -1
        if not hmac.compare_digest(self._sign(f"{parts[0]}.{parts[1]}"), parts[2]):
            return -1
        return self.now() - int(parts[0])

    def _allow(self, address: str) -> bool:
        with self.lock:
            now = self.now()
            times = [t for t in self.recent.get(address, []) if now - t < 3600]
            allowed = len(times) < PER_ADDRESS_PER_HOUR
            if allowed:
                times.append(now)
            self.recent[address] = times
            if len(self.recent) > 5000:             # never let the table grow without bound
                self.recent = {a: t for a, t in self.recent.items() if t and now - t[-1] < 3600}
            return allowed

    # -- a visitor's ticket --------------------------------------------------------
    def ticket(self, body: dict, address: str) -> tuple[int, dict]:
        if body.get("website"):                     # a field people never see
            return 200, {"ok": False, "reason": "gibberish"}
        age = self.session_age(body.get("token"))
        if age < MIN_SECONDS_ON_FORM or age > MAX_SESSION_SECONDS:
            return 400, {"ok": False, "reason": "session"}
        text = body.get("text")
        if not isinstance(text, str) or len(text) > 300:
            return 400, {"ok": False, "reason": "too_long"}
        if not self._allow(address):
            return 429, {"ok": False, "reason": "slow-down"}
        try:
            answer = self.forward({"text": text, "session": body["token"].split(".")[1],
                                   "address": address, "sv": bool(body.get("sv"))})
        except Exception:
            return 503, {"ok": False, "reason": "off"}
        shown = ("ok", "reason", "message", "outcome", "category", "what_happened", "agent_note", "cost_usd")
        return 200, {key: answer.get(key) for key in shown if key in answer}


def forward_to_sandbox(payload: dict) -> dict:
    request = urllib.request.Request(
        os.environ.get("VISITOR_URL", "http://lab-visitor:8090/ticket"),
        data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=45) as reply:
        return json.load(reply)


def make_handler(door: Door):
    class Handler(BaseHTTPRequestHandler):
        server_version, sys_version = "lab-public", ""

        def log_message(self, *_):
            pass                                    # no request log: no visitor address is written anywhere

        def _send(self, status: int, body: bytes):
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, payload: dict):
            self._send(status, json.dumps(payload, ensure_ascii=False).encode())

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path == "/health":
                return self._json(200, {"ok": True})
            if not path.startswith("/api/lab/"):
                return self._json(404, {"ok": False})
            name = path[len("/api/lab/"):]
            if name == "session":
                return self._json(200, {"token": door.new_session()})
            body = door.file(name)
            if body is None:
                return self._json(404 if name not in FILES else 503, {"ok": False, "reason": "off"})
            self._send(200, body)

        def do_POST(self):
            if self.path.split("?", 1)[0] != "/api/lab/ticket":
                return self._json(404, {"ok": False})
            origin = self.headers.get("Origin")
            # Same-site requests only, to keep other sites from posting tickets through a visitor's browser.
            if origin and origin.split("://", 1)[-1] != self.headers.get("Host", ""):
                return self._json(403, {"ok": False, "reason": "origin"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= MAX_BODY:
                    raise ValueError
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError
            except (ValueError, json.JSONDecodeError):
                return self._json(400, {"ok": False, "reason": "bad-request"})
            address = self.headers.get("X-Real-IP") or self.client_address[0]
            self._json(*door.ticket(body, address))

    return Handler


def serve(port: int = 8091) -> None:
    door = Door(os.environ.get("FEED_DIR", "/feed"), forward_to_sandbox)
    ThreadingHTTPServer(("0.0.0.0", port), make_handler(door)).serve_forever()
