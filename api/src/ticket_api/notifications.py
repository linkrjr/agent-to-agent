"""Agent A's side of B's push notification: turn B's finished A2A task into a ticket state."""

import logging
from typing import Any

from a2a.types.a2a_pb2 import Task, TaskState
from a2a.utils.proto_utils import parse_lenient
from google.protobuf.json_format import MessageToDict, ParseError

from .models import Ticket, TicketState
from .store import TicketStore

log = logging.getLogger(__name__)

OUTCOME_STATES = {"refunded": TicketState.REFUNDED, "escalated": TicketState.ESCALATED}
B_FAILED_STATES = {
    TaskState.TASK_STATE_FAILED,
    TaskState.TASK_STATE_REJECTED,
    TaskState.TASK_STATE_CANCELED,
}


DEFAULT_B_FAILURE = "agent B could not complete the task"


def failure_text(task: Task) -> str | None:
    """Text of the failed task's status message, e.g. "refund model unavailable"."""
    for part in task.status.message.parts:
        if part.text.strip():
            return part.text.strip()
    return None


class MalformedNotification(ValueError):
    """The body is not a Task (or a Task event) we can read."""


def task_id_of(payload: Any) -> str | None:
    """Find B's task id in a push body.

    B's SDK push sender posts a StreamResponse (`{"task": {...}}`, or a status/artifact
    update event); a bare Task JSON is accepted too.
    """
    if not isinstance(payload, dict):
        raise MalformedNotification("body must be a JSON object")
    if isinstance(payload.get("task"), dict):
        payload = payload["task"]
    if isinstance(payload.get("id"), str):
        return str(payload["id"])
    for key in ("statusUpdate", "artifactUpdate"):
        event = payload.get(key)
        if isinstance(event, dict) and isinstance(event.get("taskId"), str):
            return str(event["taskId"])
    return None


def parse_task(payload: dict[str, Any]) -> Task | None:
    """The Task carried by the body, or None when the body is only an update event."""
    inner = payload.get("task", payload)
    if not isinstance(inner, dict) or "id" not in inner:
        return None
    try:
        return parse_lenient(inner, Task())
    except ParseError as exc:
        raise MalformedNotification(str(exc)) from exc


def read_result(task: Task) -> tuple[str, str] | None:
    """(outcome, reply) from the task's artifact data part, if valid."""
    for artifact in task.artifacts:
        for part in artifact.parts:
            if not part.HasField("data"):
                continue
            data = MessageToDict(part.data)
            if not isinstance(data, dict):
                continue
            outcome, reply = data.get("outcome"), data.get("reply")
            if outcome in OUTCOME_STATES and isinstance(reply, str):
                return str(outcome), reply
    return None


def apply_notification(store: TicketStore, ticket: Ticket, task: Task | None) -> bool:
    """Apply B's task to the ticket. Only an `awaiting_refund` ticket can change."""
    if task is None:
        return False
    awaiting = [TicketState.AWAITING_REFUND]
    if task.status.state == TaskState.TASK_STATE_COMPLETED:
        result = read_result(task)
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
    if task.status.state in B_FAILED_STATES:
        reason = DEFAULT_B_FAILURE
        if task.status.state == TaskState.TASK_STATE_FAILED:
            reason = failure_text(task) or DEFAULT_B_FAILURE
        return store.transition(ticket.id, awaiting, TicketState.FAILED, failure_reason=reason)
    return False  # still working: nothing to record
