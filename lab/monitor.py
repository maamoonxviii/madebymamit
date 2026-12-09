"""Monitoring: checks the lab's systems and tells the owner when something changes.

An alert is sent when a check starts failing and once more when it recovers,
never on every round. Every alert is also an event, so it shows up in the
scorecard and, later, in the public view.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

from psycopg.types.json import Jsonb

SERVICES = {
    "keycloak": "http://keycloak:9000/health/ready",
    "glpi": "http://glpi/",
    "odoo": "http://odoo:8069/web/health",
    "n8n": "http://n8n:5678/healthz",
}
LAB_SERVICES = ("staff", "agent", "approver")
HEARTBEAT_LIMIT = timedelta(minutes=5)


def http_ok(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=10) as reply:
            return 200 <= reply.status < 400
    except (urllib.error.URLError, OSError, ValueError):
        return False


def beat(store, name: str) -> None:
    """Called by each lab service on every round: 'I am alive'."""
    store.run("""INSERT INTO lab.settings (key, value) VALUES (%s, to_jsonb(now()))
                 ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value""", (f"heartbeat:{name}",))


def heartbeat_fresh(store, name: str, now: datetime | None = None) -> bool:
    seen = store.value("SELECT (value #>> '{}')::timestamptz FROM lab.settings WHERE key = %s",
                       (f"heartbeat:{name}",))
    return bool(seen) and (now or datetime.now(timezone.utc)) - seen < HEARTBEAT_LIMIT


def run_checks(store, cfg, probe=http_ok) -> dict[str, str]:
    """Run every check. Returns {check name: '' if fine, else what is wrong}."""
    problems = {f"{name} svarar": "" if probe(url) else f"{name} svarar inte"
                for name, url in SERVICES.items()}
    for name in LAB_SERVICES:
        problems[f"tjänsten {name}"] = "" if heartbeat_fresh(store, name) else f"labbtjänsten {name} har stannat"
    broken = store.value("SELECT lab.audit_first_broken_row()")
    problems["granskningslogg"] = "" if broken is None else f"granskningsloggen är ändrad vid rad {broken}"
    caps = cfg["budget"]
    month = store.spent_this_month()
    problems["månadsbudget"] = ("" if month < 0.8 * caps["monthly_cap_usd"]
                                else f"{month:.2f} av {caps['monthly_cap_usd']:.2f} USD använt denna månad")
    backup_age = store.value(
        "SELECT extract(epoch FROM now() - max(occurred_at)) / 3600 FROM lab.events WHERE kind = 'backup.completed'")
    problems["backup"] = ("ingen backup har körts" if backup_age is None
                          else "" if backup_age < 26 else f"senaste backupen är {backup_age:.0f} timmar gammal")
    restore = store.one("SELECT passed, tested_at FROM lab.restore_tests ORDER BY id DESC LIMIT 1")
    problems["återläsningstest"] = "" if restore is None or restore["passed"] else "senaste återläsningstestet misslyckades"
    disk = os.statvfs("/")
    free = disk.f_bavail / disk.f_blocks
    problems["diskutrymme"] = "" if free > 0.10 else f"bara {free:.0%} ledigt diskutrymme"
    return problems


def report_changes(store, problems: dict[str, str], say) -> list[str]:
    """Compare with the last round; alert on what changed. Returns the messages sent."""
    before = store.value("SELECT value FROM lab.settings WHERE key = 'monitor_state'") or {}
    sent = []
    for check, problem in problems.items():
        was = before.get(check, "")
        if problem and not was:
            store.event("alert.raised", "monitor", check, public={"check": check, "problem": problem})
            sent.append(f"LARM: {problem}")
        elif was and not problem:
            store.event("alert.cleared", "monitor", check, public={"check": check})
            sent.append(f"Åtgärdat: {check} fungerar igen")
    store.run("""INSERT INTO lab.settings (key, value) VALUES ('monitor_state', %s)
                 ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value""", (Jsonb(problems),))
    for message in sent:
        try:
            say(message)
        except ConnectionError:
            pass  # the alert is already an event; Telegram being down must not stop monitoring
    return sent
