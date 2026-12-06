"""Helpers for talking to agent B over A2A (v1.0 JSON-RPC) in tests."""

import asyncio
from typing import Any

import httpx

from tests.conftest import handoff_request

A2A_HEADERS = {"A2A-Version": "1.0"}


async def send_handoff(client: httpx.AsyncClient, **kwargs: Any) -> dict[str, Any]:
    """Send a hand-off and return the immediate `Task` result."""
    response = await client.post(
        "/", json=handoff_request(**kwargs), headers=A2A_HEADERS
    )
    assert response.status_code == 200
    body = response.json()
    assert "error" not in body, body
    task: dict[str, Any] = body["result"]["task"]
    return task


async def get_task(client: httpx.AsyncClient, task_id: str) -> dict[str, Any]:
    response = await client.post(
        "/",
        json={
            "jsonrpc": "2.0",
            "id": 2,
            "method": "GetTask",
            "params": {"id": task_id},
        },
        headers=A2A_HEADERS,
    )
    body = response.json()
    assert "error" not in body, body
    result: dict[str, Any] = body["result"]
    return result


def state_of(task: dict[str, Any]) -> str:
    """`TASK_STATE_COMPLETED` -> `completed`."""
    state: str = task["status"]["state"]
    return state.removeprefix("TASK_STATE_").lower()


async def wait_for_state(
    client: httpx.AsyncClient, task_id: str, states: set[str], timeout: float = 5.0
) -> dict[str, Any]:
    async with asyncio.timeout(timeout):
        while True:
            task = await get_task(client, task_id)
            if state_of(task) in states:
                return task
            await asyncio.sleep(0.01)


def result_data(task: dict[str, Any]) -> dict[str, Any]:
    """The `{outcome, reply}` data part of a completed task's artifact."""
    parts = [p for a in task["artifacts"] for p in a["parts"] if "data" in p]
    assert len(parts) == 1
    data: dict[str, Any] = parts[0]["data"]
    return data
