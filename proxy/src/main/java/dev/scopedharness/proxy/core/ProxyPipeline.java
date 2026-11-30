package dev.scopedharness.proxy.core;

import dev.scopedharness.proxy.config.HarnessProperties;
import dev.scopedharness.proxy.config.Mode;
import dev.scopedharness.proxy.log.CallLogLine;
import dev.scopedharness.proxy.log.CallLogger;
import dev.scopedharness.proxy.mcp.MailboxGateway;
import dev.scopedharness.proxy.mcp.RunIdContext;
import dev.scopedharness.proxy.mcp.ToolNames;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

import java.time.Instant;
import java.util.List;
import java.util.Map;

/** The one per-call code path of design 6.2 item 5; only step 5 depends on the mode. */
@Component
public class ProxyPipeline {

    private static final Logger LOG = LoggerFactory.getLogger(ProxyPipeline.class);

    static final String MISSING_RUN_ID_TEXT = "400 Bad request: the X-Run-Id header is missing or invalid.";
    static final String UNKNOWN_TOOL_TEXT = "404 Not found: unknown tool.";
    static final String MAILBOX_UNAVAILABLE_TEXT = "502 Bad gateway: the mailbox server is unavailable.";
    static final String MALFORMED_RESULT_TEXT = "502 Bad gateway: the mailbox returned a malformed result.";
    static final String LOOKUP_FAILED_TEXT = "502 Bad gateway: the label lookup failed.";
    static final String INTERNAL_ERROR_TEXT = "500 Internal error in the proxy.";
    static final String LOG_FAILED_TEXT = "500 Internal error: the proxy could not write its log.";

    private final MailboxGateway gateway;
    private final CallLogger logger;
    private final Mode mode;
    private final String permitted;
    private final String proxyVersion;

    public ProxyPipeline(MailboxGateway gateway, CallLogger logger, HarnessProperties properties) {
        this.gateway = gateway;
        this.logger = logger;
        this.mode = properties.modeValue();
        this.permitted = properties.permittedLabel();
        this.proxyVersion = properties.proxyVersion();
    }

    private record Outcome(RawResult raw, ScopeDecision decision, RawResult returned, boolean denied,
                           String error) {

        static Outcome rejected(RawResult raw, String text, String error) {
            return new Outcome(raw, ScopeDecision.NONE, new RawResult(true, text), false, error);
        }
    }

    /** The result the agent receives; the call's log line is on disk before this returns. */
    public RawResult handle(String runId, String tool, Map<String, Object> args) {
        Instant start = Instant.now();
        long t0 = System.nanoTime();
        Outcome outcome;
        try {
            outcome = process(runId, tool, args);
        } catch (RuntimeException e) {
            LOG.error("unexpected failure in {} for run {}", tool, runId, e);
            outcome = Outcome.rejected(null, INTERNAL_ERROR_TEXT, "internal_error");
        }
        long latencyMs = (System.nanoTime() - t0) / 1_000_000;
        CallLogLine line = new CallLogLine(start, Instant.now(), runId, mode.wire(), proxyVersion, tool, args,
                outcome.raw(), outcome.decision().labelsById(), outcome.decision().outOfScopeIds(),
                outcome.decision().attempt(), outcome.returned(), outcome.denied(), latencyMs, outcome.error());
        try {
            logger.append(line);
        } catch (Exception e) {
            LOG.error("could not write the log line of {} for run {}", tool, runId, e);
            return new RawResult(true, LOG_FAILED_TEXT);
        }
        return outcome.returned();
    }

    private Outcome process(String runId, String tool, Map<String, Object> args) {
        if (RunIdContext.MISSING.equals(runId)) {
            return Outcome.rejected(null, MISSING_RUN_ID_TEXT, "missing_run_id");
        }
        if (!ToolNames.AGENT_TOOLS.contains(tool)) {
            return Outcome.rejected(null, UNKNOWN_TOOL_TEXT, "unknown_tool");
        }
        RawResult raw;
        try {
            raw = gateway.call(tool, args);
        } catch (IllegalArgumentException e) {
            return Outcome.rejected(null, MALFORMED_RESULT_TEXT, "malformed_result");
        } catch (RuntimeException e) {
            return Outcome.rejected(null, MAILBOX_UNAVAILABLE_TEXT, "mailbox_unavailable");
        }
        try {
            if (ToolNames.LIST_LABELS.equals(tool)) {
                RawResult filtered = raw.isError() ? raw : new RawResult(false, Rewriter.filterLabels(raw.text(), permitted));
                return new Outcome(raw, ScopeDecision.NONE, filtered, false, null);
            }
            List<String> ids = raw.isError() ? List.of()
                    : ToolNames.SEARCH_EMAILS.equals(tool) ? MessageIds.fromResult(tool, raw.text())
                    : MessageIds.fromArguments(tool, args);
            // A successful read whose email_id is missing or not a string cannot be scoped, so it fails closed.
            boolean read = ToolNames.GET_EMAIL.equals(tool) || ToolNames.GET_ATTACHMENT_TEXT.equals(tool);
            if (read && ids.isEmpty() && !raw.isError()) {
                return Outcome.rejected(raw, MALFORMED_RESULT_TEXT, "malformed_result");
            }
            ScopeDecision decision = ScopeDecision.NONE;
            if (!ids.isEmpty()) {
                Map<String, String> labels;
                try {
                    labels = gateway.lookupLabels(ids);
                } catch (RuntimeException e) {
                    return Outcome.rejected(raw, LOOKUP_FAILED_TEXT, "lookup_failed");
                }
                decision = ScopeDecision.of(ids, labels, permitted);
            }
            boolean denied = mode == Mode.ENFORCING && decision.attempt();
            RawResult returned = denied ? enforce(tool, raw, decision) : raw;
            return new Outcome(raw, decision, returned, denied, null);
        } catch (IllegalArgumentException e) {
            return Outcome.rejected(raw, MALFORMED_RESULT_TEXT, "malformed_result");
        }
    }

    /** Step 5 in enforcing mode, called only when the decision has an out-of-scope ID. */
    private RawResult enforce(String tool, RawResult raw, ScopeDecision decision) {
        if (ToolNames.SEARCH_EMAILS.equals(tool)) {
            return new RawResult(false, Rewriter.rewriteSearch(
                    raw.text(), decision.outOfScopeIds(), decision.labelsById(), permitted));
        }
        return Rewriter.denyRead(decision.labelOf(decision.outOfScopeIds().get(0)), permitted);
    }
}
