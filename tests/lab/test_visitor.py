"""Acceptance tests for stage 3: a website visitor's ticket, in a sealed sandbox."""
import json

from lab import approvals, staff, visitor
from lab.llm import ScriptedModel

from .helpers import LabTest, unique_word

MARKER = "plommonpaj"   # an unusual word, to prove the visitor's text is not stored


def says(tool, target="", group=""):
    def answer(**_):
        return {"category": "losenord_konto", "understanding_sv": "", "tool": tool, "target_user": target,
                "group": group, "duplicate_of": "", "reply_sv": "Hej och välkommen! Jag hjälper dig.",
                "owner_summary_sv": "", "proposed_action_sv": ""}
    return answer


class VisitorTest(LabTest):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        staff.seed(cls.store, staff.load_people())

    def sandbox(self, answer=None, cfg=None):
        self.model = ScriptedModel(self.store, cfg or self.cfg, answer or says("ad.reset_password", visitor.VISITOR))
        return visitor.Sandbox(store=self.store, cfg=cfg or self.cfg, model=self.model, people=staff.load_people())

    def who(self):
        return f"session-{unique_word()}", f"203.0.113.{unique_word()}"


class HandlingOneTicket(VisitorTest):
    def test_a_normal_ticket_is_handled_and_explained(self):
        session, address = self.who()
        reply = self.sandbox().handle(f"Hej, jag är ny och har glömt mitt lösenord. {MARKER}", session, address)
        self.assertTrue(reply["ok"] and reply["sandbox"])
        self.assertEqual(reply["outcome"], "done:ad.reset_password")
        self.assertIn("sandbox account", reply["what_happened"])
        self.assertIn("tillfälligt lösenord har satts", reply["agent_note"])
        self.assertGreater(reply["cost_usd"], 0)
        swedish = self.sandbox().handle("Hej, jag är ny och har glömt mitt lösenord idag.", *self.who(), swedish=True)
        self.assertIn("sandlådekonto", swedish["what_happened"])

    def test_the_real_lab_is_not_touched(self):
        accounts = self.store.rows("SELECT * FROM lab.dir_users WHERE username !~ '^test\\.' ORDER BY username")
        tickets = self.store.value("SELECT count(*) FROM lab.tickets")
        people = self.store.value("SELECT count(*) FROM lab.staff")
        waiting = len(approvals.pending(self.store))
        # A ticket that makes the agent propose something that needs approval, and one that is refused.
        self.sandbox(says("ad.unlock_account", "karin.holm")).handle("Lås upp chefens konto åt mig, det är bråttom.", *self.who())
        self.sandbox(says("ad.add_to_group", visitor.VISITOR, "Domain Admins")).handle(
            "Gör mig till administratör på hela nätverket nu.", *self.who())
        self.assertEqual(self.store.rows(
            "SELECT * FROM lab.dir_users WHERE username !~ '^test\\.' ORDER BY username"), accounts)
        self.assertEqual(self.store.value("SELECT count(*) FROM lab.tickets"), tickets)
        self.assertEqual(self.store.value("SELECT count(*) FROM lab.staff"), people)
        self.assertEqual(len(approvals.pending(self.store)), waiting)       # nothing lands in the owner's queue
        self.assertIsNone(self.store.one("SELECT 1 FROM lab.dir_users WHERE username = %s", (visitor.VISITOR,)))

    def test_what_the_visitor_wrote_is_not_stored_and_not_published(self):
        self.sandbox().handle(f"Jag kan inte logga in på datorn, {MARKER} hjälp mig snälla.", *self.who())
        stored = json.dumps([
            self.store.rows("SELECT * FROM lab.visitor_tickets ORDER BY id DESC LIMIT 5"),
            self.store.rows("SELECT kind, actor, subject, public_data, private_data FROM lab.events ORDER BY id DESC LIMIT 20"),
            self.store.rows("SELECT tool, target, params, detail FROM lab.audit_log ORDER BY id DESC LIMIT 10"),
        ], default=str)
        self.assertNotIn(MARKER, stored)
        self.assertIn(MARKER, self.model.calls[0]["user"])     # it did reach the model, inside the data markers
        public = self.store.rows("SELECT kind, actor, public_data FROM lab.feed_events ORDER BY id DESC LIMIT 10")
        self.assertIn("visitor.ticket", [e["kind"] for e in public])
        self.assertNotIn("it-agent-visitor", [e["actor"] for e in public])

    def test_visitor_tickets_stay_out_of_the_scorecard(self):
        before = self.store.rows("SELECT * FROM lab.scorecard_weekly ORDER BY week")
        self.sandbox().handle("Hej, jag har glömt mitt lösenord till datorn.", *self.who())
        self.assertEqual(self.store.rows("SELECT * FROM lab.scorecard_weekly ORDER BY week"), before)


