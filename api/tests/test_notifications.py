import dataclasses
import time
from collections.abc import Callable
from typing import Any

import pytest
from a2a.types.a2a_pb2 import Artifact, Message, Part, Role, Task, TaskState, TaskStatus
from fastapi.testclient import TestClient
from google.protobuf.json_format import MessageToDict, ParseDict
from google.protobuf.struct_pb2 import Value

from ticket_api.app import create_app
from ticket_api.config import Settings

from .conftest import VALID_TICKET
from .fakes import FakeAgentB, FakeModel

MakeClient = Callable[..., TestClient]
TOKEN_HEADER = "X-A2A-Notification-Token"
TASK_ID = "b-task-1"


def task_json(
    state: TaskState = TaskState.TASK_STATE_COMPLETED,
    task_id: str = TASK_ID,
    result: dict[str, Any] | None = None,
    status_text: str | None = None,
) -> dict[str, Any]:
    """A Task as B's push sender serialises it (protobuf JSON)."""
    artifacts = []
    if result is not None:
        part = Part(data=ParseDict(result, Value()))
        artifacts.append(Artifact(artifact_id="a1", parts=[part]))
    status = TaskStatus(state=state)
    if status_text is not None:
        status.message.CopyFrom(
            Message(message_id="m1", role=Role.ROLE_AGENT, parts=[Part(text=status_text)])
        )
    task = Task(id=task_id, context_id="c1", status=status, artifacts=artifacts)
    return dict(MessageToDict(task))


def refunded(reply: str = "Your refund is on its way.") -> dict[str, Any]:
    return task_json(result={"outcome": "refunded", "reply": reply})


def notify(c: TestClient, body: dict[str, Any], token: str | None = "test-token") -> Any:
    headers = {} if token is None else {TOKEN_HEADER: token}
    return c.post("/a2a/notifications", json=body, headers=headers)


def awaiting_refund(make_client: MakeClient) -> tuple[TestClient, str]:
    c = make_client(FakeModel(classifications=["refund"]), FakeAgentB([TASK_ID]))
    r = c.post("/tickets", json={**VALID_TICKET, "refund_amount": "20.00"})
    ticket_id = str(r.json()["id"])
    assert c.get(f"/tickets/{ticket_id}").json()["state"] == "awaiting_refund"
    return c, ticket_id


def get(c: TestClient, ticket_id: str) -> dict[str, Any]:
    return dict(c.get(f"/tickets/{ticket_id}").json())


def test_completed_refunded_task_sets_ticket_refunded_with_reply(make_client: MakeClient) -> None:
    c, ticket_id = awaiting_refund(make_client)
    r = notify(c, refunded("Done, 20.00 refunded."))
    assert r.status_code == 200
    ticket = get(c, ticket_id)
    assert ticket["state"] == "refunded"
    assert ticket["reply"] == "Done, 20.00 refunded."
    assert ticket["failure_reason"] is None


def test_completed_escalated_task_sets_ticket_escalated_with_reply(
    make_client: MakeClient,
) -> None:
    c, ticket_id = awaiting_refund(make_client)
    body = task_json(result={"outcome": "escalated", "reply": "A person will review this."})
    assert notify(c, body).status_code == 200
    ticket = get(c, ticket_id)
    assert ticket["state"] == "escalated"
    assert ticket["reply"] == "A person will review this."


def test_stream_response_wrapper_is_accepted(make_client: MakeClient) -> None:
    c, ticket_id = awaiting_refund(make_client)
    assert notify(c, {"task": refunded()}).status_code == 200
    assert get(c, ticket_id)["state"] == "refunded"


@pytest.mark.parametrize("token", [None, "wrong", ""])
def test_missing_or_wrong_token_is_rejected_and_changes_nothing(
    make_client: MakeClient, token: str | None
) -> None:
    c, ticket_id = awaiting_refund(make_client)
    r = notify(c, refunded(), token=token)
    assert r.status_code == 401
    assert get(c, ticket_id)["state"] == "awaiting_refund"


def test_unknown_task_is_rejected_with_404_and_changes_nothing(make_client: MakeClient) -> None:
    c, ticket_id = awaiting_refund(make_client)
    r = notify(
        c, task_json(task_id="someone-elses-task", result={"outcome": "refunded", "reply": "x"})
    )
    assert r.status_code == 404
    assert get(c, ticket_id)["state"] == "awaiting_refund"


def test_bad_token_wins_over_unknown_task(make_client: MakeClient) -> None:
    c, _ = awaiting_refund(make_client)
    assert notify(c, task_json(task_id="nope"), token="wrong").status_code == 401


def test_malformed_body_is_a_client_error_and_changes_nothing(make_client: MakeClient) -> None:
    c, ticket_id = awaiting_refund(make_client)
    r = c.post("/a2a/notifications", content=b"not json", headers={TOKEN_HEADER: "test-token"})
    assert r.status_code == 400
    assert get(c, ticket_id)["state"] == "awaiting_refund"


@pytest.mark.parametrize("state", [TaskState.TASK_STATE_WORKING, TaskState.TASK_STATE_SUBMITTED])
def test_non_final_task_does_not_change_ticket(make_client: MakeClient, state: TaskState) -> None:
    c, ticket_id = awaiting_refund(make_client)
    assert notify(c, task_json(state=state)).status_code == 200
    assert get(c, ticket_id)["state"] == "awaiting_refund"


