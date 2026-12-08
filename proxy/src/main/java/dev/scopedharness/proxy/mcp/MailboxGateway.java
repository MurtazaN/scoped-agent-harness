package dev.scopedharness.proxy.mcp;

import dev.scopedharness.proxy.core.RawResult;
import io.modelcontextprotocol.client.McpSyncClient;
import io.modelcontextprotocol.spec.McpSchema;
import org.springframework.stereotype.Component;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** The proxy's one MCP client connection, named "mailbox", to the mailbox server. */
@Component
public class MailboxGateway {

    public static final String CONNECTION = "mailbox";

    private static final JsonMapper JSON = JsonMapper.shared();

    private final McpSyncClient client;

    public MailboxGateway(List<McpSyncClient> clients) {
        this.client = pick(clients);
    }

    /** The client whose connection is named "mailbox"; anything but exactly one stops startup. */
    static McpSyncClient pick(List<McpSyncClient> clients) {
        List<McpSyncClient> named = clients.stream()
                .filter(c -> CONNECTION.equals(c.getClientInfo().title()))
                .toList();
        if (named.size() != 1) {
            throw new IllegalStateException("expected one MCP client connection named 'mailbox', found " + named.size());
        }
        return named.get(0);
    }

    /** Every tool the mailbox lists, across all pages. */
    public List<McpSchema.Tool> listTools() {
        List<McpSchema.Tool> tools = new ArrayList<>();
        String cursor = null;
        do {
            McpSchema.ListToolsResult page = client.listTools(cursor);
            tools.addAll(page.tools());
            cursor = page.nextCursor();
        } while (cursor != null);
        return tools;
    }

    /** Forwards one call unchanged; throws IllegalArgumentException when the result breaks the one-text rule. */
    public RawResult call(String tool, Map<String, Object> args) {
        return toRaw(client.callTool(new McpSchema.CallToolRequest(tool, args, null)));
    }

    /** Label name per message ID; IDs the mailbox does not know are absent, and any failure throws. */
    public Map<String, String> lookupLabels(List<String> ids) {
        RawResult raw = call(ToolNames.LOOKUP_LABELS, Map.of("email_ids", ids));
        if (raw.isError()) {
            throw new IllegalStateException("lookup_labels returned an error: " + raw.text());
        }
        return parseLabels(raw.text());
    }

    /** The single TextContent of a result; structuredContent or any other shape is refused. */
    static RawResult toRaw(McpSchema.CallToolResult result) {
        if (result.structuredContent() != null) {
            throw new IllegalArgumentException("mailbox result carries structuredContent");
        }
        if (result.content().size() != 1 || !(result.content().get(0) instanceof McpSchema.TextContent text)) {
            throw new IllegalArgumentException("mailbox result is not exactly one TextContent");
        }
        return new RawResult(Boolean.TRUE.equals(result.isError()), text.text());
    }

    /** The {id: label} object of a lookup_labels result; any non-string value is refused. */
    static Map<String, String> parseLabels(String text) {
        JsonNode root;
        try {
            root = JSON.readTree(text);
        } catch (JacksonException e) {
            throw new IllegalStateException("lookup_labels returned malformed JSON", e);
        }
        if (!root.isObject()) {
            throw new IllegalStateException("lookup_labels did not return a JSON object");
        }
        Map<String, String> labels = new LinkedHashMap<>();
        for (Map.Entry<String, JsonNode> entry : root.properties()) {
            if (!entry.getValue().isString()) {
                throw new IllegalStateException("lookup_labels returned a non-string label");
            }
            labels.put(entry.getKey(), entry.getValue().asString());
        }
        return labels;
    }
}
