package dev.scopedharness.proxy.core;

import dev.scopedharness.proxy.mcp.ToolNames;

import java.util.List;
import java.util.Map;

/** The message IDs one call touches (architecture gap 2). */
public final class MessageIds {

    private MessageIds() {
    }

    /** The email_id argument of get_email and get_attachment_text; empty for every other tool. */
    public static List<String> fromArguments(String tool, Map<String, Object> args) {
        if (!ToolNames.GET_EMAIL.equals(tool) && !ToolNames.GET_ATTACHMENT_TEXT.equals(tool)) {
            return List.of();
        }
        return args != null && args.get("email_id") instanceof String id ? List.of(id) : List.of();
    }

    /** The ids of a search_emails result in order; an element without a string id throws. */
    public static List<String> fromResult(String tool, String text) {
        if (!ToolNames.SEARCH_EMAILS.equals(tool)) {
            return List.of();
        }
        return JsonArrays.split(text).elements().stream()
                .map(element -> JsonArrays.stringField(element, "id"))
                .distinct()
                .toList();
    }
}
