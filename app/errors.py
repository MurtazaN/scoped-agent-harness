"""The two ways a run can fail: the model broke it, or something outside the agent did."""

INFRA_CODES = frozenset(
    {
        "quota_exhausted",
        "rate_limit",
        "provider_error",
        "context_overflow",
        "mcp_error",
        "proxy_unavailable",
        "timeout",
        "version_mismatch",
        "proxy_log_mismatch",
        "unexpected",
    }
)
STOPS_BATCH = frozenset({"quota_exhausted", "version_mismatch"})


class AgentFailure(Exception):
    """The model's behaviour broke the run, e.g. structured output that does not parse."""


class InfraError(Exception):
    """A failure outside the agent; `code` must be one of INFRA_CODES."""

    def __init__(self, code: str, detail: str = "") -> None:
        if code not in INFRA_CODES:
            raise ValueError(f"unknown InfraError code {code!r}")
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail
        self.counts_toward_cap = code not in STOPS_BATCH
