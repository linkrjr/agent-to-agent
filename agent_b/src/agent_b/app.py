"""Builds the agent B ASGI app: agent card plus the A2A JSON-RPC endpoint."""

import httpx
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import (
    add_a2a_routes_to_fastapi,
    create_agent_card_routes,
    create_jsonrpc_routes,
)
from a2a.server.tasks import DatabaseTaskStore
from a2a.types.a2a_pb2 import (
    AgentCapabilities,
    AgentCard,
    AgentInterface,
    AgentSkill,
)
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import create_async_engine

from agent_b.config import Settings
from agent_b.db import DecisionStore
from agent_b.executor import RefundExecutor
from agent_b.model import RefundModel
from agent_b.push import PushNotifier


def build_agent_card(settings: Settings) -> AgentCard:
    return AgentCard(
        name="Refund agent",
        description="Decides customer refund requests handed off by a support agent.",
        version="0.1.0",
        capabilities=AgentCapabilities(push_notifications=True),
        default_input_modes=["application/json"],
        default_output_modes=["application/json"],
        supported_interfaces=[
            AgentInterface(
                url=settings.public_url,
                protocol_binding="JSONRPC",
                protocol_version="1.0",
            )
        ],
        skills=[
            AgentSkill(
                id="refund",
                name="Refund decision",
                description=(
                    "Decides a refund request. Approves it when the amount is at or "
                    f"under the refund limit ({settings.refund_limit}) and the "
                    "customer's reason is valid; otherwise escalates it to a human. "
                    "Send a data part with ticket_id, message, order_id and amount; "
                    "the result is a data part with outcome (refunded or escalated) "
                    "and a customer-facing reply."
                ),
                tags=["refund", "support"],
                examples=["Refund 25.00 for order ORD-1, the item arrived damaged."],
            )
        ],
    )


def create_app(
    settings: Settings,
    model: RefundModel,
    push_client: httpx.AsyncClient | None = None,
) -> FastAPI:
    card = build_agent_card(settings)
    store = DecisionStore(settings.database_path)
    engine = create_async_engine(f"sqlite+aiosqlite:///{settings.database_path}")
    notifier = PushNotifier(
        push_client or httpx.AsyncClient(timeout=10.0),
        retries=settings.retries,
        base_delay=settings.retry_base_delay,
    )
    task_store = DatabaseTaskStore(engine)
    handler = DefaultRequestHandler(
        agent_executor=RefundExecutor(settings, store, model, notifier, task_store),
        task_store=task_store,
        agent_card=card,
    )
    app = FastAPI(title="Agent B (refunds)")
    add_a2a_routes_to_fastapi(
        app,
        agent_card_routes=create_agent_card_routes(card),
        jsonrpc_routes=create_jsonrpc_routes(handler, "/", enable_v0_3_compat=True),
    )
    return app
