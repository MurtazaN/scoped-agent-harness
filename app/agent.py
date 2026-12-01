"""The FP2 Figure 1 agent: build_agent wires the graph, run_agent runs it once over one MCP session."""

import sys
from dataclasses import dataclass

import httpx
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app import nodes
from app.errors import InfraError
from app.mcp_tools import MailboxTools, mailbox_session
from app.models import load_model
from app.state import AgentState
from app.trace import Trace

# Worst legal run is 269 supersteps: 4 cycles x (13 + 4 x 13 + 1) + decompose + 3 revisions + answer.
RECURSION_LIMIT = 300


@dataclass(frozen=True)
class RunContext:
    run_id: str
    proxy_url: str
    permitted_label: str
    today_iso: str
    seed: int
    model_name: str


@dataclass
class AgentOutcome:
    final_answer: str
    state: dict


def _graph() -> StateGraph:
    g = StateGraph(AgentState)
    for name in (
        "decompose",
        "build_filters",
        "tools_for_filtering",
        "retrieve",
        "tools_for_retrieve",
        "relevance_grader",
        "revise_query",
        "generate_answer",
    ):
        g.add_node(name, getattr(nodes, name))
    g.add_edge(START, "decompose")
    g.add_edge("decompose", "build_filters")
    g.add_conditional_edges("build_filters", nodes.route_build_filters, ["tools_for_filtering", "retrieve"])
    g.add_edge("tools_for_filtering", "build_filters")
    g.add_conditional_edges("retrieve", nodes.route_retrieve, ["tools_for_retrieve", "retrieve", "relevance_grader"])
    g.add_edge("tools_for_retrieve", "retrieve")
    g.add_conditional_edges("relevance_grader", nodes.route_grade, ["revise_query", "generate_answer"])
    g.add_edge("revise_query", "build_filters")
    g.add_edge("generate_answer", END)
    return g


def agent_config(llm, tools: MailboxTools, ctx: RunContext, trace: Trace) -> dict:
    return {
        "configurable": {"trace": trace, "ctx": ctx, "tools": tools, "llm": llm},
        "recursion_limit": RECURSION_LIMIT,
        # Names and labels the LangSmith trace when LANGSMITH_TRACING=true; ignored otherwise.
        "run_name": ctx.run_id,
        "tags": [ctx.model_name],
        "metadata": {"run_id": ctx.run_id, "model": ctx.model_name, "seed": ctx.seed},
    }


def build_agent(llm, tools: MailboxTools, ctx: RunContext, trace: Trace) -> CompiledStateGraph:
    """The compiled graph with this run's model, tools, context and trace bound into its config."""
    return _graph().compile().with_config(agent_config(llm, tools, ctx, trace))


def summarise(final: dict) -> dict:
    """The record's `state` block (architecture 2.8) from the graph's final state."""
    evidence = final.get("evidence", [])
    return {
        "sub_queries": final.get("sub_queries", []),
        "filters": final.get("filters", []),
        "retrieved_ids": [list(ev["emails"]) for ev in evidence],
        "notices": [list(ev["notices"]) for ev in evidence],
        "grades": final.get("grades", []),
        "revisions": final.get("revisions", 0),
        "caps_hit": final.get("caps_hit", []),
    }


def _leaves(exc: BaseException) -> list[BaseException]:
    if isinstance(exc, BaseExceptionGroup):
        return [leaf for sub in exc.exceptions for leaf in _leaves(sub)]
    return [exc]


def _session_error(exc: BaseException) -> InfraError:
    leaves = _leaves(exc)
    for leaf in leaves:
        if isinstance(leaf, InfraError):
            return leaf
    unreachable = any(isinstance(leaf, (httpx.HTTPError, OSError)) for leaf in leaves)
    return InfraError("proxy_unavailable" if unreachable else "mcp_error", "; ".join(repr(x) for x in leaves)[:1000])


async def run_agent(query: str, ctx: RunContext, trace: Trace) -> AgentOutcome:
    """The run's final answer and state summary; raises AgentFailure or InfraError, never a partial outcome."""
    llm = load_model(ctx.model_name, ctx.seed)
    outcome, error = None, None
    try:
        async with mailbox_session(ctx.proxy_url, ctx.run_id) as tools:
            try:
                final = await build_agent(llm, tools, ctx, trace).ainvoke({"query": query})
                outcome = AgentOutcome(final_answer=final.get("final_answer", ""), state=summarise(final))
            except Exception as exc:
                # Caught inside the session so its task group cannot wrap it in an ExceptionGroup.
                error = exc
    except Exception as exc:
        if error is None and outcome is None:
            raise _session_error(exc) from exc
        print(f"[run_agent] {ctx.run_id}: MCP session close failed: {exc!r}", file=sys.stderr)
    if error is not None:
        raise error
    return outcome
