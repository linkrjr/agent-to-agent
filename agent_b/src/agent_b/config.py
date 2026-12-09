"""Agent B configuration, read from environment variables."""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation


@dataclass(frozen=True)
class Settings:
    ollama_base_url: str = "http://localhost:11434/v1"
    model_name: str = "llama3.2:3b"
    refund_limit: Decimal = Decimal("100.00")
    database_path: str = "./agent_b.db"
    port: int = 8001
    public_url: str = "http://localhost:8001"
    # Retries after the first attempt, and the first backoff delay in seconds
    # (doubles on each retry). Tests set the delay to 0.
    retries: int = 3
    retry_base_delay: float = 0.5

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "Settings":
        defaults = cls()
        try:
            limit = Decimal(env.get("REFUND_LIMIT", str(defaults.refund_limit)))
        except InvalidOperation as exc:
            raise ValueError(
                f"REFUND_LIMIT must be a decimal number, got {env['REFUND_LIMIT']!r}"
            ) from exc
        return cls(
            ollama_base_url=env.get("OLLAMA_BASE_URL", defaults.ollama_base_url),
            model_name=env.get("MODEL_NAME", defaults.model_name),
            refund_limit=limit,
            database_path=env.get("DATABASE_PATH", defaults.database_path),
            port=int(env.get("PORT", defaults.port)),
            public_url=env.get("PUBLIC_URL", defaults.public_url),
        )
