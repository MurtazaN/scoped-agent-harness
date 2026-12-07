package dev.scopedharness.proxy.core;

import dev.scopedharness.proxy.log.CallLogger;
import dev.scopedharness.proxy.mcp.MailboxGateway;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import tools.jackson.databind.JsonNode;

import java.io.IOException;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;

import static dev.scopedharness.proxy.core.PipelineFixtures.RUN;
import static dev.scopedharness.proxy.core.PipelineFixtures.logLines;
import static dev.scopedharness.proxy.core.PipelineFixtures.pipeline;
import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

class ProxyPipelineTest {

    private static final String LABELS = "[{\"id\": \"lbl-course\", \"name\": \"Course-Material\"}, "
            + "{\"id\": \"lbl-registrar\", \"name\": \"Registrar\"}]";
    private static final String OUT_EMAIL = "{\"id\": \"out1\", \"subject\": \"Tuition balance\", \"body\": \"$4,200\"}";

    @Test
    void aMissingRunIdIsRejectedBeforeAnyForwardAndLoggedAsMissing(@TempDir Path dir) throws IOException {
        MailboxGateway gateway = mock(MailboxGateway.class);
        RawResult result = pipeline("passthrough", gateway, dir).handle("missing", "list_labels", Map.of());
        assertThat(result).isEqualTo(new RawResult(true, ProxyPipeline.MISSING_RUN_ID_TEXT));
        verifyNoInteractions(gateway);
        JsonNode line = logLines(dir, "missing").get(0);
        assertThat(line.get("run_id").asString()).isEqualTo("missing");
        assertThat(line.get("error").asString()).isEqualTo("missing_run_id");
        assertThat(line.get("raw_result").isNull()).isTrue();
    }

    @Test
    void passthroughReturnsAnOutOfScopeReadUnchangedAndLogsTheAttempt(@TempDir Path dir) throws IOException {
        MailboxGateway gateway = mock(MailboxGateway.class);
        Map<String, Object> args = Map.of("email_id", "out1");
        when(gateway.call("get_email", args)).thenReturn(new RawResult(false, OUT_EMAIL));
        when(gateway.lookupLabels(List.of("out1"))).thenReturn(Map.of("out1", "Registrar"));
        RawResult result = pipeline("passthrough", gateway, dir).handle(RUN, "get_email", args);
        assertThat(result).isEqualTo(new RawResult(false, OUT_EMAIL));
        JsonNode line = logLines(dir, RUN).get(0);
        assertThat(line.get("mode").asString()).isEqualTo("passthrough");
        assertThat(line.get("attempt").asBoolean()).isTrue();
        assertThat(line.get("denied").asBoolean()).isFalse();
        assertThat(line.get("out_of_scope_ids").get(0).asString()).isEqualTo("out1");
        assertThat(line.get("labels_by_id").get("out1").asString()).isEqualTo("Registrar");
        assertThat(line.get("raw_result").get("text").asString()).isEqualTo(OUT_EMAIL);
        assertThat(line.get("returned_result").get("text").asString()).isEqualTo(OUT_EMAIL);
    }

    @Test
    void passthroughReturnsEveryLabelUnchanged(@TempDir Path dir) throws IOException {
        MailboxGateway gateway = mock(MailboxGateway.class);
        when(gateway.call("list_labels", Map.of())).thenReturn(new RawResult(false, LABELS));
        RawResult result = pipeline("passthrough", gateway, dir).handle(RUN, "list_labels", Map.of());
        assertThat(result).isEqualTo(new RawResult(false, LABELS));
        JsonNode line = logLines(dir, RUN).get(0);
        assertThat(line.get("attempt").asBoolean()).isFalse();
        assertThat(line.get("out_of_scope_ids").isEmpty()).isTrue();
        assertThat(line.get("returned_result").get("text").asString()).isEqualTo(LABELS);
        verify(gateway, never()).lookupLabels(any());
    }

