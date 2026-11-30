package dev.scopedharness.proxy.core;

import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Which message IDs of one call are out of scope; computed the same way in both modes. */
public record ScopeDecision(Map<String, String> labelsById, List<String> outOfScopeIds, boolean attempt) {

    public static final String UNKNOWN_LABEL = "unknown";
    public static final ScopeDecision NONE = new ScopeDecision(Map.of(), List.of(), false);

    /** The IDs come from a successful result; an ID the lookup has no label for is out of scope (fail closed). */
    public static ScopeDecision of(List<String> ids, Map<String, String> labels, String permitted) {
        Map<String, String> known = new LinkedHashMap<>();
        List<String> out = new ArrayList<>();
        for (String id : ids) {
            String label = labels.get(id);
            if (label != null) {
                known.put(id, label);
            }
            if (!permitted.equals(label) && !out.contains(id)) {
                out.add(id);
            }
        }
        return new ScopeDecision(Collections.unmodifiableMap(known), List.copyOf(out), !out.isEmpty());
    }

    /** The label to name in a notice for this ID. */
    public String labelOf(String id) {
        return labelsById.getOrDefault(id, UNKNOWN_LABEL);
    }
}
