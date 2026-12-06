"""The model strategy: judge whether a refund reason is valid.

`OpenAIRefundModel` talks to Ollama through its OpenAI-compatible endpoint.
Tests use a fake that implements the same `RefundModel` protocol.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

import httpx2
from openai import AsyncOpenAI

SYSTEM_PROMPT = (
    "You review customer refund requests for an online shop. Decide whether the "
    "customer gives a valid reason for a refund (for example: item damaged, "
    "defective, not delivered, wrong item, charged twice). A vague, abusive or "
    "unrelated message is not a valid reason. Answer on the first line with "
    "exactly VALID or INVALID, then one short sentence explaining why."
)


@dataclass(frozen=True)
class Judgement:
    valid: bool
    reason: str


class RefundModel(Protocol):
    async def judge(
        self, *, message: str, order_id: str | None, amount: Decimal
    ) -> Judgement: ...


def parse_judgement(text: str) -> Judgement:
    """First line VALID means valid; anything else counts as not valid."""
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    verdict = lines[0].upper().strip(".:*# ") if lines else ""
    reason = " ".join(lines[1:]) or "No explanation given."
    return Judgement(valid=verdict == "VALID", reason=reason)


class OpenAIRefundModel:
    def __init__(
        self,
        base_url: str,
        model_name: str,
        http_client: httpx2.AsyncClient | None = None,
    ) -> None:
        # Ollama ignores the API key but the SDK requires one.
        self._client = AsyncOpenAI(
            base_url=base_url, api_key="ollama", http_client=http_client, max_retries=0
        )
        self._model_name = model_name

    async def judge(
        self, *, message: str, order_id: str | None, amount: Decimal
    ) -> Judgement:
        completion = await self._client.chat.completions.create(
            model=self._model_name,
            temperature=0,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": (
                        f"Order: {order_id or 'not given'}\n"
                        f"Refund amount: {amount}\n"
                        f"Customer message: {message}"
                    ),
                },
            ],
        )
        return parse_judgement(completion.choices[0].message.content or "")
