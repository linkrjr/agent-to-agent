from dataclasses import replace

import httpx

from agent_b.config import Settings
from tests.conftest import ClientFactory


async def test_agent_card_describes_refund_skill(client: httpx.AsyncClient) -> None:
    response = await client.get("/.well-known/agent-card.json")

    assert response.status_code == 200
    card = response.json()
    assert card["capabilities"]["pushNotifications"] is True
    skills = {s["id"]: s for s in card["skills"]}
    assert "refund" in skills
    assert skills["refund"]["description"]
    assert "limit" in skills["refund"]["description"].lower()


async def test_agent_card_advertises_public_url_from_settings(
    make_client: ClientFactory, settings: Settings
) -> None:
    custom = replace(settings, public_url="http://b.example:9999")
    async with make_client(custom) as c:
        card = (await c.get("/.well-known/agent-card.json")).json()

    assert card["supportedInterfaces"][0]["url"] == "http://b.example:9999"
