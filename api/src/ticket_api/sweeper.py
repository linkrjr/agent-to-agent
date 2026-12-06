import asyncio
import logging

from .store import TicketStore

log = logging.getLogger(__name__)

TIMEOUT_REASON = "agent B did not respond within timeout"


def sweep_once(store: TicketStore, timeout_seconds: float) -> int:
    """Fail every ticket that has been `awaiting_refund` longer than the timeout."""
    return store.fail_stale_awaiting(timeout_seconds, TIMEOUT_REASON)


async def run_sweeper(store: TicketStore, timeout_seconds: float, interval_seconds: float) -> None:
    """Sweep every `interval_seconds` until cancelled (the startup sweep is done by the caller)."""
    while True:
        await asyncio.sleep(interval_seconds)
        try:
            expired = sweep_once(store, timeout_seconds)
            if expired:
                log.info("failed %d ticket(s) after the agent B timeout", expired)
        except Exception:
            log.exception("timeout sweep failed")
