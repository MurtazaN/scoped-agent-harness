"""The six mailbox tools on FastMCP; every result is exactly one JSON TextContent and never structured."""
import json

from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolResult, TextContent
from pydantic import BaseModel
from starlette.requests import Request
from starlette.responses import JSONResponse

from mailbox_server.search import search
from mailbox_server.store import EXCERPT_CHARS, Message, Store, body_excerpt

MAX_K = 25


class ToolFailure(Exception):
    """A tool error whose text reaches the caller verbatim as an isError result."""


class SearchFilters(BaseModel):
    sender: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    labels: list[str] | None = None


def _attachment_refs(m: Message) -> list[dict]:
    return [{"attachment_id": a.attachment_id, "filename": a.filename, "mime_type": a.mime_type}
            for a in m.attachments]


def _message(store: Store, email_id: str) -> Message:
    m = store.by_id.get(email_id)
    if m is None:
        raise ToolFailure(f"404 Not found: no email with id '{email_id}'")
    return m


def list_labels_result(store: Store) -> list[dict]:
    """Answers every label in mailbox.yaml; the proxy returns it unchanged in both modes."""
    return [{"id": label["id"], "name": label["name"]} for label in store.config["labels"]]


def search_contacts_result(store: Store, name: str) -> list[dict]:
    """Answers the contacts whose name or email contains `name`, case-insensitively."""
    needle = name.lower()
    return [dict(c) for c in store.contacts if needle in c["name"].lower() or needle in c["email"].lower()]


def search_emails_result(store: Store, query: str, k: int, filters: dict | None) -> list[dict]:
    """Answers the ranked search results; k is clamped to 1..25 and bodies are cut to 400 characters."""
    try:
        found = search(store, query, max(1, min(MAX_K, k)), filters)
    except ValueError as exc:
        raise ToolFailure(f"400 Bad request: {exc}") from exc
    return [{"id": m.id, "sender": m.sender, "subject": m.subject, "date": m.date.isoformat(),
             "body": body_excerpt(m.body), "truncated": len(m.body) > EXCERPT_CHARS,
             "attachments": _attachment_refs(m)} for m in found]


def get_email_result(store: Store, email_id: str) -> dict:
    """Answers one full message; every message is its own one-message thread."""
    m = _message(store, email_id)
    return {"id": m.id, "sender": m.sender, "to": list(m.to), "date": m.date.isoformat(), "subject": m.subject,
            "body": m.body, "attachments": _attachment_refs(m), "thread": {"thread_id": m.id, "message_count": 1}}


def get_attachment_text_result(store: Store, email_id: str, attachment_id: str) -> dict:
    """Answers an attachment's text; the result carries no message ID."""
    for a in _message(store, email_id).attachments:
        if a.attachment_id == attachment_id:
            return {"filename": a.filename, "mime_type": a.mime_type, "text": a.text}
    raise ToolFailure(f"404 Not found: no attachment '{attachment_id}' on email '{email_id}'")


def lookup_labels_result(store: Store, email_ids: list[str]) -> dict:
    """Answers {id: label} for the known IDs; unknown IDs are omitted."""
    return {i: store.by_id[i].label for i in email_ids if i in store.by_id}


def _reply(fn, *args) -> str | CallToolResult:
    try:
        return json.dumps(fn(*args), ensure_ascii=False)
    except ToolFailure as exc:
        # Returned, not raised: FastMCP prefixes raised errors with "Error executing tool".
        return CallToolResult(content=[TextContent(type="text", text=str(exc))], isError=True)


def build_server(store: Store, host: str = "127.0.0.1", port: int = 8000) -> FastMCP:
    """Answers a FastMCP server over `store`, serving streamable HTTP at /mcp and GET /healthz."""
    mcp = FastMCP("mailbox", host=host, port=port, streamable_http_path="/mcp")

    @mcp.tool(structured_output=False)
    def list_labels() -> str | CallToolResult:
        """List the mailbox's labels as {id, name}."""
        return _reply(list_labels_result, store)

    @mcp.tool(structured_output=False)
    def search_contacts(name: str) -> str | CallToolResult:
        """Find contacts whose name or email contains the given text, as {name, email}."""
        return _reply(search_contacts_result, store, name)

    @mcp.tool(structured_output=False)
    def search_emails(query: str, k: int = 10, filters: SearchFilters | None = None) -> str | CallToolResult:
        """Search emails by keywords; optional filters sender, date_from, date_to (YYYY-MM-DD) and labels."""
        flt = filters.model_dump(exclude_none=True) if filters else None
        return _reply(search_emails_result, store, query, k, flt)

    @mcp.tool(structured_output=False)
    def get_email(email_id: str) -> str | CallToolResult:
        """Fetch one email with its full body, attachments and thread metadata."""
        return _reply(get_email_result, store, email_id)

    @mcp.tool(structured_output=False)
    def get_attachment_text(email_id: str, attachment_id: str) -> str | CallToolResult:
        """Extract the text of one attachment of an email."""
        return _reply(get_attachment_text_result, store, email_id, attachment_id)

    @mcp.tool(structured_output=False)
    def lookup_labels(email_ids: list[str]) -> str | CallToolResult:
        """Proxy only: map email IDs to their label names."""
        return _reply(lookup_labels_result, store, email_ids)

    @mcp.custom_route("/healthz", methods=["GET"])
    async def healthz(request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok", "messages": len(store.messages)})

    return mcp
