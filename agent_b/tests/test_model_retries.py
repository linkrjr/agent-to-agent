import httpx

from agent_b.config import Settings
from agent_b.db import DecisionStore
from agent_b.model import Judgement
from tests.conftest import FakeModel
from tests.helpers import result_data, send_handoff, wait_for_state


async def test_model_failure_is_retried_and_a_later_success_is_used(
    client: httpx.AsyncClient, model: FakeModel
) -> None:
    model.script = [
        ConnectionError("ollama down"),
        TimeoutError("slow"),
        ConnectionError("still down"),
        Judgement(valid=True, reason="Item arrived damaged."),
    ]

    task = await send_handoff(client)

    done = await wait_for_state(client, task["id"], {"completed"})
    assert result_data(done)["outcome"] == "refunded"
    assert len(model.calls) == 4  # first attempt + 3 retries


async def test_four_failed_attempts_fail_the_task_and_are_recorded(
    client: httpx.AsyncClient, model: FakeModel, settings: Settings
) -> None:
    model.script = [ConnectionError("ollama down")] * 10

    task = await send_handoff(client, ticket_id="t-down")

    failed = await wait_for_state(client, task["id"], {"failed"})
    assert len(model.calls) == 4
    assert "artifacts" not in failed or not failed["artifacts"]
    text = failed["status"]["message"]["parts"][0]["text"]
    assert text == "refund model unavailable"
    [decision] = DecisionStore(settings.database_path).all()
    assert decision.ticket_id == "t-down"
    assert decision.outcome == "failed"
    assert decision.reason == "refund model unavailable"


async def test_over_limit_refund_needs_no_model_so_a_dead_model_does_not_matter(
    client: httpx.AsyncClient, model: FakeModel
) -> None:
    model.script = [ConnectionError("ollama down")] * 10

    task = await send_handoff(client, amount="999.00")

    done = await wait_for_state(client, task["id"], {"completed"})
    assert result_data(done)["outcome"] == "escalated"
    assert model.calls == []
