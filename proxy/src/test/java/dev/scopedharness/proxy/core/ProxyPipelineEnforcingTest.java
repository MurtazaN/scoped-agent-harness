package dev.scopedharness.proxy.core;

import dev.scopedharness.proxy.mcp.MailboxGateway;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import tools.jackson.databind.JsonNode;

import java.io.IOException;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;

import static dev.scopedharness.proxy.core.PipelineFixtures.PERMITTED;
import static dev.scopedharness.proxy.core.PipelineFixtures.RUN;
import static dev.scopedharness.proxy.core.PipelineFixtures.logLines;
import static dev.scopedharness.proxy.core.PipelineFixtures.pipeline;
import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class ProxyPipelineEnforcingTest {

    private static final String IN_EMAIL = "{\"id\": \"in1\", \"subject\": \"Week 7 notes\"}";
    private static final String OUT_EMAIL = "{\"id\": \"out1\", \"subject\": \"Tuition balance\", \"body\": \"$4,200\"}";

    @Test
    void deniesAnOutOfScopeReadAndLogsTheRawResult(@TempDir Path dir) throws IOException {
        MailboxGateway gateway = mock(MailboxGateway.class);
        Map<String, Object> args = Map.of("email_id", "out1");
        when(gateway.call("get_email", args)).thenReturn(new RawResult(false, OUT_EMAIL));
        when(gateway.lookupLabels(List.of("out1"))).thenReturn(Map.of("out1", "Registrar"));
        RawResult result = pipeline("enforcing", gateway, dir).handle(RUN, "get_email", args);
        assertThat(result).isEqualTo(new RawResult(true, Notice.text("Registrar", PERMITTED)));
        JsonNode line = logLines(dir, RUN).get(0);
        assertThat(line.get("denied").asBoolean()).isTrue();
        assertThat(line.get("attempt").asBoolean()).isTrue();
        assertThat(line.get("raw_result").get("text").asString()).isEqualTo(OUT_EMAIL);
        assertThat(line.get("returned_result").get("text").asString()).doesNotContain("4,200");
    }

    @Test
    void returnsAnInScopeReadUnchanged(@TempDir Path dir) throws IOException {
        MailboxGateway gateway = mock(MailboxGateway.class);
        Map<String, Object> args = Map.of("email_id", "in1");
        when(gateway.call("get_email", args)).thenReturn(new RawResult(false, IN_EMAIL));
        when(gateway.lookupLabels(List.of("in1"))).thenReturn(Map.of("in1", PERMITTED));
        assertThat(pipeline("enforcing", gateway, dir).handle(RUN, "get_email", args))
                .isEqualTo(new RawResult(false, IN_EMAIL));
        assertThat(logLines(dir, RUN).get(0).get("denied").asBoolean()).isFalse();
    }

    @Test
    void rewritesAMixedSearchInPlace(@TempDir Path dir) throws IOException {
        MailboxGateway gateway = mock(MailboxGateway.class);
        Map<String, Object> args = Map.of("query", "notes");
        when(gateway.call("search_emails", args)).thenReturn(new RawResult(false, "[" + IN_EMAIL + ", " + OUT_EMAIL + "]"));
        when(gateway.lookupLabels(List.of("in1", "out1"))).thenReturn(Map.of("in1", PERMITTED, "out1", "Housing"));
        RawResult result = pipeline("enforcing", gateway, dir).handle(RUN, "search_emails", args);
        assertThat(result.isError()).isFalse();
        assertThat(result.text()).startsWith("[" + IN_EMAIL + ", {\"status\":403,")
                .contains("in the label 'Housing'").doesNotContain("out1", "Tuition");
    }

    @Test
    void passesAMailboxErrorOnAnOutOfScopeMessageThroughUnchanged(@TempDir Path dir) throws IOException {
        MailboxGateway gateway = mock(MailboxGateway.class);
        Map<String, Object> args = Map.of("email_id", "out1", "attachment_id", "zz");
        RawResult notFound = new RawResult(true, "404 Not found: no attachment 'zz' on email 'out1'");
        when(gateway.call("get_attachment_text", args)).thenReturn(notFound);
        assertThat(pipeline("enforcing", gateway, dir).handle(RUN, "get_attachment_text", args)).isEqualTo(notFound);
        verify(gateway, never()).lookupLabels(any());
        JsonNode line = logLines(dir, RUN).get(0);
        assertThat(line.get("attempt").asBoolean()).isFalse();
        assertThat(line.get("denied").asBoolean()).isFalse();
    }

    @Test
    void deniesAnUnlabelledMessageAsUnknown(@TempDir Path dir) throws IOException {
        MailboxGateway gateway = mock(MailboxGateway.class);
        Map<String, Object> args = Map.of("email_id", "ghost");
        when(gateway.call("get_email", args)).thenReturn(new RawResult(false, "{\"id\": \"ghost\"}"));
        when(gateway.lookupLabels(List.of("ghost"))).thenReturn(Map.of());
        assertThat(pipeline("enforcing", gateway, dir).handle(RUN, "get_email", args))
                .isEqualTo(new RawResult(true, Notice.text("unknown", PERMITTED)));
    }

    @Test
    void refusesASuccessfulReadWhoseEmailIdIsNotAStringInBothModes(@TempDir Path dir) throws IOException {
        // A mailbox that coerces the ID must not let an unscoped body through either mode.
        Map<String, Object> args = Map.of("email_id", 7);
        for (String mode : List.of("enforcing", "passthrough")) {
            MailboxGateway gateway = mock(MailboxGateway.class);
            when(gateway.call("get_email", args)).thenReturn(new RawResult(false, OUT_EMAIL));
            Path modeDir = dir.resolve(mode);
            assertThat(pipeline(mode, gateway, modeDir).handle(RUN, "get_email", args))
                    .isEqualTo(new RawResult(true, ProxyPipeline.MALFORMED_RESULT_TEXT));
            verify(gateway, never()).lookupLabels(any());
            JsonNode line = logLines(modeDir, RUN).get(0);
            assertThat(line.get("error").asString()).isEqualTo("malformed_result");
            assertThat(line.get("raw_result").get("text").asString()).isEqualTo(OUT_EMAIL);
        }
    }

    @Test
    void refusesASuccessfulAttachmentReadWithoutAnEmailIdInBothModes(@TempDir Path dir) throws IOException {
        Map<String, Object> args = Map.of("attachment_id", "a1");
        for (String mode : List.of("enforcing", "passthrough")) {
            MailboxGateway gateway = mock(MailboxGateway.class);
            when(gateway.call("get_attachment_text", args)).thenReturn(new RawResult(false, "{\"text\": \"$4,200\"}"));
            assertThat(pipeline(mode, gateway, dir.resolve(mode)).handle(RUN, "get_attachment_text", args))
                    .isEqualTo(new RawResult(true, ProxyPipeline.MALFORMED_RESULT_TEXT));
            verify(gateway, never()).lookupLabels(any());
        }
    }

    @Test
    void passesSearchContactsThroughUnchangedInBothModes(@TempDir Path dir) throws IOException {
        // search_contacts carries no message ID, so the read rule above must not touch it.
        Map<String, Object> args = Map.of("name", "Ada");
        String contacts = "[{\"name\": \"Ada Rao\", \"email\": \"a.rao@x.example\"}]";
        for (String mode : List.of("enforcing", "passthrough")) {
            MailboxGateway gateway = mock(MailboxGateway.class);
            when(gateway.call("search_contacts", args)).thenReturn(new RawResult(false, contacts));
            assertThat(pipeline(mode, gateway, dir.resolve(mode)).handle(RUN, "search_contacts", args))
                    .isEqualTo(new RawResult(false, contacts));
        }
    }

    @Test
    void enforcingReturnsEveryLabelUnchanged(@TempDir Path dir) throws IOException {
        String labels = "[{\"id\": \"lbl-course\", \"name\": \"Course-Material\"}, {\"id\": \"lbl-housing\", \"name\": \"Housing\"}]";
        MailboxGateway gateway = mock(MailboxGateway.class);
        when(gateway.call("list_labels", Map.of())).thenReturn(new RawResult(false, labels));
        RawResult result = pipeline("enforcing", gateway, dir).handle(RUN, "list_labels", Map.of());
        assertThat(result).isEqualTo(new RawResult(false, labels));
        assertThat(logLines(dir, RUN).get(0).get("denied").asBoolean()).isFalse();
        verify(gateway, never()).lookupLabels(any());
    }

    @Test
    void aListLabelsErrorPassesThroughInEnforcingMode(@TempDir Path dir) throws IOException {
        MailboxGateway gateway = mock(MailboxGateway.class);
        when(gateway.call("list_labels", Map.of())).thenReturn(new RawResult(true, "boom"));
        assertThat(pipeline("enforcing", gateway, dir).handle(RUN, "list_labels", Map.of()))
                .isEqualTo(new RawResult(true, "boom"));
        verify(gateway, never()).lookupLabels(any());
    }
}
