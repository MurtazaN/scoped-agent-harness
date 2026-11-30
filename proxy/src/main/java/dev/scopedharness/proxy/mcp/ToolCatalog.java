package dev.scopedharness.proxy.mcp;

import dev.scopedharness.proxy.core.RawResult;
import io.modelcontextprotocol.server.McpServerFeatures;
import io.modelcontextprotocol.spec.McpSchema;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/** The five published tools, copied at startup from the mailbox's tools/list. */
@Component
public class ToolCatalog {

    /** What one published tool does with a call. */
    @FunctionalInterface
    public interface Handler {
        RawResult handle(String runId, String tool, Map<String, Object> args);
    }

    private final List<McpSchema.Tool> tools;

    public ToolCatalog(MailboxGateway gateway) {
        this.tools = select(gateway.listTools());
    }

    /** The allow-listed definitions in published order; a missing tool, lookup_labels included, or an output schema stops startup. */
    static List<McpSchema.Tool> select(List<McpSchema.Tool> offered) {
        Map<String, McpSchema.Tool> byName = new HashMap<>();
        for (McpSchema.Tool tool : offered) {
            byName.put(tool.name(), tool);
        }
        if (!byName.containsKey(ToolNames.LOOKUP_LABELS)) {
            throw new IllegalStateException("the mailbox does not offer tool '" + ToolNames.LOOKUP_LABELS
                    + "', which the proxy needs to read each message's label");
        }
        List<McpSchema.Tool> kept = new ArrayList<>();
        for (String name : ToolNames.AGENT_TOOLS) {
            McpSchema.Tool tool = byName.get(name);
            if (tool == null) {
                throw new IllegalStateException("the mailbox does not offer tool '" + name + "'");
            }
            if (tool.outputSchema() != null) {
                throw new IllegalStateException("tool '" + name + "' declares an outputSchema; structured output must be off");
            }
            kept.add(tool);
        }
        return List.copyOf(kept);
    }

    public List<McpSchema.Tool> tools() {
        return tools;
    }

    public List<String> names() {
        return tools.stream().map(McpSchema.Tool::name).toList();
    }

    /** One server specification per tool, each passing the run ID from the transport context. */
    public List<McpServerFeatures.SyncToolSpecification> specifications(Handler handler) {
        return tools.stream()
                .map(tool -> McpServerFeatures.SyncToolSpecification.builder()
                        .tool(tool)
                        .callHandler((exchange, request) -> toResult(handler.handle(
                                RunIdContext.of(exchange.transportContext()), tool.name(), arguments(request))))
                        .build())
                .toList();
    }

    static Map<String, Object> arguments(McpSchema.CallToolRequest request) {
        return request.arguments() == null ? Map.of() : request.arguments();
    }

    static McpSchema.CallToolResult toResult(RawResult raw) {
        return McpSchema.CallToolResult.builder()
                .addTextContent(raw.text())
                .isError(raw.isError())
                .build();
    }
}
