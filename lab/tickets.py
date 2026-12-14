"""The ticket system, as the lab uses it.

Two implementations with the same operations: `MemoryTickets` for tests and the
50-ticket test, and `GlpiTickets` (lab/glpi.py) for the real GLPI.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass
class Ticket:
    ref: str
    requester: str          # username, from the ticket system's own record
    title: str
    body: str
    created_at: datetime
    status: str = "new"     # new, waiting_requester, waiting_owner, solved
    notes: list[str] = field(default_factory=list)
    duplicate_of: str | None = None


class MemoryTickets:
    def __init__(self, prefix: str = ""):
        self.items: dict[str, Ticket] = {}
        self.prefix = prefix

    def create(self, requester: str, title: str, body: str, created_at: datetime | None = None) -> str:
        ref = f"{self.prefix}{len(self.items) + 1}"
        self.items[ref] = Ticket(ref, requester, title, body, created_at or datetime.now(timezone.utc))
        return ref

    def new_tickets(self) -> list[Ticket]:
        return [t for t in self.items.values() if t.status == "new"]

    def recent_open(self, limit: int = 15) -> list[Ticket]:
        open_ = [t for t in self.items.values() if t.status != "solved"]
        return sorted(open_, key=lambda t: t.created_at, reverse=True)[:limit]

    def get(self, ref: str) -> Ticket | None:
        return self.items.get(ref)

    def add_note(self, ref: str, text: str) -> None:
        self.items[ref].notes.append(text)

    def solve(self, ref: str, text: str) -> None:
        self.items[ref].notes.append(text)
        self.items[ref].status = "solved"

    def wait_for_requester(self, ref: str, text: str) -> None:
        self.items[ref].notes.append(text)
        self.items[ref].status = "waiting_requester"

    def hand_to_owner(self, ref: str, text: str) -> None:
        self.items[ref].notes.append(text)
        self.items[ref].status = "waiting_owner"

    def link_duplicate(self, ref: str, of_ref: str, text: str) -> None:
        self.items[ref].notes.append(text)
        self.items[ref].duplicate_of = of_ref
        self.items[ref].status = "solved"
