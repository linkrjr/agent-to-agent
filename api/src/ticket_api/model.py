from typing import Protocol

from openai import AsyncOpenAI


class ChatModel(Protocol):
    """Strategy interface for the language model. Tests use a fake implementation."""

    async def complete(self, system: str, user: str) -> str: ...


class OpenAIChatModel:
    """Chat model served through an OpenAI-compatible endpoint (local Ollama)."""

    def __init__(self, base_url: str, model_name: str) -> None:
        # max_retries=0: retrying (with backoff) is done by ticket_api.retry, not the SDK.
        self._client = AsyncOpenAI(base_url=base_url, api_key="ollama", max_retries=0, timeout=120)
        self._model = model_name

    async def complete(self, system: str, user: str) -> str:
        response = await self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0,
        )
        return response.choices[0].message.content or ""
