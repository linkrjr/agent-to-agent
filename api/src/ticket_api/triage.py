import logging

from .agent_b import AgentB
from .config import Settings
from .model import ChatModel
from .models import Category, Ticket, TicketState
from .retry import RetriesExhausted, with_retries
from .store import TicketStore

log = logging.getLogger(__name__)

CLASSIFY_SYSTEM = (
    "You classify customer support tickets. Answer with exactly one word, nothing else: "
    "'question' if the customer asks for information or help, "
    "'refund' if the customer wants their money back, "
    "'other' for anything else."
)
REPLY_SYSTEM = (
    "You are a friendly customer support agent. Write a short, helpful reply to the "
    "customer's question. Do not promise refunds or actions you cannot take."
)


def _ticket_text(ticket: Ticket) -> str:
    return f"Subject: {ticket.subject}\n\n{ticket.message}"


def parse_category(answer: str) -> Category:
    """Map the model's answer to a category; anything unrecognised counts as `other`."""
    cleaned = answer.strip().strip(".,!?:;\"'`*").strip().lower()
    try:
        return Category(cleaned)
    except ValueError:
        return Category.OTHER


class Triage:
    """Agent A: classifies a ticket, answers questions, escalates or hands refunds to B."""

    def __init__(
        self, store: TicketStore, model: ChatModel, agent_b: AgentB, settings: Settings
    ) -> None:
        self._store = store
        self._model = model
        self._agent_b = agent_b
        self._settings = settings

    async def run(self, ticket_id: str) -> None:
        """Triage one ticket. Never raises: unexpected errors fail the ticket."""
        try:
            await self._run(ticket_id)
        except Exception:
            log.exception("triage crashed for ticket %s", ticket_id)
            self._fail(ticket_id, "internal error during triage")

    async def _run(self, ticket_id: str) -> None:
        store = self._store
        if not store.transition(ticket_id, [TicketState.RECEIVED], TicketState.TRIAGING):
            return
        ticket = store.get(ticket_id)
        assert ticket is not None

        try:
            category = parse_category(
                await self._call_model(CLASSIFY_SYSTEM, _ticket_text(ticket), want_text=False)
            )
        except RetriesExhausted:
            self._fail(ticket_id, "triage model unavailable (classification)")
            return

        if category is Category.QUESTION:
            try:
                reply = await self._call_model(REPLY_SYSTEM, _ticket_text(ticket), want_text=True)
            except RetriesExhausted:
                self._fail(ticket_id, "triage model unavailable (writing reply)")
                return
            store.transition(
                ticket_id,
                [TicketState.TRIAGING],
                TicketState.RESOLVED,
                category=category.value,
                reply=reply.strip(),
            )
        elif category is Category.OTHER or ticket.refund_amount is None:
            store.transition(
                ticket_id, [TicketState.TRIAGING], TicketState.ESCALATED, category=category.value
            )
        else:
            await self._hand_off_to_b(ticket, category)

    async def _hand_off_to_b(self, ticket: Ticket, category: Category) -> None:
        try:
            b_task_id = await with_retries(
                lambda: self._agent_b.hand_off(ticket),
                base_delay=self._settings.retry_base_delay_seconds,
            )
        except RetriesExhausted:
            self._store.transition(
                ticket.id,
                [TicketState.TRIAGING],
                TicketState.FAILED,
                category=category.value,
                failure_reason="agent B unreachable",
            )
            return
        self._store.transition(
            ticket.id,
            [TicketState.TRIAGING],
            TicketState.AWAITING_REFUND,
            category=category.value,
            b_task_id=b_task_id,
        )

    async def _call_model(self, system: str, user: str, *, want_text: bool) -> str:
        async def attempt() -> str:
            answer = await self._model.complete(system, user)
            if want_text and not answer.strip():
                raise ValueError("model returned an empty reply")
            return answer

        return await with_retries(attempt, base_delay=self._settings.retry_base_delay_seconds)

    def _fail(self, ticket_id: str, reason: str) -> None:
        self._store.transition(
            ticket_id,
            [TicketState.RECEIVED, TicketState.TRIAGING, TicketState.AWAITING_REFUND],
            TicketState.FAILED,
            failure_reason=reason,
        )
