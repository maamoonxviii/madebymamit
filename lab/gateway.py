"""The gateway n8n calls to carry out onboarding and offboarding steps.

It listens only inside the lab's container network. Every request must name
an approved run and present that run's one-time token; without both, nothing
happens. n8n itself holds no passwords.

    POST /flow/<step>    header X-Run-Token, JSON body {"run": <id>}
"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .flows import FlowError

MAX_BODY = 4096


def make_handler(flows_factory, on_beat=lambda: None):
    class Handler(BaseHTTPRequestHandler):
        server_version = "lab-gateway"
        sys_version = ""

        def log_message(self, *_):
            pass  # requests are recorded in the audit log, not in a web log

        def _answer(self, status: int, payload: dict) -> None:
            body = json.dumps(payload, default=str).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/health":
                on_beat()
                return self._answer(200, {"ok": True})
            self._answer(404, {"error": "not found"})

        def do_POST(self):
            parts = self.path.strip("/").split("/")
            if len(parts) != 2 or parts[0] != "flow":
                return self._answer(404, {"error": "not found"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= MAX_BODY:
                    raise ValueError
                run_id = int(json.loads(self.rfile.read(length))["run"])
            except (ValueError, KeyError, TypeError, json.JSONDecodeError):
                return self._answer(400, {"error": "body must be {\"run\": <number>}"})
            try:
                result = flows_factory().step(run_id, self.headers.get("X-Run-Token", ""), parts[1])
            except FlowError as refusal:
                return self._answer(403, {"error": str(refusal)})
            except Exception as error:
                return self._answer(500, {"error": f"step failed: {type(error).__name__}"})
            self._answer(200, {"step": parts[1], "result": result})

    return Handler


def serve(flows_factory, port: int = 8080, on_beat=lambda: None) -> None:
    ThreadingHTTPServer(("0.0.0.0", port), make_handler(flows_factory, on_beat)).serve_forever()
