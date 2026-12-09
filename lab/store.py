"""The lab database: events, audit log, spending, and the working tables."""
from __future__ import annotations

import os

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


def connect_from_env() -> "Store":
    return Store(
        host=os.environ.get("LAB_DB_HOST", "postgres"),
        dbname=os.environ.get("LAB_DB_NAME", "lab"),
        user=os.environ.get("LAB_DB_USER", "lab_writer"),
        password=os.environ["LAB_DB_PASSWORD"],
    )


class Store:
    def __init__(self, **conninfo):
        self.conn = psycopg.connect(autocommit=True, row_factory=dict_row, **conninfo)

    def close(self) -> None:
        self.conn.close()

    # -- generic -----------------------------------------------------------
    def rows(self, sql: str, params=()) -> list[dict]:
        return self.conn.execute(sql, params).fetchall()

    def one(self, sql: str, params=()) -> dict | None:
        return self.conn.execute(sql, params).fetchone()

    def value(self, sql: str, params=()):
        row = self.conn.execute(sql, params).fetchone()
        return next(iter(row.values())) if row else None

    def run(self, sql: str, params=()) -> None:
        self.conn.execute(sql, params)

    # -- append-only records ------------------------------------------------
    def event(self, kind: str, actor: str, subject: str | None = None,
              public: dict | None = None, private: dict | None = None) -> int:
        """Record that something happened. Only `public` may ever leave this server."""
        return self.value(
            """INSERT INTO lab.events (kind, actor, subject, public_data, private_data)
               VALUES (%s, %s, %s, %s, %s) RETURNING id""",
            (kind, actor, subject, Jsonb(public or {}), Jsonb(private or {})),
        )

    def audit(self, *, requested_by: str, actor: str, tool: str, decision: str, result: str,
              target: str | None = None, params: dict | None = None, detail: str | None = None,
              ticket_ref: str | None = None, ref_id: int | None = None, model: str | None = None,
              tokens_in: int = 0, tokens_out: int = 0, cost_usd=0) -> int:
        """Record one requested action and what became of it. Never pass a password in params."""
        return self.value(
            """INSERT INTO lab.audit_log (requested_by, actor, ticket_ref, tool, target, params,
                                          decision, result, detail, ref_id, model,
                                          tokens_in, tokens_out, cost_usd)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (requested_by, actor, ticket_ref, tool, target, Jsonb(params or {}), decision, result,
             detail, ref_id, model, tokens_in, tokens_out, cost_usd),
        )

    def model_call(self, caller: str, purpose: str, model: str,
                   tokens_in: int, tokens_out: int, cost_usd) -> None:
        self.run(
            """INSERT INTO lab.model_calls (caller, purpose, model, tokens_in, tokens_out, cost_usd)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (caller, purpose, model, tokens_in, tokens_out, cost_usd),
        )

    def spent_today(self) -> float:
        return float(self.value("SELECT lab.spent_today_usd()"))

    def spent_this_month(self) -> float:
        return float(self.value("SELECT lab.spent_this_month_usd()"))
