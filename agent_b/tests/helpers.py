"""Helpers for talking to agent B over A2A JSON-RPC in tests."""

import asyncio
from typing import Any

import httpx

from tests.conftest import handoff_request


async def send_handoff(client: httpx.AsyncClient, **kwargs: Any) -> dict[str, Any]:
    """Send a hand-off and return the immediate `Task` result."""
    response = await client.post("/", json=handoff_request(**kwargs))
    assert response.status_code == 200
    body = response.json()
    assert "error" not in body, body
    result: dict[str, Any] = body["result"]
    return result


async def get_task(client: httpx.AsyncClient, task_id: str) -> dict[str, Any]:
    response = await client.post(
        "/",
        json={
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tasks/get",
            "params": {"id": task_id},
        },
    )
    body = response.json()
    assert "error" not in body, body
    result: dict[str, Any] = body["result"]
    return result


async def wait_for_state(
    client: httpx.AsyncClient, task_id: str, states: set[str], timeout: float = 5.0
) -> dict[str, Any]:
    async with asyncio.timeout(timeout):
        while True:
            task = await get_task(client, task_id)
            if task["status"]["state"] in states:
                return task
            await asyncio.sleep(0.01)


def result_data(task: dict[str, Any]) -> dict[str, Any]:
    """The `{outcome, reply}` DataPart of a completed task's artifact."""
    parts = [p for a in task["artifacts"] for p in a["parts"] if p["kind"] == "data"]
    assert len(parts) == 1
    data: dict[str, Any] = parts[0]["data"]
    return data
