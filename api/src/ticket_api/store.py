import sqlite3
import uuid
from collections.abc import Iterable
from contextlib import closing
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from .models import Ticket, TicketIn, TicketState

SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id TEXT PRIMARY KEY,
    customer_email TEXT NOT NULL,
    subject TEXT NOT NULL,
    message TEXT NOT NULL,
    order_id TEXT,
    refund_amount TEXT,
    state TEXT NOT NULL,
    category TEXT,
    reply TEXT,
    failure_reason TEXT,
    b_task_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS tickets_state ON tickets (state);
CREATE INDEX IF NOT EXISTS tickets_b_task_id ON tickets (b_task_id);
"""

SETTABLE_FIELDS = frozenset({"category", "reply", "failure_reason", "b_task_id"})

PUBLIC_COLUMNS = (
    "id, customer_email, subject, message, order_id, refund_amount, state, category, "
    "reply, failure_reason, created_at, updated_at"
)


def _now() -> str:
    # Fixed-width ISO format so timestamps compare correctly as strings.
    return datetime.now(UTC).isoformat(timespec="microseconds")


def _to_ticket(row: sqlite3.Row) -> Ticket:
    data: dict[str, Any] = dict(row)
    if data["refund_amount"] is not None:
        data["refund_amount"] = Decimal(data["refund_amount"])
    return Ticket.model_validate(data)


class TicketStore:
    """SQLite-backed ticket storage. One short-lived connection per call keeps it thread-safe."""

    def __init__(self, path: str) -> None:
        self._path = path
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._path)
        conn.row_factory = sqlite3.Row
        return conn

    def create(self, ticket: TicketIn) -> Ticket:
        ticket_id = str(uuid.uuid4())
        now = _now()
        amount = None if ticket.refund_amount is None else str(ticket.refund_amount)
        with closing(self._connect()) as conn, conn:
            conn.execute(
                "INSERT INTO tickets (id, customer_email, subject, message, order_id, "
                "refund_amount, state, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    ticket_id,
                    str(ticket.customer_email),
                    ticket.subject,
                    ticket.message,
                    ticket.order_id,
                    amount,
                    TicketState.RECEIVED.value,
                    now,
                    now,
                ),
            )
        created = self.get(ticket_id)
        assert created is not None
        return created

    def get(self, ticket_id: str) -> Ticket | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                f"SELECT {PUBLIC_COLUMNS} FROM tickets WHERE id = ?", (ticket_id,)
            ).fetchone()
        return None if row is None else _to_ticket(row)

    def get_by_b_task_id(self, b_task_id: str) -> Ticket | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                f"SELECT {PUBLIC_COLUMNS} FROM tickets WHERE b_task_id = ?", (b_task_id,)
            ).fetchone()
        return None if row is None else _to_ticket(row)

    def fail_stale_awaiting(self, older_than_seconds: float, reason: str) -> int:
        """Fail `awaiting_refund` tickets not updated for `older_than_seconds`; return how many."""
        cutoff = (datetime.now(UTC) - timedelta(seconds=older_than_seconds)).isoformat(
            timespec="microseconds"
        )
        with closing(self._connect()) as conn, conn:
            cur = conn.execute(
                "UPDATE tickets SET state = ?, failure_reason = ?, updated_at = ? "
                "WHERE state = ? AND updated_at < ?",
                (
                    TicketState.FAILED.value,
                    reason,
                    _now(),
                    TicketState.AWAITING_REFUND.value,
                    cutoff,
                ),
            )
        return cur.rowcount

    def transition(
        self,
        ticket_id: str,
        from_states: Iterable[TicketState],
        to_state: TicketState,
        **fields: str | None,
    ) -> bool:
        """Move a ticket to `to_state` only if it is currently in one of `from_states`.

        Returns False (and changes nothing) otherwise, so final states never change.
        `fields` may set category, reply, failure_reason or b_task_id in the same update.
        """
        unknown = set(fields) - SETTABLE_FIELDS
        if unknown:
            raise ValueError(f"cannot set {sorted(unknown)}")
        allowed = [s.value for s in from_states]
        assignments = ", ".join(["state = ?", "updated_at = ?", *(f"{k} = ?" for k in fields)])
        marks = ", ".join("?" for _ in allowed)
        with closing(self._connect()) as conn, conn:
            cur = conn.execute(
                f"UPDATE tickets SET {assignments} WHERE id = ? AND state IN ({marks})",
                (to_state.value, _now(), *fields.values(), ticket_id, *allowed),
            )
        return cur.rowcount == 1

    def list(
        self, state: TicketState | None, page: int, page_size: int
    ) -> tuple[list[Ticket], int]:
        where = "" if state is None else "WHERE state = ?"
        params: tuple[Any, ...] = () if state is None else (state.value,)
        with closing(self._connect()) as conn:
            total = conn.execute(f"SELECT COUNT(*) FROM tickets {where}", params).fetchone()[0]
            rows = conn.execute(
                f"SELECT {PUBLIC_COLUMNS} FROM tickets {where} "
                "ORDER BY created_at DESC, rowid DESC LIMIT ? OFFSET ?",
                (*params, page_size, (page - 1) * page_size),
            ).fetchall()
        return [_to_ticket(r) for r in rows], total
