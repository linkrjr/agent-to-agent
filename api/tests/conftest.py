from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ticket_api.app import create_app
from ticket_api.config import Settings


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(database_path=str(tmp_path / "api.db"), shared_token="test-token")


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as c:
        yield c


VALID_TICKET = {
    "customer_email": "ana@example.com",
    "subject": "Where is my order?",
    "message": "It has not arrived yet.",
}
