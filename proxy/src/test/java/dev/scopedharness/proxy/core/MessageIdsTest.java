package dev.scopedharness.proxy.core;

import org.junit.jupiter.api.Test;

import java.util.HashMap;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class MessageIdsTest {

    @Test
    void readsTheEmailIdArgumentOfBothReadTools() {
        assertThat(MessageIds.fromArguments("get_email", Map.of("email_id", "aaaa"))).containsExactly("aaaa");
        assertThat(MessageIds.fromArguments("get_attachment_text", Map.of("email_id", "bbbb", "attachment_id", "a1")))
                .containsExactly("bbbb");
    }

    @Test
    void returnsNothingForOtherToolsOrAMissingId() {
        assertThat(MessageIds.fromArguments("search_emails", Map.of("email_id", "aaaa"))).isEmpty();
        assertThat(MessageIds.fromArguments("get_email", Map.of())).isEmpty();
        assertThat(MessageIds.fromArguments("get_email", Map.of("email_id", 7))).isEmpty();
        Map<String, Object> nullId = new HashMap<>();
        nullId.put("email_id", null);
        assertThat(MessageIds.fromArguments("get_email", nullId)).isEmpty();
        assertThat(MessageIds.fromArguments("get_email", null)).isEmpty();
    }

    @Test
    void readsSearchResultIdsInOrder() {
        String text = "[{\"id\": \"b1\", \"subject\": \"x\"}, {\"id\": \"a2\", \"subject\": \"y\"}]";
        assertThat(MessageIds.fromResult("search_emails", text)).containsExactly("b1", "a2");
        assertThat(MessageIds.fromResult("search_emails", "[]")).isEmpty();
        assertThat(MessageIds.fromResult("get_attachment_text", "{\"filename\": \"f.pdf\"}")).isEmpty();
    }

    @Test
    void failsClosedOnAResultItCannotRead() {
        assertThatThrownBy(() -> MessageIds.fromResult("search_emails", "[{\"subject\": \"no id\"}]"))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> MessageIds.fromResult("search_emails", "{\"id\": \"x\"}"))
                .isInstanceOf(IllegalArgumentException.class);
    }
}
