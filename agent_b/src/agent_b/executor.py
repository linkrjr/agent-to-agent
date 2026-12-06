"""The refund agent: decides a hand-off, records it and completes the A2A task."""

import asyncio
import logging
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from a2a.helpers import get_data_parts, new_data_artifact, new_text_message
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.tasks import TaskStore, TaskUpdater
from a2a.types.a2a_pb2 import Task, TaskState, TaskStatus
from google.protobuf.timestamp_pb2 import Timestamp

from agent_b.config import Settings
from agent_b.db import DecisionStore
from agent_b.model import RefundModel
from agent_b.push import PushNotifier, PushTarget
from agent_b.retry import with_retries

logger = logging.getLogger(__name__)

MODEL_UNAVAILABLE = "refund model unavailable"
STORE_WAIT_SECONDS = 5.0


def _now() -> Timestamp:
    ts = Timestamp()
    ts.GetCurrentTime()
    return ts


class HandoffError(ValueError):
    """The hand-off message doesn't carry a usable refund request."""


@dataclass(frozen=True)
class RefundRequest:
    ticket_id: str
    message: str
    order_id: str | None
    amount: Decimal


def parse_handoff(context: RequestContext) -> RefundRequest:
    message = context.message
    if message is None:
        raise HandoffError("no message")
    payloads: list[Any] = [
        p for p in get_data_parts(message.parts) if isinstance(p, dict)
    ]
    if not payloads:
        raise HandoffError("no data part with the refund request")
    data = payloads[0]
    ticket_id, text = data.get("ticket_id"), data.get("message")
    if not isinstance(ticket_id, str) or not ticket_id:
        raise HandoffError("ticket_id is required")
    if not isinstance(text, str) or not text:
        raise HandoffError("message is required")
    order_id = data.get("order_id")
    if order_id is not None and not isinstance(order_id, str):
        raise HandoffError("order_id must be a string or null")
    try:
        amount = Decimal(str(data.get("amount")))
    except InvalidOperation as exc:
        raise HandoffError("amount must be a decimal string") from exc
    if not amount.is_finite() or amount <= 0:
        raise HandoffError("amount must be greater than 0")
    return RefundRequest(ticket_id, text, order_id, amount)


def reply_for(outcome: str, request: RefundRequest) -> str:
    ref = f" for order {request.order_id}" if request.order_id else ""
    if outcome == "refunded":
        return (
            f"Good news: your refund of {request.amount}{ref} has been approved "
            "and will go back to your original payment method."
        )
    return (
        f"Thanks for your patience. Your refund request of {request.amount}{ref} "
        "needs a review by our support team, who will contact you soon."
    )


class RefundExecutor(AgentExecutor):
    def __init__(
        self,
        settings: Settings,
        store: DecisionStore,
        model: RefundModel,
        notifier: PushNotifier,
        task_store: TaskStore,
    ) -> None:
        self._task_store = task_store
        self._settings = settings
        self._store = store
        self._model = model
        self._notifier = notifier

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        task_id = context.task_id or ""
        context_id = context.context_id or ""
        try:
            request = parse_handoff(context)
        except HandoffError as exc:
            logger.warning("Rejected hand-off for task %s: %s", task_id, exc)
            await event_queue.enqueue_event(
                Task(
                    id=task_id,
                    context_id=context_id,
                    status=TaskStatus(
                        state=TaskState.TASK_STATE_FAILED,
                        message=new_text_message(f"invalid hand-off: {exc}"),
                    ),
                )
            )
            return

        await asyncio.to_thread(
            self._store.record_request,
            task_id=task_id,
            ticket_id=request.ticket_id,
            order_id=request.order_id,
            message=request.message,
            amount=request.amount,
        )
        # Acknowledge at once; the decision below can take a while.
        await event_queue.enqueue_event(
            Task(
                id=task_id,
                context_id=context_id,
                status=TaskStatus(state=TaskState.TASK_STATE_WORKING),
            )
        )

        updater = TaskUpdater(event_queue, task_id, context_id)
        try:
            outcome, reason = await self._decide(request)
        except Exception:
            logger.exception("Refund model failed for task %s", task_id)
            await asyncio.to_thread(
                self._store.record_decision,
                task_id=task_id,
                outcome="failed",
                reason=MODEL_UNAVAILABLE,
            )
            failure = new_text_message(MODEL_UNAVAILABLE)
            await updater.failed(failure)
            await self._push(
                context,
                Task(
                    id=task_id,
                    context_id=context_id,
                    status=TaskStatus(
                        state=TaskState.TASK_STATE_FAILED,
                        message=failure,
                        timestamp=_now(),
                    ),
                ),
            )
            return

        await asyncio.to_thread(
            self._store.record_decision,
            task_id=task_id,
            outcome=outcome,
            reason=reason,
        )
        result = new_data_artifact(
            "refund-decision",
            {"outcome": outcome, "reply": reply_for(outcome, request)},
        )
        await updater.add_artifact(
            list(result.parts), artifact_id=result.artifact_id, name=result.name
        )
        await updater.complete()
        await self._push(
            context,
            Task(
                id=task_id,
                context_id=context_id,
                status=TaskStatus(
                    state=TaskState.TASK_STATE_COMPLETED, timestamp=_now()
                ),
                artifacts=[result],
            ),
        )

    async def _push(self, context: RequestContext, task: Task) -> None:
        """Send the finished task to A's notification URL, if the hand-off gave one."""
        config = context.configuration
        if config is None or not config.HasField("task_push_notification_config"):
            return
        push = config.task_push_notification_config
        if not push.url:
            return
        await self._wait_until_stored(context, task)
        await self._notifier.send(PushTarget(push.url, push.token), task)

    async def _wait_until_stored(self, context: RequestContext, task: Task) -> None:
        """Events are saved asynchronously; wait so `tasks/get` agrees with the push."""
        try:
            async with asyncio.timeout(STORE_WAIT_SECONDS):
                while True:
                    stored = await self._task_store.get(task.id, context.call_context)
                    if stored is not None and stored.status.state == task.status.state:
                        return
                    await asyncio.sleep(0.01)
        except TimeoutError:
            logger.warning("Task %s not yet stored as final; pushing anyway", task.id)

    async def _decide(self, request: RefundRequest) -> tuple[str, str]:
        limit = self._settings.refund_limit
        if request.amount > limit:
            return (
                "escalated",
                f"Amount {request.amount} is above the refund limit of {limit}.",
            )
        judgement = await with_retries(
            lambda: self._model.judge(
                message=request.message,
                order_id=request.order_id,
                amount=request.amount,
            ),
            retries=self._settings.retries,
            base_delay=self._settings.retry_base_delay,
        )
        return ("refunded" if judgement.valid else "escalated"), judgement.reason

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        # Decisions are quick and final; there is nothing to cancel.
        return None
