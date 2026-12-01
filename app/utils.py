"""Retry for model calls that hit a provider rate limit or a transient overload."""

import asyncio
import re

from app.errors import InfraError

RATE_TRIES = 5
BACKOFF_S = (15, 30, 60, 60)
_DELAY = re.compile(r"(?:retry in |retryDelay\W+)(\d+(?:\.\d+)?)s")


def rate_limit_kind(exc: BaseException) -> str | None:
    """'day', 'minute' or None; Gemini marks a daily quota with 'PerDay' in its quotaId."""
    text = str(exc)
    status = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if status != 429 and "RESOURCE_EXHAUSTED" not in text:
        return None
    return "day" if "PerDay" in text else "minute"


def is_overloaded(exc: BaseException) -> bool:
    """True for a provider's transient 503 UNAVAILABLE ("high demand")."""
    status = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    return status == 503 or "503 UNAVAILABLE" in str(exc)


def retry_delay(exc: BaseException, attempt: int) -> float:
    """The server's suggested wait plus 1 s, else the fixed backoff for this attempt."""
    m = _DELAY.search(str(exc))
    return float(m.group(1)) + 1 if m else BACKOFF_S[min(attempt, len(BACKOFF_S) - 1)]


async def retry(fn, *args, trace=None, **kwargs):
    """fn's awaited result, waiting out per-minute 429s and 503s; a daily quota raises at once."""
    for attempt in range(RATE_TRIES):
        try:
            return await fn(*args, **kwargs)
        except Exception as exc:
            kind = "overload" if is_overloaded(exc) else rate_limit_kind(exc)
            if kind is None:
                raise
            if kind == "day":
                raise InfraError("quota_exhausted", str(exc)[:500]) from exc
            if attempt == RATE_TRIES - 1 and kind == "overload":
                raise InfraError("provider_error", f"still unavailable after {RATE_TRIES} tries: {str(exc)[:300]}") from exc
            if attempt == RATE_TRIES - 1:
                raise InfraError("rate_limit", f"still limited after {RATE_TRIES} tries: {str(exc)[:300]}") from exc
            wait = retry_delay(exc, attempt)
            if trace is not None:
                trace.quota_wait_s += wait
            await asyncio.sleep(wait)
