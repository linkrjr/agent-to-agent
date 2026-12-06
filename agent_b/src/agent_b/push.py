"""Push notifications: POST the finished A2A task to agent A's notification URL."""

import logging
from dataclasses import dataclass
from typing import Any

import httpx
from a2a.types.a2a_pb2 import Task
from a2a.utils.proto_utils import to_stream_response
from google.protobuf.json_format import MessageToDict

from agent_b.retry import with_retries

logger = logging.getLogger(__name__)

TOKEN_HEADER = "X-A2A-Notification-Token"


@dataclass(frozen=True)
class PushTarget:
    url: str
    token: str


def task_to_json(task: Task) -> dict[str, Any]:
    """The body a2a-sdk's own push sender posts: a v1.0 `{"task": {...}}`."""
    body: dict[str, Any] = MessageToDict(to_stream_response(task))
    return body


class PushNotifier:
    def __init__(
        self, client: httpx.AsyncClient, *, retries: int, base_delay: float
    ) -> None:
        self._client = client
        self._retries = retries
        self._base_delay = base_delay

    async def send(self, target: PushTarget, task: Task) -> bool:
        """Deliver the task; retry on any error or non-2xx. Never raises."""
        payload = task_to_json(task)

        async def attempt() -> None:
            response = await self._client.post(
                target.url, json=payload, headers={TOKEN_HEADER: target.token}
            )
            response.raise_for_status()

        try:
            await with_retries(
                attempt, retries=self._retries, base_delay=self._base_delay
            )
        except Exception:
            logger.exception(
                "Giving up pushing task %s to %s after %d attempts",
                task.id,
                target.url,
                self._retries + 1,
            )
            return False
        return True
