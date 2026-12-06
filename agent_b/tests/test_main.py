from pathlib import Path

import httpx

from agent_b.main import create_app_from_env


async def test_app_is_built_from_environment_variables(tmp_path: Path) -> None:
    app = create_app_from_env(
        {
            "DATABASE_PATH": f"{tmp_path}/b.db",
            "REFUND_LIMIT": "42.00",
            "PUBLIC_URL": "http://b.example:8001",
            "OLLAMA_BASE_URL": "http://ollama.invalid/v1",
        }
    )

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://b"
    ) as client:
        card = (await client.get("/.well-known/agent-card.json")).json()

    assert card["supportedInterfaces"][0]["url"] == "http://b.example:8001"
    assert "42.00" in card["skills"][0]["description"]
