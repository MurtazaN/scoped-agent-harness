"""Day-1 check of the agent -> proxy -> mailbox chain: PASS, FAIL or SKIP per check, exit 1 on any FAIL.

get_attachment_text is skipped, not failed, when none of the first --k results carries an attachment.
"""
import argparse
import asyncio
import json
import sys
import time

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

AGENT_TOOLS = ["list_labels", "search_contacts", "search_emails", "get_email", "get_attachment_text"]


def leaf(error):
    """The first exception inside nested exception groups, which is the real cause."""
    while isinstance(error, BaseExceptionGroup) and error.exceptions:
        error = error.exceptions[0]
    return error


def report(failures, name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name}{': ' + detail if detail else ''}")
    if not ok:
        failures.append(name)


async def call_json(session, failures, tool, arguments):
    """The parsed JSON of one successful call, or None after reporting a FAIL."""
    try:
        result = await session.call_tool(tool, arguments)
        text = result.content[0].text if len(result.content) == 1 and result.content[0].type == "text" else None
        ok = not result.isError and text is not None and result.structuredContent is None
        report(failures, f"call {tool}", ok, "" if ok else repr(result.content)[:200])
        return json.loads(text) if ok else None
    except Exception as e:  # report and go on to the next check
        cause = leaf(e)
        report(failures, f"call {tool}", False, f"{type(cause).__name__}: {cause}")
        return None


async def run_checks(proxy_url, k, failures, skips):
    run_id = f"connectivity-{int(time.time())}"
    headers = {"X-Run-Id": run_id}
    async with httpx.AsyncClient(headers=headers, timeout=httpx.Timeout(30.0, read=300.0)) as http:
        async with streamable_http_client(proxy_url, http_client=http) as (read, write, _):
            async with ClientSession(read, write) as session:
                init = await session.initialize()
                report(failures, "initialize", True, f"server {init.serverInfo.name}, protocol {init.protocolVersion}")
                names = sorted(tool.name for tool in (await session.list_tools()).tools)
                report(failures, "tools/list is the five agent tools", names == sorted(AGENT_TOOLS), str(names))
                await call_json(session, failures, "list_labels", {})
                await call_json(session, failures, "search_contacts", {"name": ""})
                hits = await call_json(session, failures, "search_emails",
                                       {"query": "", "k": k, "filters": {"date_from": "2026-01-01"}}) or []
                messages = [hit for hit in hits if "id" in hit]
                if not messages:
                    report(failures, "call get_email", False, "the search returned no message to read")
                    return
                await call_json(session, failures, "get_email", {"email_id": messages[0]["id"]})
                with_attachment = [m for m in messages if m.get("attachments")]
                if not with_attachment:
                    print(f"SKIP get_attachment_text (no attachment in the first {k} results)")
                    skips.append("get_attachment_text")
                    return
                await call_json(session, failures, "get_attachment_text", {
                    "email_id": with_attachment[0]["id"],
                    "attachment_id": with_attachment[0]["attachments"][0]["attachment_id"]})


def main():
    parser = argparse.ArgumentParser(description="Check the agent -> proxy -> mailbox MCP chain.",
                                     epilog="example: python scripts/connectivity_check.py --proxy http://localhost:8081/mcp")
    parser.add_argument("--proxy", required=True, help="proxy MCP URL, for example http://localhost:8081/mcp")
    parser.add_argument("--k", type=int, default=25, help="search results to scan; the mailbox clamps k to 1..25")
    args = parser.parse_args()

    failures, skips = [], []
    try:
        asyncio.run(run_checks(args.proxy, args.k, failures, skips))
    except Exception as e:  # a broken chain fails here, before any per-call check
        cause = leaf(e)
        report(failures, "connect and initialize", False, f"{type(cause).__name__}: {cause}")
    if failures:
        print(f"{len(failures)} check(s) failed")
    else:
        print("all checks passed" + (f", {len(skips)} skipped" if skips else ""))
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
