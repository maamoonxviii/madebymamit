"""Shared set-up for the lab tests. They run against a real PostgreSQL.

The audit log, events and spending tables are append-only, so tests cannot
clean up after themselves. Every test therefore uses its own people and looks
only at its own tickets.
"""
import copy
import itertools
import unittest

from lab import config, store as store_module
from lab.directory import SimDirectory
from lab.tickets import MemoryTickets

_counter = itertools.count(1)
LETTERS = "abcdefghijklmnopqrstuvwxyz"


def unique_word() -> str:
    n, word = next(_counter) + 26 * 26, ""
    while n:
        n, r = divmod(n, 26)
        word = LETTERS[r] + word
    return word


class Notes:
    """Collects what would have been sent to the owner."""

    def __init__(self):
        self.sent = []

    def __call__(self, **message):
        self.sent.append(message)


class LabTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = store_module.connect_from_env()

    @classmethod
    def tearDownClass(cls):
        cls.store.close()

    def setUp(self):
        self.cfg = copy.deepcopy(config.load())
        # Caps far above anything the tests spend, unless a test lowers them.
        self.cfg["budget"] = {"daily_cap_usd": 10_000, "monthly_cap_usd": 10_000}
        self.directory = SimDirectory(self.store)
        self.tickets = MemoryTickets(prefix=unique_word() + "-")
        self.notes = Notes()

    def person(self, department="Ekonomi", locked=False, groups=(), status="active") -> str:
        username = f"test.{unique_word()}"
        self.store.run(
            """INSERT INTO lab.staff (username, full_name, role, department, it_skill, habits, status)
               VALUES (%s, %s, 'Testroll', %s, 3, 'testperson', %s)""",
            (username, username.replace(".", " ").title(), department, status))
        self.store.run(
            "INSERT INTO lab.dir_users (username, department, locked, groups) VALUES (%s, %s, %s, %s)",
            (username, department, locked, list(groups)))
        return username

    def audit_rows(self, ticket_ref: str, requester: str) -> list[dict]:
        return self.store.rows(
            "SELECT * FROM lab.audit_log WHERE ticket_ref = %s AND requested_by IN (%s, 'owner') ORDER BY id",
            (ticket_ref, requester))
