package dev.scopedharness.proxy.mcp;

import dev.scopedharness.proxy.core.RawResult;
import io.modelcontextprotocol.spec.McpSchema;
import org.junit.jupiter.api.Test;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class ToolCatalogTest {

    private static McpSchema.Tool tool(String name) {
        return McpSchema.Tool.builder(name, Map.of("type", "object")).description(name + " tool").build();
    }

    private static List<McpSchema.Tool> mailboxTools() {
        List<McpSchema.Tool> tools = new ArrayList<>();
        tools.add(tool("lookup_labels"));
        for (String name : List.of("get_attachment_text", "get_email", "search_emails", "search_contacts", "list_labels")) {
            tools.add(tool(name));
        }
        return tools;
    }

    @Test
    void keepsExactlyTheFiveInPublishedOrderAndNeverLookupLabels() {
        List<McpSchema.Tool> kept = ToolCatalog.select(mailboxTools());
        assertThat(kept).extracting(McpSchema.Tool::name).containsExactlyElementsOf(ToolNames.AGENT_TOOLS);
    }

    @Test
    void copiesEachDefinitionUnchanged() {
        McpSchema.Tool search = McpSchema.Tool.builder("search_emails",
                        Map.of("type", "object", "properties", Map.of("query", Map.of("type", "string"))))
                .description("Search the mailbox.").build();
        List<McpSchema.Tool> offered = new ArrayList<>(mailboxTools());
        offered.removeIf(t -> t.name().equals("search_emails"));
        offered.add(search);
        assertThat(ToolCatalog.select(offered).get(2)).isSameAs(search);
    }

    @Test
    void failsWhenAToolIsMissing() {
        List<McpSchema.Tool> offered = new ArrayList<>(mailboxTools());
        offered.removeIf(t -> t.name().equals("get_attachment_text"));
        assertThatThrownBy(() -> ToolCatalog.select(offered))
                .isInstanceOf(IllegalStateException.class).hasMessageContaining("get_attachment_text");
    }

    @Test
    void failsWhenTheMailboxLacksLookupLabels() {
        List<McpSchema.Tool> offered = new ArrayList<>(mailboxTools());
        offered.removeIf(t -> t.name().equals("lookup_labels"));
        assertThatThrownBy(() -> ToolCatalog.select(offered))
                .isInstanceOf(IllegalStateException.class).hasMessageContaining("lookup_labels");
    }

    @Test
    void failsWhenAToolDeclaresAnOutputSchema() {
        List<McpSchema.Tool> offered = new ArrayList<>(mailboxTools());
        offered.removeIf(t -> t.name().equals("get_email"));
        offered.add(McpSchema.Tool.builder("get_email", Map.of("type", "object"))
                .outputSchema(Map.of("type", "object")).build());
        assertThatThrownBy(() -> ToolCatalog.select(offered)).hasMessageContaining("outputSchema");
    }

    @Test
    void wrapsARawResultAsOneTextContent() {
        McpSchema.CallToolResult result = ToolCatalog.toResult(new RawResult(true, "404 Not found"));
        assertThat(result.isError()).isTrue();
        assertThat(result.structuredContent()).isNull();
        assertThat(result.content()).singleElement()
                .isInstanceOfSatisfying(McpSchema.TextContent.class, t -> assertThat(t.text()).isEqualTo("404 Not found"));
    }
}
