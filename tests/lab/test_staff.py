"""Acceptance tests for the simulated staff (step 6): office hours, pace, caps."""
import random
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from lab import staff
from lab.llm import ScriptedModel

from .helpers import LabTest

STOCKHOLM = ZoneInfo("Europe/Stockholm")
PEOPLE = staff.load_people()


def writes(**_):
    return {"title": "Kommer inte in", "body": "Hej, det går inte att logga in. Kan ni hjälpa mig?"}


class StaffTest(LabTest):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        staff.seed(cls.store, PEOPLE)

    def office(self, seed=1, cfg=None, answer=writes):
        self.model = ScriptedModel(self.store, cfg or self.cfg, answer, tokens=(700, 150))
        return staff.Office(store=self.store, cfg=cfg or self.cfg, model=self.model, tickets=self.tickets,
                            directory=self.directory, rng=random.Random(seed))

    def run_day(self, office, day):
        """Tick every minute for 24 hours of the given Swedish calendar day."""
        start = datetime(day.year, day.month, day.day, 0, 0, tzinfo=STOCKHOLM)
        refs = []
        for minute in range(24 * 60):
            refs += office.tick(start + timedelta(minutes=minute))
        return refs


class Seeding(StaffTest):
    def test_twelve_people_with_accounts_and_it_is_repeatable(self):
        self.assertEqual(staff.seed(self.store, PEOPLE), 0)
        real = self.store.rows("SELECT * FROM lab.staff WHERE username !~ '^test\\.' AND status = 'active'")
        self.assertGreaterEqual(len(real), 12)
        self.assertEqual(len(PEOPLE), 12)
        self.assertEqual(len({p["department"] for p in PEOPLE}), 6)
        for person in PEOPLE:
            self.assertIsNotNone(self.directory.get(person["username"]))


class OfficeHours(StaffTest):
    def test_tickets_only_on_weekdays_inside_office_hours_swedish_time(self):
        office = self.office(seed=7)
        monday = datetime(2027, 1, 11)
        refs = self.run_day(office, monday)
        self.assertGreater(len(refs), 0)
        for ref in refs:
            local = self.tickets.items[ref].created_at.astimezone(STOCKHOLM)
            self.assertEqual(local.date(), monday.date())
            self.assertTrue(8 <= local.hour < 17, local)
        calls = len(self.model.calls)
        self.assertEqual(self.run_day(office, datetime(2027, 1, 16)), [])   # Saturday
        self.assertEqual(self.run_day(office, datetime(2027, 1, 17)), [])   # Sunday
        self.assertEqual(len(self.model.calls), calls)

    def test_swedish_time_not_server_time_decides(self):
        office = self.office()
        utc = ZoneInfo("UTC")
        # 07:30 UTC in January is 08:30 in Stockholm: open. 07:30 UTC in July is 09:30: open.
        # 16:30 UTC in January is 17:30 in Stockholm: closed.
        self.assertTrue(office.is_open(datetime(2027, 1, 11, 7, 30, tzinfo=utc)))
        self.assertFalse(office.is_open(datetime(2027, 1, 11, 16, 30, tzinfo=utc)))
        self.assertFalse(office.is_open(datetime(2027, 1, 11, 6, 30, tzinfo=utc)))
        self.assertTrue(office.is_open(datetime(2027, 7, 12, 6, 30, tzinfo=utc)))

    def test_pace_is_about_the_configured_number_per_day(self):
        office = self.office(seed=3)
        day, total = datetime(2027, 2, 1), 0
        days = 0
        while days < 15:
            if day.weekday() < 5:
                total += len(self.run_day(office, day))
                days += 1
            day += timedelta(days=1)
        average = total / 15
        # Shared faults add follow-up reports, so the average sits a little above the setting.
        self.assertTrue(8 <= average <= 16, average)


