package dev.scopedharness.proxy.core;

import dev.scopedharness.proxy.config.HarnessProperties;
import dev.scopedharness.proxy.log.CallLogger;
import dev.scopedharness.proxy.mcp.MailboxGateway;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;

/** Shared set-up for the ProxyPipeline tests: a mocked mailbox and a real logger in a temp dir. */
final class PipelineFixtures {

    static final String PERMITTED = "Course-Material";
    static final String RUN = "test-run-1";

    private PipelineFixtures() {
    }

    static ProxyPipeline pipeline(String mode, MailboxGateway gateway, Path dir) throws IOException {
        HarnessProperties properties = new HarnessProperties(mode, PERMITTED, dir.toString(), "0.1.0+test");
        return new ProxyPipeline(gateway, new CallLogger(dir), properties);
    }

    static List<JsonNode> logLines(Path dir, String runId) throws IOException {
        return Files.readAllLines(dir.resolve(runId + ".jsonl")).stream()
                .map(line -> JsonMapper.shared().readTree(line))
                .toList();
    }
}
