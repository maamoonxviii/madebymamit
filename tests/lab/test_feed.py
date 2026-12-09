"""Acceptance test for the public feed (step 9): public data only, read-only login."""
import json
import os
import tempfile
from pathlib import Path

import psycopg

from lab import feed, staff
from lab.store import Store

from .helpers import LabTest


class Feed(LabTest):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        staff.seed(cls.store, staff.load_people())
        cls.reader = Store(host=os.environ["LAB_DB_HOST"], dbname="lab", user="lab_reader", password="test-only")  # secret-scan: allow
        cls.store.event("ticket.created", "anna.berg", "feed-1",
                        public={"requester": "anna.berg", "title": "Glömt lösenord"},
                        private={"scenario": "forgot_password", "marker": "PRIVATE-MARKER"})
        cls.store.event("ticket.created", "test.person", "feed-2", public={"requester": "test.person"})
        cls.store.event("ticket.classified", "it-agent-eval", "feed-3", public={"category": "x"})

    @classmethod
    def tearDownClass(cls):
        cls.reader.close()
        super().tearDownClass()

    def test_the_feed_holds_public_data_only(self):
        files = feed.build(self.reader, self.cfg)
        text = json.dumps(files, default=feed._plain, ensure_ascii=False)
        self.assertIn("Glömt lösenord", text)
        for private in ("PRIVATE-MARKER", "private_data", "forgot_password", "truth_", "scenario",
                        "test.person", "it-agent-eval", "habits"):
            self.assertNotIn(private, text, private)
        self.assertTrue(files["meta.json"]["simulated"])
        self.assertEqual(len(files["staff.json"]["staff"]), 12)

    def test_the_feed_login_can_read_nothing_private_and_write_nothing(self):
        for statement in ("SELECT * FROM lab.events", "SELECT * FROM lab.audit_log", "SELECT * FROM lab.tickets",
                          "SELECT * FROM lab.staff", "SELECT * FROM lab.model_calls", "SELECT * FROM lab.settings",
                          "INSERT INTO lab.events (kind, actor) VALUES ('x.y', 'z')",
                          "UPDATE lab.staff SET role = 'x'", "DELETE FROM lab.tickets"):
            with self.assertRaises(psycopg.errors.InsufficientPrivilege, msg=statement):
                self.reader.rows(statement) if statement.startswith("SELECT") else self.reader.run(statement)

    def test_files_are_written_whole_and_are_valid_json(self):
        with tempfile.TemporaryDirectory() as folder:
            feed.write(feed.build(self.reader, self.cfg), Path(folder))
            names = sorted(p.name for p in Path(folder).iterdir())
            self.assertEqual(names, ["docs.json", "events.json", "meta.json", "scorecard.json", "staff.json"])
            for name in names:
                json.loads((Path(folder) / name).read_text("utf-8"))
