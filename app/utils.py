"""Retry for model calls that hit a provider rate limit or a transient overload (Gemini, OpenAI-style APIs, Bedrock)."""

import asyncio
import re

from app.errors import InfraError

RATE_TRIES = 5
BACKOFF_S = (15, 30, 60, 60)
_DELAY = re.compile(r"(?:retry in |retryDelay\W+)(\d+(?:\.\d+)?)s")


def http_status(exc: BaseException) -> int | None:
    """The HTTP status of a provider error: openai's status_code, google-genai's code or botocore's response.
    Only integers count, because openai's `code` is the error's name, such as 'rate_limit_exceeded'."""
    for value in (getattr(exc, "status_code", None), getattr(exc, "code", None)):
        if isinstance(value, int):
            return value
    response = getattr(exc, "response", None)
    return response.get("ResponseMetadata", {}).get("HTTPStatusCode") if isinstance(response, dict) else None


def rate_limit_kind(exc: BaseException) -> str | None:
    """'day', 'minute' or None; Gemini marks a daily quota with 'PerDay' in its quotaId, Bedrock with "per day"."""
    text = str(exc)
    if http_status(exc) != 429 and "RESOURCE_EXHAUSTED" not in text:
        return None
    return "day" if "PerDay" in text or "per day" in text.lower() else "minute"


def is_overloaded(exc: BaseException) -> bool:
    """True for a provider's transient 503: Gemini's UNAVAILABLE ("high demand"), Bedrock's ServiceUnavailable."""
    return http_status(exc) == 503 or "503 UNAVAILABLE" in str(exc)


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
