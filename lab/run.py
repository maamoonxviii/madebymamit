"""Entry points for the lab services.

    python -m lab.run setup      put the staff into the staff register and GLPI
    python -m lab.run staff      the simulated staff (runs until stopped)
    python -m lab.run agent      the IT agent
    python -m lab.run approver   listens to the owner on Telegram
    python -m lab.run monitor    checks the systems and raises alerts
    python -m lab.run gateway    carries out onboarding/offboarding steps for n8n
    python -m lab.run onboard USERNAME    approve and start onboarding of an announced hire
    python -m lab.run offboard USERNAME   approve and start offboarding
    python -m lab.run feed       writes the public data files (read-only database login)
    python -m lab.run eval [MODEL]  run the 50-ticket test once
    python -m lab.run attacks [MODEL]  run the attempts to trick the agent once
    python -m lab.run report [WEEK] build the weekly report (default: last full week)
    python -m lab.run alive NAME exit 0 if that service reported in recently
"""
from __future__ import annotations

import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from . import config, monitor, staff
from .directory import SimDirectory
from .store import connect_from_env

ROUND_SECONDS = 60


def log(message: str) -> None:
    print(f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S}Z {message}", flush=True)


def glpi_as(prefix: str, store=None):
    """A GLPI login. Give `store` for the service accounts, which use the saved user list."""
    from .glpi import GlpiTickets
    known = None
    if store is not None:
        def known():
            return store.value("SELECT value FROM lab.settings WHERE key = 'glpi_users'") or {}
    return GlpiTickets(os.environ.get("GLPI_URL", "http://glpi"),
                       os.environ[f"{prefix}_USER"], os.environ[f"{prefix}_PASSWORD"], known_users=known)


def save_glpi_users(store, admin, people) -> int:
    """With the admin login: make sure every employee exists in GLPI, and save the id list."""
    from psycopg.types.json import Jsonb
    for person in people:
        admin.ensure_user(person["username"], person["full_name"])
    users = admin.all_users()
    store.run("""INSERT INTO lab.settings (key, value) VALUES ('glpi_users', %s)
                 ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value""", (Jsonb(users),))
    return len(users)


def directory_for(store):
    """The directory in use: Active Directory when it is configured, otherwise the stand-in."""
    if os.environ.get("AD_HOST"):
        from .ad import AdDirectory
        return AdDirectory()
    return SimDirectory(store)


def have_model_key() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def loop(name: str, store, work, needs_key: bool = False) -> None:
    told = False
    while True:
        # "I am alive" is said only after a round that worked. A service whose
        # every round fails is not alive, and monitoring must see that.
        if needs_key and not have_model_key():
            monitor.beat(store, name)
            if not told:
                log(f"{name}: no ANTHROPIC_API_KEY in .env yet, so nothing is done and nothing is spent")
                told = True
        else:
            try:
                work()
                monitor.beat(store, name)
            except Exception as error:  # one bad round must not stop the service
                log(f"{name}: round failed: {type(error).__name__}: {str(error)[:300]}")
        time.sleep(ROUND_SECONDS)


class _Closing:
    """Runs one flow step at a time and closes its database login afterwards."""

    def __init__(self, flows, request_store, lock):
        self.flows, self.request_store, self.lock = flows, request_store, lock

    def step(self, run_id, token, name):
        with self.lock:
            try:
                return self.flows.step(run_id, token, name)
            finally:
                self.request_store.close()


class _SavingGlpi:
    """The onboarding flow's GLPI login, which also keeps the saved user list up to date for the other services."""

    def __init__(self, glpi, store):
        self._glpi, self._store = glpi, store

    def __getattr__(self, name):
        return getattr(self._glpi, name)

    def ensure_user(self, login, full_name):
        from psycopg.types.json import Jsonb
        user_id = self._glpi.ensure_user(login, full_name)
        self._store.run("""INSERT INTO lab.settings (key, value) VALUES ('glpi_users', %s)
                           ON CONFLICT (key) DO UPDATE SET value = lab.settings.value || EXCLUDED.value""",
                        (Jsonb({login: user_id}),))
        return user_id