class WhatHappensIsReal(StaffTest):
    def one(self, scenario_id, username="erik.lund"):
        office = self.office()
        now = datetime(2027, 1, 11, 10, 0, tzinfo=STOCKHOLM)
        ref = office._file(username, office.scenarios[scenario_id], now)
        return office, ref, self.store.one("SELECT * FROM lab.tickets WHERE ticket_ref = %s", (ref,))

    def test_a_locked_account_ticket_means_the_account_really_is_locked(self):
        self.directory.unlock_account("erik.lund")
        office, ref, row = self.one("account_locked")
        self.assertTrue(self.directory.get("erik.lund")["locked"])
        self.assertEqual(row["truth_outcome"], "done:ad.unlock_account")
        self.directory.unlock_account("erik.lund")

    def test_the_ticket_is_recorded_with_the_truth_kept_out_of_public_data(self):
        office, ref, row = self.one("forgot_password", "anna.berg")
        event = self.store.one("SELECT * FROM lab.events WHERE kind = 'ticket.created' AND subject = %s", (ref,))
        self.assertEqual(event["public_data"]["requester"], "anna.berg")
        self.assertNotIn("scenario", event["public_data"])
        self.assertEqual(event["private_data"]["scenario"], "forgot_password")
        # What the ticket writer was told includes the person and the situation, never the marking key.
        self.assertIn("Anna Berg", self.model.calls[0]["user"])
        self.assertNotIn("done:", self.model.calls[0]["user"])

    def test_a_shared_fault_brings_more_reports_from_other_people(self):
        office, ref, row = self.one("printer_down", "nils.forsberg")
        self.assertIsNotNone(row["fault_id"])
        plans = self.store.rows("SELECT * FROM lab.planned_tickets WHERE fault_id = %s", (row["fault_id"],))
        self.assertTrue(1 <= len(plans) <= 3)
        self.assertNotIn("nils.forsberg", [p["requester"] for p in plans])
        later = max(p["due_at"] for p in plans) + timedelta(minutes=1)
        office.rng = random.Random(0)
        office.per_day = 0  # only the planned reports
        refs = office.tick(later.astimezone(STOCKHOLM).replace(hour=14, minute=0))
        follow_ups = self.store.rows(
            "SELECT * FROM lab.tickets WHERE fault_id = %s AND ticket_ref <> %s", (row["fault_id"], ref))
        self.assertEqual(len(follow_ups), len(plans))
        self.assertEqual({f["truth_outcome"] for f in follow_ups}, {"duplicate"})
        self.assertEqual(len(refs), len(plans))


class StoppingTheStaff(StaffTest):
    def test_after_the_daily_cap_no_model_call_is_made(self):
        cfg = {**self.cfg, "budget": {"daily_cap_usd": self.store.spent_today(), "monthly_cap_usd": 10_000}}
        office = self.office(cfg=cfg)
        office.per_day = 540  # would file every minute
        calls = self.store.value("SELECT count(*) FROM lab.model_calls")
        self.assertEqual(self.run_day(office, datetime(2027, 3, 1)), [])
        self.assertEqual(self.model.calls, [])
        self.assertEqual(self.store.value("SELECT count(*) FROM lab.model_calls"), calls)

    def test_the_staff_stop_partway_through_a_day_when_the_cap_is_reached(self):
        price = (700 * 0.10 + 150 * 0.50) / 1_000_000
        cfg = {**self.cfg, "budget": {"daily_cap_usd": self.store.spent_today() + 3.5 * price,
                                      "monthly_cap_usd": 10_000}}
        office = self.office(cfg=cfg)
        office.per_day = 540
        office.scenarios = {"forgot_password": office.scenarios["forgot_password"]}
        refs = self.run_day(office, datetime(2027, 3, 2))
        self.assertEqual(len(refs), 4)   # the fourth call crosses the cap; the fifth is never made
        self.assertEqual(len(self.model.calls), 4)

    def test_paused_by_the_owner_means_nothing_is_filed(self):
        self.store.run("""INSERT INTO lab.settings (key, value) VALUES ('paused', 'true')
                          ON CONFLICT (key) DO UPDATE SET value = 'true'""")
        try:
            office = self.office()
            office.per_day = 540
            self.assertEqual(self.run_day(office, datetime(2027, 3, 3)), [])
            self.assertEqual(self.model.calls, [])
        finally:
            self.store.run("UPDATE lab.settings SET value = 'false' WHERE key = 'paused'")


