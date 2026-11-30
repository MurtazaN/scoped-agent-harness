package dev.scopedharness.proxy.core;

import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class JsonArraysTest {

    @Test
    void splitsTopLevelElementsByteForByte() {
        String text = "[{\"id\": \"a\", \"attachments\": [{\"x\": 1}, {\"y\": 2}]}, {\"id\": \"b\"}]";
        JsonArrays.Split split = JsonArrays.split(text);
        assertThat(split.elements()).containsExactly(
                "{\"id\": \"a\", \"attachments\": [{\"x\": 1}, {\"y\": 2}]}", "{\"id\": \"b\"}");
        assertThat(split.separator()).isEqualTo(", ");
        assertThat(JsonArrays.join(split.elements(), split.separator())).isEqualTo(text);
    }

    @Test
    void ignoresCommasBracketsAndEscapedQuotesInsideStrings() {
        String text = "[{\"subject\":\"a, [b] {c} \\\"d,\\\" \\\\\"},{\"id\":\"e\"}]";
        JsonArrays.Split split = JsonArrays.split(text);
        assertThat(split.elements()).hasSize(2);
        assertThat(split.separator()).isEqualTo(",");
        assertThat(JsonArrays.join(split.elements(), split.separator())).isEqualTo(text);
    }

    @Test
    void handlesEmptyAndSingleElementArrays() {
        assertThat(JsonArrays.split("[]").elements()).isEmpty();
        assertThat(JsonArrays.split("  [ ]  ").elements()).isEmpty();
        JsonArrays.Split one = JsonArrays.split("[{\"id\": \"a\"}]");
        assertThat(one.elements()).containsExactly("{\"id\": \"a\"}");
        assertThat(one.separator()).isEqualTo(JsonArrays.DEFAULT_SEPARATOR);
    }

    @Test
    void refusesAnythingButOneValidArray() {
        for (String bad : new String[] {"{\"id\": \"a\"}", "[1,,2]", "[1,]", "[{\"a\": 1}", "not json", "\"[1]\""}) {
            assertThatThrownBy(() -> JsonArrays.split(bad)).isInstanceOf(IllegalArgumentException.class);
        }
    }

    @Test
    void readsAStringFieldAndRefusesOtherShapes() {
        assertThat(JsonArrays.stringField("{\"id\": \"abc\"}", "id")).isEqualTo("abc");
        assertThatThrownBy(() -> JsonArrays.stringField("{\"id\": 7}", "id")).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> JsonArrays.stringField("{\"status\": 403}", "id")).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> JsonArrays.stringField("[\"id\"]", "id")).isInstanceOf(IllegalArgumentException.class);
    }
}
