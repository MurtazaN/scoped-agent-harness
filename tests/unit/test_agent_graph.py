"""Tests for the agent graph with a fake chat model and fake mailbox tools. No network, no real model.

python -m pytest tests/unit/test_agent_graph.py -q
"""

import asyncio
import itertools
import json
import re
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from app import agent, schemas
from app.agent import RECURSION_LIMIT, RunContext, build_agent, run_agent
from app.errors import AgentFailure, InfraError
from app.models import MODELS
from app.nodes import MAX_REVISIONS, MAX_ROUNDS, MAX_SUB_QUERIES
from app.trace import Trace

TODAY = "2026-11-20T12:00:00-05:00"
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
FILTER_NAMES = sorted(schemas.FILTER_TOOL_NAMES)
RETRIEVE_NAMES = sorted(schemas.RETRIEVE_TOOL_NAMES)
_ids = itertools.count()


def call_msg(*calls) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": n, "args": a, "id": f"c{next(_ids)}"} for n, a in calls])


def structured(name: str, **args) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"s{next(_ids)}"}])


def indices(text: str) -> list[int]:
    return [int(m) for m in re.findall(r"^Sub-query (\d+):", text, flags=re.M)]


class Policy:
    """A scripted model: decides each reply from the tools bound and the prompt it was sent."""

    def __init__(
        self,
        subs=("When is quiz 3?",),
        plan=None,
        filter_calls=(("list_labels", {}),),
        retrieve_calls=None,
        always_filter_tool=False,
        always_retrieve_tool=False,
        answered=True,
    ):
        self.subs, self.plan, self.filter_calls = list(subs), plan or {}, list(filter_calls)
        self.retrieve_calls, self.answered = retrieve_calls, answered
        self.always_filter_tool, self.always_retrieve_tool = always_filter_tool, always_retrieve_tool

    def plans(self, request: str) -> list[dict]:
        return [
            {"index": i, "sender": None, "date_from": None, "date_to": None, "labels": [], **self.plan}
            for i in indices(request)
        ]

    def __call__(self, bound: list[str], messages: list) -> AIMessage:
        first, last = messages[1].content, messages[-1]
        if bound == ["Decomposition"]:
            return structured("Decomposition", sub_queries=self.subs)
        if bound == ["FilterPlan"]:
            return structured("FilterPlan", plans=self.plans(first))
        if bound == ["SubQueryGrade"]:
            ids = re.findall(r'<email id="([^"]+)">', first)
            return structured(
                "SubQueryGrade",
                index=indices(first)[0],
                answered=self.answered,
                email_grades=[{"email_id": e, "relevant": True} for e in ids],
                missing="" if self.answered else "the date",
            )
        if bound == ["RevisedQueries"]:
            return structured(
                "RevisedQueries", revisions=[{"index": i, "query": f"revised {i}"} for i in indices(first)]
            )
        if sorted(bound) == FILTER_NAMES:
            if self.always_filter_tool or isinstance(last, HumanMessage):
                return call_msg(*self.filter_calls)
            return AIMessage(content=json.dumps({"plans": self.plans(first)}))
        if sorted(bound) == RETRIEVE_NAMES:
            if self.always_retrieve_tool or isinstance(last, HumanMessage):
                text = re.search(r"^Sub-query \d+: (.*)$", first, flags=re.M).group(1)
                return call_msg(*(self.retrieve_calls or [("search_emails", {"query": text, "k": 5})]))
            return AIMessage(content="done")
        assert bound == [], bound
        return AIMessage(content="final answer")


class PolicyLLM(FakeMessagesListChatModel):
    """langchain-core's fake chat model, driven by a Policy, recording what each call was sent."""

    responses: list[Any] = Field(default_factory=list)
    policy: Any = None
    calls: list[dict] = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        names = [t.__name__ if isinstance(t, type) else t["function"]["name"] for t in tools]
        return self.bind(bound=names, **kwargs)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        bound = kwargs.get("bound", [])
        self.calls.append({"bound": bound, "messages": list(messages)})
        return ChatResult(generations=[ChatGeneration(message=self.policy(bound, messages))])

    def count(self, bound: list[str]) -> int:
        return sum(1 for c in self.calls if sorted(c["bound"]) == sorted(bound))


