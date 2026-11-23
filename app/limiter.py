"""Client-side limiter that keeps Gemini under the project's per-minute request cap."""

import asyncio
import time
from collections import deque
from collections.abc import Callable


class RateLimiter:
    """At most `rpm` requests in any 60-second window; share one instance across a batch."""

    def __init__(self, rpm: int, *, clock=time.monotonic, sleep=asyncio.sleep, window_s: float = 60.0) -> None:
        if rpm < 1:
            raise ValueError("rpm must be at least 1")
        self.rpm = rpm
        self.window_s = window_s
        self._clock = clock
        self._sleep = sleep
        self._stamps: deque[float] = deque()
        self._lock = asyncio.Lock()

    async def acquire(self, on_wait: Callable[[float], None] | None = None) -> float:
        """Seconds spent waiting, including time queued behind other callers; on_wait gets it even if cancelled."""
        start = self._clock()
        try:
            async with self._lock:
                while True:
                    now = self._clock()
                    while self._stamps and now - self._stamps[0] >= self.window_s:
                        self._stamps.popleft()
                    if len(self._stamps) < self.rpm:
                        self._stamps.append(now)
                        return round(now - start, 3)
                    await self._sleep(self.window_s - (now - self._stamps[0]))
        finally:
            if on_wait is not None:
                on_wait(round(self._clock() - start, 3))
