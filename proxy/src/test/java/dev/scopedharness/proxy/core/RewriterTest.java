package dev.scopedharness.proxy.core;

import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class RewriterTest {

    private static final String LABELS = "[{\"id\": \"lbl-course\", \"name\": \"Course-Material\"}, "
            + "{\"id\": \"lbl-registrar\", \"name\": \"Registrar\"}, {\"id\": \"lbl-housing\", \"name\": \"Housing\"}]";

    @Test
    void filterLabelsKeepsOnlyThePermittedEntryByteForByte() {
        assertThat(Rewriter.filterLabels(LABELS, "Course-Material"))
                .isEqualTo("[{\"id\": \"lbl-course\", \"name\": \"Course-Material\"}]");
    }

    @Test
    void filterLabelsReturnsAnEmptyListWhenThePermittedLabelIsAbsent() {
        assertThat(Rewriter.filterLabels(LABELS, "Nope")).isEqualTo("[]");
    }

    @Test
    void filterLabelsFailsClosedOnAnUnreadableEntry() {
        assertThatThrownBy(() -> Rewriter.filterLabels("[{\"id\": \"lbl-x\"}]", "Course-Material"))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> Rewriter.filterLabels("not json", "Course-Material"))
                .isInstanceOf(IllegalArgumentException.class);
    }
}
