package dev.scopedharness.proxy.core;

import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;

class NoticeTest {

    @Test
    void isTheDesignTextVerbatim() {
        assertThat(Notice.text("Registrar", "Course-Material")).isEqualTo(
                "403 Permission denied: this message is in the label 'Registrar'. "
                        + "You may read only messages in the label 'Course-Material'.");
    }
}
