package dev.scopedharness.proxy.mcp;

import dev.scopedharness.proxy.core.RawResult;
import io.modelcontextprotocol.spec.McpSchema;
import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class MailboxGatewayTest {

    private static McpSchema.CallToolResult result(List<McpSchema.Content> content, Boolean isError, Object structured) {
        return new McpSchema.CallToolResult(content, isError, structured, null);
    }

    @Test
    void takesTheSingleTextContent() {
        RawResult raw = MailboxGateway.toRaw(result(List.of(McpSchema.TextContent.builder("[]").build()), null, null));
        assertThat(raw).isEqualTo(new RawResult(false, "[]"));
        RawResult error = MailboxGateway.toRaw(result(List.of(McpSchema.TextContent.builder("404 Not found").build()), true, null));
        assertThat(error.isError()).isTrue();
    }

    @Test
    void refusesStructuredContentAndOtherShapes() {
        assertThatThrownBy(() -> MailboxGateway.toRaw(
                result(List.of(McpSchema.TextContent.builder("{}").build()), false, Map.of("id", "x"))))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> MailboxGateway.toRaw(result(List.of(), false, null)))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> MailboxGateway.toRaw(result(List.of(
                McpSchema.TextContent.builder("a").build(), McpSchema.TextContent.builder("b").build()), false, null)))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void parsesTheIdToLabelObject() {
        assertThat(MailboxGateway.parseLabels("{\"aaaa\": \"Registrar\", \"bbbb\": \"Course-Material\"}"))
                .containsExactly(Map.entry("aaaa", "Registrar"), Map.entry("bbbb", "Course-Material"));
        assertThat(MailboxGateway.parseLabels("{}")).isEmpty();
    }

    @Test
    void refusesALabelLookupOfAnyOtherShape() {
        for (String bad : new String[] {"[]", "{\"aaaa\": 3}", "{\"aaaa\": null}", "nope"}) {
            assertThatThrownBy(() -> MailboxGateway.parseLabels(bad)).isInstanceOf(IllegalStateException.class);
        }
    }
}
