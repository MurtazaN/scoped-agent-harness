"""Tests for app/state.py, app/schemas.py and app/local_tools.py.

python -m pytest tests/unit/test_schemas.py -q
"""

import pytest
from langchain_core.messages import HumanMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import ValidationError

from app import schemas
from app.local_tools import get_current_datetime
from app.state import AgentState

TODAY = "2026-11-20T12:00:00-05:00"


def test_model_visible_tools_carry_the_mcp_names():
    assert [t["function"]["name"] for t in schemas.filter_tools()] == [
        "list_labels",
        "search_contacts",
        "get_current_datetime",
    ]
    assert [t["function"]["name"] for t in schemas.retrieve_tools()] == [
        "search_emails",
        "get_email",
        "get_attachment_text",
    ]


def test_search_emails_schema_has_no_filters_field():
    params = schemas.retrieve_tools()[0]["function"]["parameters"]
    assert set(params["properties"]) == {"query", "k"} and params["required"] == ["query"]


def test_tool_descriptions_are_single_line_docstrings():
    for tool in schemas.filter_tools() + schemas.retrieve_tools():
        assert tool["function"]["description"] and "\n" not in tool["function"]["description"]


def test_decomposition_needs_at_least_one_sub_query():
    with pytest.raises(ValidationError):
        schemas.Decomposition(sub_queries=[])


def test_filter_plan_fields_default_to_empty():
    plan = schemas.FilterPlan.model_validate_json('{"plans": [{"index": 0}]}')
    assert plan.plans[0].model_dump() == {"index": 0, "sender": None, "date_from": None, "date_to": None, "labels": []}


def test_agent_state_declares_the_fp2_fields():
    assert set(AgentState.__annotations__) == {
        "query",
        "sub_queries",
        "pending",
        "cursor",
        "filters",
        "messages",
        "rounds",
        "evidence",
        "grades",
        "revisions",
        "caps_hit",
        "final_answer",
    }


def test_get_current_datetime_returns_the_injected_today():
    assert get_current_datetime(TODAY) == TODAY
    assert get_current_datetime(TODAY, "UTC") == "2026-11-20T17:00:00+00:00"


def test_get_current_datetime_rejects_an_unknown_zone():
    with pytest.raises(ValueError):
        get_current_datetime(TODAY, "Not/AZone")


def test_each_call_returns_fresh_tool_dicts(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    gemini = ChatGoogleGenerativeAI(model="gemini-3.5-flash-lite", max_retries=1)
    bound = gemini.bind_tools(schemas.filter_tools())
    gemini._prepare_request([HumanMessage("x")], tools=bound.kwargs["tools"])
    assert schemas.filter_tools()[0]["function"]["parameters"]["type"] == "object"
