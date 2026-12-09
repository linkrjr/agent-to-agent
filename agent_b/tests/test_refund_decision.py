import asyncio
from dataclasses import replace
from decimal import Decimal

import httpx

from agent_b.config import Settings
from agent_b.db import DecisionStore
from agent_b.model import Judgement
from tests.conftest import ClientFactory, FakeModel
from tests.helpers import (
    A2A_HEADERS,
    get_task,
    result_data,
    send_handoff,
    state_of,
    wait_for_state,
)


async def test_handoff_is_acknowledged_as_working_before_the_decision(
    make_client: ClientFactory, model: FakeModel
) -> None:
    gate = model.gate = asyncio.Event()

    async with make_client() as client:
        task = await send_handoff(client)

        assert state_of(task) == "working"
        assert task["id"]
        assert "artifacts" not in task
        gate.set()
        done = await wait_for_state(client, task["id"], {"completed"})
        assert result_data(done)["outcome"] == "refunded"


async def test_amount_at_or_under_limit_with_valid_reason_is_refunded(
    client: httpx.AsyncClient, model: FakeModel
) -> None:
    task = await send_handoff(client, amount="25.00")

    done = await wait_for_state(client, task["id"], {"completed"})

    data = result_data(done)
    assert data["outcome"] == "refunded"
    assert data["reply"]
    assert len(model.calls) == 1
    assert model.calls[0]["message"] == "The blender arrived broken."
    assert model.calls[0]["order_id"] == "ORD-1"
    assert model.calls[0]["amount"] == Decimal("25.00")


async def test_amount_equal_to_limit_can_be_approved(
    client: httpx.AsyncClient,
) -> None:
    task = await send_handoff(client, amount="100.00")

    done = await wait_for_state(client, task["id"], {"completed"})

    assert result_data(done)["outcome"] == "refunded"


async def test_amount_above_limit_is_escalated_without_asking_the_model(
    client: httpx.AsyncClient, model: FakeModel
) -> None:
    task = await send_handoff(client, amount="100.01")

    done = await wait_for_state(client, task["id"], {"completed"})

    data = result_data(done)
    assert data["outcome"] == "escalated"
    assert data["reply"]
    assert model.calls == []


async def test_reason_judged_invalid_is_escalated(
    client: httpx.AsyncClient, model: FakeModel
) -> None:
    model.script = [Judgement(valid=False, reason="No actual problem described.")]

    task = await send_handoff(client, message="I just want free money.")

    done = await wait_for_state(client, task["id"], {"completed"})
    assert result_data(done)["outcome"] == "escalated"


async def test_refund_limit_is_configurable(
    make_client: ClientFactory, settings: Settings
) -> None:
    async with make_client(replace(settings, refund_limit=Decimal("10.00"))) as client:
        over = await send_handoff(client, amount="10.01")
        at = await send_handoff(client, amount="10.00")

        assert (
            result_data(await wait_for_state(client, over["id"], {"completed"}))[
                "outcome"
            ]
            == "escalated"
        )
        assert (
            result_data(await wait_for_state(client, at["id"], {"completed"}))[
                "outcome"
            ]
            == "refunded"
        )


async def test_every_decision_is_recorded_in_its_own_database(
    client: httpx.AsyncClient, model: FakeModel, settings: Settings
) -> None:
    model.script = [Judgement(valid=True, reason="Item arrived damaged.")]
    ok = await send_handoff(client, ticket_id="t-ok", amount="30.00")
    big = await send_handoff(client, ticket_id="t-big", amount="500.00")
    await wait_for_state(client, ok["id"], {"completed"})
    await wait_for_state(client, big["id"], {"completed"})

    decisions = {d.ticket_id: d for d in DecisionStore(settings.database_path).all()}

    assert decisions["t-ok"].outcome == "refunded"
    assert decisions["t-ok"].amount == Decimal("30.00")
    assert decisions["t-ok"].task_id == ok["id"]
    assert decisions["t-ok"].reason == "Item arrived damaged."
    assert decisions["t-big"].outcome == "escalated"
    assert decisions["t-big"].amount == Decimal("500.00")
    assert "limit" in (decisions["t-big"].reason or "").lower()


async def test_decisions_and_tasks_survive_a_restart(
    make_client: ClientFactory, settings: Settings
) -> None:
    async with make_client() as first:
        task = await send_handoff(first, ticket_id="t-restart")
        await wait_for_state(first, task["id"], {"completed"})

    async with make_client() as second:
        again = await get_task(second, task["id"])
        assert state_of(again) == "completed"
        assert result_data(again)["outcome"] == "refunded"
    stored = DecisionStore(settings.database_path).all()
    assert [d.ticket_id for d in stored] == ["t-restart"]


async def test_malformed_handoff_is_rejected_without_a_decision(
    client: httpx.AsyncClient, settings: Settings, model: FakeModel
) -> None:
    request = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "SendMessage",
        "params": {
            "message": {
                "role": "ROLE_USER",
                "messageId": "m-bad",
                "parts": [{"text": "please refund me"}],
            },
            "configuration": {"returnImmediately": True},
        },
    }

    response = await client.post("/", json=request, headers=A2A_HEADERS)

    task = response.json()["result"]["task"]
    failed = await wait_for_state(client, task["id"], {"failed"})
    assert state_of(failed) == "failed"
    assert model.calls == []
    assert DecisionStore(settings.database_path).all() == []
