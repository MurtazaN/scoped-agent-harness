"""Synchronous helpers over the mcp 1.30.0 streamable-HTTP client, for the proxy contract suite."""
import asyncio
from dataclasses import dataclass

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


@dataclass(frozen=True)
class Result:
    is_error: bool
    text: str
    structured: object


async def _in_session(url, run_id, work):
    headers = {} if run_id is None else {"X-Run-Id": run_id}
    async with httpx.AsyncClient(headers=headers, timeout=httpx.Timeout(30.0, read=300.0)) as http:
        async with streamable_http_client(url, http_client=http) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await work(session)


def _single_text(result):
    """The one TextContent's text; any other content shape fails the test."""
    if len(result.content) != 1 or result.content[0].type != "text":
        raise AssertionError(f"expected exactly one TextContent, got {result.content!r}")
    return result.content[0].text


def list_tools(url, run_id=None):
    """The server's tools/list as mcp.types.Tool objects."""
    async def work(session):
        return (await session.list_tools()).tools
    return asyncio.run(_in_session(url, run_id, work))


def call_many(url, calls, run_id=None):
    """One Result per (tool, arguments) pair, all sent in one MCP session; no header when run_id is None."""
    async def work(session):
        results = []
        for tool, arguments in calls:
            result = await session.call_tool(tool, arguments)
            results.append(Result(bool(result.isError), _single_text(result), result.structuredContent))
        return results
    return asyncio.run(_in_session(url, run_id, work))


def call(url, tool, arguments, run_id=None):
    """The Result of one call in its own session."""
    return call_many(url, [(tool, arguments)], run_id)[0]