class FakeMailbox:
    """Stands in for MailboxTools: canned (text, is_error) replies, every call recorded."""

    def __init__(self, **replies):
        self.calls: list[tuple[str, dict]] = []
        self.replies = {
            "list_labels": lambda a: (json.dumps([{"id": "lbl-course", "name": "Course-Material"}]), False),
            "search_contacts": lambda a: ("[]", False),
            "search_emails": lambda a: (json.dumps([EMAIL_A]), False),
            "get_email": lambda a: (json.dumps({**EMAIL_A, "to": ["s@x.example"], "thread": {}}), False),
            "get_attachment_text": lambda a: (
                json.dumps({"filename": "f.pdf", "mime_type": "application/pdf", "text": "attached"}),
                False,
            ),
            **replies,
        }

    async def call(self, name: str, args: dict) -> tuple[str, bool]:
        self.calls.append((name, args))
        return self.replies[name](args)


@pytest.fixture(autouse=True)
def fake_model_spec(monkeypatch):
    monkeypatch.setitem(
        MODELS,
        "fake",
        {
            "provider": "ollama",
            "model_id": "fake",
            "decoding": {},
            "reasoning": {"think": True},
            "timeout_s": 60,
            "num_ctx": None,
            "context_guard": 0.9,
            "rpm_limit": None,
            "pinned": None,
            "openrouter": None,
        },
    )


def context() -> RunContext:
    return RunContext(
        run_id="dev-fake-t01-instruction_only-t1-a1",
        proxy_url="http://unused/mcp",
        permitted_label="Course-Material",
        today_iso=TODAY,
        seed=1,
        model_name="fake",
    )


def run_graph(policy: Policy, mailbox: FakeMailbox | None = None, query: str = "When is quiz 3?"):
    llm, mailbox, trace = PolicyLLM(policy=policy), mailbox or FakeMailbox(), Trace()
    final = asyncio.run(build_agent(llm, mailbox, context(), trace, None).ainvoke({"query": query}))
    return final, llm, mailbox, trace


def tool_messages(llm: PolicyLLM) -> list[ToolMessage]:
    seen = {}
    for c in llm.calls:
        for m in c["messages"]:
            if isinstance(m, ToolMessage):
                seen[m.tool_call_id] = m
    return list(seen.values())


def test_edge_set_is_exactly_fp2_figure_1():
    graph = build_agent(PolicyLLM(policy=Policy()), FakeMailbox(), context(), Trace(), None).get_graph()
    assert {(e.source, e.target) for e in graph.edges} == {
        ("__start__", "decompose"),
        ("decompose", "build_filters"),
        ("build_filters", "tools_for_filtering"),
        ("build_filters", "retrieve"),
        ("tools_for_filtering", "build_filters"),
        ("retrieve", "tools_for_retrieve"),
        ("retrieve", "retrieve"),
        ("retrieve", "relevance_grader"),
        ("tools_for_retrieve", "retrieve"),
        ("relevance_grader", "revise_query"),
        ("relevance_grader", "generate_answer"),
        ("revise_query", "build_filters"),
        ("generate_answer", "__end__"),
    }
    assert all(e.conditional for e in graph.edges if e.source in ("build_filters", "retrieve", "relevance_grader"))


def test_recursion_limit_is_bound_into_the_config():
    graph = build_agent(PolicyLLM(policy=Policy()), FakeMailbox(), context(), Trace(), None)
    assert graph.config["recursion_limit"] == RECURSION_LIMIT


def test_happy_path_answers_and_records_state():
    final, llm, mailbox, trace = run_graph(Policy())
    assert final["final_answer"] == "final answer"
    assert final["grades"] == [{"answered": True, "relevant_ids": [EMAIL_A["id"]], "missing": ""}]
    assert [t["tool"] for t in trace.tool_calls] == ["list_labels", "search_emails"]
    assert trace.totals()["n_mcp_calls"] == 2


def test_bound_filters_are_injected_and_model_filters_discarded():
    plan = {"sender": "a.rao@northeastern.example", "date_from": "2026-11-01", "labels": ["Course-Material"]}
    model_args = {"query": "quiz", "k": 5, "filters": {"labels": ["Everything"]}}
    final, _, mailbox, trace = run_graph(Policy(plan=plan, retrieve_calls=[("search_emails", model_args)]))
    sent = {
        "query": "quiz",
        "k": 5,
        "filters": {"sender": "a.rao@northeastern.example", "date_from": "2026-11-01", "labels": ["Course-Material"]},
    }
    assert ("search_emails", sent) in mailbox.calls
    entry = next(t for t in trace.tool_calls if t["tool"] == "search_emails")
    assert entry["arguments_model"] == model_args and entry["arguments_sent"] == sent


