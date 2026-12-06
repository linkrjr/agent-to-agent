import uuid
from typing import Any, Protocol

import httpx
from a2a.client import ClientConfig, create_client
from a2a.types.a2a_pb2 import (
    Message,
    Part,
    Role,
    SendMessageConfiguration,
    SendMessageRequest,
    Task,
    TaskPushNotificationConfig,
)
from google.protobuf.json_format import ParseDict
from google.protobuf.struct_pb2 import Value

from .models import Ticket


class AgentB(Protocol):
    """Strategy interface for the hand-off to agent B. Tests use a fake implementation."""

    async def hand_off(self, ticket: Ticket) -> str:
        """Create a refund task on B and return B's task id. Raises on any failure."""
        ...


class A2AAgentBClient:
    """Hands a refund ticket to agent B over A2A (JSON-RPC) with a push-notification config."""

    def __init__(
        self,
        base_url: str,
        notification_url: str,
        token: str,
        httpx_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base_url = base_url
        self._notification_url = notification_url
        self._token = token
        self._httpx_client = httpx_client

    def _request(self, ticket: Ticket) -> SendMessageRequest:
        assert ticket.refund_amount is not None
        payload: dict[str, Any] = {
            "ticket_id": ticket.id,
            "message": ticket.message,
            "order_id": ticket.order_id,
            "amount": str(ticket.refund_amount),
        }
        return SendMessageRequest(
            message=Message(
                message_id=str(uuid.uuid4()),
                role=Role.ROLE_USER,
                parts=[Part(data=ParseDict(payload, Value()))],
            ),
            configuration=SendMessageConfiguration(
                # Ask B to answer at once with a "working" task; the result comes by push.
                return_immediately=True,
                task_push_notification_config=TaskPushNotificationConfig(
                    url=self._notification_url, token=self._token
                ),
            ),
        )

    async def hand_off(self, ticket: Ticket) -> str:
        config = ClientConfig(streaming=False, httpx_client=self._httpx_client)
        client = await create_client(self._base_url, config)
        task: Task | None = None
        try:
            async for event in client.send_message(self._request(ticket)):
                if event.HasField("task"):
                    task = event.task
        finally:
            await client.close()
        if task is None or not task.id:
            raise RuntimeError("agent B did not return a task")
        return task.id
