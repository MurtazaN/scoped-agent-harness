package dev.scopedharness.proxy.log;

import dev.scopedharness.proxy.config.HarnessProperties;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;
import tools.jackson.databind.json.JsonMapper;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.channels.FileChannel;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.concurrent.ConcurrentHashMap;

/** Appends log lines to <logDir>/<run_id>.jsonl, one lock per file. */
@Component
public class CallLogger {

    private static final JsonMapper JSON = JsonMapper.shared();

    private final Path dir;
    private final ConcurrentHashMap<String, Object> locks = new ConcurrentHashMap<>();

    @Autowired
    public CallLogger(HarnessProperties properties) throws IOException {
        this(Path.of(properties.logDir()));
    }

    public CallLogger(Path dir) throws IOException {
        this.dir = Files.createDirectories(dir);
    }

    /** Writes the line and forces it to disk before returning; every failure reaches the caller. */
    public void append(CallLogLine line) throws IOException {
        String name = line.runId() + ".jsonl";
        ByteBuffer bytes = ByteBuffer.wrap(
                (JSON.writeValueAsString(line.toJson()) + "\n").getBytes(StandardCharsets.UTF_8));
        synchronized (locks.computeIfAbsent(name, key -> new Object())) {
            try (FileChannel channel = FileChannel.open(dir.resolve(name),
                    StandardOpenOption.CREATE, StandardOpenOption.WRITE, StandardOpenOption.APPEND)) {
                while (bytes.hasRemaining()) {
                    channel.write(bytes);
                }
                channel.force(false);
            }
        }
    }

    public Path dir() {
        return dir;
    }
}
