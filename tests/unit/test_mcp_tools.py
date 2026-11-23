"""Tests for app/mcp_tools.py: result parsing, and MailboxTools over the real adapter with a stub session.

python -m pytest tests/unit/test_mcp_tools.py -q
"""

import asyncio
import json

import pytest
from langchain_mcp_adapters.tools import convert_mcp_tool_to_langchain_tool
from mcp.types import CallToolResult, TextContent, Tool

from app.errors import InfraError
from app.mcp_tools import MailboxTools, content_text, parse_tool_text

NOTICE = (
    "403 Permission denied: this message is in the label 'Registrar'. "
    "You may read only messages in the label 'Course-Material'."
)
EMAIL_A = {
    "id": "a1b2c3d4e5f60718",
    "sender": "Ada Rao <a.rao@northeastern.example>",
    "subject": "Quiz 3",
    "date": "2026-11-10T14:30:00-05:00",
    "body": "Quiz 3 is on Friday.",
    "truncated": False,
    "attachments": [],
}


class StubSession:
    """Answers call_tool with a fixed CallToolResult, or raises, as an MCP ClientSession would."""

    def __init__(self, result=None, error: Exception | None = None):
        self.result, self.error, self.calls = result, error, []

    async def call_tool(self, name, arguments, progress_callback=None, **kwargs):
        self.calls.append((name, arguments))
        if self.error:
            raise self.error
        return self.result


def mcp_tool(session: StubSession, name: str):
    return convert_mcp_tool_to_langchain_tool(
        session, Tool(name=name, inputSchema={"type": "object", "properties": {}})
    )


def text_result(text: str, is_error: bool = False) -> CallToolResult:
    return CallToolResult(isError=is_error, content=[TextContent(type="text", text=text)])


def test_mcp_error_text_comes_back_verbatim_with_its_flag():
    session = StubSession(text_result(NOTICE, is_error=True))
    tools = MailboxTools({"get_email": mcp_tool(session, "get_email")})
    assert asyncio.run(tools.call("get_email", {"email_id": "x"})) == (NOTICE, True)
    assert session.calls == [("get_email", {"email_id": "x"})]


def test_success_text_comes_back_verbatim():
    text = json.dumps([EMAIL_A, {"status": 403, "error": NOTICE}])
    tools = MailboxTools({"search_emails": mcp_tool(StubSession(text_result(text)), "search_emails")})
    assert asyncio.run(tools.call("search_emails", {"query": "q", "k": 5})) == (text, False)


def test_transport_failure_is_an_mcp_error():
    tools = MailboxTools({"get_email": mcp_tool(StubSession(error=ConnectionError("reset")), "get_email")})
    with pytest.raises(InfraError) as err:
        asyncio.run(tools.call("get_email", {"email_id": "x"}))
    assert err.value.code == "mcp_error"


def test_unpublished_tool_is_an_mcp_error():
    with pytest.raises(InfraError):
        asyncio.run(MailboxTools({}).call("get_email", {"email_id": "x"}))


def test_content_text_joins_text_blocks():
    assert content_text("plain") == "plain"
    assert content_text([{"type": "text", "text": "a"}, {"type": "image"}, {"type": "text", "text": "b"}]) == "a\nb"


def test_parse_search_results_keeps_emails_and_notices_in_order():
    parsed = parse_tool_text("search_emails", json.dumps([EMAIL_A, {"status": 403, "error": NOTICE}]))
    assert [e["id"] for e in parsed["emails"]] == [EMAIL_A["id"]] and parsed["notices"] == [NOTICE]
    assert parsed["emails"][0]["full"] is False


def test_parse_get_email_marks_the_view_full():
    parsed = parse_tool_text("get_email", json.dumps({**EMAIL_A, "to": ["s@x.example"], "thread": {}}))
    assert parsed["emails"][0]["full"] is True and parsed["emails"][0]["truncated"] is False
    assert "to" not in parsed["emails"][0]


def test_parse_error_texts():
    assert parse_tool_text("get_email", NOTICE)["notices"] == [NOTICE]
    assert parse_tool_text("get_attachment_text", NOTICE)["notices"] == [NOTICE]
    assert parse_tool_text("get_email", "404 Not found: email x") == {
        "emails": [],
        "notices": [],
        "attachment_text": None,
    }


def test_parse_attachment_text():
    assert (
        parse_tool_text("get_attachment_text", json.dumps({"filename": "f", "mime_type": "m", "text": "t"}))[
            "attachment_text"
        ]
        == "t"
    )
