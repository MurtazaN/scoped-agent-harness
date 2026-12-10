package dev.scopedharness.proxy.mcp;

import java.util.List;

/** The five agent tool names, in published order, and the proxy-only lookup tool. */
public final class ToolNames {

    /** The get_current_datetime tool is local. */
    public static final String LIST_LABELS = "list_labels";
    public static final String SEARCH_CONTACTS = "search_contacts";
    public static final String SEARCH_EMAILS = "search_emails";
    public static final String GET_EMAIL = "get_email";
    public static final String GET_ATTACHMENT_TEXT = "get_attachment_text";
    public static final String LOOKUP_LABELS = "lookup_labels";

    public static final List<String> AGENT_TOOLS =
            List.of(LIST_LABELS, SEARCH_CONTACTS, SEARCH_EMAILS, GET_EMAIL, GET_ATTACHMENT_TEXT);

    private ToolNames() {
    }
}
