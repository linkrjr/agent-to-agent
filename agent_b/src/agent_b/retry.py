"""Retry with exponential backoff."""

import asyncio
from collections.abc import Awaitable, Callable


async def with_retries[T](
    fn: Callable[[], Awaitable[T]],
    *,
    retries: int,
    base_delay: float,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> T:
    """Call `fn`; on failure retry up to `retries` more times.

    The delay before retry n (1-based) is `base_delay * 2 ** (n - 1)`.
    The last error is raised once every attempt has failed.
    """
    attempt = 0
    while True:
        try:
            return await fn()
        except Exception:
            if attempt >= retries:
                raise
            await sleep(base_delay * 2**attempt)
            attempt += 1
