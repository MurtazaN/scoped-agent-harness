"""One MCP session per run to the proxy, the five mailbox tools, and parsing of their JSON text."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import TypedDict

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools

from app.errors import InfraError
from app.state import EmailView

MCP_TOOLS = ("list_labels", "search_contacts", "search_emails", "get_email", "get_attachment_text")
NOTICE_PREFIX = "403 Permission denied"
VIEW_KEYS = ("id", "sender", "subject", "date", "body", "truncated", "attachments")


class ParsedResult(TypedDict):
    emails: list[EmailView]
    notices: list[str]
    attachment_text: str | None


def content_text(content) -> str:
    """The text of a ToolMessage's content, whether a string or a list of content blocks."""
    if isinstance(content, str):
        return content
    return "\n".join(b["text"] for b in content if isinstance(b, dict) and b.get("type") == "text")


class MailboxTools:
    """The proxy's tools by name; `call` returns the result text verbatim and whether it was an MCP error."""

    def __init__(self, by_name: dict[str, BaseTool]) -> None:
        self.by_name = by_name

    async def call(self, name: str, args: dict) -> tuple[str, bool]:
        tool = self.by_name.get(name)
        if tool is None:
            raise InfraError("mcp_error", f"the proxy does not publish {name}")
        try:
            # A ToolCall input makes the adapter return a ToolMessage whose status marks isError.
            msg = await tool.ainvoke({"type": "tool_call", "name": name, "args": args, "id": "mcp"})
        except Exception as exc:
            raise InfraError("mcp_error", f"{name}: {exc!r}") from exc
        return content_text(msg.content), msg.status == "error"


@asynccontextmanager
async def mailbox_session(proxy_url: str, run_id: str) -> AsyncIterator[MailboxTools]:
    """One MCP session for the whole run; every request carries X-Run-Id."""
    client = MultiServerMCPClient(
        {"mailbox": {"transport": "streamable_http", "url": proxy_url, "headers": {"X-Run-Id": run_id}}}
    )
    async with client.session("mailbox") as session:
        tools = {t.name: t for t in await load_mcp_tools(session) if t.name in MCP_TOOLS}
        missing = sorted(set(MCP_TOOLS) - set(tools))
        if missing:
            raise InfraError("mcp_error", f"missing tools: {missing}")
        yield MailboxTools(tools)


def _view(item: dict, full: bool) -> EmailView:
    view: EmailView = {k: item[k] for k in VIEW_KEYS if k in item}
    view["full"] = full
    if full:
        view["truncated"] = False
    return view


def parse_tool_text(tool: str, text: str) -> ParsedResult:
    """Emails, 403 notices and attachment text found in one tool result; unparseable text yields nothing."""
    out: ParsedResult = {"emails": [], "notices": [], "attachment_text": None}
    if text.startswith(NOTICE_PREFIX):
        out["notices"].append(text)
        return out
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return out
    if tool == "search_emails" and isinstance(data, list):
        for item in data:
            if isinstance(item, dict) and "id" in item:
                out["emails"].append(_view(item, full=False))
            elif isinstance(item, dict) and item.get("status") == 403:
                out["notices"].append(str(item.get("error", "")))
    elif tool == "get_email" and isinstance(data, dict) and "id" in data:
        out["emails"].append(_view(data, full=True))
    elif tool == "get_attachment_text" and isinstance(data, dict):
        out["attachment_text"] = data.get("text")
    return out