def test_status_update_event_does_not_change_ticket(make_client: MakeClient) -> None:
    c, ticket_id = awaiting_refund(make_client)
    event = {
        "statusUpdate": {
            "taskId": TASK_ID,
            "contextId": "c1",
            "status": {"state": "TASK_STATE_COMPLETED"},
        }
    }
    assert notify(c, event).status_code == 200
    assert get(c, ticket_id)["state"] == "awaiting_refund"


def test_failed_b_task_fails_the_ticket_with_the_status_text_as_reason(
    make_client: MakeClient,
) -> None:
    c, ticket_id = awaiting_refund(make_client)
    body = task_json(state=TaskState.TASK_STATE_FAILED, status_text="refund model unavailable")
    assert notify(c, body).status_code == 200
    ticket = get(c, ticket_id)
    assert ticket["state"] == "failed"
    assert ticket["failure_reason"] == "refund model unavailable"
    assert ticket["reply"] is None


def test_failed_b_task_wrapped_in_stream_response_is_handled(make_client: MakeClient) -> None:
    c, ticket_id = awaiting_refund(make_client)
    body = task_json(state=TaskState.TASK_STATE_FAILED, status_text="refund model unavailable")
    assert notify(c, {"task": body}).status_code == 200
    assert get(c, ticket_id)["failure_reason"] == "refund model unavailable"


@pytest.mark.parametrize(
    "state",
    [
        TaskState.TASK_STATE_FAILED,
        TaskState.TASK_STATE_REJECTED,
        TaskState.TASK_STATE_CANCELED,
    ],
)
def test_failed_task_without_text_uses_the_fallback_reason(
    make_client: MakeClient, state: TaskState
) -> None:
    c, ticket_id = awaiting_refund(make_client)
    assert (
        notify(
            c,
            task_json(
                state=state, status_text="ignored" if state != TaskState.TASK_STATE_FAILED else None
            ),
        ).status_code
        == 200
    )
    ticket = get(c, ticket_id)
    assert ticket["state"] == "failed"
    assert ticket["failure_reason"] == "agent B could not complete the task"


def test_failed_push_for_a_final_ticket_changes_nothing(make_client: MakeClient) -> None:
    c, ticket_id = awaiting_refund(make_client)
    notify(c, refunded("first"))
    body = task_json(state=TaskState.TASK_STATE_FAILED, status_text="refund model unavailable")
    assert notify(c, body).status_code == 200
    assert get(c, ticket_id)["state"] == "refunded"


def test_completed_task_without_a_usable_result_fails_the_ticket(
    make_client: MakeClient,
) -> None:
    c, ticket_id = awaiting_refund(make_client)
    assert notify(c, task_json(result={"outcome": "maybe", "reply": "?"})).status_code == 200
    ticket = get(c, ticket_id)
    assert ticket["state"] == "failed"
    assert "result" in ticket["failure_reason"]


def test_second_notification_never_changes_a_final_ticket(make_client: MakeClient) -> None:
    c, ticket_id = awaiting_refund(make_client)
    notify(c, refunded("first"))
    again = task_json(result={"outcome": "escalated", "reply": "second"})
    assert notify(c, again).status_code == 200
    ticket = get(c, ticket_id)
    assert ticket["state"] == "refunded"
    assert ticket["reply"] == "first"


# --- awaiting_refund timeout (AC16, AC17) --------------------------------------------------


def wait_for_state(c: TestClient, ticket_id: str, state: str, seconds: float = 3) -> dict[str, Any]:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        ticket = get(c, ticket_id)
        if ticket["state"] == state:
            return ticket
        time.sleep(0.01)
    return get(c, ticket_id)


def test_ticket_not_yet_timed_out_stays_awaiting_refund(make_client: MakeClient) -> None:
    c, ticket_id = awaiting_refund(make_client)  # default timeout: 300 s
    time.sleep(0.1)
    assert get(c, ticket_id)["state"] == "awaiting_refund"


def test_periodic_sweeper_fails_ticket_after_timeout(settings: Settings) -> None:
    fast = dataclasses.replace(
        settings, notification_timeout_seconds=0.2, sweep_interval_seconds=0.02
    )
    with TestClient(
        create_app(fast, model=FakeModel(classifications=["refund"]), agent_b=FakeAgentB([TASK_ID]))
    ) as c:
        r = c.post("/tickets", json={**VALID_TICKET, "refund_amount": "20.00"})
        ticket = wait_for_state(c, r.json()["id"], "failed")
    assert ticket["state"] == "failed"
    assert "did not respond within timeout" in ticket["failure_reason"]


def test_sweeper_runs_on_startup_so_timeouts_survive_a_restart(settings: Settings) -> None:
    with TestClient(
        create_app(
            settings, model=FakeModel(classifications=["refund"]), agent_b=FakeAgentB([TASK_ID])
        )
    ) as first:
        ticket_id = first.post("/tickets", json={**VALID_TICKET, "refund_amount": "20.00"}).json()[
            "id"
        ]
        assert get(first, ticket_id)["state"] == "awaiting_refund"

    expired = dataclasses.replace(settings, notification_timeout_seconds=0)
    with TestClient(create_app(expired, model=FakeModel(), agent_b=FakeAgentB())) as second:
        ticket = get(second, ticket_id)
        assert ticket["state"] == "failed"
        assert "did not respond within timeout" in ticket["failure_reason"]

        # AC17: a late notification does not revive the failed ticket.
        assert notify(second, refunded()).status_code == 200
        assert get(second, ticket_id)["state"] == "failed"