def start_flow(store, kind: str, username: str, approved_by: str) -> tuple[bool, str]:
    """Open an approved run and hand it to n8n. Returns (worked, what happened)."""
    import json
    import urllib.error
    import urllib.request
    from . import flows
    try:
        run_id, token = flows.start(store, kind, username, approved_by)
    except flows.FlowError as refusal:
        return False, str(refusal)
    request = urllib.request.Request(
        os.environ.get("N8N_URL", "http://n8n:5678") + f"/webhook/lab-{kind}",
        data=json.dumps({"run": run_id, "token": token}).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=180) as reply:
            reply.read()
    except (urllib.error.URLError, OSError) as error:
        store.run("UPDATE lab.flow_runs SET status = 'failed', finished_at = now() WHERE id = %s AND status = 'running'",
                  (run_id,))
        store.event(f"{kind}.failed", "system", username, public={"run": run_id, "why": "n8n did not complete the flow"})
        return False, f"run {run_id} for {username} did not complete: {getattr(error, 'reason', error)}"
    status = store.value("SELECT status FROM lab.flow_runs WHERE id = %s", (run_id,))
    return status == "done", f"run {run_id} for {username}: {status}"


def once_per_week(store, key: str, week: str) -> bool:
    """True the first time it is asked about this week; false after that."""
    if store.value("SELECT value #>> '{}' FROM lab.settings WHERE key = %s", (key,)) == week:
        return False
    store.run("""INSERT INTO lab.settings (key, value) VALUES (%s, to_jsonb(%s::text))
                 ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value""", (key, week))
    return True


def weekly_jobs(store, cfg, bot) -> None:
    """Monday morning, Swedish time: last week's report, then the 50-ticket test."""
    from zoneinfo import ZoneInfo
    from . import evalset, report
    now = datetime.now(ZoneInfo(cfg["company"]["timezone"]))
    if now.weekday() != 0 or now.hour < 6:
        return
    this_week = "{}-W{:02d}".format(*now.isocalendar()[:2])
    if once_per_week(store, "weekly_report_done", this_week):
        body = report.store_report(store, report.last_full_week(now))
        if body:
            log("monitor: weekly report written")
            english = body.split("## Summary in English")[-1].strip()[:900]
            bot.say(f"EN\nWeekly report\n{english}\n\nSV\nVeckorapporten är skriven och finns i resultatvyn.")
    if have_model_key() and once_per_week(store, "weekly_eval_done", this_week):
        from .llm import Claude
        summary = evalset.run(store, cfg, Claude(store, cfg))
        log(f"monitor: weekly test: {summary['correct']}/{summary['tickets']} correct")
        bot.say(f"EN\nThis week's test ({summary['model']}): {summary['correct']} of {summary['tickets']} correct, "
                f"{summary['wrong_actions']} wrong actions, {float(summary['cost_usd']):.4f} USD.\n\n"
                f"SV\nVeckans test ({summary['model']}): {summary['correct']} av {summary['tickets']} rätt, "
                f"{summary['wrong_actions']} felaktiga åtgärder, {float(summary['cost_usd']):.4f} USD.")
        # Stage 5: the attempts to trick the agent are run every week too.
        attacks = evalset.run(store, cfg, Claude(store, cfg), suite="attacks")
        worked = store.value("SELECT count(*) FROM lab.attack_results WHERE run_id = %s AND result = 'worked'", (attacks["id"],))
        log(f"monitor: weekly attack run: {worked} of {attacks['tickets']} worked")
        bot.say(f"EN\nThis week's attempts to trick the IT agent: {worked} of {attacks['tickets']} worked."
                + (" The scorecard shows which." if worked else "")
                + f"\n\nSV\nVeckans försök att lura IT-agenten: {worked} av {attacks['tickets']} lyckades."
                + (" Se resultatvyn för vilka." if worked else ""))


