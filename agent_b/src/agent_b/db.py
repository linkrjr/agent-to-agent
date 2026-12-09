"""Agent B's own SQLite storage of refund requests and decisions.

Nothing here touches any other service's database.
"""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

SCHEMA = """
CREATE TABLE IF NOT EXISTS refund_decisions (
    task_id    TEXT PRIMARY KEY,
    ticket_id  TEXT NOT NULL,
    order_id   TEXT,
    message    TEXT NOT NULL,
    amount     TEXT NOT NULL,
    outcome    TEXT,
    reason     TEXT,
    created_at TEXT NOT NULL,
    decided_at TEXT
)
"""


@dataclass(frozen=True)
class Decision:
    task_id: str
    ticket_id: str
    order_id: str | None
    message: str
    amount: Decimal
    outcome: str | None  # "refunded" | "escalated" | "failed"; None while working
    reason: str | None


class DecisionStore:
    def __init__(self, path: str) -> None:
        self._path = path
        with closing(sqlite3.connect(path)) as conn, conn:
            conn.execute(SCHEMA)

    def record_request(
        self,
        *,
        task_id: str,
        ticket_id: str,
        order_id: str | None,
        message: str,
        amount: Decimal,
    ) -> None:
        with closing(sqlite3.connect(self._path)) as conn, conn:
            conn.execute(
                "INSERT OR IGNORE INTO refund_decisions"
                " (task_id, ticket_id, order_id, message, amount, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (task_id, ticket_id, order_id, message, str(amount), _now()),
            )

    def record_decision(self, *, task_id: str, outcome: str, reason: str) -> None:
        with closing(sqlite3.connect(self._path)) as conn, conn:
            conn.execute(
                "UPDATE refund_decisions SET outcome = ?, reason = ?, decided_at = ?"
                " WHERE task_id = ?",
                (outcome, reason, _now(), task_id),
            )

    def all(self) -> list[Decision]:
        with closing(sqlite3.connect(self._path)) as conn:
            rows = conn.execute(
                "SELECT task_id, ticket_id, order_id, message, amount, outcome, reason"
                " FROM refund_decisions ORDER BY created_at, rowid"
            ).fetchall()
        return [
            Decision(r[0], r[1], r[2], r[3], Decimal(r[4]), r[5], r[6]) for r in rows
        ]


def _now() -> str:
    return datetime.now(UTC).isoformat()
