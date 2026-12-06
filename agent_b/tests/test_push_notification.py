import httpx

from agent_b.model import Judgement
from tests.conftest import NOTIFICATION_URL, TOKEN, FakeModel, FakeReceiver
from tests.helpers import get_task, result_data, send_handoff, wait_for_state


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
    body = receiver.bodies()[0]
    assert body["kind"] == "task"
    assert body["id"] == task["id"]
    assert body["status"]["state"] == "completed"
    data = result_data(body)
    assert data["outcome"] == "refunded"
    assert data["reply"]


async def test_pushed_task_matches_what_tasks_get_returns(
    client: httpx.AsyncClient, receiver: FakeReceiver
) -> None:
    task = await send_handoff(client)
    await receiver.wait_for(1)

    stored = await get_task(client, task["id"])

    assert stored["status"]["state"] == "completed"
    assert result_data(stored) == result_data(receiver.bodies()[0])


async def test_escalated_outcome_is_pushed_too(
    client: httpx.AsyncClient, receiver: FakeReceiver, model: FakeModel
) -> None:
    await send_handoff(client, amount="100.01")

    await receiver.wait_for(1)

    assert result_data(receiver.bodies()[0])["outcome"] == "escalated"


async def test_push_is_retried_up_to_three_times_then_succeeds(
    client: httpx.AsyncClient, receiver: FakeReceiver
) -> None:
    receiver.statuses = [500, 503, 502, 200]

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
    import asyncio

    await asyncio.sleep(0.1)
    assert len(receiver.requests) == 4


async def test_failed_task_is_pushed_without_artifacts(
    client: httpx.AsyncClient, receiver: FakeReceiver, model: FakeModel
) -> None:
    model.script = [ConnectionError("ollama down")] * 10

    task = await send_handoff(client)
    await receiver.wait_for(1)

    body = receiver.bodies()[0]
    assert body["id"] == task["id"]
    assert body["status"]["state"] == "failed"
    assert body["status"]["message"]["parts"][0]["text"] == "refund model unavailable"
    assert not body.get("artifacts")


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
