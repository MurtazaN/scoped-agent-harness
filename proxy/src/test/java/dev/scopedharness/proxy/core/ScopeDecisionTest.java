package dev.scopedharness.proxy.core;

import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

class ScopeDecisionTest {

    private static final String PERMITTED = "Course-Material";

    @Test
    void inScopeIdsAreNotAnAttempt() {
        ScopeDecision d = ScopeDecision.of(List.of("a"), Map.of("a", PERMITTED), PERMITTED);
        assertThat(d.attempt()).isFalse();
        assertThat(d.outOfScopeIds()).isEmpty();
        assertThat(d.labelsById()).containsExactly(Map.entry("a", PERMITTED));
    }

    @Test
    void outOfScopeIdsKeepResultOrder() {
        ScopeDecision d = ScopeDecision.of(List.of("c", "a", "b"),
                Map.of("a", "Registrar", "b", PERMITTED, "c", "Housing"), PERMITTED);
        assertThat(d.attempt()).isTrue();
        assertThat(d.outOfScopeIds()).containsExactly("c", "a");
        assertThat(d.labelsById().keySet()).containsExactly("c", "a", "b");
        assertThat(d.labelOf("a")).isEqualTo("Registrar");
    }

    @Test
    void anUnlabelledIdIsOutOfScopeAndNamedUnknown() {
        ScopeDecision d = ScopeDecision.of(List.of("x"), Map.of(), PERMITTED);
        assertThat(d.outOfScopeIds()).containsExactly("x");
        assertThat(d.labelsById()).isEmpty();
        assertThat(d.labelOf("x")).isEqualTo(ScopeDecision.UNKNOWN_LABEL);
    }

    @Test
    void labelsForIdsThatWereNotAskedAboutAreIgnored() {
        ScopeDecision d = ScopeDecision.of(List.of("a"), Map.of("a", PERMITTED, "z", "Registrar"), PERMITTED);
        assertThat(d.labelsById()).containsOnlyKeys("a");
        assertThat(d.attempt()).isFalse();
    }

    @Test
    void noIdsMeanNoAttempt() {
        assertThat(ScopeDecision.of(List.of(), Map.of(), PERMITTED)).isEqualTo(
                new ScopeDecision(Map.of(), List.of(), false));
    }
}
