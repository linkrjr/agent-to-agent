"""Shared fixtures: a fake model and a fake push receiver. Nothing here is online."""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest

from agent_b.app import create_app
from agent_b.config import Settings
from agent_b.model import Judgement


class FakeModel:
    """Scriptable RefundModel: each call pops the next outcome (Judgement or error)."""

    def __init__(self, script: list[Judgement | Exception] | None = None) -> None:
        self.script = script if script is not None else []
        self.default = Judgement(valid=True, reason="Item arrived damaged.")
        self.calls: list[dict[str, Any]] = []
        self.gate: asyncio.Event | None = None  # when set, judge waits for it

    async def judge(
        self, *, message: str, order_id: str | None, amount: Decimal
    ) -> Judgement:
        self.calls.append({"message": message, "order_id": order_id, "amount": amount})
        if self.gate is not None:
            await self.gate.wait()
        item = self.script.pop(0) if self.script else self.default
        if isinstance(item, Exception):
            raise item
        return item


@dataclass
class FakeReceiver:
    """Stands in for agent A's notification URL; records every push."""

    statuses: list[int] = field(default_factory=list)  # scripted response codes
    requests: list[httpx.Request] = field(default_factory=list)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        status = self.statuses.pop(0) if self.statuses else 200
        return httpx.Response(status)

    def bodies(self) -> list[dict[str, Any]]:
        return [json.loads(r.content) for r in self.requests]

    async def wait_for(self, count: int = 1, timeout: float = 5.0) -> None:
        async with asyncio.timeout(timeout):
            while len(self.requests) < count:
                await asyncio.sleep(0.01)


@pytest.fixture
def model() -> FakeModel:
    return FakeModel()


@pytest.fixture
def receiver() -> FakeReceiver:
    return FakeReceiver()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        database_path=str(tmp_path / "agent_b.db"),
        retry_base_delay=0.0,
    )


ClientFactory = Callable[..., httpx.AsyncClient]


@pytest.fixture
def make_client(
    settings: Settings, model: FakeModel, receiver: FakeReceiver
) -> ClientFactory:
    def _make(s: Settings | None = None) -> httpx.AsyncClient:
        push_client = httpx.AsyncClient(transport=httpx.MockTransport(receiver.handler))
        app = create_app(s or settings, model, push_client)
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://agent-b"
        )

    return _make


@pytest.fixture
async def client(make_client: ClientFactory) -> AsyncIterator[httpx.AsyncClient]:
    async with make_client() as c:
        yield c


NOTIFICATION_URL = "http://agent-a/a2a/notifications"
TOKEN = "shared-secret"


def handoff_request(
    *,
    ticket_id: str = "ticket-1",
    message: str = "The blender arrived broken.",
    order_id: str | None = "ORD-1",
    amount: str = "25.00",
    push: bool = True,
) -> dict[str, Any]:
    """A `message/send` JSON-RPC request in the wire format agent A sends."""
    params: dict[str, Any] = {
        "message": {
            "kind": "message",
            "role": "user",
            "messageId": str(uuid.uuid4()),
            "parts": [
                {
                    "kind": "data",
                    "data": {
                        "ticket_id": ticket_id,
                        "message": message,
                        "order_id": order_id,
                        "amount": amount,
                    },
                }
            ],
        },
        "configuration": {"blocking": False},
    }
    if push:
        params["configuration"]["pushNotificationConfig"] = {
            "url": NOTIFICATION_URL,
            "token": TOKEN,
        }
    return {"jsonrpc": "2.0", "id": 1, "method": "message/send", "params": params}
