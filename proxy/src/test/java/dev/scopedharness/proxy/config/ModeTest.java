package dev.scopedharness.proxy.config;

import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class ModeTest {

    @Test
    void parsesTheTwoExactValues() {
        assertThat(Mode.parse("passthrough")).isEqualTo(Mode.PASSTHROUGH);
        assertThat(Mode.parse("enforcing")).isEqualTo(Mode.ENFORCING);
        assertThat(Mode.ENFORCING.wire()).isEqualTo("enforcing");
    }

    @Test
    void refusesEveryOtherSpelling() {
        for (String bad : new String[] {"PASSTHROUGH", "pass-through", "Enforcing", "", " enforcing", "${MODE}"}) {
            assertThatThrownBy(() -> Mode.parse(bad)).isInstanceOf(IllegalArgumentException.class);
        }
        assertThatThrownBy(() -> Mode.parse(null)).isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void propertiesRefuseABlankLabelOrVersion() {
        assertThatThrownBy(() -> new HarnessProperties("enforcing", " ", "logs/proxy", "0.1.0+abc"))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> new HarnessProperties("enforcing", "Course-Material", "logs/proxy", ""))
                .isInstanceOf(IllegalArgumentException.class);
        assertThat(new HarnessProperties("enforcing", "Course-Material", "logs/proxy", "0.1.0+abc").modeValue())
                .isEqualTo(Mode.ENFORCING);
    }
}
