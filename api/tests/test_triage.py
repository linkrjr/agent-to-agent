from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ticket_api.retry import RetriesExhausted, with_retries

from .conftest import VALID_TICKET
from .fakes import FakeAgentB, FakeModel

MakeClient = Callable[..., TestClient]


def submit(client: TestClient, **overrides: Any) -> dict[str, Any]:
    r = client.post("/tickets", json={**VALID_TICKET, **overrides})
    assert r.status_code == 202
    got = client.get(f"/tickets/{r.json()['id']}")
    assert got.status_code == 200
    return dict(got.json())


def test_question_ticket_is_resolved_with_a_reply(make_client: MakeClient) -> None:
    model = FakeModel(classifications=["question"], replies=["Your order ships Monday."])
    agent_b = FakeAgentB()
    ticket = submit(make_client(model, agent_b), refund_amount="20.00")
    assert ticket["state"] == "resolved"
    assert ticket["category"] == "question"
    assert ticket["reply"] == "Your order ships Monday."
    assert ticket["failure_reason"] is None
    assert agent_b.calls == []


def test_other_ticket_is_escalated_without_reply_call(make_client: MakeClient) -> None:
    model = FakeModel(classifications=["other"])
    agent_b = FakeAgentB()
    ticket = submit(make_client(model, agent_b), refund_amount="20.00")
    assert ticket["state"] == "escalated"
    assert ticket["category"] == "other"
    assert model.reply_calls == 0
    assert agent_b.calls == []


def test_refund_without_amount_is_escalated(make_client: MakeClient) -> None:
    model = FakeModel(classifications=["refund"])
    agent_b = FakeAgentB()
    ticket = submit(make_client(model, agent_b))
    assert ticket["state"] == "escalated"
    assert ticket["category"] == "refund"
    assert agent_b.calls == []


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("Refund.", "refund"),
        ("  QUESTION\n", "question"),
        ("complaint", "other"),
        ("", "other"),
        ("I think this is a refund request", "other"),
    ],
)
def test_model_answer_is_normalised_and_unknown_counts_as_other(
    make_client: MakeClient, answer: str, expected: str
) -> None:
    ticket = submit(make_client(FakeModel(classifications=[answer])))
    assert ticket["category"] == expected


def test_ticket_is_triaging_while_model_classifies(make_client: MakeClient) -> None:
    seen: list[str] = []
    holder: dict[str, TestClient] = {}

    def spy(system: str, user: str) -> None:
        store = holder["c"].app.state.store  # type: ignore[attr-defined]
        items, _ = store.list(None, 1, 10)
        seen.extend(t.state.value for t in items)

    c = make_client(FakeModel(on_call=spy))
    holder["c"] = c
    submit(c)
    assert seen[0] == "triaging"


def test_classification_retried_then_succeeds(make_client: MakeClient) -> None:
    boom = RuntimeError("down")
    model = FakeModel(classifications=[boom, boom, boom, "question"])
    ticket = submit(make_client(model))
    assert model.classify_calls == 4
    assert ticket["state"] == "resolved"


def test_classification_fails_after_four_attempts(make_client: MakeClient) -> None:
    model = FakeModel(classifications=[RuntimeError("down")])
    ticket = submit(make_client(model))
    assert model.classify_calls == 4
    assert ticket["state"] == "failed"
    assert "triage model unavailable" in ticket["failure_reason"]
    assert ticket["reply"] is None


def test_reply_generation_retried_then_fails_with_reason(make_client: MakeClient) -> None:
    model = FakeModel(classifications=["question"], replies=[RuntimeError("down")])
    ticket = submit(make_client(model))
    assert model.reply_calls == 4
    assert ticket["state"] == "failed"
    assert "reply" in ticket["failure_reason"]


def test_empty_reply_counts_as_a_failed_attempt(make_client: MakeClient) -> None:
    model = FakeModel(classifications=["question"], replies=["  ", "A real reply."])
    ticket = submit(make_client(model))
    assert model.reply_calls == 2
    assert ticket["state"] == "resolved"
    assert ticket["reply"] == "A real reply."


async def test_with_retries_backs_off_exponentially_and_gives_up_after_four_attempts() -> None:
    delays: list[float] = []
    attempts = 0

    async def fake_sleep(d: float) -> None:
        delays.append(d)

    async def always_fails() -> None:
        nonlocal attempts
        attempts += 1
        raise RuntimeError("nope")

    with pytest.raises(RetriesExhausted):
        await with_retries(always_fails, base_delay=0.5, sleep=fake_sleep)
    assert attempts == 4
    assert delays == [0.5, 1.0, 2.0]


async def test_with_retries_returns_first_success() -> None:
    calls = 0

    async def flaky() -> str:
        nonlocal calls
        calls += 1
        if calls < 3:
            raise RuntimeError("x")
        return "ok"

    async def no_sleep(d: float) -> None:
        return None

    assert await with_retries(flaky, base_delay=1, sleep=no_sleep) == "ok"
    assert calls == 3
