"""The real model strategy, exercised against a fake OpenAI-compatible endpoint."""

import json
from decimal import Decimal

import httpx2
import pytest

from agent_b.model import OpenAIRefundModel, parse_judgement


def completion(text: str) -> dict[str, object]:
    return {
        "id": "c1",
        "object": "chat.completion",
        "created": 0,
        "model": "llama3.2:3b",
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": text},
            }
        ],
    }


@pytest.mark.parametrize(
    ("text", "valid"),
    [
        ("VALID\nItem arrived broken.", True),
        ("Valid.\nDamaged item.", True),
        ("VALID The customer describes a clear defect.", True),  # one-line answer
        ("**VALID**: The headphones do not turn on.", True),
        ("VALID. Item damaged.", True),
        ("INVALID\nNo reason given.", False),
        ("INVALID The customer gives no reason.", False),
        ("I think this is valid", False),  # not in the required format -> not valid
        ("", False),
        ("...", False),
    ],
)
def test_parse_judgement(text: str, valid: bool) -> None:
    assert parse_judgement(text).valid is valid


@pytest.mark.parametrize(
    "text",
    [
        "VALID The customer provides a clear description.",
        "**VALID**: The customer provides a clear description.",
        "VALID\nThe customer provides\na clear description.",
    ],
)
def test_parse_judgement_reason_is_the_rest_of_the_answer(text: str) -> None:
    assert parse_judgement(text).reason == "The customer provides a clear description."


def test_parse_judgement_keeps_the_explanation() -> None:
    assert parse_judgement("VALID\nItem arrived broken.").reason == (
        "Item arrived broken."
    )


async def test_openai_model_calls_ollama_compatible_endpoint() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=completion("VALID\nBlender arrived broken."))

    model = OpenAIRefundModel(
        "http://ollama.test/v1",
        "llama3.2:3b",
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )

    judgement = await model.judge(
        message="The blender arrived broken.", order_id="ORD-1", amount=Decimal("25.00")
    )

    assert judgement.valid is True
    assert judgement.reason == "Blender arrived broken."
    assert str(seen[0].url) == "http://ollama.test/v1/chat/completions"
    body = json.loads(seen[0].content)
    assert body["model"] == "llama3.2:3b"
    prompt = body["messages"][-1]["content"]
    assert "The blender arrived broken." in prompt
    assert "ORD-1" in prompt
    assert "25.00" in prompt
