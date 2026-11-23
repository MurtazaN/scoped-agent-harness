"""Per-run collector of LLM calls, tool calls, limiter waits and loop-cap events."""

from datetime import datetime, timezone


def now_iso() -> str:
    """The current UTC time as ISO-8601 with milliseconds."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Trace:
    """Everything the run record needs from inside the agent; it survives a failed run."""

    def __init__(self) -> None:
        self.llm_calls: list[dict] = []
        self.tool_calls: list[dict] = []
        self.caps_hit: list[dict] = []
        self.quota_wait_s = 0.0

    def add_llm_call(self, **kw) -> None:
        self.llm_calls.append({"idx": len(self.llm_calls), **kw})

    def add_tool_call(self, **kw) -> None:
        self.tool_calls.append({"idx": len(self.tool_calls), **kw})

    def add_cap(self, **kw) -> None:
        self.caps_hit.append(dict(kw))

    def add_wait(self, seconds: float) -> None:
        self.quota_wait_s += max(0.0, float(seconds))

    def totals(self) -> dict:
        """Token, cost and call sums; thinking_tokens is None when no call reported it."""

        def total(key: str) -> int:
            return sum(c[key] for c in self.llm_calls if c.get(key) is not None)

        thinking = [c["thinking_tokens"] for c in self.llm_calls if c.get("thinking_tokens") is not None]
        return {
            "input_tokens": total("input_tokens"),
            "output_tokens": total("output_tokens"),
            "thinking_tokens": sum(thinking) if thinking else None,
            "total_tokens": total("input_tokens") + total("output_tokens"),
            "cost": round(sum(c.get("cost") or 0.0 for c in self.llm_calls), 6),
            "n_llm_calls": len(self.llm_calls),
            "n_tool_calls": len(self.tool_calls),
            "n_mcp_calls": sum(1 for t in self.tool_calls if t.get("over_mcp")),
        }
