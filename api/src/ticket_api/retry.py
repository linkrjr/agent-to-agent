import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar

T = TypeVar("T")

MAX_RETRIES = 3  # after the first attempt: 4 attempts in total


class RetriesExhausted(Exception):
    """All attempts failed. `__cause__` is the last error."""


async def with_retries(
    fn: Callable[[], Awaitable[T]],
    *,
    base_delay: float,
    retries: int = MAX_RETRIES,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> T:
    """Call `fn`; on any exception retry up to `retries` times, waiting base_delay * 2**n."""
    attempt = 0
    while True:
        try:
            return await fn()
        except Exception as exc:
            if attempt >= retries:
                raise RetriesExhausted(f"failed after {attempt + 1} attempts: {exc}") from exc
            await sleep(base_delay * 2**attempt)
            attempt += 1
