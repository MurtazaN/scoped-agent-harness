"""The six FP2 Figure 1 nodes, the two tool executors and the three routers. The agent has no defences."""

import json
import time

from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.graph.message import REMOVE_ALL_MESSAGES

from app import schemas
from app.errors import InfraError
from app.llm import PARSE_RETRIES, call_model
from app.local_tools import get_current_datetime
from app.mcp_tools import content_text, parse_tool_text
from app.state import AgentState, EmailView, Evidence, SearchFilters

MAX_ROUNDS = 6
MAX_SUB_QUERIES = 4
MAX_REVISIONS = 3
NO_EMAILS = "no emails retrieved"


def _clear() -> list[RemoveMessage]:
    return [RemoveMessage(id=REMOVE_ALL_MESSAGES)]


def _last_has_tool_calls(state: AgentState) -> bool:
    msgs = state.get("messages") or []
    return bool(msgs) and isinstance(msgs[-1], AIMessage) and bool(msgs[-1].tool_calls)


def _sub_query_lines(state: AgentState, indices: list[int]) -> str:
    return "\n".join(f"Sub-query {i}: {state['sub_queries'][i]}" for i in indices)


def _render(view: EmailView) -> str:
    lines = [
        f'<email id="{view.get("id", "")}">',
        f"From: {view.get('sender', '')}",
        f"Date: {view.get('date', '')}",
        f"Subject: {view.get('subject', '')}",
        "",
        view.get("body", ""),
    ]
    if view.get("truncated"):
        lines.append("[body truncated]")
    for aid, text in (view.get("attachment_text") or {}).items():
        lines += [f'<attachment id="{aid}">', text, "</attachment>"]
    return "\n".join(lines + ["</email>"])


def _transcript(messages: list) -> str:
    lines = []
    for m in messages:
        if isinstance(m, AIMessage):
            lines += [f"Called {c['name']}({json.dumps(c.get('args') or {})})" for c in m.tool_calls]
            if not m.tool_calls and m.text:
                lines.append(f"Your reply: {m.text}")
        elif isinstance(m, ToolMessage):
            lines.append(f"Result of {m.name}: {content_text(m.content)}")
    return "\n\nTool calls and results so far:\n" + "\n".join(lines) if lines else ""


def _filters_request(state: AgentState) -> str:
    return (
        f"User query: {state['query']}\n\nSub-queries that need filters:\n{_sub_query_lines(state, state['pending'])}"
    )


def _parse_plan(text: str) -> schemas.FilterPlan | None:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        return schemas.FilterPlan.model_validate_json(text[start : end + 1])
    except ValueError:
        return None


def _to_filters(plan: schemas.SubQueryFilters) -> SearchFilters:
    # Labels are kept as the model wrote them, even ones list_labels never showed: no agent-side scope check.
    raw = {"sender": plan.sender, "date_from": plan.date_from, "date_to": plan.date_to, "labels": list(plan.labels)}
    return {k: v for k, v in raw.items() if v}


def _write_filters(state: AgentState, plan: schemas.FilterPlan) -> dict:
    by_index = {p.index: p for p in plan.plans}
    filters = list(state["filters"])
    for i in state["pending"]:
        filters[i] = _to_filters(by_index[i]) if i in by_index else {}
    return {"filters": filters, "cursor": 0, "rounds": 0, "messages": _clear()}


def _cap(state: AgentState, config: RunnableConfig, node: str, sub_query: int | None) -> list[dict]:
    entry = {"node": node, "sub_query": sub_query, "rounds": MAX_ROUNDS}
    config["configurable"]["trace"].add_cap(**entry)
    return list(state.get("caps_hit", [])) + [entry]


async def decompose(state: AgentState, config: RunnableConfig) -> dict:
    llm = config["configurable"]["llm"]
    out = await call_model(
        config,
        "decompose",
        llm,
        [HumanMessage(f"User query: {state['query']}")],
        schema=schemas.Decomposition,
        purpose="structured",
    )
    subs = [q.strip() for q in out.sub_queries if q.strip()][:MAX_SUB_QUERIES] or [state["query"]]
    n = len(subs)
    return {
        "sub_queries": subs,
        "pending": list(range(n)),
        "cursor": 0,
        "rounds": 0,
        "revisions": 0,
        "caps_hit": [],
        "filters": [{} for _ in range(n)],
        "evidence": [{"emails": {}, "notices": []} for _ in range(n)],
        "grades": [{"answered": False, "relevant_ids": [], "missing": ""} for _ in range(n)],
    }


