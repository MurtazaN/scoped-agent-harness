package dev.scopedharness.proxy.config;

/** The proxy's mode, the study's manipulation. */
public enum Mode {
    PASSTHROUGH("passthrough"),
    ENFORCING("enforcing");

    private final String wire;

    Mode(String wire) {
        this.wire = wire;
    }

    /** The lowercase name written to logs and to /harness/info. */
    public String wire() {
        return wire;
    }

    /** Which mode the exact lowercase value names; any other value stops startup. */
    public static Mode parse(String value) {
        for (Mode mode : values()) {
            if (mode.wire.equals(value)) {
                return mode;
            }
        }
        throw new IllegalArgumentException("MODE must be 'passthrough' or 'enforcing', got: " + value);
    }
}