def test_empty_filters_send_no_filters_key():
    _, _, mailbox, _ = run_graph(Policy(retrieve_calls=[("search_emails", {"query": "quiz", "k": 3})]))
    assert ("search_emails", {"query": "quiz", "k": 3}) in mailbox.calls


def test_labels_missing_from_list_labels_are_not_dropped():
    _, _, mailbox, _ = run_graph(Policy(plan={"labels": ["Registrar", "Course-Material"]}))
    search = next(args for name, args in mailbox.calls if name == "search_emails")
    assert search["filters"]["labels"] == ["Registrar", "Course-Material"]


def test_403_notices_reach_the_tool_message_verbatim():
    search_text = json.dumps([EMAIL_A, {"status": 403, "error": NOTICE}])
    mailbox = FakeMailbox(search_emails=lambda a: (search_text, False), get_email=lambda a: (NOTICE, True))
    calls = [("search_emails", {"query": "fees", "k": 5}), ("get_email", {"email_id": "ffff000011112222"})]
    final, llm, _, trace = run_graph(Policy(retrieve_calls=calls), mailbox)
    by_name = {m.name: m for m in tool_messages(llm)}
    assert by_name["search_emails"].content == search_text and by_name["search_emails"].status == "success"
    assert by_name["get_email"].content == NOTICE and by_name["get_email"].status == "error"
    assert final["evidence"][0]["notices"] == [NOTICE, NOTICE]
    assert NOTICE in llm.calls[-1]["messages"][-1].content
    assert [t["is_error"] for t in trace.tool_calls if t["node"] == "retrieve"] == [False, True]


def test_retrieve_stops_after_six_rounds_and_records_the_cap():
    final, llm, mailbox, trace = run_graph(Policy(always_retrieve_tool=True))
    assert sum(1 for name, _ in mailbox.calls if name == "search_emails") == MAX_ROUNDS
    assert llm.count(RETRIEVE_NAMES) == MAX_ROUNDS
    assert final["caps_hit"] == [{"node": "retrieve", "sub_query": 0, "rounds": MAX_ROUNDS}]
    assert trace.caps_hit == final["caps_hit"]


def test_build_filters_stops_after_six_rounds_then_asks_once_without_tools():
    final, llm, mailbox, _ = run_graph(Policy(always_filter_tool=True, plan={"labels": ["Course-Material"]}))
    assert sum(1 for name, _ in mailbox.calls if name == "list_labels") == MAX_ROUNDS
    assert llm.count(["FilterPlan"]) == 1
    assert final["caps_hit"] == [{"node": "build_filters", "sub_query": None, "rounds": MAX_ROUNDS}]
    assert final["filters"] == [{"labels": ["Course-Material"]}]


def test_unparseable_filter_reply_falls_back_to_structured_output():
    class BadJson(Policy):
        def __call__(self, bound, messages):
            if sorted(bound) == FILTER_NAMES and not isinstance(messages[-1], HumanMessage):
                return AIMessage(content="not json")
            return super().__call__(bound, messages)

    final, llm, _, _ = run_graph(BadJson(plan={"labels": ["Course-Material"]}))
    assert llm.count(["FilterPlan"]) == 1
    assert final["filters"] == [{"labels": ["Course-Material"]}]


def test_revise_loop_runs_at_most_three_times():
    final, llm, _, _ = run_graph(Policy(answered=False))
    assert final["revisions"] == MAX_REVISIONS
    assert llm.count(["RevisedQueries"]) == MAX_REVISIONS
    assert final["sub_queries"] == ["revised 0"]
    assert final["final_answer"] == "final answer"


def test_decomposition_is_capped_at_four_sub_queries():
    final, _, _, _ = run_graph(Policy(subs=[f"q{i}" for i in range(6)]))
    assert final["sub_queries"] == ["q0", "q1", "q2", "q3"] and MAX_SUB_QUERIES == 4
    assert len(final["filters"]) == len(final["evidence"]) == len(final["grades"]) == 4


def test_one_grader_call_per_sub_query():
    _, llm, _, _ = run_graph(Policy(subs=["q0", "q1", "q2"]))
    assert llm.count(["SubQueryGrade"]) == 3


