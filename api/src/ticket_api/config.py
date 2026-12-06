import os
from dataclasses import dataclass

DEV_SHARED_TOKEN = "dev-shared-token"


@dataclass(frozen=True)
class Settings:
    """Service configuration. Every field maps to an environment variable (see from_env)."""

    ollama_base_url: str = "http://localhost:11434/v1"
    model_name: str = "llama3.2:3b"
    agent_b_url: str = "http://localhost:8001"
    notification_url: str = "http://localhost:8000/a2a/notifications"
    notification_timeout_seconds: float = 300
    # Dev default so the sample starts with one command; set SHARED_TOKEN for anything real.
    shared_token: str = DEV_SHARED_TOKEN
    database_path: str = "./api.db"
    port: int = 8000
    # Not in the spec's variable list: tuning knobs so tests and demos run fast.
    retry_base_delay_seconds: float = 0.5
    sweep_interval_seconds: float = 30

    @classmethod
    def from_env(cls) -> "Settings":
        d = cls()
        env = os.environ
        return cls(
            ollama_base_url=env.get("OLLAMA_BASE_URL", d.ollama_base_url),
            model_name=env.get("MODEL_NAME", d.model_name),
            agent_b_url=env.get("AGENT_B_URL", d.agent_b_url),
            notification_url=env.get("NOTIFICATION_URL", d.notification_url),
            notification_timeout_seconds=float(
                env.get("NOTIFICATION_TIMEOUT_SECONDS", d.notification_timeout_seconds)
            ),
            shared_token=env.get("SHARED_TOKEN", d.shared_token),
            database_path=env.get("DATABASE_PATH", d.database_path),
            port=int(env.get("PORT", d.port)),
            retry_base_delay_seconds=float(
                env.get("RETRY_BASE_DELAY_SECONDS", d.retry_base_delay_seconds)
            ),
            sweep_interval_seconds=float(
                env.get("SWEEP_INTERVAL_SECONDS", d.sweep_interval_seconds)
            ),
        )
