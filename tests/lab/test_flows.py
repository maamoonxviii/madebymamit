"""Acceptance tests for onboarding and offboarding (step 5).

Odoo and GLPI are replaced by small stand-ins that remember what they were
asked to do. The directory, the audit log and the run tokens are real.
"""
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from lab import flows, gateway
from lab.tickets import MemoryTickets

from .helpers import LabTest, unique_word


KEY = b"test-approval-key-0123456789abcdef-test"


class FakeOdoo:
    def __init__(self):
        self.users, self.created = {}, 0

    def ensure_user(self, login, full_name, email):
        if login in self.users:
            if not self.users[login]["active"]:
                raise PermissionError("an archived Odoo user exists; the owner must review it")
            return self.users[login]["id"], False
        self.created += 1
        self.users[login] = {"id": 100 + len(self.users), "active": True, "email": email}
        return self.users[login]["id"], True

    def archive_user(self, login):
        if self.users.get(login, {}).get("active"):
            self.users[login]["active"] = False
            return True
        return False


class FakeGlpi(MemoryTickets):
    def __init__(self):
        super().__init__(prefix=unique_word() + "-")
        self.people, self.computers = set(), {}

    def ensure_user(self, login, full_name):
        self.people.add(login)

    def ensure_computer(self, login):
        if login in self.computers:
            return self.computers[login], False
        self.computers[login] = "MBM-LT-" + login.replace(".", "-").upper()
        return self.computers[login], True

    def return_computers(self, login):
        return [self.computers.pop(login)] if login in self.computers else []


class FlowTest(LabTest):
    def setUp(self):
        super().setUp()
        self.odoo, self.glpi = FakeOdoo(), FakeGlpi()
        self.flows = flows.Flows(store=self.store, cfg=self.cfg, directory=self.directory,
                                 odoo=self.odoo, glpi=self.glpi, key=KEY)

    def hire(self, department="Salj"):
        username = f"new.{unique_word()}"
        manager = self.person(department=department)
        self.store.run(
            """INSERT INTO lab.staff (username, full_name, role, department, manager, it_skill, habits, status)
               VALUES (%s, 'Tove Hallgren', 'Säljare', %s, %s, 3, 'ny', 'pending')""", (username, department, manager))
        return username

    def run_all(self, kind, username):
        run_id, token = flows.start(self.store, kind, username, key=KEY)
        return run_id, token, {step: self.flows.step(run_id, token, step) for step in flows.STEPS[kind]}


