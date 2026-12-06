"""The model strategy: judge whether a refund reason is valid.

`OpenAIRefundModel` talks to Ollama through its OpenAI-compatible endpoint.
Tests use a fake that implements the same `RefundModel` protocol.
"""

import re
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
    """The first word is the verdict; VALID means valid, anything else is not.

    The explanation is the rest of the answer, on the same line or the next ones.
    """
    match = re.match(r"\W*(\w+)\W*(.*)", text.strip(), re.DOTALL)
    verdict, rest = (match.group(1), match.group(2)) if match else ("", "")
    reason = " ".join(rest.split()) or "No explanation given."
    return Judgement(valid=verdict.upper() == "VALID", reason=reason)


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
