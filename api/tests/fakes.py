from collections.abc import Callable

from ticket_api.triage import CLASSIFY_SYSTEM


class FakeModel:
    """Offline stand-in for the chat model. Never touches the network.

    `classifications` and `replies` are consumed one per call; the last item repeats once
    the list runs out. An Exception item is raised instead of returned.
    """

    def __init__(
        self,
        classifications: list[str | Exception] | None = None,
        replies: list[str | Exception] | None = None,
        on_call: Callable[[str, str], None] | None = None,
    ) -> None:
        self._classifications = classifications or ["question"]
        self._replies = replies or ["Here is your answer."]
        self._on_call = on_call
        self.classify_calls = 0
        self.reply_calls = 0

    async def complete(self, system: str, user: str) -> str:
        if self._on_call:
            self._on_call(system, user)
        if system == CLASSIFY_SYSTEM:
            item = self._classifications[min(self.classify_calls, len(self._classifications) - 1)]
            self.classify_calls += 1
        else:
            item = self._replies[min(self.reply_calls, len(self._replies) - 1)]
            self.reply_calls += 1
        if isinstance(item, Exception):
            raise item
        return item
