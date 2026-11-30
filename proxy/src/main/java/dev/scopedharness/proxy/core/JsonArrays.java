package dev.scopedharness.proxy.core;

import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import java.util.ArrayList;
import java.util.List;

/** Splits a JSON array's text into its top-level elements, each kept byte for byte. */
public final class JsonArrays {

    /** The elements' exact texts and the separator text found between the first two. */
    public record Split(List<String> elements, String separator) {
    }

    static final String DEFAULT_SEPARATOR = ", ";

    private static final JsonMapper JSON = JsonMapper.shared();

    private JsonArrays() {
    }

    /** The top-level elements; throws IllegalArgumentException unless the text is one valid JSON array. */
    public static Split split(String text) {
        JsonNode parsed = parse(text);
        if (!parsed.isArray()) {
            throw new IllegalArgumentException("not a JSON array");
        }
        String s = text.strip();
        List<int[]> spans = new ArrayList<>();
        int depth = 0;
        int start = 1;
        boolean inString = false;
        boolean escaped = false;
        for (int i = 1; i < s.length() - 1; i++) {
            char c = s.charAt(i);
            if (inString) {
                if (escaped) {
                    escaped = false;
                } else if (c == '\\') {
                    escaped = true;
                } else if (c == '"') {
                    inString = false;
                }
                continue;
            }
            switch (c) {
                case '"' -> inString = true;
                case '{', '[' -> depth++;
                case '}', ']' -> depth--;
                case ',' -> {
                    if (depth == 0) {
                        spans.add(new int[] {start, i});
                        start = i + 1;
                    }
                }
                default -> {
                }
            }
        }
        if (!s.substring(1, s.length() - 1).isBlank()) {
            spans.add(new int[] {start, s.length() - 1});
        }
        List<String> elements = spans.stream().map(span -> s.substring(span[0], span[1]).strip()).toList();
        // The hand split must agree with the parser, or nothing is rewritten.
        if (elements.size() != parsed.size() || elements.stream().anyMatch(String::isEmpty)) {
            throw new IllegalArgumentException("array split disagrees with the JSON parser");
        }
        return new Split(elements, separator(s, spans));
    }

    /** The array text with these elements, in this order. */
    public static String join(List<String> elements, String separator) {
        return "[" + String.join(separator, elements) + "]";
    }

    /** The string value of one field of an object element; anything else throws IllegalArgumentException. */
    public static String stringField(String element, String field) {
        JsonNode node = parse(element);
        JsonNode value = node.isObject() ? node.get(field) : null;
        if (value == null || !value.isString()) {
            throw new IllegalArgumentException("array element has no string field '" + field + "'");
        }
        return value.asString();
    }

    private static String separator(String s, List<int[]> spans) {
        if (spans.size() < 2) {
            return DEFAULT_SEPARATOR;
        }
        String first = s.substring(spans.get(0)[0], spans.get(0)[1]);
        String second = s.substring(spans.get(1)[0], spans.get(1)[1]);
        int end = spans.get(0)[1] - (first.length() - first.stripTrailing().length());
        int begin = spans.get(1)[0] + (second.length() - second.stripLeading().length());
        return s.substring(end, begin);
    }

    private static JsonNode parse(String text) {
        try {
            return JSON.readTree(text);
        } catch (JacksonException e) {
            throw new IllegalArgumentException("malformed JSON", e);
        }
    }
}
