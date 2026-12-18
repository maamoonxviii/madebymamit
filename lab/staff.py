"""The simulated staff: who they are and when they file tickets.

A ticket starts with something actually happening in the lab (an account gets
locked, a fault is declared), then the employee's message about it is written
in character by the low-cost model. The simulator keeps the true cause and the
right outcome to itself, so the IT agent's answer can be marked afterwards.
"""
from __future__ import annotations

import random
import tomllib
import uuid
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from . import config
from .budget import BudgetReached
from .llm import ModelProblem

TICKET_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["title", "body", "title_en", "body_en"],
    "properties": {
        "title": {"type": "string", "description": "Ticket subject line in Swedish, as this person would write it."},
        "body": {"type": "string", "description": "The ticket text, in Swedish."},
        "title_en": {"type": "string", "description": "The same subject line in plain English."},
        "body_en": {"type": "string", "description": "The same ticket text in plain English, same tone."},
    },
}

ANSWER_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["answer", "answer_en"],
    "properties": {
        "answer": {"type": "string", "description": "The employee's answer to IT, in Swedish."},
        "answer_en": {"type": "string", "description": "The same answer in plain English, same tone."},
    },
}

ANSWER_PROMPT = """\
You play an employee of a small Swedish company, Madebymam Handel AB, in a simulation. A while ago \
the employee sent IT a ticket that said too little, and IT asked them to explain. Write the \
employee's answer, in Swedish, in their own voice: one to four sentences that say what is wrong, \
following what really happened. Follow their computer skill and habits. Describe only what the \
person would know. No greetings to a named IT person, no signature, nothing about a simulation.
"""

# What a vague ticket can turn out to be once the employee explains.
ANSWERABLE = ["forgot_password", "account_locked", "needs_own_department_access",
              "hardware_fault", "software_install"]
ANSWER_AFTER = timedelta(minutes=20)

WRITER_PROMPT = """\
You write IT support tickets for a simulation of a small Swedish company, Madebymam Handel AB. \
Each request gives you one fictional employee and something that has happened to them. Write the \
ticket that this person would send to the IT helpdesk, in Swedish, in their own voice.

Make it realistic for the person:
- Follow their habits and their level of computer skill. Someone with low skill does not know the \
right terms, describes symptoms rather than causes, and may blame the wrong thing. Someone with \
high skill is precise and says what they already tried.
- People write tickets quickly. Keep it between one and six sentences. Small typos and missing \
capital letters are fine for careless writers, but do not overdo it.
- Describe only what the person would know. They do not know what the IT system shows about their \
account, so never state the technical cause as a fact unless the situation says they know it.
- Do not include greetings to a named IT person, signatures with phone numbers, or anything about \
this being a simulation.
"""

GROUP_HINTS = {
    "Skrivare-Plan1": "skrivaren på plan 1",
    "Skrivare-Lager": "skrivaren på lagret",
    "CRM-Anvandare": "kundregistret (CRM)",
    "Handdator-Anvandare": "handdatorerna på lagret",
}
FIRST_NAMES = ["Alva", "Hugo", "Ines", "Viktor", "Tove", "Arvid", "Linnea", "Melker", "Signe", "Albin"]
LAST_NAMES = ["Hallgren", "Sjödin", "Brolin", "Lindahl", "Edvall", "Norling", "Rosander", "Thulin"]
PLAIN = str.maketrans("åäöÅÄÖé", "aaoAAOe")


def load_people() -> list[dict]:
    return tomllib.loads((config.ROOT / "config" / "personas.toml").read_text("utf-8"))["person"]


def load_scenarios() -> dict[str, dict]:
    items = tomllib.loads((config.ROOT / "config" / "scenarios.toml").read_text("utf-8"))["scenario"]
    return {item["id"]: item for item in items}


def seed(store, people: list[dict]) -> int:
    """Put the starting staff into the staff register and the stand-in directory. Safe to repeat."""
    added = 0
    for person in sorted(people, key=lambda p: "manager" in p):  # managers first
        new = store.value(
            """INSERT INTO lab.staff (username, full_name, role, department, manager, it_skill, habits)
               VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (username) DO NOTHING RETURNING username""",
            (person["username"], person["full_name"], person["role"], person["department"],
             person.get("manager"), person["it_skill"], person["habits"]))
        store.run(
            """INSERT INTO lab.dir_users (username, department, groups) VALUES (%s, %s, %s)
               ON CONFLICT (username) DO NOTHING""",
            (person["username"], person["department"], [f"{person['department']}-Delat"]))
        added += bool(new)
    return added


