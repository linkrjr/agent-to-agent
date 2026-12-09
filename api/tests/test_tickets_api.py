from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ticket_api.app import create_app
from ticket_api.config import Settings

from .conftest import VALID_TICKET
from .fakes import FakeAgentB, FakeModel


def post(client: TestClient, **overrides: Any) -> Any:
    body = {**VALID_TICKET, **overrides}
    return client.post("/tickets", json=body)


def test_submit_valid_ticket_returns_202_with_id_and_received(client: TestClient) -> None:
    r = post(client)
    assert r.status_code == 202
    body = r.json()
    assert body["state"] == "received"
    assert isinstance(body["id"], str) and body["id"]


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"customer_email": "not-an-email"}, "customer_email"),
        ({"subject": ""}, "subject"),
        ({"subject": "x" * 201}, "subject"),
        ({"message": ""}, "message"),
        ({"message": "x" * 5001}, "message"),
        ({"order_id": "x" * 65}, "order_id"),
        ({"refund_amount": 0}, "refund_amount"),
        ({"refund_amount": -5}, "refund_amount"),
        ({"refund_amount": "10.123"}, "refund_amount"),
    ],
)
def test_submit_invalid_field_returns_422_with_per_field_error(
    client: TestClient, overrides: dict[str, Any], field: str
) -> None:
    r = post(client, **overrides)
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert [e["field"] for e in detail] == [field]
    assert detail[0]["message"]
    assert client.get("/tickets").json()["total"] == 0


@pytest.mark.parametrize("missing", ["customer_email", "subject", "message"])
def test_submit_missing_required_field_returns_422(client: TestClient, missing: str) -> None:
    body = {k: v for k, v in VALID_TICKET.items() if k != missing}
    r = client.post("/tickets", json=body)
    assert r.status_code == 422
    assert [e["field"] for e in r.json()["detail"]] == [missing]


def test_submit_boundary_values_accepted(client: TestClient) -> None:
    r = post(client, subject="x" * 200, message="x" * 5000, order_id="x" * 64, refund_amount="0.01")
    assert r.status_code == 202


def test_get_ticket_returns_all_fields(client: TestClient) -> None:
    ticket_id = post(client, order_id="A-1", refund_amount="25.50").json()["id"]
    r = client.get(f"/tickets/{ticket_id}")
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == ticket_id
    assert body["customer_email"] == "ana@example.com"
    assert body["subject"] == VALID_TICKET["subject"]
    assert body["message"] == VALID_TICKET["message"]
    assert body["order_id"] == "A-1"
    assert body["refund_amount"] == "25.50"
    # Triage has already run by the time the test client returns (fake model: "question").
    assert body["state"] == "resolved"
    assert body["category"] == "question"
    assert body["reply"] == "Here is your answer."
    assert body["failure_reason"] is None
    assert body["created_at"] and body["updated_at"]


def test_get_unknown_ticket_returns_404(client: TestClient) -> None:
    r = client.get("/tickets/does-not-exist")
    assert r.status_code == 404
    assert r.json()["detail"]


def test_list_empty_returns_empty_items_with_page_details(client: TestClient) -> None:
    r = client.get("/tickets")
    assert r.status_code == 200
    assert r.json() == {"items": [], "page": 1, "page_size": 20, "total": 0}


def test_list_is_newest_first_and_paginated(client: TestClient) -> None:
    ids = [post(client, subject=f"s{i}").json()["id"] for i in range(25)]
    first = client.get("/tickets").json()
    assert first["page_size"] == 20
    assert first["total"] == 25
    assert [t["id"] for t in first["items"]] == ids[::-1][:20]
    second = client.get("/tickets", params={"page": 2}).json()
    assert [t["id"] for t in second["items"]] == ids[::-1][20:]


def test_list_page_size_above_100_rejected(client: TestClient) -> None:
    assert client.get("/tickets", params={"page_size": 101}).status_code == 422
    assert client.get("/tickets", params={"page_size": 100}).status_code == 200


def test_list_unknown_state_rejected(client: TestClient) -> None:
    r = client.get("/tickets", params={"state": "bogus"})
    assert r.status_code == 422
    assert r.json()["detail"][0]["field"] == "state"


def test_list_filters_by_state(client: TestClient) -> None:
    post(client)
    assert client.get("/tickets", params={"state": "resolved"}).json()["total"] == 1
    assert client.get("/tickets", params={"state": "failed"}).json()["items"] == []


def test_tickets_survive_restart(settings: Settings) -> None:
    with TestClient(create_app(settings, model=FakeModel(), agent_b=FakeAgentB())) as c1:
        ticket_id = post(c1).json()["id"]
    with TestClient(create_app(settings, model=FakeModel(), agent_b=FakeAgentB())) as c2:
        r = c2.get(f"/tickets/{ticket_id}")
    assert r.status_code == 200
    assert Path(settings.database_path).exists()


def test_settings_read_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://ollama:1/v1")
    monkeypatch.setenv("MODEL_NAME", "m")
    monkeypatch.setenv("AGENT_B_URL", "http://b:2")
    monkeypatch.setenv("NOTIFICATION_URL", "http://a:3/n")
    monkeypatch.setenv("NOTIFICATION_TIMEOUT_SECONDS", "42")
    monkeypatch.setenv("SHARED_TOKEN", "secret")
    monkeypatch.setenv("DATABASE_PATH", "/tmp/x.db")
    monkeypatch.setenv("PORT", "9000")
    s = Settings.from_env()
    assert s.ollama_base_url == "http://ollama:1/v1"
    assert s.model_name == "m"
    assert s.agent_b_url == "http://b:2"
    assert s.notification_url == "http://a:3/n"
    assert s.notification_timeout_seconds == 42
    assert s.shared_token == "secret"
    assert s.database_path == "/tmp/x.db"
    assert s.port == 9000


def test_settings_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "OLLAMA_BASE_URL",
        "MODEL_NAME",
        "AGENT_B_URL",
        "NOTIFICATION_URL",
        "NOTIFICATION_TIMEOUT_SECONDS",
        "SHARED_TOKEN",
        "DATABASE_PATH",
        "PORT",
    ):
        monkeypatch.delenv(name, raising=False)
    s = Settings.from_env()
    assert s.ollama_base_url == "http://localhost:11434/v1"
    assert s.model_name == "llama3.2:3b"
    assert s.agent_b_url == "http://localhost:8001"
    assert s.notification_url == "http://localhost:8000/a2a/notifications"
    assert s.notification_timeout_seconds == 300
    assert s.database_path == "./api.db"
    assert s.port == 8000
    assert s.shared_token
