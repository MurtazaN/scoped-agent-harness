package dev.scopedharness.proxy.config;

import org.springframework.boot.context.properties.ConfigurationProperties;

/** The harness.* settings, read once at startup; a blank or unknown value stops startup. */
@ConfigurationProperties("harness")
public record HarnessProperties(String mode, String permittedLabel, String logDir, String proxyVersion) {

    public HarnessProperties {
        Mode.parse(mode);
        requireText(permittedLabel, "harness.permitted-label");
        requireText(logDir, "harness.log-dir");
        requireText(proxyVersion, "harness.proxy-version");
    }

    /** The parsed mode. */
    public Mode modeValue() {
        return Mode.parse(mode);
    }

    private static void requireText(String value, String name) {
        if (value == null || value.isBlank()) {
            throw new IllegalArgumentException(name + " must not be blank");
        }
    }
}
