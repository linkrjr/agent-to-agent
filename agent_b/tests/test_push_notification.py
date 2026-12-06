import asyncio
from typing import Any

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
    TaskState,
)
from a2a.utils.proto_utils import parse_lenient
from google.protobuf.json_format import ParseDict
from google.protobuf.struct_pb2 import Value

from agent_b.model import Judgement
from tests.conftest import (
    NOTIFICATION_URL,
    TOKEN,
    ClientFactory,
    FakeModel,
    FakeReceiver,
)
from tests.helpers import get_task, result_data, send_handoff, state_of, wait_for_state


def pushed_task(receiver: FakeReceiver, index: int = 0) -> dict[str, Any]:
    """The `Task` inside the pushed `StreamResponse` body."""
    body = receiver.bodies()[index]
    assert list(body) == ["task"]
    task: dict[str, Any] = body["task"]
    return task


async def test_completed_task_is_pushed_to_agent_a_with_the_token(
    client: httpx.AsyncClient, receiver: FakeReceiver
) -> None:
    task = await send_handoff(client, amount="25.00")

    await receiver.wait_for(1)

    request = receiver.requests[0]
    assert request.method == "POST"
    assert str(request.url) == NOTIFICATION_URL
    assert request.headers["X-A2A-Notification-Token"] == TOKEN
    assert request.headers["content-type"].startswith("application/json")
    pushed = pushed_task(receiver)
    assert pushed["id"] == task["id"]
    assert state_of(pushed) == "completed"
    data = result_data(pushed)
    assert data["outcome"] == "refunded"
    assert data["reply"]


async def test_pushed_task_matches_what_get_task_returns(
    client: httpx.AsyncClient, receiver: FakeReceiver
) -> None:
    task = await send_handoff(client)
    await receiver.wait_for(1)

    stored = await get_task(client, task["id"])

    assert state_of(stored) == "completed"
    assert result_data(stored) == result_data(pushed_task(receiver))


async def test_escalated_outcome_is_pushed_too(
    client: httpx.AsyncClient, receiver: FakeReceiver
) -> None:
    await send_handoff(client, amount="100.01")

    await receiver.wait_for(1)

    assert result_data(pushed_task(receiver))["outcome"] == "escalated"


async def test_push_is_retried_up_to_three_times_then_succeeds(
    client: httpx.AsyncClient, receiver: FakeReceiver
) -> None:
    # 404 is what A answers when the push beats its bookkeeping of B's task id.
    receiver.statuses = [404, 503, 502, 200]

    await send_handoff(client)
    await receiver.wait_for(4)

    assert len(receiver.requests) == 4
    assert len({r.headers["X-A2A-Notification-Token"] for r in receiver.requests}) == 1
    bodies = receiver.bodies()
    assert all(b == bodies[0] for b in bodies)


async def test_push_gives_up_after_four_attempts_and_task_stays_completed(
    client: httpx.AsyncClient, receiver: FakeReceiver
) -> None:
    receiver.statuses = [500] * 10

    task = await send_handoff(client)
    await receiver.wait_for(4)
    await wait_for_state(client, task["id"], {"completed"})

    # Give a stray fifth attempt a chance to show up; there must not be one.
    await asyncio.sleep(0.1)
    assert len(receiver.requests) == 4


async def test_failed_task_is_pushed_without_artifacts(
    client: httpx.AsyncClient, receiver: FakeReceiver, model: FakeModel
) -> None:
    model.script = [ConnectionError("ollama down")] * 10

    task = await send_handoff(client)
    await receiver.wait_for(1)

    pushed = pushed_task(receiver)
    assert pushed["id"] == task["id"]
    assert state_of(pushed) == "failed"
    assert pushed["status"]["message"]["parts"][0]["text"] == "refund model unavailable"
    assert not pushed.get("artifacts")


async def test_no_push_when_the_handoff_has_no_notification_config(
    client: httpx.AsyncClient, receiver: FakeReceiver
) -> None:
    task = await send_handoff(client, push=False)

    done = await wait_for_state(client, task["id"], {"completed"})

    assert result_data(done)["outcome"] == "refunded"
    assert receiver.requests == []


async def test_push_does_not_block_the_next_handoff_when_receiver_is_down(
    client: httpx.AsyncClient, receiver: FakeReceiver, model: FakeModel
) -> None:
    receiver.statuses = [500] * 4
    model.script = [Judgement(valid=True, reason="ok")] * 2

    first = await send_handoff(client, ticket_id="t1")
    second = await send_handoff(client, ticket_id="t2")

    await wait_for_state(client, first["id"], {"completed"})
    await wait_for_state(client, second["id"], {"completed"})


async def test_a2a_sdk_client_gets_working_task_and_a_push_it_can_parse(
    make_client: ClientFactory, receiver: FakeReceiver
) -> None:
    """Agent A's view: official a2a-sdk client in, official Task parser on the push."""
    payload = {
        "ticket_id": "t-sdk",
        "message": "The blender arrived broken.",
        "order_id": None,
        "amount": "12.50",
    }
    request = SendMessageRequest(
        message=Message(
            message_id="m-sdk",
            role=Role.ROLE_USER,
            parts=[Part(data=ParseDict(payload, Value()))],
        ),
        configuration=SendMessageConfiguration(
            return_immediately=True,
            task_push_notification_config=TaskPushNotificationConfig(
                url=NOTIFICATION_URL, token=TOKEN
            ),
        ),
    )

    async with make_client() as http:
        client = await create_client(
            "http://agent-b", ClientConfig(streaming=False, httpx_client=http)
        )
        task: Task | None = None
        async for event in client.send_message(request):
            if event.HasField("task"):
                task = event.task
        await client.close()

        assert task is not None
        assert task.status.state == TaskState.TASK_STATE_WORKING
        await receiver.wait_for(1)

    parsed = parse_lenient(pushed_task(receiver), Task())
    assert parsed.id == task.id
    assert parsed.status.state == TaskState.TASK_STATE_COMPLETED
