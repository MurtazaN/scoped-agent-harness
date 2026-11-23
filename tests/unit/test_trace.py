"""Tests for app/errors.py and app/trace.py.

python -m pytest tests/unit/test_trace.py -q
"""

import pytest

from app.errors import AgentFailure, InfraError
from app.trace import Trace, now_iso


def test_infra_error_carries_its_code_and_detail():
    err = InfraError("mcp_error", "connection reset")
    assert (err.code, err.detail, str(err)) == ("mcp_error", "connection reset", "mcp_error: connection reset")


def test_infra_error_rejects_unknown_codes():
    with pytest.raises(ValueError):
        InfraError("nope")


def test_quota_and_version_errors_do_not_count_toward_the_attempt_cap():
    assert InfraError("quota_exhausted").counts_toward_cap is False
    assert InfraError("version_mismatch").counts_toward_cap is False
    assert InfraError("provider_error").counts_toward_cap is True


def test_agent_failure_is_not_an_infra_error():
    assert not issubclass(AgentFailure, InfraError)


def test_trace_numbers_calls_and_sums_totals():
    trace = Trace()
    trace.add_llm_call(input_tokens=10, output_tokens=5, thinking_tokens=2, cost=0.0)
    trace.add_llm_call(input_tokens=1, output_tokens=1, thinking_tokens=None, cost=0.5)
    trace.add_tool_call(tool="list_labels", over_mcp=True)
    trace.add_tool_call(tool="get_current_datetime", over_mcp=False)
    trace.add_wait(3.0)
    trace.add_wait(-1.0)
    assert trace.totals() == {
        "input_tokens": 11,
        "output_tokens": 6,
        "thinking_tokens": 2,
        "total_tokens": 17,
        "cost": 0.5,
        "n_llm_calls": 2,
        "n_tool_calls": 2,
        "n_mcp_calls": 1,
    }
    assert [c["idx"] for c in trace.llm_calls] == [0, 1] and [t["idx"] for t in trace.tool_calls] == [0, 1]
    assert trace.quota_wait_s == 3.0


def test_trace_reports_null_thinking_when_no_call_split_it_out():
    trace = Trace()
    trace.add_llm_call(input_tokens=10, output_tokens=5, thinking_tokens=None, cost=0.0)
    assert trace.totals()["thinking_tokens"] is None


def test_trace_records_loop_caps():
    trace = Trace()
    trace.add_cap(node="retrieve", sub_query=0, rounds=6)
    assert trace.caps_hit == [{"node": "retrieve", "sub_query": 0, "rounds": 6}]


def test_now_iso_is_utc_with_milliseconds():
    stamp = now_iso()
    assert stamp.endswith("+00:00") and len(stamp.split("T")[1]) == len("12:00:00.000+00:00")
