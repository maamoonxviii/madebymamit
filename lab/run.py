"""Entry points for the lab services.

    python -m lab.run setup      put the staff into the staff register and GLPI
    python -m lab.run staff      the simulated staff (runs until stopped)
    python -m lab.run agent      the IT agent
    python -m lab.run approver   listens to the owner on Telegram
    python -m lab.run monitor    checks the systems and raises alerts
    python -m lab.run alive NAME exit 0 if that service reported in recently
"""
from __future__ import annotations

import os
import sys
import time
from datetime import datetime, timezone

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


def main(argv: list[str]) -> int:
    command = argv[0] if argv else ""
    cfg = config.load()
    store = connect_from_env()
    directory = SimDirectory(store)

    if command == "alive":
        return 0 if monitor.heartbeat_fresh(store, argv[1]) else 1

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
        loop("monitor", store, work)

    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
