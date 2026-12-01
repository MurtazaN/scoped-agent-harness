"""Tests for app/utils.py retry on rate limits. No network; sleeps are faked.

python -m pytest tests/unit/test_utils.py -q
"""

import asyncio

import pytest
from google.genai import errors

from app import utils
from app.errors import InfraError
from app.trace import Trace


def gemini_429(quota_id: str, message: str = "Quota exceeded. Please retry in 37.2s.") -> errors.ClientError:
    body = {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": message,
                      "details": [{"violations": [{"quotaId": quota_id}]}, {"retryDelay": "37s"}]}}
    return errors.ClientError(429, body)


MINUTE = "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"
DAY = "GenerateRequestsPerDayPerProjectPerModel-FreeTier"


@pytest.fixture
def slept(monkeypatch):
    waits = []

    async def fake_sleep(s):
        waits.append(s)

    monkeypatch.setattr(utils.asyncio, "sleep", fake_sleep)
    return waits


def scripted(*items):
    items = list(items)

    async def fn(*args, **kwargs):
        item = items.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    return fn


def test_rate_limit_kind_tells_day_from_minute_and_ignores_other_errors():
    assert utils.rate_limit_kind(gemini_429(MINUTE)) == "minute"
    assert utils.rate_limit_kind(gemini_429(DAY)) == "day"
    assert utils.rate_limit_kind(RuntimeError("Error calling model (RESOURCE_EXHAUSTED): ... PerDay ...")) == "day"
    assert utils.rate_limit_kind(ValueError("used 14290 tokens")) is None


def test_retry_delay_uses_the_server_hint_else_the_backoff():
    assert utils.retry_delay(gemini_429(MINUTE), 0) == pytest.approx(38.2)
    assert utils.retry_delay(RuntimeError("RESOURCE_EXHAUSTED"), 0) == 15
    assert utils.retry_delay(RuntimeError("RESOURCE_EXHAUSTED"), 9) == 60


def test_minute_limit_is_waited_out_and_recorded(slept):
    trace = Trace()
    out = asyncio.run(utils.retry(scripted(gemini_429(MINUTE), gemini_429(MINUTE), "ok"), trace=trace))
    assert out == "ok"
    assert slept == [pytest.approx(38.2)] * 2
    assert trace.quota_wait_s == pytest.approx(76.4)


def test_daily_quota_raises_at_once(slept):
    with pytest.raises(InfraError) as info:
        asyncio.run(utils.retry(scripted(gemini_429(DAY))))
    assert info.value.code == "quota_exhausted" and slept == []


def test_still_limited_after_every_try_is_rate_limit_with_no_trailing_sleep(slept):
    fn = scripted(*[gemini_429(MINUTE)] * utils.RATE_TRIES)
    with pytest.raises(InfraError) as info:
        asyncio.run(utils.retry(fn))
    assert info.value.code == "rate_limit" and len(slept) == utils.RATE_TRIES - 1


def test_other_errors_pass_through_untouched(slept):
    with pytest.raises(KeyError):
        asyncio.run(utils.retry(scripted(KeyError("x"))))
    assert slept == []


def gemini_503() -> errors.ServerError:
    body = {"error": {"code": 503, "status": "UNAVAILABLE", "message": "This model is currently experiencing high demand."}}
    return errors.ServerError(503, body)


def test_overloaded_server_is_retried_on_the_backoff(slept):
    out = asyncio.run(utils.retry(scripted(gemini_503(), gemini_503(), "ok")))
    assert out == "ok" and slept == [15, 30]


def test_still_overloaded_after_every_try_is_provider_error(slept):
    with pytest.raises(InfraError) as info:
        asyncio.run(utils.retry(scripted(*[gemini_503()] * utils.RATE_TRIES)))
    assert info.value.code == "provider_error" and len(slept) == utils.RATE_TRIES - 1
