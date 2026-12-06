from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, EmailStr, Field


class TicketState(StrEnum):
    RECEIVED = "received"
    TRIAGING = "triaging"
    AWAITING_REFUND = "awaiting_refund"
    RESOLVED = "resolved"
    REFUNDED = "refunded"
    ESCALATED = "escalated"
    FAILED = "failed"


FINAL_STATES = frozenset(
    {TicketState.RESOLVED, TicketState.REFUNDED, TicketState.ESCALATED, TicketState.FAILED}
)
NON_FINAL_STATES = frozenset(set(TicketState) - FINAL_STATES)


class Category(StrEnum):
    QUESTION = "question"
    REFUND = "refund"
    OTHER = "other"


class TicketIn(BaseModel):
    customer_email: EmailStr
    subject: str = Field(min_length=1, max_length=200)
    message: str = Field(min_length=1, max_length=5000)
    order_id: str | None = Field(default=None, max_length=64)
    # Serialized as a JSON string (e.g. "25.50") to keep exact decimals.
    refund_amount: Decimal | None = Field(default=None, gt=0, decimal_places=2)


class TicketCreated(BaseModel):
    id: str
    state: TicketState


class Ticket(BaseModel):
    id: str
    customer_email: str
    subject: str
    message: str
    order_id: str | None
    refund_amount: Decimal | None
    state: TicketState
    category: Category | None
    reply: str | None
    failure_reason: str | None
    created_at: datetime
    updated_at: datetime


class TicketPage(BaseModel):
    items: list[Ticket]
    page: int
    page_size: int
    total: int
