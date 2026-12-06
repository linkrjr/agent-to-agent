import pytest

from agent_b.retry import with_retries


class Flaky:
    def __init__(self, failures: int) -> None:
        self.failures = failures
        self.calls = 0

    async def __call__(self) -> str:
        self.calls += 1
        if self.calls <= self.failures:
            raise ConnectionError(f"fail {self.calls}")
        return "ok"


async def test_backoff_doubles_between_attempts() -> None:
    delays: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        delays.append(seconds)

    flaky = Flaky(failures=3)
    result = await with_retries(flaky, retries=3, base_delay=0.5, sleep=fake_sleep)

    assert result == "ok"
    assert flaky.calls == 4
    assert delays == [0.5, 1.0, 2.0]


async def test_gives_up_after_first_attempt_plus_retries_and_raises_last_error() -> (
    None
):
    async def no_sleep(seconds: float) -> None:
        return None

    flaky = Flaky(failures=99)

    with pytest.raises(ConnectionError, match="fail 4"):
        await with_retries(flaky, retries=3, base_delay=0.0, sleep=no_sleep)

    assert flaky.calls == 4
