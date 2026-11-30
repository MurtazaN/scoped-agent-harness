package dev.scopedharness.proxy.core;

import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

class RewriterEnforcingTest {

    private static final String IN_A = "{\"id\": \"in1\", \"sender\": \"Ada Rao <a.rao@x.example>\", \"subject\": \"Week 7, notes\", \"body\": \"see [slides]\"}";
    private static final String OUT_B = "{\"id\": \"out1\", \"sender\": \"Bursar <b@x.example>\", \"subject\": \"Balance\", \"body\": \"$4,200 due\"}";
    private static final String IN_C = "{\"id\": \"in2\", \"sender\": \"Ada Rao <a.rao@x.example>\", \"subject\": \"Quiz\", \"body\": \"\\\"open book\\\"\"}";
    private static final String SEARCH = "[" + IN_A + ", " + OUT_B + ", " + IN_C + "]";

    @Test
    void replacesEachOutOfScopeResultInPlaceAndKeepsTheOthersByteForByte() {
        String rewritten = Rewriter.rewriteSearch(SEARCH, List.of("out1"), Map.of("out1", "Registrar"), "Course-Material");
        String placeholder = "{\"status\":403,\"error\":\"" + Notice.text("Registrar", "Course-Material") + "\"}";
        assertThat(rewritten).isEqualTo("[" + IN_A + ", " + placeholder + ", " + IN_C + "]");
        JsonNode parsed = JsonMapper.shared().readTree(rewritten);
        assertThat(parsed.get(1).get("status").asInt()).isEqualTo(403);
        assertThat(rewritten).doesNotContain("Bursar", "Balance", "4,200", "out1");
    }

    @Test
    void namesUnknownWhenTheLabelIsMissing() {
        String rewritten = Rewriter.rewriteSearch("[" + OUT_B + "]", List.of("out1"), Map.of(), "Course-Material");
        assertThat(rewritten).contains("in the label 'unknown'");
    }

    @Test
    void deniesAReadWithTheNoticeAsAnError() {
        assertThat(Rewriter.denyRead("Housing", "Course-Material"))
                .isEqualTo(new RawResult(true, Notice.text("Housing", "Course-Material")));
    }
}
