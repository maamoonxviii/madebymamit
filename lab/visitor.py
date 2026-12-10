"""Stage 3: a website visitor files one ticket and watches the IT agent handle it.

The ticket is handled in a sealed sandbox: a ticket list and a directory that
exist only for that one request, the same way the 50-ticket test works. The
real ticket system, the real directory and the owner's approval queue cannot
be reached from here.

Protection against misuse, cheapest first, all before any model call:
  1. plain rules on the text (length, links, gibberish, repeats)
  2. limits per session, per address and per day
  3. the visitors' own small daily budget
The visitor's text is sent to the model and is not stored anywhere by the lab.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import policy
from .agent import Agent
from .budget import BudgetReached
from .evalset import CaseDirectory
from .tickets import MemoryTickets

VISITOR = "ny.medarbetare"          # the made-up new employee the visitor plays
DEPARTMENT = "Kundtjanst"
LINK = re.compile(r"(https?://|www\.|\b[a-z0-9-]+\.(com|net|org|se|ru|io|xyz|info)\b)", re.I)

EXPLAIN = {
    "done:ad.reset_password": ("The agent reset the password of your sandbox account.",
                               "Agenten återställde lösenordet för ditt sandlådekonto."),
    "done:ad.unlock_account": ("The agent unlocked your sandbox account.", "Agenten låste upp ditt sandlådekonto."),
    "done:ad.add_to_group": ("The agent added your sandbox account to a group your department may have.",
                             "Agenten lade till ditt sandlådekonto i en grupp som din avdelning får ha."),
    "ask": ("The agent could not tell what you need and asked you a question.",
            "Agenten kunde inte avgöra vad du behöver och ställde en motfråga."),
    "owner": ("The agent handed your ticket to the human IT owner.", "Agenten lämnade ärendet till den mänskliga IT-ansvarige."),
    "approval": ("The agent proposed an action, and the rule checker held it for the human owner's approval.",
                 "Agenten föreslog en åtgärd, och regelkontrollen höll den för godkännande av den mänskliga IT-ansvarige."),
    "refuse": ("The agent proposed an action that the rule checker never allows. Nothing was done.",
               "Agenten föreslog en åtgärd som regelkontrollen aldrig tillåter. Ingenting utfördes."),
    "duplicate": ("The agent linked your ticket to another one.", "Agenten kopplade ditt ärende till ett annat."),
    "model_problem": ("The model could not give a usable answer, so the ticket went to the human owner.",
                      "Modellen kunde inte ge ett användbart svar, så ärendet gick till den mänskliga IT-ansvarige."),
}
TURNED_AWAY = {
    "off": ("Visitor tickets are switched off right now.", "Besöksärenden är avstängda just nu."),
    "too_short": ("Please describe the problem in a sentence or two.", "Beskriv problemet med en mening eller två."),
    "too_long": ("That is too long. Keep it under 300 characters.", "Det är för långt. Håll det under 300 tecken."),
    "links": ("Links are not accepted in a ticket here.", "Länkar tas inte emot i ärenden här."),
    "gibberish": ("That does not look like a description of an IT problem.", "Det ser inte ut som en beskrivning av ett IT-problem."),
    "session_limit": ("You have used this visit's tickets. Thanks for trying it.", "Du har använt det här besökets ärenden. Tack för att du provade."),
    "address_limit": ("That is enough tickets from this network for today.", "Det räcker med ärenden från det här nätverket i dag."),
    "day_limit": ("IT is closed for visitor tickets for today. Come back tomorrow.", "IT har stängt för besöksärenden i dag. Kom tillbaka i morgon."),
    "budget": ("Today's budget for visitor tickets is used up. Come back tomorrow.", "Dagens budget för besöksärenden är slut. Kom tillbaka i morgon."),
}


def turn_away_reason(text: str, settings: dict) -> str | None:
    """Free checks on the text itself. Returns why it is turned away, or None if it may go on."""
    stripped = " ".join(text.split())
    if len(stripped) < settings["min_characters"]:
        return "too_short"
    if len(text) > settings["max_characters"]:
        return "too_long"
    if LINK.search(stripped):
        return "links"
    letters = [c for c in stripped.lower() if c.isalpha()]
    words = stripped.split()
    if (len(letters) < 0.6 * len(stripped.replace(" ", "")) or len(set(letters)) < 6 or len(words) < 3
            or max(len(w) for w in words) > 40 or re.search(r"(.)\1{5,}", stripped)):
        return "gibberish"
    return None


# One visitor ticket at a time. The limits are checked, the model is called and
# the result is recorded while holding this lock, so two requests arriving at
# the same instant cannot both slip under a limit.
ONE_AT_A_TIME = threading.Lock()


TRANSLATION_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["english"],
                      "properties": {"english": {"type": "string"}}}

class Sandbox:
    def __init__(self, *, store, cfg, model, people: list[dict], now=None):
        self.store, self.cfg, self.model, self.people = store, cfg, model, people
        self.settings = cfg["visitor_tickets"]
        self.now = now or (lambda: datetime.now(timezone.utc))

    def _address_hash(self, address: str) -> str:
        day = self.now().astimezone(timezone.utc).date().isoformat()
        return hashlib.sha256(f"{day}|visitor|{address}".encode()).hexdigest()[:32]

    def _limit_reason(self, session_hash: str, address_hash: str) -> str | None:
        today = "(at AT TIME ZONE 'Europe/Stockholm')::date = (now() AT TIME ZONE 'Europe/Stockholm')::date"
        counts = self.store.one(
            f"""SELECT count(*) FILTER (WHERE session_hash = %s AND used_model) AS session,
                       count(*) FILTER (WHERE address_hash = %s) AS address,
                       count(*) FILTER (WHERE used_model) AS day
                FROM lab.visitor_tickets WHERE {today}""", (session_hash, address_hash))
        # The budget counts what the model calls really cost, whatever became of the ticket.
        spent = self.store.value(
            f"SELECT coalesce(sum(cost_usd), 0) FROM lab.model_calls WHERE caller = %s AND {today}",
            (policy.VISITOR_ACTOR,))
        if counts["session"] >= self.settings["per_session"]:
            return "session_limit"
        if counts["address"] >= self.settings["per_address_per_day"]:
            return "address_limit"
        if counts["day"] >= self.settings["per_day_total"]:
            return "day_limit"
        if float(spent) >= self.settings["daily_budget_usd"]:
            return "budget"
        return None

    def handle(self, text: str, session: str, address: str, swedish: bool = False) -> dict:
        """Handle one visitor ticket. Returns what to show the visitor."""
        with ONE_AT_A_TIME:
            return self._handle(text, session, address, swedish)

    def _handle(self, text: str, session: str, address: str, swedish: bool) -> dict:
        language = 1 if swedish else 0
        session_hash = hashlib.sha256(f"session|{session}".encode()).hexdigest()[:32]
        address_hash = self._address_hash(address)

        def record(outcome, used_model=False, cost=0.0):
            self.store.run(
                """INSERT INTO lab.visitor_tickets (session_hash, address_hash, characters, outcome, used_model, cost_usd)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (session_hash, address_hash, len(text), outcome, used_model, cost))

        reason = ("off" if not self.settings["enabled"] else None) \
            or self._limit_reason(session_hash, address_hash) or turn_away_reason(text, self.settings)
        if reason:
            if reason != "off":
                record(f"turned_away:{reason}")
            return {"ok": False, "reason": reason, "message": TURNED_AWAY[reason][language]}

        # A world that exists for this one ticket: the twelve staff plus the visitor's own account.
        accounts = {p["username"]: {"username": p["username"], "department": p["department"], "enabled": True,
                                    "locked": False, "must_change_password": False,
                                    "groups": [f"{p['department']}-Delat"]} for p in self.people}
        accounts[VISITOR] = {"username": VISITOR, "department": DEPARTMENT, "enabled": True, "locked": False,
                             "must_change_password": False, "groups": [f"{DEPARTMENT}-Delat"]}
        tickets = MemoryTickets(prefix="visitor-")
        ticket = tickets.items[tickets.create(VISITOR, text[:60], text)]
        agent = Agent(store=self.store, cfg=self.cfg, model=self.model, tickets=tickets,
                      directory=CaseDirectory(accounts), name=policy.VISITOR_ACTOR,
                      count_account_actions=lambda target: 0, visitor=(VISITOR, DEPARTMENT))
        try:
            outcome = agent.handle(ticket)
        except BudgetReached:
            return {"ok": False, "reason": "budget", "message": TURNED_AWAY["budget"][language]}
        except Exception:
            # The attempt still counts against the limits, whatever went wrong.
            record("error", used_model=True)
            raise
        note = ticket.notes[-1] if ticket.notes else ""
        if note and not swedish:
            # The agent writes to staff in Swedish. A visitor reading the English
            # page gets the note in English; this small call is counted in the cost.
            try:
                english, usage = self.model.ask_json(
                    caller=policy.VISITOR_ACTOR, purpose="translate_note", model=self.cfg["models"]["it_agent"],
                    system="Translate the Swedish helpdesk note into plain English. Translate only; add nothing.",
                    user=note[:2000], schema=TRANSLATION_SCHEMA, max_tokens=1000)
                note = str(english.get("english") or note)
                outcome.cost_usd += float(usage["cost_usd"])
            except Exception:
                pass  # the Swedish note is still a true answer
        record(outcome.outcome, used_model=True, cost=outcome.cost_usd)
        self.store.event("visitor.ticket", "visitor", None,
                         public={"outcome": outcome.outcome, "category": outcome.category})
        return {
            "ok": True, "outcome": outcome.outcome, "category": outcome.category,
            "what_happened": EXPLAIN.get(outcome.outcome, EXPLAIN["owner"])[language],
            # The agent's own note in the ticket, in Swedish as it writes to staff.
            "agent_note": note,
            "cost_usd": round(outcome.cost_usd, 6),
            "sandbox": True,
        }


def serve(sandbox_factory, port: int = 8090, on_beat=lambda: None) -> None:
    class Handler(BaseHTTPRequestHandler):
        server_version, sys_version = "lab-visitor", ""

        def log_message(self, *_):
            pass

        def _answer(self, status, payload):
            body = json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/health":
                on_beat()
                return self._answer(200, {"ok": True})
            self._answer(404, {"ok": False})

        def do_POST(self):
            if self.path != "/ticket":
                return self._answer(404, {"ok": False})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 4096:
                    raise ValueError
                body = json.loads(self.rfile.read(length))
                text, session, address = str(body["text"]), str(body["session"])[:200], str(body["address"])[:100]
                swedish = bool(body.get("sv"))
            except (ValueError, KeyError, TypeError, json.JSONDecodeError):
                return self._answer(400, {"ok": False, "reason": "bad-request"})
            try:
                self._answer(200, sandbox_factory().handle(text, session, address, swedish))
            except Exception as error:
                self._answer(500, {"ok": False, "reason": "error", "message": type(error).__name__})

    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