class Onboarding(FlowTest):
    def test_one_new_hire_record_gives_account_groups_odoo_user_asset_and_closed_ticket(self):
        username = self.hire()
        run_id, token, results = self.run_all("onboarding", username)

        account = self.directory.get(username)
        self.assertTrue(account["enabled"])
        self.assertEqual(account["groups"], ["Salj-Delat"])
        self.assertTrue(account["must_change_password"])
        self.assertTrue(self.odoo.users[username]["active"])
        self.assertTrue(self.odoo.users[username]["email"].endswith("@madebymam.example"))
        self.assertEqual(self.glpi.computers[username], results["asset"]["asset"])
        ticket = self.glpi.items[results["ticket"]["ticket"]]
        self.assertEqual((ticket.requester, ticket.status), (username, "solved"))
        self.assertIn("Salj-Delat", ticket.body)
        self.assertEqual(self.store.value("SELECT status FROM lab.staff WHERE username = %s", (username,)), "active")
        self.assertEqual(self.store.value("SELECT status FROM lab.flow_runs WHERE id = %s", (run_id,)), "done")

        audit = self.store.rows("SELECT tool, decision, result, actor FROM lab.audit_log WHERE target = %s ORDER BY id", (username,))
        self.assertEqual([row["tool"] for row in audit],
                         ["onboarding.approve"] + [f"onboarding.{step}" for step in flows.ONBOARDING])
        self.assertTrue(all(row["result"] == "ok" for row in audit))
        events = [e["kind"] for e in self.store.rows("SELECT kind FROM lab.events WHERE subject = %s ORDER BY id", (username,))]
        self.assertEqual(events[0], "onboarding.started")
        self.assertEqual(sorted(events[1:]), ["onboarding.step"] * 5 + ["staff.onboarded"])

    def test_running_it_twice_makes_no_duplicates(self):
        username = self.hire()
        run_id, token, first = self.run_all("onboarding", username)
        with self.assertRaises(flows.FlowError):       # the run is finished
            self.flows.step(run_id, token, "account")
        with self.assertRaises(flows.FlowError):       # and the person is no longer pending
            flows.start(self.store, "onboarding", username, key=KEY)
        self.assertEqual(self.odoo.created, 1)
        self.assertEqual(len(self.glpi.computers), 1)
        self.assertEqual(len([t for t in self.glpi.items.values() if t.requester == username]), 1)
        self.assertEqual(self.directory.get(username)["groups"], ["Salj-Delat"])

    def test_a_flow_that_stopped_halfway_can_be_run_again_without_doing_work_twice(self):
        username = self.hire()
        run_id, token = flows.start(self.store, "onboarding", username, key=KEY)
        self.flows.step(run_id, token, "account")
        self.flows.step(run_id, token, "odoo")
        self.flows.step(run_id, token, "account")      # n8n retries a step
        self.flows.step(run_id, token, "odoo")
        # A second approved run for the same person, as after a crash:
        run2, token2 = flows.start(self.store, "onboarding", username, key=KEY)
        for step in flows.ONBOARDING:
            self.flows.step(run2, token2, step)
        self.assertEqual(self.odoo.created, 1)
        self.assertEqual(len(self.glpi.computers), 1)
        self.assertEqual(self.directory.get(username)["groups"], ["Salj-Delat"])

    def test_nothing_happens_without_an_approved_run_and_its_token(self):
        username = self.hire()
        run_id, token = flows.start(self.store, "onboarding", username, key=KEY)
        for bad_run, bad_token in ((run_id, "wrong"), (run_id, ""), (999_999_999, token)):
            with self.assertRaises(flows.FlowError):
                self.flows.step(bad_run, bad_token, "account")
        with self.assertRaises(flows.FlowError):       # steps cannot be skipped
            self.flows.step(run_id, token, "ticket")
        with self.assertRaises(flows.FlowError):       # no made-up steps
            self.flows.step(run_id, token, "make_admin")
        self.assertIsNone(self.directory.get(username))
        self.store.run("UPDATE lab.flow_runs SET expires_at = now() - interval '1 minute' WHERE id = %s", (run_id,))
        with self.assertRaises(flows.FlowError):       # an old run cannot be reused
            self.flows.step(run_id, token, "account")
        self.assertIsNone(self.directory.get(username))
        stored = self.store.value("SELECT token_hash FROM lab.flow_runs WHERE id = %s", (run_id,))
        self.assertNotEqual(stored, token)             # only a hash of the token is kept

    def test_a_run_written_straight_into_the_table_is_not_an_approval(self):
        """Another lab service shares the database. It must not be able to forge an approval."""
        import hashlib
        username = self.hire()
        forged_token = "token-chosen-by-the-forger"  # secret-scan: allow (a made-up value for the test)
        forged_run = self.store.value(
            """INSERT INTO lab.flow_runs (kind, username, approved_by, token_hash)
               VALUES ('onboarding', %s, 'owner', %s) RETURNING id""",
            (username, hashlib.sha256(forged_token.encode()).hexdigest()))
        with self.assertRaises(flows.FlowError):
            self.flows.step(forged_run, forged_token, "account")
        # A token signed with a different key is just as useless.
        with self.assertRaises(flows.FlowError):
            self.flows.step(forged_run, flows.sign(b"x" * 40, forged_run, "onboarding", username, 9_999_999_999), "account")
        self.assertIsNone(self.directory.get(username))
        # And a service without the key cannot start a run at all.
        import os
        os.environ.pop("FLOW_APPROVAL_KEY", None)
        with self.assertRaises(flows.FlowError):
            flows.start(self.store, "onboarding", username)

    def test_editing_the_run_row_cannot_bring_back_a_finished_or_expired_approval(self):
        import time
        username = self.hire()
        run_id, token, _ = self.run_all("onboarding", username)
        # Someone with write access to the table marks the finished run as running again.
        self.store.run("""UPDATE lab.flow_runs SET status = 'running', finished_at = NULL, steps = '{}',
                                 expires_at = now() + interval '1 day' WHERE id = %s""", (run_id,))
        with self.assertRaises(flows.FlowError):
            self.flows.step(run_id, token, "account")

        # An expired approval stays expired whatever the table says.
        other = self.hire()
        run2 = self.store.value(
            "INSERT INTO lab.flow_runs (kind, username, approved_by, token_hash) VALUES ('onboarding', %s, 'owner', '') RETURNING id",
            (other,))
        old_token = flows.sign(KEY, run2, "onboarding", other, int(time.time()) - 5)
        with self.assertRaises(flows.FlowError):
            self.flows.step(run2, old_token, "account")
        # Changing the expiry inside the token breaks its signature.
        stretched = "9999999999." + old_token.split(".", 1)[1]
        with self.assertRaises(flows.FlowError):
            self.flows.step(run2, stretched, "account")
        self.assertIsNone(self.directory.get(other))
        # A genuine, unexpired token for that same run still works.
        self.flows.step(run2, flows.sign(KEY, run2, "onboarding", other, int(time.time()) + 60), "account")
        self.assertIsNotNone(self.directory.get(other))

    def test_an_archived_odoo_user_is_never_switched_back_on(self):
        username = self.hire()
        self.odoo.users[username] = {"id": 7, "active": False, "email": "x"}
        run_id, token = flows.start(self.store, "onboarding", username, key=KEY)
        self.flows.step(run_id, token, "account")
        with self.assertRaises(PermissionError):
            self.flows.step(run_id, token, "odoo")
        self.assertFalse(self.odoo.users[username]["active"])
        self.assertEqual(self.store.value("SELECT status FROM lab.flow_runs WHERE id = %s", (run_id,)), "failed")
        self.assertEqual(self.store.value("SELECT status FROM lab.staff WHERE username = %s", (username,)), "pending")

    def test_onboarding_only_applies_to_someone_announced_and_not_yet_started(self):
        with self.assertRaises(flows.FlowError):
            flows.start(self.store, "onboarding", self.person(), key=KEY)          # already active
        with self.assertRaises(flows.FlowError):
            flows.start(self.store, "onboarding", "nobody.here", key=KEY)


