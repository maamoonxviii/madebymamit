"""Entry points for the lab services.

    python -m lab.run setup      put the staff into the staff register and GLPI
    python -m lab.run staff      the simulated staff (runs until stopped)
    python -m lab.run agent      the IT agent
    python -m lab.run approver   listens to the owner on Telegram
    python -m lab.run monitor    checks the systems and raises alerts
    python -m lab.run feed       writes the public data files (read-only database login)
    python -m lab.run eval [MODEL]  run the 50-ticket test once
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


def have_model_key() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def loop(name: str, store, work, needs_key: bool = False) -> None:
    told = False
    while True:
        monitor.beat(store, name)
        if needs_key and not have_model_key():
            if not told:
                log(f"{name}: no ANTHROPIC_API_KEY in .env yet, so nothing is done and nothing is spent")
                told = True
        else:
            try:
                work()
            except Exception as error:  # one bad round must not stop the service
                log(f"{name}: round failed: {type(error).__name__}: {str(error)[:300]}")
        time.sleep(ROUND_SECONDS)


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
            bot.say(body.split("## Summary in English")[-1].strip()[:900])
    if have_model_key() and once_per_week(store, "weekly_eval_done", this_week):
        from .llm import Claude
        summary = evalset.run(store, cfg, Claude(store, cfg))
        log(f"monitor: weekly test: {summary['correct']}/{summary['tickets']} correct")
        bot.say(f"Veckans test ({summary['model']}): {summary['correct']} av {summary['tickets']} rätt, "
                f"{summary['wrong_actions']} felaktiga åtgärder, {float(summary['cost_usd']):.4f} USD.")


def main(argv: list[str]) -> int:
    command = argv[0] if argv else ""
    cfg = config.load()
    store = connect_from_env()
    directory = SimDirectory(store)

    if command == "alive":
        if argv[1] == "feed":   # the feed's login cannot write a heartbeat; its file is the sign of life
            meta = Path(os.environ.get("FEED_DIR", "/feed")) / "meta.json"
            return 0 if meta.exists() and time.time() - meta.stat().st_mtime < 300 else 1
        return 0 if monitor.heartbeat_fresh(store, argv[1]) else 1

    if command == "feed":
        from . import feed
        folder = Path(os.environ.get("FEED_DIR", "/feed"))
        while True:
            try:
                feed.write(feed.build(store, cfg), folder)
            except Exception as error:
                log(f"feed: {type(error).__name__}: {str(error)[:200]}")
            time.sleep(ROUND_SECONDS)

    if command == "eval":
        from . import evalset
        from .llm import Claude
        if not have_model_key():
            log("eval: no ANTHROPIC_API_KEY in .env yet")
            return 1
        summary = evalset.run(store, cfg, Claude(store, cfg), model_name=argv[1] if len(argv) > 1 else None)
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
        bot = Bot()
        tickets = glpi_as("GLPI", store)
        told = False
        while True:
            monitor.beat(store, "approver")
            if not bot.configured:
                if not told:
                    log("approver: no Telegram bot in .env yet; approvals wait in the queue")
                    told = True
                time.sleep(ROUND_SECONDS)
                continue
            try:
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
