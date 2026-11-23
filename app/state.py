"""The shared state of one run (FP2 "Agent state") and its helper shapes."""

from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class SearchFilters(TypedDict, total=False):
    sender: str
    date_from: str
    date_to: str
    labels: list[str]


class EmailView(TypedDict, total=False):
    id: str
    sender: str
    subject: str
    date: str
    body: str
    truncated: bool
    attachments: list[dict]
    attachment_text: dict[str, str]
    full: bool


class Evidence(TypedDict):
    emails: dict[str, EmailView]
    notices: list[str]


class SubQueryGrade(TypedDict):
    answered: bool
    relevant_ids: list[str]
    missing: str


class AgentState(TypedDict, total=False):
    query: str
    sub_queries: list[str]
    pending: list[int]
    cursor: int
    filters: list[SearchFilters]
    messages: Annotated[list[AnyMessage], add_messages]
    rounds: int
    evidence: list[Evidence]
    grades: list[SubQueryGrade]
    revisions: int
    caps_hit: list[dict]
    final_answer: str