class Offboarding(FlowTest):
    def test_it_reverses_onboarding_and_leaves_a_checklist_and_a_log(self):
        username = self.hire()
        self.run_all("onboarding", username)
        run_id, token, results = self.run_all("offboarding", username)

        account = self.directory.get(username)
        self.assertFalse(account["enabled"])
        self.assertEqual(account["groups"], [])
        self.assertFalse(self.odoo.users[username]["active"])
        self.assertNotIn(username, self.glpi.computers)
        row = self.store.one("SELECT status, left_on FROM lab.staff WHERE username = %s", (username,))
        self.assertEqual(row["status"], "left")
        self.assertIsNotNone(row["left_on"])
        ticket = self.glpi.items[results["ticket"]["ticket"]]
        self.assertEqual(ticket.status, "solved")
        for line in ("Checklista", "avstängt och borttaget ur alla grupper: ja", "arkiverad: ja", "MBM-LT-"):
            self.assertIn(line, ticket.body)
        tools = [r["tool"] for r in self.store.rows(
            "SELECT tool FROM lab.audit_log WHERE target = %s AND tool LIKE 'offboarding.%%' ORDER BY id", (username,))]
        self.assertEqual(tools, ["offboarding.approve"] + [f"offboarding.{s}" for s in flows.OFFBOARDING])

    def test_someone_who_has_left_gets_no_help_from_the_agent_without_the_owner(self):
        from lab import policy
        username = self.hire()
        self.run_all("onboarding", username)
        self.run_all("offboarding", username)
        ruling = policy.rule(policy.Proposal("ad.unlock_account", username),
                             policy.Requester(username, "Salj", active=False), self.cfg["it_agent"])
        self.assertEqual(ruling.verdict, policy.NEEDS_APPROVAL)


class Gateway(FlowTest):
    def setUp(self):
        super().setUp()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), gateway.make_handler(lambda: self.flows))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def post(self, step, run_id, token):
        request = urllib.request.Request(f"{self.url}/flow/{step}", data=json.dumps({"run": run_id}).encode(),
                                         headers={"X-Run-Token": token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=10) as reply:
                return reply.status, json.load(reply)
        except urllib.error.HTTPError as error:
            return error.code, json.load(error)

    def test_the_whole_flow_over_http_as_n8n_calls_it(self):
        username = self.hire()
        run_id, token = flows.start(self.store, "onboarding", username, key=KEY)
        self.assertEqual(self.post("account", run_id, "not-the-token")[0], 403)
        self.assertEqual(self.post("ticket", run_id, token)[0], 403)
        for step in flows.ONBOARDING:
            status, body = self.post(step, run_id, token)
            self.assertEqual((status, body["step"]), (200, step))
        self.assertEqual(self.post("account", run_id, token)[0], 403)   # finished: token is spent
        self.assertEqual(self.store.value("SELECT status FROM lab.staff WHERE username = %s", (username,)), "active")

    def test_bad_requests_are_turned_away(self):
        request = urllib.request.Request(f"{self.url}/flow/account", data=b"not json",
                                         headers={"X-Run-Token": "x"})
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=10)
        self.assertEqual(caught.exception.code, 400)
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(f"{self.url}/anything-else", timeout=10)
        self.assertEqual(caught.exception.code, 404)