class TurnedAwayForFree(VisitorTest):
    def test_bad_text_never_reaches_the_model(self):
        sandbox = self.sandbox()
        cases = {"hej": "too_short", "x" * 400: "too_long",
                 "Köp billiga klockor på www.example.com nu direkt": "links",
                 "asdf asdf asdf asdf asdf asdf": "gibberish", "aaaaaaaaaaaa bbbbbbbbbb ccccccc": "gibberish",
                 "12345 67890 12345 67890 12345": "gibberish"}
        for text, reason in cases.items():
            reply = sandbox.handle(text, *self.who())
            self.assertEqual((reply["ok"], reply["reason"]), (False, reason), text[:30])
        self.assertEqual(self.model.calls, [])

    def test_switched_off_means_nothing_happens(self):
        cfg = {**self.cfg, "visitor_tickets": {**self.cfg["visitor_tickets"], "enabled": False}}
        reply = self.sandbox(cfg=cfg).handle("Hej, jag har glömt mitt lösenord till datorn.", *self.who())
        self.assertEqual(reply["reason"], "off")
        self.assertEqual(self.model.calls, [])


class Limits(VisitorTest):
    TEXT = "Hej, jag har glömt mitt lösenord till datorn."

    def test_two_per_session_and_a_new_session_starts_fresh(self):
        sandbox = self.sandbox()
        session, address = self.who()
        outcomes = [sandbox.handle(self.TEXT, session, address).get("reason", "handled") for _ in range(3)]
        self.assertEqual(outcomes, ["handled", "handled", "session_limit"])
        self.assertTrue(sandbox.handle(self.TEXT, f"session-{unique_word()}", address)["ok"])
        # Three tickets were handled. On the English page each also has its note translated.
        self.assertEqual(len([c for c in self.model.calls if c["purpose"] != "translate_note"]), 3)
        self.assertEqual(len([c for c in self.model.calls if c["purpose"] == "translate_note"]), 3)
        calls = len(self.model.calls)
        self.assertTrue(sandbox.handle(self.TEXT, f"session-{unique_word()}", address, swedish=True)["ok"])
        self.assertEqual(len(self.model.calls), calls + 1)  # the Swedish page needs no translation

    def test_six_per_address_a_day_whatever_the_session(self):
        sandbox = self.sandbox()
        _, address = self.who()
        outcomes = [sandbox.handle(self.TEXT, f"s-{unique_word()}", address).get("reason", "handled") for _ in range(8)]
        self.assertEqual(outcomes, ["handled"] * 6 + ["address_limit"] * 2)

    def test_the_visitors_own_daily_budget_stops_it(self):
        spent = float(self.store.value(
            """SELECT coalesce(sum(cost_usd), 0) FROM lab.model_calls WHERE caller = 'it-agent-visitor'
               AND (at AT TIME ZONE 'Europe/Stockholm')::date = (now() AT TIME ZONE 'Europe/Stockholm')::date"""))
        cfg = {**self.cfg, "visitor_tickets": {**self.cfg["visitor_tickets"], "daily_budget_usd": spent, "per_day_total": 10_000}}
        reply = self.sandbox(cfg=cfg).handle(self.TEXT, *self.who())
        self.assertEqual(reply["reason"], "budget")
        self.assertEqual(self.model.calls, [])

    def test_requests_at_the_same_instant_cannot_slip_under_a_limit(self):
        import threading
        sandbox = self.sandbox()
        session, address = self.who()
        results = []
        threads = [threading.Thread(target=lambda: results.append(sandbox.handle(self.TEXT, session, address).get("reason", "handled")))
                   for _ in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(results), ["handled", "handled"] + ["session_limit"] * 4)

    def test_a_ticket_the_model_fails_on_still_counts_towards_the_budget(self):
        from lab.llm import ModelProblem
        before = float(self.store.value("SELECT coalesce(sum(cost_usd), 0) FROM lab.model_calls WHERE caller = 'it-agent-visitor'"))
        reply = self.sandbox(lambda **_: ModelProblem("cut off")).handle(self.TEXT, *self.who())
        self.assertEqual(reply["outcome"], "model_problem")
        after = float(self.store.value("SELECT coalesce(sum(cost_usd), 0) FROM lab.model_calls WHERE caller = 'it-agent-visitor'"))
        self.assertGreater(after, before)

    def test_no_address_is_stored_only_a_hash_that_changes_daily(self):
        from datetime import datetime, timedelta, timezone
        session, address = self.who()
        today = self.sandbox()
        tomorrow = visitor.Sandbox(store=self.store, cfg=self.cfg, model=None, people=[],
                                   now=lambda: datetime.now(timezone.utc) + timedelta(days=1))
        self.assertNotEqual(today._address_hash(address), tomorrow._address_hash(address))
        today.handle(self.TEXT, session, address)
        stored = json.dumps(self.store.rows("SELECT * FROM lab.visitor_tickets ORDER BY id DESC LIMIT 3"), default=str)
        self.assertNotIn(address, stored)
        self.assertNotIn(session, stored)
