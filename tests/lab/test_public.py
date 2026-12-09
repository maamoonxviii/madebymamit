"""Acceptance tests for the lab's public door: what the internet can and cannot do."""
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from lab import public


class Clock:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t


class DoorTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        Path(self.folder.name, "meta.json").write_text('{"simulated": true}')
        Path(self.folder.name, "secret.json").write_text('{"password": "x"}')
        self.sent = []
        self.clock = Clock()
        self.door = public.Door(self.folder.name, lambda payload: self.sent.append(payload) or
                                {"ok": True, "outcome": "ask", "what_happened": "…", "internal": "must not leak"},
                                now=self.clock)

    def tearDown(self):
        self.folder.cleanup()

    def ready_token(self):
        token = self.door.new_session()
        self.clock.t += 6
        return token

    def test_only_the_five_public_files_are_handed_out(self):
        self.assertEqual(json.loads(self.door.file("meta")), {"simulated": True})
        for name in ("secret", "../meta", "meta.json", "", "/etc/passwd", ".env"):
            self.assertIsNone(self.door.file(name), name)

    def test_a_broken_file_is_never_passed_on(self):
        self.door.file("meta")
        self.clock.t += 30
        Path(self.folder.name, "meta.json").write_text('{"half": ')
        self.assertEqual(json.loads(self.door.file("meta")), {"simulated": True})   # the last good copy
        Path(self.folder.name, "events.json").write_text("not json")
        self.assertIsNone(self.door.file("events"))

    def test_a_ticket_needs_a_genuine_session_that_is_a_few_seconds_old(self):
        fresh = self.door.new_session()
        self.assertEqual(self.door.ticket({"token": fresh, "text": "Hej, jag kan inte logga in."}, "a")[1]["reason"], "session")
        for bad in (None, "", "abc", "1.2.3", fresh[:-2] + "xx", f"{int(self.clock.t) - 10}.forged.{'0' * 40}"):
            self.assertEqual(self.door.ticket({"token": bad, "text": "Hej, jag kan inte logga in."}, "a")[1]["reason"], "session")
        self.clock.t += 6
        status, reply = self.door.ticket({"token": fresh, "text": "Hej, jag kan inte logga in."}, "a")
        self.assertEqual((status, reply["ok"]), (200, True))
        self.clock.t += 4000
        self.assertEqual(self.door.ticket({"token": fresh, "text": "Hej igen, samma problem."}, "a")[1]["reason"], "session")
        self.assertEqual(len(self.sent), 1)

    def test_the_hidden_field_and_long_text_stop_a_ticket_before_it_is_passed_on(self):
        token = self.ready_token()
        self.assertFalse(self.door.ticket({"token": token, "text": "Hej, hjälp mig.", "website": "http://spam"}, "a")[1]["ok"])
        self.assertEqual(self.door.ticket({"token": token, "text": "x" * 301}, "a")[1]["reason"], "too_long")
        self.assertEqual(self.door.ticket({"token": token, "text": 12345}, "a")[1]["reason"], "too_long")
        self.assertEqual(self.sent, [])

    def test_eight_tickets_an_hour_per_address(self):
        token = self.ready_token()
        results = [self.door.ticket({"token": token, "text": "Hej, jag kan inte logga in."}, "198.51.100.7")[0] for _ in range(10)]
        self.assertEqual(results, [200] * 8 + [429] * 2)
        self.assertEqual(self.door.ticket({"token": token, "text": "Hej, jag kan inte logga in."}, "198.51.100.8")[0], 200)

    def test_only_the_fields_the_page_shows_are_returned_and_no_token_is_passed_on(self):
        token = self.ready_token()
        status, reply = self.door.ticket({"token": token, "text": "Hej, jag kan inte logga in.", "sv": True}, "a")
        self.assertNotIn("internal", reply)
        self.assertEqual(self.sent[0]["sv"], True)
        self.assertNotIn(token, json.dumps(self.sent[0]))       # only the random middle part is used as the session name

    def test_the_sandbox_being_down_is_reported_plainly(self):
        def down(payload):
            raise ConnectionError
        door = public.Door(self.folder.name, down, now=self.clock)
        token = door.new_session()
        self.clock.t += 6
        self.assertEqual(door.ticket({"token": token, "text": "Hej, jag kan inte logga in."}, "a"), (503, {"ok": False, "reason": "off"}))


class OverHttp(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        Path(self.folder.name, "meta.json").write_text('{"simulated": true}')
        self.door = public.Door(self.folder.name, lambda payload: {"ok": True, "outcome": "ask"})
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), public.make_handler(self.door))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.folder.cleanup()

    def call(self, path, body=None, headers=None):
        request = urllib.request.Request(self.url + path, data=json.dumps(body).encode() if body is not None else None,
                                         headers={"Content-Type": "application/json", **(headers or {})})
        try:
            with urllib.request.urlopen(request, timeout=10) as reply:
                return reply.status, json.load(reply), reply.headers
        except urllib.error.HTTPError as error:
            return error.code, json.load(error), error.headers

    def test_reading_data_and_unknown_paths(self):
        status, body, headers = self.call("/api/lab/meta")
        self.assertEqual((status, body), (200, {"simulated": True}))
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(self.call("/api/lab/staff")[0], 503)          # a known file that is not there yet
        for path in ("/api/lab/secret", "/api/lab/../../etc/passwd", "/anything", "/api/lab/meta.json"):
            self.assertEqual(self.call(path)[0], 404, path)

    def test_a_ticket_posted_from_another_site_is_refused(self):
        token = self.call("/api/lab/session")[1]["token"]
        host = self.url.split("://")[1]
        body = {"token": token, "text": "Hej, jag kan inte logga in."}
        self.assertEqual(self.call("/api/lab/ticket", body, {"Origin": "https://evil.example", "Host": host})[0], 403)
        self.assertEqual(self.call("/api/lab/ticket", body, {"Origin": f"http://{host}"})[1]["reason"], "session")   # too soon

    def test_oversized_and_malformed_requests_are_refused(self):
        self.assertEqual(self.call("/api/lab/ticket", {"text": "x" * 5000})[0], 400)
        self.assertEqual(self.call("/api/lab/ticket", ["not", "an", "object"])[0], 400)
