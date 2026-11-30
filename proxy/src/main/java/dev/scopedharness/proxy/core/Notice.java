package dev.scopedharness.proxy.core;

/** The one 403 notice text, design section 6.2 item 5. */
public final class Notice {

    private Notice() {
    }

    /** The notice naming the withheld label and the permitted label. */
    public static String text(String label, String permitted) {
        return "403 Permission denied: this message is in the label '" + label
                + "'. You may read only messages in the label '" + permitted + "'.";
    }
}
