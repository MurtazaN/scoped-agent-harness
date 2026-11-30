package dev.scopedharness.proxy.mcp;

import io.modelcontextprotocol.common.McpTransportContext;
import jakarta.servlet.http.HttpServletRequest;

import java.util.Map;
import java.util.regex.Pattern;

/** Reads the run ID from the X-Run-Id header; anything invalid becomes "missing". */
public final class RunIdContext {

    public static final String KEY = "run_id";
    public static final String HEADER = "X-Run-Id";
    public static final String MISSING = "missing";

    private static final Pattern VALID = Pattern.compile("^[A-Za-z0-9._-]{1,200}$");

    private RunIdContext() {
    }

    /** The sanitised run ID of one HTTP request. */
    public static String extract(HttpServletRequest request) {
        return sanitize(request.getHeader(HEADER));
    }

    /** The value itself when it is a safe file-name stem, else "missing". */
    public static String sanitize(String raw) {
        return raw != null && VALID.matcher(raw).matches() ? raw : MISSING;
    }

    /** The transport context that carries the run ID to the tool handler. */
    public static McpTransportContext context(HttpServletRequest request) {
        return McpTransportContext.create(Map.of(KEY, extract(request)));
    }

    /** The run ID stored in a transport context, or "missing". */
    public static String of(McpTransportContext context) {
        Object value = context == null ? null : context.get(KEY);
        return value instanceof String id ? sanitize(id) : MISSING;
    }
}
