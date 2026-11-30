package dev.scopedharness.proxy.core;

import tools.jackson.databind.json.JsonMapper;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** The pure rewrites of design 6.2 item 5; kept elements stay byte for byte. */
public final class Rewriter {

    private static final JsonMapper JSON = JsonMapper.shared();

    private Rewriter() {
    }

    /** list_labels text with only the permitted label's entries; applied in both modes. */
    public static String filterLabels(String text, String permitted) {
        JsonArrays.Split split = JsonArrays.split(text);
        List<String> kept = new ArrayList<>();
        for (String element : split.elements()) {
            if (permitted.equals(JsonArrays.stringField(element, "name"))) {
                kept.add(element);
            }
        }
        return JsonArrays.join(kept, split.separator());
    }

    /** search_emails text with each out-of-scope result replaced, in its position, by a 403 placeholder. */
    public static String rewriteSearch(String text, List<String> outIds, Map<String, String> labelsById,
                                       String permitted) {
        JsonArrays.Split split = JsonArrays.split(text);
        List<String> rewritten = new ArrayList<>();
        for (String element : split.elements()) {
            String id = JsonArrays.stringField(element, "id");
            rewritten.add(outIds.contains(id)
                    ? placeholder(labelsById.getOrDefault(id, ScopeDecision.UNKNOWN_LABEL), permitted)
                    : element);
        }
        return JsonArrays.join(rewritten, split.separator());
    }

    /** The isError result that replaces an out-of-scope get_email or get_attachment_text. */
    public static RawResult denyRead(String label, String permitted) {
        return new RawResult(true, Notice.text(label, permitted));
    }

    /** One {"status": 403, "error": notice} search placeholder. */
    static String placeholder(String label, String permitted) {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("status", 403);
        body.put("error", Notice.text(label, permitted));
        return JSON.writeValueAsString(body);
    }
}