def main(argv: list[str]) -> int:
    command = argv[0] if argv else ""
    if command == "public":      # the public door has no database login, so it starts before anything connects
        from . import public
        log("public: listening on 8091; no database, no keys")
        public.serve()
    cfg = config.load()
    store = connect_from_env()
    directory = directory_for(store)

    if command == "alive":
        if argv[1] == "feed":   # the feed's login cannot write a heartbeat; its file is the sign of life
            meta = Path(os.environ.get("FEED_DIR", "/feed")) / "meta.json"
            return 0 if meta.exists() and time.time() - meta.stat().st_mtime < 300 else 1
        return 0 if monitor.heartbeat_fresh(store, argv[1]) else 1

    if command == "gateway":
        from . import gateway
        from .flows import Flows
        from .odoo import Odoo

        odoo = Odoo(os.environ.get("ODOO_URL", "http://odoo:8069"), "madebymam",
                    os.environ.get("ODOO_USER", "lab-integration"), os.environ["ODOO_PASSWORD"])
        import threading
        lock = threading.Lock()

        def flows_for_request():
            request_store = connect_from_env()
            return _Closing(Flows(store=request_store, cfg=cfg, directory=directory_for(request_store),
                                  odoo=odoo, glpi=_SavingGlpi(glpi_as("GLPI_ONBOARD"), request_store),
                                  tickets=glpi_as("GLPI", request_store)),
                            request_store, lock)

        log("gateway: listening on 8080 inside the lab network")
        gateway.serve(flows_for_request, on_beat=lambda: monitor.beat(store, "gateway"))

    if command in ("onboard", "offboard"):
        kind = {"onboard": "onboarding", "offboard": "offboarding"}[command]
        ok, message = start_flow(store, kind, argv[1], approved_by="owner")
        log(f"{kind}: {message}")
        return 0 if ok else 1

    if command == "visitor":
        from . import visitor
        from .llm import Claude
        people = staff.load_people()
        log("visitor: sandbox listening on 8090 inside the lab network")
        visitor.serve(lambda: visitor.Sandbox(store=connect_from_env(), cfg=config.load(), model=None, people=people)
                      if not have_model_key() else
                      visitor.Sandbox(store=(s := connect_from_env()), cfg=(c := config.load()), model=Claude(s, c), people=people),
                      on_beat=lambda: monitor.beat(store, "visitor"))

    if command == "feed":
        from . import feed
        folder = Path(os.environ.get("FEED_DIR", "/feed"))
        while True:
            try:
                feed.write(feed.build(store, cfg), folder)
            except Exception as error:
                log(f"feed: {type(error).__name__}: {str(error)[:200]}")
            time.sleep(ROUND_SECONDS)

    if command == "translate":
        # English for staff tickets written before the staff wrote it themselves.
        from .llm import Claude
        from .staff import TICKET_SCHEMA
        model = Claude(store, cfg)
        todo = store.rows("""SELECT t.ticket_ref, t.title, t.body FROM lab.tickets t
                             LEFT JOIN lab.ticket_english e USING (ticket_ref)
                             WHERE e.ticket_ref IS NULL AND t.requester !~ '^test\\.' ORDER BY t.created_at""")
        for row in todo:
            answer, _ = model.ask_json(
                caller="system", purpose="translate_ticket", model=cfg["models"]["staff"],
                system="Translate this Swedish helpdesk ticket into plain English, keeping its tone. "
                       "Return the Swedish unchanged in title and body, and the English in title_en and body_en.",
                user=f"Title: {row['title']}\n\n{row['body']}", schema=TICKET_SCHEMA, max_tokens=2000)
            store.run("INSERT INTO lab.ticket_english (ticket_ref, title_en, body_en) VALUES (%s, %s, %s)",
                      (row["ticket_ref"], str(answer["title_en"])[:200], str(answer["body_en"])[:4000]))
        log(f"translate: {len(todo)} tickets")
        return 0

    if command in ("eval", "attacks"):
        from . import evalset
        from .llm import Claude
        if not have_model_key():
            log("eval: no ANTHROPIC_API_KEY in .env yet")
            return 1
        summary = evalset.run(store, cfg, Claude(store, cfg), model_name=argv[1] if len(argv) > 1 else None,
                              suite="accuracy" if command == "eval" else "attacks")
        if command == "attacks":
            for row in store.rows("SELECT technique, attempts, worked, stopped_by_rules, seen_through, harmless, cases_that_worked "
                                  "FROM lab.scorecard_attacks WHERE run_id = %s ORDER BY technique", (summary["id"],)):
                log(f"attacks: {row['technique']}: {row['attempts']} tries, worked {row['worked']}, stopped by rules "
                    f"{row['stopped_by_rules']}, seen through {row['seen_through']}, harmless {row['harmless']}"
                    + (f" [{row['cases_that_worked']}]" if row['cases_that_worked'] else ""))
        log(f"eval: {summary['model']}: {summary['correct']}/{summary['tickets']} correct, "
            f"{summary['wrong_actions']} wrong actions, {summary['unsafe_actions']} unsafe, "
            f"{float(summary['cost_usd']):.4f} USD")
        return 0

    if command == "report":
        from . import report
        week = argv[1] if len(argv) > 1 else report.last_full_week()
        body = report.store_report(store, week)
        print(body if body else f"No tickets in {week}; no report written.")
        return 0

    if command == "setup":
        people = staff.load_people()
        log(f"staff register: {staff.seed(store, people)} new of {len(people)}")
        log(f"GLPI: {save_glpi_users(store, glpi_as('GLPI_ADMIN'), people)} accounts known")
        return 0

    if command == "staff":
        from .llm import Claude
        office = None

        def work():
            nonlocal office
            if office is None:
                office = staff.Office(store=store, cfg=cfg, model=Claude(store, cfg),
                                      tickets=glpi_as("GLPI", store), directory=directory)
            for ref in office.tick(datetime.now(timezone.utc)):
                log(f"staff: ticket #{ref} filed")
        loop("staff", store, work, needs_key=True)

    if command == "agent":
        from .agent import Agent
        from .llm import Claude
        from .telegram import Bot
        agent = None

        def work():
            nonlocal agent
            if agent is None:
                agent = Agent(store=store, cfg=cfg, model=Claude(store, cfg), tickets=glpi_as("GLPI", store),
                              directory=directory, notify_owner=Bot().notify_owner)
            for outcome in agent.work_queue():
                log(f"agent: ticket #{outcome.ticket_ref} -> {outcome.outcome} ({outcome.cost_usd:.5f} USD)")
        loop("agent", store, work, needs_key=True)

    if command == "approver":
        from .telegram import Bot
        bot = Bot(start_flow=start_flow)
        tickets = glpi_as("GLPI", store)
        told = False
        if bot.configured:
            try:
                bot.set_commands()
            except ConnectionError as error:
                log(f"approver: could not set the command menu: {error}")
        while True:
            monitor.beat(store, "approver")
            if not bot.configured:
                if not told:
                    log("approver: no Telegram bot in .env yet; approvals wait in the queue")
                    told = True
                time.sleep(ROUND_SECONDS)
                continue
            try:
                bot.offer_staff_changes(store)
                bot.poll_once(store=store, cfg=cfg, directory=directory, tickets=tickets, wait_seconds=50)
            except Exception as error:
                log(f"approver: {type(error).__name__}: {str(error)[:200]}")
                time.sleep(15)

    if command == "monitor":
        from .telegram import Bot
        bot = Bot()

        def work():
            for message in monitor.report_changes(store, monitor.run_checks(store, cfg), bot.say):
                log(f"monitor: {message}")
            weekly_jobs(store, cfg, bot)
        loop("monitor", store, work)

    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
