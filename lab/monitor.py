"""Monitoring: checks the lab's systems and tells the owner when something changes.

An alert is sent when a check starts failing and once more when it recovers,
never on every round. Every alert is also an event, so it shows up in the
scorecard and, later, in the public view.
"""
from __future__ import annotations

import json
import glob
import os
import re
import ssl
import time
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
    # Read from tables that only the backup and restore jobs can write, so a
    # lab service cannot make these two checks look fine.
    backup_age = store.value("SELECT extract(epoch FROM now() - max(taken_at)) / 3600 FROM lab.backups")
    problems["backup"] = ("ingen backup har körts" if backup_age is None
                          else "" if backup_age < 26 else f"senaste backupen är {backup_age:.0f} timmar gammal")
    restore = store.one(
        "SELECT passed, extract(epoch FROM now() - tested_at) / 86400 AS days FROM lab.restore_tests ORDER BY id DESC LIMIT 1")
    problems["återläsningstest"] = ("inget återläsningstest har körts" if restore is None
                                    else "senaste återläsningstestet misslyckades" if not restore["passed"]
                                    else "" if restore["days"] < 35
                                    else f"senaste återläsningstestet är {restore['days']:.0f} dagar gammalt")
    # Copies kept away from the machines they protect (see tools/home_jobs.sh).
    hours = {row["kind"]: row["hours"] for row in store.rows(
        "SELECT kind, extract(epoch FROM now() - max(made_at)) / 3600 AS hours FROM lab.offsite_copies GROUP BY kind")}
    problems["extern backupkopia"] = aged(hours.get("lab-backup"), 30, "kopian av backupen utanför servern")
    problems["backup av domänkontrollanten"] = (
        aged(hours.get("dc-directory"), 30, "exporten av katalogen")
        or aged(hours.get("dc-image"), 8 * 24 + 6, "avbilden av domänkontrollanten"))
    problems["diskutrymme"] = disk_problem(["/", SCRATCH])
    problems["certifikat"] = certificate_problem(
        [os.environ.get("AD_CA_FILE", "")] + sorted(glob.glob(f"{SCRATCH}/certs/*.pem")))
    return problems


# A small working volume of the monitor's own. It is watched like the main disk,
# and it is where the saboteur plants a full disk or an expired certificate, so
# that those drills never touch the server's real disk or a real certificate.
SCRATCH = "/lab-scratch"


def aged(hours, limit: float, what: str) -> str:
    if hours is None:
        return f"{what} har aldrig gjorts"
    return "" if hours < limit else f"{what} är {hours:.0f} timmar gammal"


def disk_problem(paths: list[str]) -> str:
    for path in paths:
        try:
            disk = os.statvfs(path)
        except OSError:
            continue
        free = disk.f_bavail / disk.f_blocks if disk.f_blocks else 1
        if free <= 0.10:
            where = "arbetsvolymen" if path == SCRATCH else "serverdisken"
            return f"bara {free:.0%} ledigt diskutrymme på {where}"
    return ""


def certificate_problem(files: list[str], now: float | None = None) -> str:
    """Certificates the lab depends on: gone past their last day, or close to it."""
    now = now or time.time()
    for path in files:
        if not path or not os.path.exists(path):
            continue
        try:
            ends = ssl.cert_time_to_seconds(ssl._ssl._test_decode_cert(path)["notAfter"])
        except Exception:
            return f"certifikatet {os.path.basename(path)} går inte att läsa"
        days = (ends - now) / 86400
        if days < 0:
            return f"certifikatet {os.path.basename(path)} har gått ut"
        if days < 21:
            return f"certifikatet {os.path.basename(path)} går ut om {days:.0f} dagar"
    return ""


# The checks and their problems are named in Swedish, which is what the public
# view and the documents use. Telegram messages carry English as well.
_ENGLISH = [
    (r"^labbtjänsten (\S+) har stannat$", r"the lab service \1 has stopped"),
    (r"^tjänsten (\S+)$", r"the lab service \1"),
    (r"^(\S+) svarar inte$", r"\1 is not answering"),
    (r"^(\S+) svarar$", r"\1"),
    (r"^granskningsloggen är ändrad vid rad (\d+)$", r"the audit log has been changed at row \1"),
    (r"^granskningslogg$", "the audit log"),
    (r"^(\S+) av (\S+) USD använt denna månad$", r"\1 of \2 USD used this month"),
    (r"^månadsbudget$", "the monthly budget"),
    (r"^ingen backup har körts$", "no backup has run"),
    (r"^senaste backupen är (\d+) timmar gammal$", r"the latest backup is \1 hours old"),
    (r"^backup$", "the backup"),
    (r"^inget återläsningstest har körts$", "no restore test has run"),
    (r"^senaste återläsningstestet misslyckades$", "the latest restore test failed"),
    (r"^senaste återläsningstestet är (\d+) dagar gammalt$", r"the latest restore test is \1 days old"),
    (r"^återläsningstest$", "the restore test"),
    (r"^bara (\S+) ledigt diskutrymme på arbetsvolymen$", r"only \1 free disk space on the working volume"),
    (r"^bara (\S+) ledigt diskutrymme på serverdisken$", r"only \1 free disk space on the server disk"),
    (r"^certifikatet (\S+) har gått ut$", r"the certificate \1 has expired"),
    (r"^certifikatet (\S+) går ut om (\d+) dagar$", r"the certificate \1 expires in \2 days"),
    (r"^certifikatet (\S+) går inte att läsa$", r"the certificate \1 cannot be read"),
    (r"^certifikat$", "the certificates"),
    (r"^kopian av backupen utanför servern har aldrig gjorts$", "no copy of the backup has been made off the server"),
    (r"^kopian av backupen utanför servern är (\d+) timmar gammal$", r"the copy of the backup off the server is \1 hours old"),
    (r"^exporten av katalogen har aldrig gjorts$", "the directory has never been exported"),
    (r"^exporten av katalogen är (\d+) timmar gammal$", r"the export of the directory is \1 hours old"),
    (r"^avbilden av domänkontrollanten har aldrig gjorts$", "no image of the domain controller has been made"),
    (r"^avbilden av domänkontrollanten är (\d+) timmar gammal$", r"the image of the domain controller is \1 hours old"),
    (r"^extern backupkopia$", "the copy of the backup off the server"),
    (r"^backup av domänkontrollanten$", "the backup of the domain controller"),
    (r"^diskutrymme$", "disk space"),
]


def english(text: str) -> str:
    """A check name or problem in English. Unknown text is returned as it is."""
    for pattern, replacement in _ENGLISH:
        if re.match(pattern, text):
            return re.sub(pattern, replacement, text)
    return text


def report_changes(store, problems: dict[str, str], say) -> list[str]:
    """Compare with the last round; alert on what changed. Returns the messages sent."""
    before = store.value("SELECT value FROM lab.settings WHERE key = 'monitor_state'") or {}
    sent = []
    for check, problem in problems.items():
        was = before.get(check, "")
        if problem and not was:
            store.event("alert.raised", "monitor", check, public={"check": check, "problem": problem})
            sent.append(f"ALERT: {english(problem)}\nLARM: {problem}")
        elif was and not problem:
            store.event("alert.cleared", "monitor", check, public={"check": check})
            sent.append(f"Fixed: {english(check)} is working again\nÅtgärdat: {check} fungerar igen")
    store.run("""INSERT INTO lab.settings (key, value) VALUES ('monitor_state', %s)
                 ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value""", (Jsonb(problems),))
    for message in sent:
        try:
            say(message)
        except ConnectionError:
            pass  # the alert is already an event; Telegram being down must not stop monitoring
    return sent
