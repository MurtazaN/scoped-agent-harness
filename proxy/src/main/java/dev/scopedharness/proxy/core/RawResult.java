package dev.scopedharness.proxy.core;

/** One tool result as the proxy sees it: the error flag and the single text payload. */
public record RawResult(boolean isError, String text) {
}
