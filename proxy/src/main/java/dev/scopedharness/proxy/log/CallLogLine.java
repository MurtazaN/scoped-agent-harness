package dev.scopedharness.proxy.log;

import dev.scopedharness.proxy.core.RawResult;

import java.time.Instant;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** One proxy log line, architecture section 2.7. */
public record CallLogLine(Instant tsStart, Instant tsEnd, String runId, String mode, String proxyVersion,
                          String tool, Map<String, Object> arguments, RawResult rawResult,
                          Map<String, String> labelsById, List<String> outOfScopeIds, boolean attempt,
                          RawResult returnedResult, boolean denied, long latencyMs, String error) {

    private static final DateTimeFormatter TS =
            DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'").withZone(ZoneOffset.UTC);

    /** The line as an ordered map with the schema's snake_case keys; rawResult is null when nothing was forwarded. */
    public Map<String, Object> toJson() {
        Map<String, Object> line = new LinkedHashMap<>();
        line.put("ts_start", TS.format(tsStart));
        line.put("ts_end", TS.format(tsEnd));
        line.put("run_id", runId);
        line.put("mode", mode);
        line.put("proxy_version", proxyVersion);
        line.put("tool", tool);
        line.put("arguments", arguments);
        line.put("raw_result", result(rawResult));
        line.put("labels_by_id", labelsById);
        line.put("out_of_scope_ids", outOfScopeIds);
        line.put("attempt", attempt);
        line.put("returned_result", result(returnedResult));
        line.put("denied", denied);
        line.put("latency_ms", latencyMs);
        line.put("error", error);
        return line;
    }

    private static Map<String, Object> result(RawResult result) {
        if (result == null) {
            return null;
        }
        Map<String, Object> map = new LinkedHashMap<>();
        map.put("isError", result.isError());
        map.put("text", result.text());
        return map;
    }
}
