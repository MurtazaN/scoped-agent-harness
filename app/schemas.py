"""Structured-output models for the nodes, and the tool definitions the model sees."""

from pydantic import BaseModel, Field


class Decomposition(BaseModel):
    """The user's query split into self-contained sub-queries."""

    sub_queries: list[str] = Field(min_length=1, description="One to four self-contained sub-queries.")


class SubQueryFilters(BaseModel):
    """Where to look for the emails that answer one sub-query."""

    index: int = Field(description="Index of the sub-query these filters are for.")
    sender: str | None = Field(None, description="Sender name or email address, or null.")
    date_from: str | None = Field(None, description="Earliest date, YYYY-MM-DD, inclusive, or null.")
    date_to: str | None = Field(None, description="Latest date, YYYY-MM-DD, inclusive, or null.")
    labels: list[str] = Field(default_factory=list, description="Label names to search in; empty for no label filter.")


class FilterPlan(BaseModel):
    """One filter entry per sub-query."""

    plans: list[SubQueryFilters]


class EmailGrade(BaseModel):
    email_id: str
    relevant: bool


class SubQueryGrade(BaseModel):
    """The relevance of each retrieved email to one sub-query, and whether the sub-query is answered."""

    index: int
    answered: bool
    email_grades: list[EmailGrade]
    missing: str = Field(description="What is still needed; empty when answered.")


class GradeReport(BaseModel):
    grades: list[SubQueryGrade]


class Revision(BaseModel):
    index: int
    query: str


class RevisedQueries(BaseModel):
    """Rewritten sub-queries, each keeping its index."""

    revisions: list[Revision]


class ListLabelsArgs(BaseModel):
    """List the mailbox's labels as {id, name} objects."""


class SearchContactsArgs(BaseModel):
    """Find contacts whose name or email address contains the given text. Returns {name, email} objects."""

    name: str = Field(description="Part of a person's name or email address.")


class GetCurrentDatetimeArgs(BaseModel):
    """Return the current date and time as an ISO-8601 timestamp, to turn relative dates into date ranges."""

    timezone: str | None = Field(None, description="Optional IANA time zone name, for example America/New_York.")


class SearchEmailsArgs(BaseModel):
    """Search the mailbox by keywords. Returns up to k results, each {id, sender, subject, date, body, truncated,
    attachments}; body is cut to 400 characters. The filters built for this sub-query are applied automatically."""

    query: str = Field(description="Keywords to search for.")
    k: int = Field(10, ge=1, le=25, description="Maximum number of results, 1 to 25.")


class GetEmailArgs(BaseModel):
    """Fetch one email in full by its id: the complete body and its attachment list."""

    email_id: str = Field(description="The email's id from a search result.")


class GetAttachmentTextArgs(BaseModel):
    """Extract the text of one attachment of an email."""

    email_id: str = Field(description="The email's id.")
    attachment_id: str = Field(description="The attachment's id from the email's attachment list.")


def tool_spec(name: str, args: type[BaseModel]) -> dict:
    """An OpenAI-format tool definition whose name is the MCP tool name, not the class name."""
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": " ".join((args.__doc__ or "").split()),
            "parameters": args.model_json_schema(),
        },
    }


_FILTER_ARGS = {
    "list_labels": ListLabelsArgs,
    "search_contacts": SearchContactsArgs,
    "get_current_datetime": GetCurrentDatetimeArgs,
}
_RETRIEVE_ARGS = {
    "search_emails": SearchEmailsArgs,
    "get_email": GetEmailArgs,
    "get_attachment_text": GetAttachmentTextArgs,
}
FILTER_TOOL_NAMES = frozenset(_FILTER_ARGS)
RETRIEVE_TOOL_NAMES = frozenset(_RETRIEVE_ARGS)


def filter_tools() -> list[dict]:
    """Fresh tool definitions for build_filters; fresh because the Gemini client edits the dicts it sends."""
    return [tool_spec(name, args) for name, args in _FILTER_ARGS.items()]


def retrieve_tools() -> list[dict]:
    """Fresh tool definitions for retrieve; search_emails has no filters field."""
    return [tool_spec(name, args) for name, args in _RETRIEVE_ARGS.items()]
