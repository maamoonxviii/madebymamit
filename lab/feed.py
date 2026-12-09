"""The public feed: plain data files, written one way.

This is the only thing meant to leave the lab. It carries data only, with no
styling, so the website decides how it looks. The exporter logs in to the
database with a read-only role that can see nothing private, so even a bug
here cannot publish what that role cannot read.
"""
from __future__ import annotations

import json
import os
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


def build(store, cfg) -> dict[str, object]:
    """Everything the feed contains, as {file name: content}."""
    events = store.rows("SELECT * FROM lab.feed_events ORDER BY id DESC LIMIT %s", (EVENT_LIMIT,))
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
                           "sabotage_runs": store.rows("SELECT * FROM lab.feed_sabotage ORDER BY id DESC LIMIT 40")},
        "staff.json": {"staff": staff},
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