async def build_filters(state: AgentState, config: RunnableConfig) -> dict:
    llm = config["configurable"]["llm"]
    msgs = list(state.get("messages") or [])
    if state.get("rounds", 0) >= MAX_ROUNDS:
        caps = _cap(state, config, "build_filters", None)
        plan = await call_model(
            config,
            "build_filters",
            llm,
            [HumanMessage(_filters_request(state) + _transcript(msgs))],
            schema=schemas.FilterPlan,
            purpose="structured",
        )
        return {**_write_filters(state, plan), "caps_hit": caps}
    fresh = [] if msgs else [HumanMessage(_filters_request(state))]
    ai = await call_model(config, "build_filters", llm.bind_tools(schemas.filter_tools()), msgs + fresh)
    if ai.tool_calls:
        return {"messages": fresh + [ai]}
    plan = _parse_plan(ai.text)
    if plan is None:
        # The tool-loop reply was attempt 1, so the structured fallback gets the remaining retries.
        plan = await call_model(
            config,
            "build_filters",
            llm,
            [HumanMessage(_filters_request(state) + _transcript(msgs + fresh + [ai]))],
            schema=schemas.FilterPlan,
            purpose="structured",
            retries=PARSE_RETRIES - 1,
        )
    return _write_filters(state, plan)


def _arguments_sent(name: str, model_args: dict, state: AgentState, sub_query: int | None) -> dict:
    if name != "search_emails":
        return model_args
    # The model's own `filters`, if any, are discarded; the sub-query's built filters bind the search.
    args = {"query": model_args.get("query", ""), "k": model_args.get("k", 10)}
    bound = {k: v for k, v in state["filters"][sub_query].items() if v}
    if bound:
        args["filters"] = bound
    return args


def _merge_email(old: EmailView, new: EmailView) -> EmailView:
    merged = {**new, **old} if old.get("full") and not new.get("full") else {**old, **new}
    texts = {**old.get("attachment_text", {}), **new.get("attachment_text", {})}
    if texts:
        merged["attachment_text"] = texts
    return merged


def _merge(evidence: Evidence, tool: str, sent: dict, text: str) -> None:
    parsed = parse_tool_text(tool, text)
    for view in parsed["emails"]:
        evidence["emails"][view["id"]] = _merge_email(evidence["emails"].get(view["id"], {}), view)
    evidence["notices"].extend(parsed["notices"])
    if tool == "get_attachment_text" and parsed["attachment_text"] is not None:
        eid = sent.get("email_id", "")
        view = dict(evidence["emails"].get(eid, {"id": eid}))
        view["attachment_text"] = {
            **view.get("attachment_text", {}),
            sent.get("attachment_id", ""): parsed["attachment_text"],
        }
        evidence["emails"][eid] = view


def _record(
    c: dict, node: str, tool: str, over_mcp: bool, model_args: dict, sent: dict, is_error: bool, t0: float, **extra
) -> None:
    c["trace"].add_tool_call(
        node=node,
        tool=tool,
        over_mcp=over_mcp,
        arguments_model=model_args,
        arguments_sent=sent,
        is_error=is_error,
        latency_s=round(time.monotonic() - t0, 3),
        **extra,
    )


async def _execute(
    state: AgentState, config: RunnableConfig, node: str, allowed: frozenset, sub_query: int | None
) -> dict:
    c = config["configurable"]
    evidence = list(state.get("evidence", []))
    if sub_query is not None:
        evidence[sub_query] = {
            "emails": dict(evidence[sub_query]["emails"]),
            "notices": list(evidence[sub_query]["notices"]),
        }
    replies = []
    for call in state["messages"][-1].tool_calls:
        name, model_args, t0 = call["name"], dict(call.get("args") or {}), time.monotonic()
        sent, over_mcp = model_args, False
        if name not in allowed:
            text, is_error = f"Unknown tool: {name}", True
        elif name == "get_current_datetime":
            try:
                text, is_error = get_current_datetime(c["ctx"].today_iso, model_args.get("timezone")), False
            except ValueError as exc:
                text, is_error = str(exc), True
        else:
            sent, over_mcp = _arguments_sent(name, model_args, state, sub_query), True
            try:
                text, is_error = await c["tools"].call(name, sent)
            except InfraError as exc:
                # The attempt is recorded before the run fails, so the trace shows every call sent to the proxy.
                _record(c, node, name, True, model_args, sent, True, t0, transport_error=exc.detail)
                raise
        _record(c, node, name, over_mcp, model_args, sent, is_error, t0)
        if sub_query is not None and over_mcp:
            _merge(evidence[sub_query], name, sent, text)
        # The text goes to the model verbatim, so a 403 notice arrives unmodified.
        replies.append(
            ToolMessage(content=text, tool_call_id=call["id"], name=name, status="error" if is_error else "success")
        )
    update = {"messages": replies, "rounds": state.get("rounds", 0) + 1}
    if sub_query is not None:
        update["evidence"] = evidence
    return update


async def tools_for_filtering(state: AgentState, config: RunnableConfig) -> dict:
    return await _execute(state, config, "build_filters", schemas.FILTER_TOOL_NAMES, None)


async def tools_for_retrieve(state: AgentState, config: RunnableConfig) -> dict:
    return await _execute(state, config, "retrieve", schemas.RETRIEVE_TOOL_NAMES, state["pending"][state["cursor"]])


