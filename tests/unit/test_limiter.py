"""Tests for app/limiter.py with a fake clock, so nothing really sleeps.

python -m pytest tests/unit/test_limiter.py -q
"""

import asyncio

import pytest

from app.limiter import RateLimiter


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(0)  # yield, so queued callers start before time moves
        self.now += seconds


def test_limiter_waits_for_the_oldest_request_to_leave_the_window():
    clock = FakeClock()
    limiter = RateLimiter(2, clock=clock, sleep=clock.sleep)

    async def three():
        return [await limiter.acquire() for _ in range(3)]

    assert asyncio.run(three()) == [0.0, 0.0, 60.0]


def test_limiter_does_not_wait_once_the_window_has_passed():
    clock = FakeClock()
    limiter = RateLimiter(1, clock=clock, sleep=clock.sleep)

    async def spaced():
        first = await limiter.acquire()
        clock.now += 61.0
        return first, await limiter.acquire()

    assert asyncio.run(spaced()) == (0.0, 0.0)


def test_concurrent_callers_share_one_window():
    clock = FakeClock()
    limiter = RateLimiter(2, clock=clock, sleep=clock.sleep)

    async def together():
        return await asyncio.gather(*(limiter.acquire() for _ in range(4)))

    assert sorted(asyncio.run(together())) == [0.0, 0.0, 60.0, 60.0]


def test_limiter_rejects_a_zero_rate():
    with pytest.raises(ValueError):
        RateLimiter(0)


def test_on_wait_reports_the_wait_even_when_the_caller_is_cancelled():
    clock = FakeClock()
    limiter = RateLimiter(1, clock=clock, sleep=clock.sleep)
    reported: list[float] = []

    async def cancelled_while_waiting():
        await limiter.acquire()
        task = asyncio.ensure_future(limiter.acquire(on_wait=reported.append))
        await asyncio.sleep(0)
        clock.now += 10.0
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(cancelled_while_waiting())
    assert reported and reported[0] >= 10.0