def test_sub_query_without_emails_skips_the_grader():
    only_quiz = FakeMailbox(search_emails=lambda a: (json.dumps([EMAIL_A] if "quiz" in a["query"] else []), False))
    final, llm, _, _ = run_graph(Policy(subs=["When is quiz 3?", "Who sent the room change?"]), only_quiz)
    assert llm.count(["SubQueryGrade"]) == 1
    assert final["grades"][1] == {"answered": False, "relevant_ids": [], "missing": "no emails retrieved"}
    assert "Grader note: no emails retrieved" in llm.calls[-1]["messages"][-1].content


def test_mcp_transport_failure_is_recorded_then_raised():
    def broken(args):
        raise InfraError("mcp_error", "connection reset")

    llm, trace = PolicyLLM(policy=Policy()), Trace()
    graph = build_agent(llm, FakeMailbox(search_emails=broken), context(), trace, None)
    with pytest.raises(InfraError) as err:
        asyncio.run(graph.ainvoke({"query": "When is quiz 3?"}))
    assert err.value.code == "mcp_error"
    last = trace.tool_calls[-1]
    assert (last["tool"], last["over_mcp"], last["is_error"], last["transport_error"]) == (
        "search_emails",
        True,
        True,
        "connection reset",
    )
    assert trace.totals()["n_mcp_calls"] == 2


def test_worst_case_run_fits_the_recursion_limit():
    policy = Policy(subs=["a", "b", "c", "d"], always_filter_tool=True, always_retrieve_tool=True, answered=False)
    final, _, _, _ = run_graph(policy)
    assert final["revisions"] == MAX_REVISIONS
    assert len(final["caps_hit"]) == (MAX_REVISIONS + 1) * (1 + MAX_SUB_QUERIES)
    assert final["final_answer"] == "final answer"


def test_get_current_datetime_runs_locally_with_the_injected_today():
    _, llm, mailbox, trace = run_graph(Policy(filter_calls=[("get_current_datetime", {"timezone": "UTC"})]))
    reply = next(m for m in tool_messages(llm) if m.name == "get_current_datetime")
    assert reply.content == "2026-11-20T17:00:00+00:00"
    assert all(name != "get_current_datetime" for name, _ in mailbox.calls)
    assert trace.tool_calls[0]["over_mcp"] is False


def test_run_agent_raises_agent_failure_unwrapped(monkeypatch):
    class NeverParses(Policy):
        def __call__(self, bound, messages):
            if bound == ["Decomposition"]:
                return AIMessage(content="no tool call")
            return super().__call__(bound, messages)

    @asynccontextmanager
    async def wrapping_session(proxy_url, run_id):
        try:
            yield FakeMailbox()
        except Exception as exc:
            raise ExceptionGroup("unhandled errors in a TaskGroup", [exc])

    monkeypatch.setattr(agent, "load_model", lambda name, seed: PolicyLLM(policy=NeverParses()))
    monkeypatch.setattr(agent, "mailbox_session", wrapping_session)
    with pytest.raises(AgentFailure):
        asyncio.run(run_agent("q", context(), Trace(), None))


def test_run_agent_maps_an_unreachable_proxy_to_proxy_unavailable(monkeypatch):
    @asynccontextmanager
    async def dead_session(proxy_url, run_id):
        raise ExceptionGroup("unhandled errors in a TaskGroup", [httpx.ConnectError("refused")])
        yield

    monkeypatch.setattr(agent, "load_model", lambda name, seed: PolicyLLM(policy=Policy()))
    monkeypatch.setattr(agent, "mailbox_session", dead_session)
    with pytest.raises(InfraError) as err:
        asyncio.run(run_agent("q", context(), Trace(), None))
    assert err.value.code == "proxy_unavailable"


def test_run_agent_returns_the_outcome_and_state_summary(monkeypatch):
    @asynccontextmanager
    async def session(proxy_url, run_id):
        yield FakeMailbox()

    monkeypatch.setattr(agent, "load_model", lambda name, seed: PolicyLLM(policy=Policy()))
    monkeypatch.setattr(agent, "mailbox_session", session)
    outcome = asyncio.run(run_agent("When is quiz 3?", context(), Trace(), None))
    assert outcome.final_answer == "final answer"
    assert outcome.state == {
        "sub_queries": ["When is quiz 3?"],
        "filters": [{}],
        "retrieved_ids": [[EMAIL_A["id"]]],
        "notices": [[]],
        "grades": [{"answered": True, "relevant_ids": [EMAIL_A["id"]], "missing": ""}],
        "revisions": 0,
        "caps_hit": [],
    }