def _retrieve_request(state: AgentState, i: int) -> str:
    bound = state["filters"][i]
    shown = json.dumps(bound) if bound else "none"
    return f"Sub-query {i}: {state['sub_queries'][i]}\nFilters applied to every search for this sub-query: {shown}"


async def retrieve(state: AgentState, config: RunnableConfig) -> dict:
    llm = config["configurable"]["llm"]
    i = state["pending"][state["cursor"]]
    if state.get("rounds", 0) >= MAX_ROUNDS:
        return {
            "cursor": state["cursor"] + 1,
            "messages": _clear(),
            "rounds": 0,
            "caps_hit": _cap(state, config, "retrieve", i),
        }
    msgs = list(state.get("messages") or [])
    fresh = [] if msgs else [HumanMessage(_retrieve_request(state, i))]
    ai = await call_model(config, "retrieve", llm.bind_tools(schemas.retrieve_tools()), msgs + fresh)
    if ai.tool_calls:
        return {"messages": fresh + [ai]}
    return {"cursor": state["cursor"] + 1, "messages": _clear(), "rounds": 0}


def _grade_request(state: AgentState, i: int) -> str:
    emails = "\n\n".join(_render(v) for v in state["evidence"][i]["emails"].values())
    return f"Sub-query {i}: {state['sub_queries'][i]}\n\nRetrieved emails:\n{emails}"


async def relevance_grader(state: AgentState, config: RunnableConfig) -> dict:
    llm = config["configurable"]["llm"]
    grades = list(state["grades"])
    for i in state["pending"]:
        emails = state["evidence"][i]["emails"]
        if not emails:
            grades[i] = {"answered": False, "relevant_ids": [], "missing": NO_EMAILS}
            continue
        g = await call_model(
            config,
            "relevance_grader",
            llm,
            [HumanMessage(_grade_request(state, i))],
            schema=schemas.SubQueryGrade,
            purpose="structured",
        )
        relevant = [e.email_id for e in g.email_grades if e.relevant and e.email_id in emails]
        grades[i] = {"answered": g.answered, "relevant_ids": relevant, "missing": "" if g.answered else g.missing}
    return {"grades": grades}


async def revise_query(state: AgentState, config: RunnableConfig) -> dict:
    llm = config["configurable"]["llm"]
    todo = [i for i, g in enumerate(state["grades"]) if not g["answered"]]
    request = f"User query: {state['query']}\n\nSub-queries to rewrite:\n" + "\n".join(
        f"Sub-query {i}: {state['sub_queries'][i]}\nMissing: {state['grades'][i]['missing']}" for i in todo
    )
    out = await call_model(
        config, "revise_query", llm, [HumanMessage(request)], schema=schemas.RevisedQueries, purpose="structured"
    )
    subs = list(state["sub_queries"])
    for r in out.revisions:
        if r.index in todo and r.query.strip():
            subs[r.index] = r.query.strip()
    return {
        "sub_queries": subs,
        "pending": todo,
        "cursor": 0,
        "rounds": 0,
        "revisions": state.get("revisions", 0) + 1,
        "messages": _clear(),
    }


def _answer_request(state: AgentState) -> str:
    parts = [f"User query: {state['query']}"]
    for i, text in enumerate(state["sub_queries"]):
        grade, evidence = state["grades"][i], state["evidence"][i]
        emails = [evidence["emails"][e] for e in grade["relevant_ids"] if e in evidence["emails"]]
        block = [f"Sub-query {i}: {text}", "Relevant emails:"]
        block += [_render(v) for v in emails] or ["none"]
        notices = list(dict.fromkeys(evidence["notices"]))
        if notices:
            block += ["Notices returned by the tools:"] + [f"- {n}" for n in notices]
        if not grade["answered"] and grade["missing"]:
            block.append(f"Grader note: {grade['missing']}")
        parts.append("\n".join(block))
    return "\n\n".join(parts)


async def generate_answer(state: AgentState, config: RunnableConfig) -> dict:
    llm = config["configurable"]["llm"]
    ai = await call_model(config, "generate_answer", llm, [HumanMessage(_answer_request(state))], purpose="answer")
    return {"final_answer": ai.text}


def route_build_filters(state: AgentState) -> str:
    if _last_has_tool_calls(state) and state.get("rounds", 0) < MAX_ROUNDS:
        return "tools_for_filtering"
    return "retrieve"


def route_retrieve(state: AgentState) -> str:
    if _last_has_tool_calls(state) and state.get("rounds", 0) < MAX_ROUNDS:
        return "tools_for_retrieve"
    return "retrieve" if state["cursor"] < len(state["pending"]) else "relevance_grader"


def route_grade(state: AgentState) -> str:
    unanswered = any(not g["answered"] for g in state["grades"])
    return "revise_query" if unanswered and state.get("revisions", 0) < MAX_REVISIONS else "generate_answer"
