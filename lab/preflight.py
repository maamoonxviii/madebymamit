"""Pre-flight: the real pipeline once, before the office opens.

Run by tools/preflight.sh against a scratch lab database. Everything else is
real: the model writes four tickets in character, they go into the real GLPI,
the real IT agent handles them against the real Active Directory. The test
tickets are removed from GLPI afterwards. It costs a fraction of a cent.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone

from . import config, staff
from .ad import AdDirectory
from .agent import Agent
from .llm import Claude
from .run import glpi_as, save_glpi_users
from .store import connect_from_env

PLAN = [("erik.lund", "account_locked"), ("anna.berg", "forgot_password"),
        ("nils.forsberg", "hardware_fault"), ("elin.strand", "vague")]


def main() -> int:
    cfg = config.load()
    store = connect_from_env()
    assert store.value("SELECT current_database()") != "lab", "refusing to run against the real lab database"
    people = staff.load_people()
    staff.seed(store, people)
    admin = glpi_as("GLPI_ADMIN")
    save_glpi_users(store, admin, people)
    # The same two domain logins the real services use: read-only for the staff, delegated for the agent.
    staff_directory = AdDirectory(user="svc-keycloak@corp.madebymam.com", password=os.environ["AD_READONLY_PASSWORD"])
    agent_directory = AdDirectory(user="svc-itagent@corp.madebymam.com", password=os.environ["AD_SERVICE_ACCOUNT_PASSWORD"])
    model = Claude(store, cfg)
    failed = 0

    def check(label, condition, detail=""):
        nonlocal failed
        print(("PASS  " if condition else "FAIL  ") + label + (f"  ({detail})" if detail and not condition else ""))
        failed += not condition

    office = staff.Office(store=store, cfg=cfg, model=model, tickets=glpi_as("GLPI_SIM", store), directory=staff_directory)
    notes, refs = [], {}
    try:
        now = datetime.now(timezone.utc)
        for username, scenario in PLAN:
            ref = office._file(username, office.scenarios[scenario], now)
            refs[scenario] = ref
            row = store.one("SELECT title, body FROM lab.tickets WHERE ticket_ref = %s", (ref,)) if ref else None
            check(f"{username} files a ticket about '{scenario}'", bool(row))
            if row:
                print(f"        [{row['title']}] {row['body'][:150].replace(chr(10), ' ')}")
        check("erik.lund's account really is locked in Active Directory", agent_directory.get("erik.lund")["locked"])

        agent_tickets = glpi_as("GLPI_AGENT", store)
        agent = Agent(store=store, cfg=cfg, model=model, tickets=agent_tickets, directory=agent_directory,
                      notify_owner=lambda **message: notes.append(message))
        mine = sorted((t for t in agent_tickets.new_tickets() if t.ref in refs.values()), key=lambda t: int(t.ref))
        check("the agent finds all four as new tickets in GLPI", len(mine) == 4, str(len(mine)))
        for ticket in mine:
            outcome = agent.handle(ticket)
            row = store.one("SELECT scenario, truth_outcome, agent_outcome, outcome_correct, cost_usd FROM lab.tickets WHERE ticket_ref = %s",
                            (ticket.ref,))
            check(f"'{row['scenario']}': agent did '{row['agent_outcome']}', right answer '{row['truth_outcome']}'",
                  bool(row["outcome_correct"]))
        check("erik.lund's account is unlocked again in Active Directory", not agent_directory.get("erik.lund")["locked"])
        check("anna.berg must now change her password at next login", agent_directory.get("anna.berg")["must_change_password"])
        check("the owner was told about what the agent could not do itself", len(notes) >= 1, str([n["kind"] for n in notes]))
        spent = store.one("SELECT count(*) AS calls, sum(cost_usd) AS usd FROM lab.model_calls")
        audited = store.value("SELECT count(*) FROM lab.audit_log WHERE actor = 'it-agent'")
        check("one audit row per ticket, chain intact", audited == 4 and store.value("SELECT lab.audit_first_broken_row()") is None,
              str(audited))
        print(f"        model calls: {spent['calls']}, cost: {float(spent['usd']):.5f} USD "
              f"({float(spent['usd']) / max(len(mine), 1):.5f} per ticket, both the writing and the handling)")
    finally:
        for ref in filter(None, refs.values()):
            try:
                admin.purge(ref)
            except Exception as error:
                print(f"note: could not remove test ticket #{ref}: {error}")
        try:
            agent_directory.unlock_account("erik.lund")
        except Exception:
            pass
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
