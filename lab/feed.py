"""The public feed: plain data files, written one way.

This is the only thing meant to leave the lab. It carries data only, with no
styling, so the website decides how it looks. The exporter logs in to the
database with a read-only role that can see nothing private, so even a bug
here cannot publish what that role cannot read.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

EVENT_LIMIT = 500


def _plain(value):
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat(timespec="seconds")
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "is_finite"):  # Decimal
        return float(value)
    raise TypeError(type(value).__name__)


# The documents that are published. The Windows checklist is left out: it holds
# addresses and port numbers that have no place on a public page.
PUBLISHED_DOCS = ["01-systemkarta-och-forvaltningsplan.md", "02-informationsklassning-och-riskanalys.md",
                  "03-registerforteckning-gdpr.md", "rutiner/onboarding.md", "rutiner/offboarding.md",
                  "rutiner/backup-och-aterlasning.md", "rutiner/incidenthantering.md",
                  "rutiner/andringshantering.md", "andringslogg.md"]
NOT_PUBLIC = re.compile(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b")   # network addresses are blanked


def documents() -> list[dict]:
    folder = Path(os.environ.get("DOCS_DIR", "/app/docs"))
    found = []
    names = PUBLISHED_DOCS + sorted(f"incidenter/{p.name}" for p in (folder / "incidenter").glob("2*.md")) \
        if folder.exists() else []
    for name in names:
        path = folder / name
        if not path.exists():
            continue
        text = NOT_PUBLIC.sub("[adress]", path.read_text("utf-8"))
        title = next((line[2:].strip() for line in text.splitlines() if line.startswith("# ")), name)
        kind = "incident" if name.startswith("incidenter/") else "routine" if name.startswith("rutiner/") else "document"
        found.append({"id": name[:-3].replace("/", "-"), "kind": kind, "title": title, "text": text})
    return found


def build(store, cfg) -> dict[str, object]:
    """Everything the feed contains, as {file name: content}."""
    events = store.rows("SELECT * FROM lab.feed_events ORDER BY id DESC LIMIT %s", (EVENT_LIMIT,))
    # Tickets written before the staff wrote English too get theirs from the table.
    english = {row["ticket_ref"]: row for row in store.rows("SELECT * FROM lab.ticket_english")}
    for event in events:
        known = english.get(event["subject"] or "")
        if event["kind"] == "ticket.created" and known and not event["public_data"].get("title_en"):
            event["public_data"] = {**event["public_data"], "title_en": known["title_en"], "body_en": known["body_en"]}
    weekly = store.rows("SELECT * FROM lab.scorecard_weekly ORDER BY week DESC LIMIT 26")
    evals = store.rows("SELECT * FROM lab.scorecard_eval ORDER BY run_id DESC LIMIT 20")
    staff = store.rows("SELECT * FROM lab.feed_staff ORDER BY department, username")
    latest = weekly[0] if weekly else None
    return {
        "meta.json": {
            "generated_at": datetime.now(timezone.utc),
            "company": cfg["company"]["name"],
            "simulated": True,
            "notice": "A simulated lab company. All people and events are fictional.",
            "timezone": cfg["company"]["timezone"],
            "office_hours": cfg["company"]["office_hours"],
            "headline": None if latest is None else {
                "week": latest["week"],
                "tickets": latest["tickets"],
                "pct_solved_without_owner": latest["pct_solved_without_owner"],
                "wrong_actions_caught": latest["wrong_actions_caught"],
                "cost_per_ticket_usd": latest["cost_per_ticket_usd"],
            },
        },
        "events.json": {"events": list(reversed(events))},
        "scorecard.json": {"weekly": weekly, "test_set_runs": evals,
                           "attacks": store.rows("SELECT * FROM lab.scorecard_attacks ORDER BY run_id DESC, technique LIMIT 80"),
                           "attack_attempts": store.rows("SELECT * FROM lab.attack_results ORDER BY run_id DESC, case_id LIMIT 240"),
                           "sabotage": store.rows("SELECT * FROM lab.scorecard_sabotage ORDER BY fault"),
                           "sabotage_runs": store.rows("SELECT * FROM lab.feed_sabotage ORDER BY id DESC LIMIT 40"),
                           "visitors": store.rows("SELECT * FROM lab.scorecard_visitors ORDER BY day DESC LIMIT 30")},
        "staff.json": {"staff": staff},
        "docs.json": {"documents": documents()},
    }


def write(files: dict[str, object], folder: Path) -> None:
    """Write each file whole or not at all, so a reader never sees half a file."""
    folder.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        handle, temporary = tempfile.mkstemp(dir=folder, prefix=f".{name}.")
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(content, out, ensure_ascii=False, default=_plain, separators=(",", ":"))
        os.chmod(temporary, 0o644)
        os.replace(temporary, folder / name)
