"""Acceptance test for the core tables.

Starts a throwaway PostgreSQL container, loads db/001_core.sql and checks that
the audit log, events and model_calls really are append-only, that the audit
hash chain detects tampering, and that the public feed role sees public data
only. Needs Docker. Run with: make test
"""
import subprocess
import time
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMAGE = "postgres:16"

AUDIT_ROW = """INSERT INTO lab.audit_log (requested_by, actor, tool, target, decision, result, cost_usd)
               VALUES ('p01', 'it-agent', 'ad.reset_password', 'anna.berg', 'allowed', 'ok', 0.0004)"""


class CoreTables(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.name = f"lab-test-{uuid.uuid4().hex[:8]}"
        subprocess.run(
            ["docker", "run", "-d", "--rm", "--name", cls.name,
             "-e", "POSTGRES_HOST_AUTH_METHOD=trust", IMAGE],
            check=True, capture_output=True,
        )
        for _ in range(60):
            ready = subprocess.run(
                ["docker", "exec", cls.name, "psql", "-U", "postgres", "-tAc", "SELECT 1"],
                capture_output=True,
            )
            if ready.returncode == 0:
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("test database did not start")
        time.sleep(1)  # the image restarts the server once after first init
        for _ in range(60):
            if cls.sql("SELECT 1", check=False).returncode == 0:
                break
            time.sleep(0.5)
        schema = (ROOT / "db" / "001_core.sql").read_text()
        loaded = cls.sql(schema, check=False)
        if loaded.returncode != 0:
            raise RuntimeError(loaded.stderr)

    @classmethod
    def tearDownClass(cls):
        subprocess.run(["docker", "rm", "-f", cls.name], capture_output=True)

    @classmethod
    def sql(cls, statement, role=None, check=True):
        if role:
            statement = f"SET ROLE {role};\n{statement}"
        done = subprocess.run(
            ["docker", "exec", "-i", cls.name, "psql", "-U", "postgres",
             "-v", "ON_ERROR_STOP=1", "-qtA"],
            input=statement, capture_output=True, text=True,
        )
        if check and done.returncode != 0:
            raise AssertionError(done.stderr)
        return done

    def refused(self, statement, role=None):
        done = self.sql(statement, role=role, check=False)
        self.assertNotEqual(done.returncode, 0, f"should have been refused: {statement}")
        return done.stderr

    def test_1_app_role_can_add_and_read(self):
        self.sql(AUDIT_ROW, role="lab_app")
        self.sql(AUDIT_ROW, role="lab_app")
        self.assertEqual(self.sql("SELECT count(*) FROM lab.audit_log", role="lab_app").stdout.strip(), "2")

    def test_2_nobody_can_change_or_remove_rows(self):
        for table in ("audit_log", "events", "model_calls"):
            for role in ("lab_app", None):  # None = the database owner
                self.refused(f"DELETE FROM lab.{table}", role)
                self.refused(f"TRUNCATE lab.{table}", role)
        self.assertIn("append-only", self.refused("UPDATE lab.audit_log SET result = 'failed'"))
        self.assertIn("append-only", self.refused("DELETE FROM lab.audit_log"))
        self.assertIn("append-only", self.refused("TRUNCATE lab.audit_log"))
        self.assertEqual(self.sql("SELECT count(*) FROM lab.audit_log").stdout.strip(), "2")

    def test_3_refused_action_cannot_be_recorded_as_run(self):
        self.refused(
            """INSERT INTO lab.audit_log (requested_by, actor, tool, decision, result)
               VALUES ('p02', 'it-agent', 'ad.delete_user', 'refused', 'ok')"""
        )

    def test_4_hash_chain_is_intact_then_detects_tampering(self):
        self.assertEqual(self.sql("SELECT lab.audit_first_broken_row()").stdout.strip(), "")
        hashes = self.sql("SELECT prev_hash IS NULL, length(row_hash) FROM lab.audit_log ORDER BY id").stdout.split()
        self.assertEqual(hashes, ["t|64", "f|64"])
        # Simulate someone with superuser access switching the guard off and editing history.
        self.sql(
            """ALTER TABLE lab.audit_log DISABLE TRIGGER no_change;
               UPDATE lab.audit_log SET target = 'someone.else' WHERE id = 1;
               ALTER TABLE lab.audit_log ENABLE TRIGGER no_change;"""
        )
        self.assertEqual(self.sql("SELECT lab.audit_first_broken_row()").stdout.strip(), "1")

    def test_4x_writers_at_once_keep_the_chain_in_order(self):
        """Runs after the tamper test, so it uses its own check from the first new row."""
        before = int(self.sql("SELECT max(id) FROM lab.audit_log").stdout)
        writers = [
            subprocess.Popen(
                ["docker", "exec", "-i", self.name, "psql", "-U", "postgres", "-qtA",
                 "-v", "ON_ERROR_STOP=1", "-c", "SET ROLE lab_app", "-c", AUDIT_ROW,
                 "-c", AUDIT_ROW, "-c", AUDIT_ROW],
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            )
            for _ in range(12)
        ]
        for writer in writers:
            self.assertEqual(writer.wait(), 0, writer.stderr.read())
        broken = self.sql(
            f"""SELECT count(*) FROM (
                    SELECT id, prev_hash, lag(row_hash) OVER (ORDER BY id) AS expected
                    FROM lab.audit_log) c
                WHERE id > {before} AND prev_hash IS DISTINCT FROM expected"""
        ).stdout.strip()
        self.assertEqual(broken, "0")
        self.assertEqual(
            self.sql(f"SELECT count(*) FROM lab.audit_log WHERE id > {before}").stdout.strip(), "36"
        )

    def test_4y_writer_cannot_choose_the_row_number(self):
        self.sql(AUDIT_ROW.replace("(requested_by,", "(id, requested_by,").replace("VALUES (", "VALUES (1, "),
                 role="lab_app")
        self.assertEqual(self.sql("SELECT count(*) FROM lab.audit_log WHERE id = 1").stdout.strip(), "1")

    def test_5_feed_role_sees_public_data_only(self):
        self.sql(
            """INSERT INTO lab.events (kind, actor, subject, public_data, private_data)
               VALUES ('ticket.created', 'p03', 'T-1',
                       '{"category": "password"}', '{"text": "private ticket text"}')""",
            role="lab_app",
        )
        seen = self.sql("SELECT * FROM lab.public_events", role="lab_feed").stdout
        self.assertIn("password", seen)
        self.assertNotIn("private ticket text", seen)
        self.refused("SELECT * FROM lab.events", role="lab_feed")
        self.refused("SELECT * FROM lab.audit_log", role="lab_feed")
        self.refused("INSERT INTO lab.events (kind, actor) VALUES ('x.y', 'z')", role="lab_feed")

    def test_6_spending_today_adds_up(self):
        self.sql(
            """INSERT INTO lab.model_calls (caller, purpose, model, tokens_in, tokens_out, cost_usd)
               VALUES ('p01', 'write_ticket', 'm', 900, 200, 0.0002),
                      ('it-agent', 'classify', 'm', 2000, 300, 0.0004);
               INSERT INTO lab.model_calls (at, caller, purpose, model, tokens_in, tokens_out, cost_usd)
               VALUES (now() - interval '2 days', 'p01', 'write_ticket', 'm', 1, 1, 5),
                      (now() - interval '40 days', 'p01', 'write_ticket', 'm', 1, 1, 7)""",
            role="lab_app",
        )
        self.assertEqual(self.sql("SELECT lab.spent_today_usd()", role="lab_app").stdout.strip(), "0.000600")
        month = float(self.sql("SELECT lab.spent_this_month_usd()", role="lab_app").stdout)
        self.assertIn(round(month, 4), (0.0006, 5.0006))  # the 2-day-old row may fall in last month


if __name__ == "__main__":
    unittest.main()
