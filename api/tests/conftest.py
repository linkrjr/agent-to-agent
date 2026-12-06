from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ticket_api.app import create_app
from ticket_api.config import Settings

from .fakes import FakeModel

VALID_TICKET = {
    "customer_email": "ana@example.com",
    "subject": "Where is my order?",
    "message": "It has not arrived yet.",
}


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        database_path=str(tmp_path / "api.db"),
        shared_token="test-token",
        retry_base_delay_seconds=0,
        sweep_interval_seconds=3600,
    )


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings, model=FakeModel())) as c:
        yield c


@pytest.fixture
def make_client(settings: Settings) -> Iterator[Callable[[FakeModel], TestClient]]:
    """Build a client around a given fake model; clients are closed at teardown."""
    clients: list[TestClient] = []

    def factory(model: FakeModel) -> TestClient:
        c = TestClient(create_app(settings, model=model))
        c.__enter__()
        clients.append(c)
        return c

    yield factory
    for c in clients:
        c.__exit__(None, None, None)