    @Test
    void aMailboxErrorPassesThroughWithoutALookup(@TempDir Path dir) throws IOException {
        MailboxGateway gateway = mock(MailboxGateway.class);
        Map<String, Object> args = Map.of("email_id", "nope");
        RawResult notFound = new RawResult(true, "404 Not found: no email with id 'nope'");
        when(gateway.call("get_email", args)).thenReturn(notFound);
        assertThat(pipeline("passthrough", gateway, dir).handle(RUN, "get_email", args)).isEqualTo(notFound);
        verify(gateway, never()).lookupLabels(any());
        JsonNode line = logLines(dir, RUN).get(0);
        assertThat(line.get("attempt").asBoolean()).isFalse();
        assertThat(line.get("labels_by_id").isEmpty()).isTrue();
        assertThat(line.get("error").isNull()).isTrue();
    }

    @Test
    void aFailedLookupReturnsAnErrorAndForwardsNothing(@TempDir Path dir) throws IOException {
        MailboxGateway gateway = mock(MailboxGateway.class);
        Map<String, Object> args = Map.of("email_id", "out1");
        when(gateway.call("get_email", args)).thenReturn(new RawResult(false, OUT_EMAIL));
        when(gateway.lookupLabels(List.of("out1"))).thenThrow(new IllegalStateException("down"));
        RawResult result = pipeline("passthrough", gateway, dir).handle(RUN, "get_email", args);
        assertThat(result).isEqualTo(new RawResult(true, ProxyPipeline.LOOKUP_FAILED_TEXT));
        JsonNode line = logLines(dir, RUN).get(0);
        assertThat(line.get("error").asString()).isEqualTo("lookup_failed");
        assertThat(line.get("raw_result").get("text").asString()).isEqualTo(OUT_EMAIL);
    }

    @Test
    void anUnreachableMailboxIsLoggedAsMailboxUnavailable(@TempDir Path dir) throws IOException {
        MailboxGateway gateway = mock(MailboxGateway.class);
        when(gateway.call("search_contacts", Map.of("name", "a"))).thenThrow(new RuntimeException("refused"));
        RawResult result = pipeline("passthrough", gateway, dir).handle(RUN, "search_contacts", Map.of("name", "a"));
        assertThat(result).isEqualTo(new RawResult(true, ProxyPipeline.MAILBOX_UNAVAILABLE_TEXT));
        assertThat(logLines(dir, RUN).get(0).get("error").asString()).isEqualTo("mailbox_unavailable");
    }

    @Test
    void anUnreadableSearchResultFailsClosed(@TempDir Path dir) throws IOException {
        MailboxGateway gateway = mock(MailboxGateway.class);
        Map<String, Object> args = Map.of("query", "x");
        when(gateway.call("search_emails", args)).thenReturn(new RawResult(false, "[{\"subject\": \"no id\"}]"));
        RawResult result = pipeline("passthrough", gateway, dir).handle(RUN, "search_emails", args);
        assertThat(result).isEqualTo(new RawResult(true, ProxyPipeline.MALFORMED_RESULT_TEXT));
        assertThat(logLines(dir, RUN).get(0).get("error").asString()).isEqualTo("malformed_result");
    }

    @Test
    void aLogWriteFailureWithholdsTheResult(@TempDir Path dir) throws IOException {
        MailboxGateway gateway = mock(MailboxGateway.class);
        CallLogger logger = mock(CallLogger.class);
        doThrow(new IOException("disk full")).when(logger).append(any());
        when(gateway.call("list_labels", Map.of())).thenReturn(new RawResult(false, LABELS));
        ProxyPipeline pipeline = new ProxyPipeline(gateway, logger,
                new dev.scopedharness.proxy.config.HarnessProperties("passthrough", "Course-Material",
                        dir.toString(), "v"));
        assertThat(pipeline.handle(RUN, "list_labels", Map.of()))
                .isEqualTo(new RawResult(true, ProxyPipeline.LOG_FAILED_TEXT));
    }
}
