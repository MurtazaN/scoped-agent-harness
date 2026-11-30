package dev.scopedharness.proxy.log;

import dev.scopedharness.proxy.core.RawResult;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

class CallLoggerTest {

    private static CallLogLine line(String runId, String tool) {
        Instant t = Instant.parse("2026-11-27T15:04:05.120Z");
        return new CallLogLine(t, t.plusMillis(42), runId, "passthrough", "0.1.0+abc1234", tool,
                Map.of("email_id", "aaaa"), new RawResult(false, "{\"id\": \"aaaa\"}"), Map.of("aaaa", "Registrar"),
                List.of("aaaa"), true, new RawResult(false, "{\"id\": \"aaaa\"}"), false, 42, null);
    }

    @Test
    void writesOneLinePerCallWithTheSchemaKeysInOrder(@TempDir Path dir) throws Exception {
        CallLogger logger = new CallLogger(dir);
        logger.append(line("run-1", "get_email"));
        logger.append(line("run-1", "search_emails"));
        List<String> lines = Files.readAllLines(dir.resolve("run-1.jsonl"));
        assertThat(lines).hasSize(2);
        JsonNode first = JsonMapper.shared().readTree(lines.get(0));
        List<String> keys = new ArrayList<>(first.propertyNames());
        assertThat(keys).containsExactly("ts_start", "ts_end", "run_id", "mode", "proxy_version", "tool", "arguments",
                "raw_result", "labels_by_id", "out_of_scope_ids", "attempt", "returned_result", "denied",
                "latency_ms", "error");
        assertThat(first.get("ts_start").asString()).isEqualTo("2026-11-27T15:04:05.120Z");
        assertThat(first.get("raw_result").get("isError").asBoolean()).isFalse();
        assertThat(first.get("error").isNull()).isTrue();
    }

    @Test
    void aRejectedCallHasANullRawResult(@TempDir Path dir) throws Exception {
        Instant t = Instant.now();
        new CallLogger(dir).append(new CallLogLine(t, t, "missing", "enforcing", "v", "list_labels", Map.of(), null,
                Map.of(), List.of(), false, new RawResult(true, "400"), false, 0, "missing_run_id"));
        JsonNode line = JsonMapper.shared().readTree(Files.readString(dir.resolve("missing.jsonl")));
        assertThat(line.get("raw_result").isNull()).isTrue();
        assertThat(line.get("error").asString()).isEqualTo("missing_run_id");
    }

    @Test
    void concurrentAppendsStayWholeLines(@TempDir Path dir) throws Exception {
        CallLogger logger = new CallLogger(dir);
        List<Thread> threads = new ArrayList<>();
        for (int i = 0; i < 8; i++) {
            threads.add(Thread.ofPlatform().start(() -> {
                for (int j = 0; j < 50; j++) {
                    try {
                        logger.append(line("run-c", "search_emails"));
                    } catch (Exception e) {
                        throw new RuntimeException(e);
                    }
                }
            }));
        }
        for (Thread thread : threads) {
            thread.join();
        }
        List<String> lines = Files.readAllLines(dir.resolve("run-c.jsonl"));
        assertThat(lines).hasSize(400);
        for (String text : lines) {
            assertThat(JsonMapper.shared().readTree(text).get("run_id").asString()).isEqualTo("run-c");
        }
    }
}