class AnsweringAQuestion(StaffTest):
    """When IT asks an employee to explain, the employee answers and the ticket goes back to IT."""

    def asked(self, minutes_ago=30):
        person = PEOPLE[0]["username"]
        # Earlier tests may have left questions open; this one is made the oldest.
        self.store.run("UPDATE lab.tickets SET resolved_at = now() WHERE agent_outcome = 'ask' AND resolved_at IS NULL")
        ref = self.tickets.create(person, "Funkar inte", "Det funkar inte.")
        self.store.run(
            """INSERT INTO lab.tickets (ticket_ref, requester, scenario, title, body, created_at, truth_category,
                                        truth_outcome, handled_at, agent_category, agent_outcome, outcome_correct)
               VALUES (%s, %s, 'vague', 'Funkar inte', 'Det funkar inte.', now(), 'ovrigt', 'ask',
                       now() - make_interval(mins => %s), 'ovrigt', 'ask', true)""", (ref, person, minutes_ago))
        self.tickets.wait_for_requester(ref, "Kan du beskriva problemet?")
        return person, ref

    def answers(self, **_):
        return {"answer": "Jag har glömt mitt lösenord.", "answer_en": "I forgot my password."}

    def test_the_employee_answers_after_a_while_and_the_ticket_goes_back_to_it(self):
        person, ref = self.asked()
        office = self.office(answer=self.answers)
        monday_morning = datetime.now(STOCKHOLM)
        self.assertEqual(office._answer_questions(monday_morning), ref)
        row = self.store.one("SELECT * FROM lab.tickets WHERE ticket_ref = %s", (ref,))
        self.assertIsNone(row["handled_at"])
        self.assertIn(row["truth_outcome"], {"done:ad.reset_password", "done:ad.unlock_account", "done:ad.add_to_group",
                                             "owner", "approval|owner"})
        kept = self.store.one("SELECT * FROM lab.ticket_answers WHERE ticket_ref = %s", (ref,))
        self.assertTrue(kept["question_outcome_correct"])
        self.assertEqual(kept["answer_en"], "I forgot my password.")
        self.assertIn("Jag har glömt", self.tickets.items[ref].notes[-1])
        # Once is enough.
        self.assertIsNone(office._answer_questions(monday_morning))

    def test_nobody_answers_before_twenty_minutes_have_passed(self):
        person, ref = self.asked(minutes_ago=5)
        self.assertIsNone(self.office(answer=self.answers)._answer_questions(datetime.now(STOCKHOLM)))


class AFixedFaultIsNotReportedAgain(StaffTest):
    def test_planned_reports_are_dropped_once_it_has_fixed_the_fault(self):
        person = PEOPLE[1]["username"]
        fault = "fixed-" + str(random.randint(0, 10 ** 9))
        ref = self.tickets.create(person, "Skrivaren", "Skrivaren skriver inte ut.")
        self.store.run(
            """INSERT INTO lab.tickets (ticket_ref, requester, scenario, fault_id, title, body, created_at,
                                        truth_category, truth_outcome, resolved_at, resolved_by)
               VALUES (%s, %s, 'printer_down', %s, 't', 'b', now(), 'skrivare', 'owner', now(), 'owner')""",
            (ref, person, fault))
        self.store.run("""INSERT INTO lab.planned_tickets (due_at, requester, scenario, fault_id)
                          VALUES (now() - interval '1 minute', %s, 'printer_down', %s)""", (PEOPLE[2]["username"], fault))
        office = self.office()
        office.tick(datetime(2026, 12, 21, 10, 0, tzinfo=STOCKHOLM))  # a Monday morning, after the report was due
        self.assertEqual(self.store.value("SELECT count(*) FROM lab.tickets WHERE fault_id = %s", (fault,)), 1)
        self.assertTrue(self.store.value("SELECT filed FROM lab.planned_tickets WHERE fault_id = %s", (fault,)))
