"""Agent A's side of B's push notification: turn B's finished A2A task into a ticket state.

B pushes the flat A2A v0.3 Task JSON, e.g.
{"kind": "task", "id": "...", "status": {"state": "completed"},
 "artifacts": [{"parts": [{"kind": "data", "data": {"outcome": "refunded", "reply": "..."}}]}]}
"""

import logging
from typing import Any

from .models import Ticket, TicketState
from .store import TicketStore

log = logging.getLogger(__name__)

OUTCOME_STATES = {"refunded": TicketState.REFUNDED, "escalated": TicketState.ESCALATED}
B_FAILED_STATES = {"failed", "rejected", "canceled"}
DEFAULT_B_FAILURE = "agent B could not complete the task"


class MalformedNotification(ValueError):
    """The body is not a Task we can read."""


def task_id_of(payload: Any) -> str | None:
    """B's task id in a push body (a Task, or a status/artifact update event)."""
    if not isinstance(payload, dict):
        raise MalformedNotification("body must be a JSON object")
    for key in ("id", "taskId"):
        if isinstance(payload.get(key), str):
            return str(payload[key])
    return None


def _state(payload: dict[str, Any]) -> str | None:
    status = payload.get("status")
    state = status.get("state") if isinstance(status, dict) else None
    return state if isinstance(state, str) else None


def read_result(payload: dict[str, Any]) -> tuple[str, str] | None:
    """(outcome, reply) from the task's artifact data part, if valid."""
    for artifact in payload.get("artifacts") or []:
        for part in artifact.get("parts") or []:
            data = part.get("data") if part.get("kind") == "data" else None
            if isinstance(data, dict):
                outcome, reply = data.get("outcome"), data.get("reply")
                if outcome in OUTCOME_STATES and isinstance(reply, str):
                    return str(outcome), reply
    return None


def failure_text(payload: dict[str, Any]) -> str:
    """The text of the failed task's status message, e.g. "refund model unavailable"."""
    message = payload["status"].get("message")
    parts = message.get("parts") if isinstance(message, dict) else None
    for part in parts or []:
        text = part.get("text") if isinstance(part, dict) else None
        if isinstance(text, str) and text.strip():
            return text.strip()
    return DEFAULT_B_FAILURE


def apply_notification(store: TicketStore, ticket: Ticket, payload: dict[str, Any]) -> bool:
    """Apply B's task to the ticket. Only an `awaiting_refund` ticket can change."""
    if payload.get("kind", "task") != "task":
        return False  # a status/artifact update event: the final Task is what counts
    awaiting = [TicketState.AWAITING_REFUND]
    state = _state(payload)
    if state == "completed":
        result = read_result(payload)
        if result is None:
            log.warning("agent B result for ticket %s has no usable outcome", ticket.id)
            return store.transition(
                ticket.id,
                awaiting,
                TicketState.FAILED,
                failure_reason="agent B returned no usable result",
            )
        outcome, reply = result
        return store.transition(ticket.id, awaiting, OUTCOME_STATES[outcome], reply=reply)
    if state in B_FAILED_STATES:
        reason = failure_text(payload) if state == "failed" else DEFAULT_B_FAILURE
        return store.transition(ticket.id, awaiting, TicketState.FAILED, failure_reason=reason)
    return False  # still working: nothing to record
