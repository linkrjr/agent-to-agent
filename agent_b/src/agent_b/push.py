"""Push notifications: POST the finished A2A task to agent A's notification URL."""

import logging
from dataclasses import dataclass
from typing import Any

import httpx
from a2a.compat.v0_3.conversions import to_compat_task
from a2a.types.a2a_pb2 import Task

from agent_b.retry import with_retries

logger = logging.getLogger(__name__)

TOKEN_HEADER = "X-A2A-Notification-Token"


@dataclass(frozen=True)
class PushTarget:
    url: str
    token: str


def task_to_json(task: Task) -> dict[str, Any]:
    """The flat A2A `Task` JSON (v0.3 wire format, `state: "completed"` etc.)."""
    compat = to_compat_task(task)
    return compat.model_dump(mode="json", by_alias=True, exclude_none=True)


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
