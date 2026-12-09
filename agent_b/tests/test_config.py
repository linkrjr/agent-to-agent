from decimal import Decimal

import pytest

from agent_b.config import Settings


def test_defaults() -> None:
    s = Settings.from_env({})

    assert s.ollama_base_url == "http://localhost:11434/v1"
    assert s.model_name == "llama3.2:3b"
    assert s.refund_limit == Decimal("100.00")
    assert s.database_path == "./agent_b.db"
    assert s.port == 8001
    assert s.public_url == "http://localhost:8001"


def test_reads_every_value_from_environment() -> None:
    s = Settings.from_env(
        {
            "OLLAMA_BASE_URL": "http://ollama:1234/v1",
            "MODEL_NAME": "qwen3:8b",
            "REFUND_LIMIT": "250.50",
            "DATABASE_PATH": "/tmp/x.db",
            "PORT": "9001",
            "PUBLIC_URL": "http://b:9001",
        }
    )

    assert s.ollama_base_url == "http://ollama:1234/v1"
    assert s.model_name == "qwen3:8b"
    assert s.refund_limit == Decimal("250.50")
    assert s.database_path == "/tmp/x.db"
    assert s.port == 9001
    assert s.public_url == "http://b:9001"


def test_invalid_refund_limit_is_rejected() -> None:
    with pytest.raises(ValueError, match="REFUND_LIMIT"):
        Settings.from_env({"REFUND_LIMIT": "lots"})