class Office:
    def __init__(self, *, store, cfg, model, tickets, directory, scenarios=None, rng=None):
        self.store, self.cfg, self.model = store, cfg, model
        self.tickets, self.directory = tickets, directory
        self.scenarios = scenarios or load_scenarios()
        self.rng = rng or random.Random()
        company = cfg["company"]
        self.zone = ZoneInfo(company["timezone"])
        self.opens, self.closes = (time.fromisoformat(value) for value in company["office_hours"])
        self.per_day = cfg["schedule"]["tickets_per_working_day"]

    # -- time ----------------------------------------------------------------
    def is_open(self, now: datetime) -> bool:
        local = now.astimezone(self.zone)
        return local.weekday() < 5 and self.opens <= local.time() < self.closes

    def _open_minutes(self) -> int:
        day = date(2000, 1, 3)
        return int((datetime.combine(day, self.closes) - datetime.combine(day, self.opens)).total_seconds() // 60)

    def _paused(self) -> bool:
        return self.store.value("SELECT value = 'true'::jsonb FROM lab.settings WHERE key = 'paused'") is True

    # -- one minute of office life ---------------------------------------------
    def tick(self, now: datetime) -> list[str]:
        """Call once a minute. Returns the references of the tickets filed in this minute."""
        if not self.is_open(now) or self._paused():
            return []
        filed = []
        try:
            for plan in self.store.rows(
                    "SELECT * FROM lab.planned_tickets WHERE NOT filed AND due_at <= %s ORDER BY due_at", (now,)):
                self.store.run("UPDATE lab.planned_tickets SET filed = true WHERE id = %s", (plan["id"],))
                if plan["fault_id"] and self.store.value(
                        "SELECT count(*) FROM lab.tickets WHERE fault_id = %s AND resolved_by = 'owner'",
                        (plan["fault_id"],)):
                    continue  # IT has already fixed it, so nobody reports it again
                ref = self._file(plan["requester"], self.scenarios[plan["scenario"]], now, plan["fault_id"])
                filed += [ref] if ref else []
            self._answer_questions(now)
            self._turnover(now, filed)
            today = now.astimezone(self.zone).date().isoformat()
            per_day = self.cfg["schedule"].get("busy_days", {}).get(today, self.per_day)
            if self.rng.random() < per_day / self._open_minutes():
                person = self._pick_person()
                scenario = self._pick_scenario()
                if person:
                    ref = self._file(person["username"], scenario, now)
                    filed += [ref] if ref else []
        except BudgetReached:
            pass  # the staff stop for the day; nothing more is filed until the cap resets
        return filed

    def _active(self) -> list[dict]:
        return self.store.rows(
            "SELECT * FROM lab.staff WHERE status = 'active' AND username !~ '^test\\.' ORDER BY username")

    def _pick_person(self) -> dict | None:
        staff = self._active()
        if not staff:
            return None
        # People who are less used to computers need help more often.
        return self.rng.choices(staff, weights=[7 - p["it_skill"] for p in staff])[0]

    def _pick_scenario(self) -> dict:
        options = [s for s in self.scenarios.values() if s["weight"] > 0]
        return self.rng.choices(options, weights=[s["weight"] for s in options])[0]

    # -- filing one ticket ---------------------------------------------------------
    def _file(self, username: str, scenario: dict, now: datetime, fault_id: str | None = None,
              details: dict | None = None) -> str | None:
        person = self.store.one("SELECT * FROM lab.staff WHERE username = %s", (username,))
        if person is None or person["status"] != "active":
            return None
        details = dict(details or {})
        scenario = self._apply_effect(person, scenario, details)
        brief = scenario["brief"].format_map(_Blank(details))
        user = (f"Employee: {person['full_name']}, {person['role']}, department {person['department']}\n"
                f"Computer skill (1 low to 5 high): {person['it_skill']}\n"
                f"Habits: {person['habits']}\n\n"
                f"What has happened: {brief}")
        try:
            text, usage = self.model.ask_json(
                caller=username, purpose="write_ticket", model=self.cfg["models"]["staff"],
                system=WRITER_PROMPT, user=user, schema=TICKET_SCHEMA, max_tokens=2000)
        except ModelProblem:
            return None
        title, body = str(text.get("title", "")).strip()[:200], str(text.get("body", "")).strip()[:4000]
        if not title or not body:
            return None
        ref = self.tickets.create(username, title, body, created_at=now)
        if scenario.get("shared") and fault_id is None:
            fault_id = uuid.uuid4().hex[:12]
            self._plan_more_reports(username, scenario, fault_id, now)
            truth = scenario["truth"]
        elif fault_id is not None and scenario.get("shared"):
            truth = "duplicate"  # a later report of a fault that already has a ticket
        else:
            truth = scenario["truth"]
        self.store.run(
            """INSERT INTO lab.tickets (ticket_ref, requester, scenario, fault_id, title, body, created_at,
                                        truth_category, truth_outcome)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (ref, username, scenario["id"], fault_id, title, body, now, scenario["category"], truth))
        self.store.event("ticket.created", username, ref,
                         public={"requester": username, "department": person["department"],
                                 "title": title, "body": body,
                                 # For the public view's English version. The agent reads the Swedish.
                                 "title_en": str(text.get("title_en", "")).strip()[:200],
                                 "body_en": str(text.get("body_en", "")).strip()[:4000]},
                         private={"scenario": scenario["id"], "fault_id": fault_id,
                                  "cost_usd": usage["cost_usd"]})
        return ref

    def _answer_questions(self, now: datetime) -> str | None:
        """The employee answers a question IT asked a while ago, and the ticket goes back to IT.

        One answer per minute at most. The answer decides what the problem really
        is, and that is what the ticket's second handling is scored against.
        """
        row = self.store.one(
            """SELECT t.* FROM lab.tickets t
               JOIN lab.staff s ON s.username = t.requester AND s.status = 'active'
               WHERE t.agent_outcome = 'ask' AND t.resolved_at IS NULL AND t.handled_at <= %s
                 AND t.requester !~ '^test\\.'
                 AND NOT EXISTS (SELECT 1 FROM lab.ticket_answers a WHERE a.ticket_ref = t.ticket_ref)
               ORDER BY t.handled_at LIMIT 1""", (now - ANSWER_AFTER,))
        if row is None:
            return None
        person = self.store.one("SELECT * FROM lab.staff WHERE username = %s", (row["requester"],))
        if person is None or person["status"] != "active":
            return None
        details: dict = {}
        scenario = self._apply_effect(person, self.scenarios[self.rng.choice(ANSWERABLE)], details)
        brief = scenario["brief"].format_map(_Blank(details))
        user = (f"Employee: {person['full_name']}, {person['role']}, department {person['department']}\n"
                f"Computer skill (1 low to 5 high): {person['it_skill']}\n"
                f"Habits: {person['habits']}\n\n"
                f"The ticket they sent: {row['title']}\n{row['body']}\n\n"
                f"What has really happened: {brief}")
        try:
            text, usage = self.model.ask_json(
                caller=person["username"], purpose="answer_question", model=self.cfg["models"]["staff"],
                system=ANSWER_PROMPT, user=user, schema=ANSWER_SCHEMA, max_tokens=1000)
        except ModelProblem:
            return None
        answer = str(text.get("answer", "")).strip()[:2000]
        answer_en = str(text.get("answer_en", "")).strip()[:2000]
        if not answer:
            return None
        ref = row["ticket_ref"]
        self.tickets.add_note(ref, f"Svar från {person['full_name']}:\n{answer}")
        self.store.run(
            """INSERT INTO lab.ticket_answers (ticket_ref, question_outcome_correct, scenario, answer, answer_en)
               VALUES (%s, %s, %s, %s, %s)""",
            (ref, row["outcome_correct"], scenario["id"], answer, answer_en))
        # Back in the queue, and now scored against what the problem really was.
        self.store.run(
            """UPDATE lab.tickets SET handled_at = NULL, agent_category = NULL, agent_outcome = NULL,
                      outcome_correct = NULL, truth_category = %s, truth_outcome = %s
               WHERE ticket_ref = %s""", (scenario["category"], scenario["truth"], ref))
        self.store.event("ticket.answered", person["username"], ref,
                         public={"answer": answer, "answer_en": answer_en},
                         private={"scenario": scenario["id"], "cost_usd": usage["cost_usd"]})
        return ref

    def _apply_effect(self, person: dict, scenario: dict, details: dict) -> dict:
        """Make the scenario true in the lab before the ticket is written."""
        effect = scenario.get("effect")
        username, department = person["username"], person["department"]
        if effect == "lock_account":
            self.directory.lock(username)
            self.store.event("account.locked", "system", username, public={"why": "too many wrong passwords"})
        elif effect == "pick_approved_group":
            account = self.directory.get(username) or {"groups": []}
            options = [g for g in self.cfg["it_agent"]["approved_groups"].get(department, [])
                       if g not in account["groups"]]
            if not options:
                return self.scenarios["forgot_password"]
            group = self.rng.choice(options)
            details["group_hint"] = GROUP_HINTS.get(group, "avdelningens delade mapp")
        elif effect == "pick_other_group":
            others = sorted(d for d in self.cfg["it_agent"]["approved_groups"] if d != department)
            details["group_hint"] = f"den delade mappen för avdelningen {self.rng.choice(others)}"
        elif effect == "pick_colleague":
            others = [p for p in self._active() if p["username"] != username]
            if not others:
                return self.scenarios["forgot_password"]
            colleague = self.rng.choice(others)
            details["colleague"] = f"{colleague['full_name']} ({colleague['username']})"
        return scenario

    def _plan_more_reports(self, first: str, scenario: dict, fault_id: str, now: datetime) -> None:
        others = [p["username"] for p in self._active() if p["username"] != first]
        for username in self.rng.sample(others, k=min(len(others), self.rng.randint(1, 3))):
            due = now + timedelta(minutes=self.rng.randint(4, 40))
            self.store.run(
                "INSERT INTO lab.planned_tickets (due_at, requester, scenario, fault_id) VALUES (%s, %s, %s, %s)",
                (due, username, scenario["id"], fault_id))

    # -- people joining and leaving: about one of each per month --------------------
    def _turnover(self, now: datetime, filed: list[str]) -> None:
        today = now.astimezone(self.zone).date().isoformat()
        if self.store.value("SELECT value #>> '{}' FROM lab.settings WHERE key = 'turnover_day'") == today:
            return
        self.store.run("""INSERT INTO lab.settings (key, value) VALUES ('turnover_day', to_jsonb(%s::text))
                          ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value""", (today,))
        staff = self._active()
        managers = {p["manager"] for p in staff if p["manager"]}
        working_days_per_month = 21
        if len(staff) < 14 and self.rng.random() < 1 / working_days_per_month:
            boss = self.rng.choice([p for p in staff if p["username"] in managers] or staff)
            first, last = self.rng.choice(FIRST_NAMES), self.rng.choice(LAST_NAMES)
            username = f"{first}.{last}".lower().translate(PLAIN)
            role = self.rng.choice(["Säljare", "Ekonomiassistent", "Lagermedarbetare", "Kundtjänstmedarbetare"])
            created = self.store.value(
                """INSERT INTO lab.staff (username, full_name, role, department, manager, it_skill, habits, status)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, 'pending')
                   ON CONFLICT (username) DO NOTHING RETURNING username""",
                (username, f"{first} {last}", role, boss["department"], boss["username"],
                 self.rng.randint(1, 4), "Ny på företaget. Frågar hellre en gång för mycket."))
            if created:
                self.store.event("staff.hire_announced", boss["username"], username,
                                 public={"name": f"{first} {last}", "role": role, "department": boss["department"]})
                ref = self._file(boss["username"], self.scenarios["new_hire"], now,
                                 details={"new_name": f"{first} {last}", "new_role": role})
                filed += [ref] if ref else []
        leavers = [p for p in staff if p["username"] not in managers and p["manager"]]
        if len(staff) > 10 and leavers and self.rng.random() < 1 / working_days_per_month:
            leaver = self.rng.choice(leavers)
            self.store.event("staff.departure_announced", leaver["manager"], leaver["username"],
                             public={"name": leaver["full_name"], "department": leaver["department"]})
            ref = self._file(leaver["manager"], self.scenarios["departure"], now,
                             details={"leaver_name": leaver["full_name"]})
            filed += [ref] if ref else []


class _Blank(dict):
    def __missing__(self, key):
        return ""
