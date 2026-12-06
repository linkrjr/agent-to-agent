import uuid
from typing import Any, Protocol

import httpx

from .models import Ticket


class AgentB(Protocol):
    """Strategy interface for the hand-off to agent B. Tests use a fake implementation."""

    async def hand_off(self, ticket: Ticket) -> str:
        """Create a refund task on B and return B's task id. Raises on any failure."""
        ...


class A2AAgentBClient:
    """Hands a refund ticket to agent B over A2A (v0.3 JSON-RPC `message/send`).

    The request is hand-rolled with httpx because B speaks the v0.3 wire format, which the
    1.x a2a-sdk client does not send by default. B answers at once with a "working" task and
    later pushes the result to `notification_url` carrying `token`.
    """

    def __init__(
        self,
        base_url: str,
        notification_url: str,
        token: str,
        httpx_client: httpx.AsyncClient | None = None,
        timeout_seconds: float = 30,
    ) -> None:
        self._base_url = base_url.rstrip("/") + "/"
        self._notification_url = notification_url
        self._token = token
        self._httpx_client = httpx_client
        self._timeout = timeout_seconds

    def _request(self, ticket: Ticket) -> dict[str, Any]:
        assert ticket.refund_amount is not None
        data = {
            "ticket_id": ticket.id,
            "message": ticket.message,
            "order_id": ticket.order_id,
            "amount": str(ticket.refund_amount),
        }
        return {
            "jsonrpc": "2.0",
            "id": str(uuid.uuid4()),
            "method": "message/send",
            "params": {
                "message": {
                    "kind": "message",
                    "role": "user",
                    "messageId": str(uuid.uuid4()),
                    "parts": [{"kind": "data", "data": data}],
                },
                "configuration": {
                    "blocking": False,
                    "pushNotificationConfig": {
                        "url": self._notification_url,
                        "token": self._token,
                    },
                },
            },
        }

    async def hand_off(self, ticket: Ticket) -> str:
        body = self._request(ticket)
        if self._httpx_client is not None:
            response = await self._httpx_client.post(self._base_url, json=body)
        else:
            async with httpx.AsyncClient(timeout=self._timeout) as http:
                response = await http.post(self._base_url, json=body)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or "error" in payload:
            raise RuntimeError(f"agent B rejected the hand-off: {payload!r}")
        result = payload.get("result")
        task_id = result.get("id") if isinstance(result, dict) else None
        if not isinstance(task_id, str) or not task_id:
            raise RuntimeError("agent B did not return a task")
        return task_id
