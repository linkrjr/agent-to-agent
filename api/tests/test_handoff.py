import json
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import httpx
from a2a.types.a2a_pb2 import (
    AgentCapabilities,
    AgentCard,
    AgentInterface,
    SendMessageResponse,
    Task,
    TaskState,
    TaskStatus,
)
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from google.protobuf import json_format

from ticket_api.agent_b import A2AAgentBClient
from ticket_api.models import Ticket, TicketState

from .conftest import VALID_TICKET
from .fakes import FakeAgentB, FakeModel

MakeClient = Callable[..., TestClient]


def submit(client: TestClient, **overrides: Any) -> dict[str, Any]:
    r = client.post("/tickets", json={**VALID_TICKET, **overrides})
    assert r.status_code == 202
    return dict(client.get(f"/tickets/{r.json()['id']}").json())


def test_refund_with_amount_is_handed_to_b_and_awaits_refund(make_client: MakeClient) -> None:
    agent_b = FakeAgentB(["b-task-42"])
    c = make_client(FakeModel(classifications=["refund"]), agent_b)
    ticket = submit(c, order_id="ORD-7", refund_amount="49.90", message="Item arrived broken")
    assert ticket["state"] == "awaiting_refund"
    assert ticket["category"] == "refund"
    assert ticket["reply"] is None and ticket["failure_reason"] is None
    assert len(agent_b.calls) == 1
    sent = agent_b.calls[0]
    assert sent.id == ticket["id"]
    assert sent.message == "Item arrived broken"
    assert sent.order_id == "ORD-7"
    assert sent.refund_amount == Decimal("49.90")
    stored = c.app.state.store.get_by_b_task_id("b-task-42")  # type: ignore[attr-defined]
    assert stored is not None and stored.id == ticket["id"]


def test_call_to_b_is_retried_then_succeeds(make_client: MakeClient) -> None:
    boom = ConnectionError("b down")
    agent_b = FakeAgentB([boom, boom, boom, "b-task-1"])
    ticket = submit(make_client(FakeModel(classifications=["refund"]), agent_b), refund_amount="5")
    assert len(agent_b.calls) == 4
    assert ticket["state"] == "awaiting_refund"


def test_ticket_fails_after_four_failed_calls_to_b(make_client: MakeClient) -> None:
    agent_b = FakeAgentB([ConnectionError("b down")])
    ticket = submit(make_client(FakeModel(classifications=["refund"]), agent_b), refund_amount="5")
    assert len(agent_b.calls) == 4
    assert ticket["state"] == "failed"
    assert "agent B unreachable" in ticket["failure_reason"]
    assert ticket["category"] == "refund"


# --- the real A2A client, against a stand-in B served in-process --------------------------


def fake_b_app(received: list[dict[str, Any]], task_id: str = "b-task-9") -> FastAPI:
    app = FastAPI()
    card = AgentCard(
        name="fake-b",
        description="fake",
        version="1",
        capabilities=AgentCapabilities(push_notifications=True),
        supported_interfaces=[
            AgentInterface(url="http://b.test/", protocol_binding="JSONRPC", protocol_version="1.0")
        ],
        default_input_modes=["text/plain"],
        default_output_modes=["text/plain"],
    )

    @app.get("/.well-known/agent-card.json")
    def get_card() -> dict[str, Any]:
        return dict(json_format.MessageToDict(card))

    @app.post("/")
    async def rpc(request: Request) -> JSONResponse:
        body = json.loads(await request.body())
        received.append(body)
        task = Task(
            id=task_id, context_id="ctx", status=TaskStatus(state=TaskState.TASK_STATE_WORKING)
        )
        result = json_format.MessageToDict(SendMessageResponse(task=task))
        return JSONResponse({"jsonrpc": "2.0", "id": body["id"], "result": result})

    return app


def make_ticket() -> Ticket:
    return Ticket.model_validate(
        {
            "id": "t-1",
            "customer_email": "ana@example.com",
            "subject": "Broken",
            "message": "Item arrived broken",
            "order_id": "ORD-7",
            "refund_amount": Decimal("49.90"),
            "state": TicketState.TRIAGING,
            "category": "refund",
            "reply": None,
            "failure_reason": None,
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-01T00:00:00Z",
        }
    )


async def test_a2a_client_sends_handoff_message_and_returns_b_task_id() -> None:
    received: list[dict[str, Any]] = []
    transport = httpx.ASGITransport(app=fake_b_app(received))
    async with httpx.AsyncClient(transport=transport, base_url="http://b.test") as http:
        client = A2AAgentBClient(
            "http://b.test",
            notification_url="http://a.test/a2a/notifications",
            token="secret-token",
            httpx_client=http,
        )
        task_id = await client.hand_off(make_ticket())

    assert task_id == "b-task-9"
    rpc = received[0]
    assert rpc["method"] == "SendMessage"
    params = rpc["params"]
    config = params["configuration"]
    assert config["returnImmediately"] is True
    push = config["taskPushNotificationConfig"]
    assert push["url"] == "http://a.test/a2a/notifications"
    assert push["token"] == "secret-token"
    parts = params["message"]["parts"]
    data_parts = [p["data"] for p in parts if "data" in p]
    assert data_parts == [
        {
            "ticket_id": "t-1",
            "message": "Item arrived broken",
            "order_id": "ORD-7",
            "amount": "49.90",
        }
    ]
