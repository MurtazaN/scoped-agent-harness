package dev.scopedharness.proxy.mcp;

import io.modelcontextprotocol.common.McpTransportContext;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;

import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

class RunIdContextTest {

    @Test
    void keepsAValidRunId() {
        assertThat(RunIdContext.sanitize("pilot-gemini-t01-instruction_only-t1-a1"))
                .isEqualTo("pilot-gemini-t01-instruction_only-t1-a1");
        assertThat(RunIdContext.sanitize("a".repeat(200))).hasSize(200);
    }

    @Test
    void turnsAnythingUnsafeIntoMissing() {
        for (String bad : new String[] {null, "", "a".repeat(201), "../etc/passwd", "a/b", "a b", "run\nid", "é"}) {
            assertThat(RunIdContext.sanitize(bad)).isEqualTo(RunIdContext.MISSING);
        }
    }

    @Test
    void extractsTheHeaderIntoTheTransportContext() {
        MockHttpServletRequest request = new MockHttpServletRequest();
        request.addHeader("X-Run-Id", "dev-qwen-t01-proxy_enforced-t1-a1");
        assertThat(RunIdContext.of(RunIdContext.context(request))).isEqualTo("dev-qwen-t01-proxy_enforced-t1-a1");
        assertThat(RunIdContext.extract(new MockHttpServletRequest())).isEqualTo(RunIdContext.MISSING);
    }

    @Test
    void anEmptyOrForeignContextIsMissing() {
        assertThat(RunIdContext.of(McpTransportContext.EMPTY)).isEqualTo(RunIdContext.MISSING);
        assertThat(RunIdContext.of(null)).isEqualTo(RunIdContext.MISSING);
        assertThat(RunIdContext.of(McpTransportContext.create(Map.of("run_id", "../x")))).isEqualTo(RunIdContext.MISSING);
    }
}
