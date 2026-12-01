"""Per-run collector of LLM calls, tool calls and caps, and the reply fields each entry holds."""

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
        self.quota_wait_s: float = 0.0

    def add_llm_call(self, **kw) -> None:
        self.llm_calls.append({"idx": len(self.llm_calls), **kw})

    def add_tool_call(self, **kw) -> None:
        self.tool_calls.append({"idx": len(self.tool_calls), **kw})

    def add_cap(self, **kw) -> None:
        self.caps_hit.append(dict(kw))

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


def provider_label(spec: dict) -> str:
    """The host that served the call, with the pinned OpenRouter provider."""
    if spec["provider"] == "openrouter":
        return f"openrouter/{spec['openrouter']['provider_order'][0]}"
    return spec["provider"]


def token_usage(raw, spec: dict) -> dict:
    """Input, output and thinking tokens from a reply; thinking is None when the host does not split it."""
    usage = getattr(raw, "usage_metadata", None) or {}
    details = usage.get("output_token_details") or {}
    # Gemini omits the reasoning key when it thought 0 tokens; Ollama never splits thinking out.
    thinking = details.get("reasoning", 0 if spec["provider"] == "google" else None)
    return {
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "thinking_tokens": thinking,
    }


def reply_cost(meta: dict) -> float:
    """The reply's reported cost in USD, 0.0 when the host reports none."""
    return float((meta.get("token_usage") or {}).get("cost") or 0.0)
