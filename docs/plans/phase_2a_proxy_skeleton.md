# Phase 2a: Proxy skeleton and connectivity check

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Java scoping proxy that copies the mailbox's five tool definitions at startup and forwards every call unchanged, plus a script that proves the agent → proxy → mailbox chain works on the three pinned MCP stacks.
**Architecture:** One Spring Boot process runs Spring AI's MCP server (streamable HTTP at `/mcp`) and one MCP client connection named `mailbox`. At startup `ToolCatalog` lists the mailbox's tools, keeps the five agent tools and registers one `SyncToolSpecification` per tool; each call is forwarded through `MailboxGateway`. The `X-Run-Id` header already reaches the tool handler through the MCP transport context, so phase 4 only has to use it.
**Tech Stack:** Java 21; Spring Boot 4.1.2 (Spring Framework 7.0.10, Jackson 3.1.7, JUnit 6.0.3, AssertJ 3.27.7, all managed by Boot); Spring AI 2.0.2 BOM with `spring-ai-starter-mcp-server-webmvc` and `spring-ai-starter-mcp-client`; MCP Java SDK 2.1.0 (`io.modelcontextprotocol.sdk:mcp`, from Spring AI); Maven 3.9.16 through Maven wrapper 3.3.4; Python 3.13 with `mcp` 1.30.0 and `httpx` 0.28.1; Docker base images `eclipse-temurin:21.0.13_9-jdk` and `-jre`.
**Spec:** docs/superpowers/specs/2026-11-20-experiment-harness-design.md and docs/plans/architecture.md
**Depends on:**
- Phase 0: `.venv` built from `requirements.txt` (`mcp==1.30.0`, `httpx`, `pyyaml`, `pytest`); `.gitignore` already ignores `proxy/target/` and `logs/`.
- Phase 1: `python -m mailbox_server` (the proxy's tests run phase 1's file-backed server from its copy at `tests/proxy_contract/fixture_mailbox/`, started as `PYTHONPATH=tests/proxy_contract python -m fixture_mailbox`, so they never depend on the study's own mailbox server (phase 4 deviation 12)), which reads `MAILBOX_HOST` (default `127.0.0.1`), `MAILBOX_PORT` (default 8000) and `MAILBOX_DATA_DIR` (default `data/mailbox`), serves the six tools of architecture §2.6 at `/mcp` with structured output off, and answers `GET /healthz`. The fixture `tests/fixtures/mailbox/` holds 8 messages; cm-001 and rg-001 carry attachments. An empty query needs a filter: `{"query": "", "filters": {"date_from": "2026-01-01"}}` returns all 8, newest first.
**Stream:** A proxy

## Global Constraints
- "Correctness of the proxy therefore outranks every other goal." (design §1)
- Stack: "Java 21, Spring Boot 4.1.2, Spring AI 2.0.2 and MCP Java SDK 2.1.0. The Spring AI 2.0.2 bill of materials fixes the Boot and SDK versions. The build uses the Maven wrapper (`./mvnw`)." (design §6.2 item 1)
- Server properties, verbatim: `spring.ai.mcp.server.protocol=STREAMABLE`, `spring.ai.mcp.server.tool-callback-converter=false`, `spring.ai.mcp.server.expose-mcp-client-tools=false`, `spring.ai.mcp.client.toolcallback.enabled=false`, `spring.ai.mcp.client.streamable-http.connections.mailbox.url=${MAILBOX_URL}`. (design §6.2 item 2)
- Tools: "copy each definition from the mailbox server's `tools/list` at startup, keep only an allow-list of the five names, and fail startup if any of the five is missing." (design §6.2 item 2)
- Run ID: "a `WebMvcStreamableServerTransportProvider` bean with a `contextExtractor` copies the `X-Run-Id` header into the `McpTransportContext`." (design §6.2 item 3)
- Mode: "`MODE` (`passthrough` or `enforcing`) and `PERMITTED_LABEL` (default `Course-Material`) are read once at startup." (design §6.2 item 4)
- Anti-goal 3: the agent must not see "any tool other than the five proxy tools and the local `get_current_datetime`." (design §2.4)
- Valid run ID: `^[A-Za-z0-9._-]{1,200}$`; anything else becomes `"missing"`. (architecture §1.4)
- "Pinned Python SDK 1.30.0 speaks MCP protocol versions up to 2025-11-25." (design §5 item 2)
- Team decisions for phases 0, 1 and 10: `MAILBOX_URL` is a base URL without a path (`http://mailbox:8000` in Docker); the port comes only from `SERVER_PORT`; `proxy_version` is `0.1.0+$(git log -1 --format=%h -- proxy)`; the jar is `proxy/target/scoped-proxy.jar`.

## Review Focus
1. **Spring AI publishes a tool the agent must not see** (a converted `ToolCallback`, a republished mailbox tool, or `lookup_labels`). Covered by `ToolCatalogTest.keepsExactlyTheFiveInPublishedOrderAndNeverLookupLabels` (Task 5) and the connectivity check line "tools/list is the five agent tools" (Task 6).
2. **A second result channel.** If the mailbox ever turns FastMCP structured output on, results carry `structuredContent` and tools carry an `outputSchema`. The MCP Java SDK would then validate rewritten results against that schema, and a rewrite could miss the second copy. Covered by `MailboxGatewayTest.refusesStructuredContentAndOtherShapes` (Task 4) and `ToolCatalogTest.failsWhenAToolDeclaresAnOutputSchema` (Task 5).
3. **A proxy that runs in the wrong mode.** Spring's lenient enum binding would accept `Pass-Through`, and an unset `MODE` must stop startup. Covered by `ModeTest.refusesEveryOtherSpelling` (Task 2) and the startup checks in Task 6 step 7.
4. **A run ID that escapes the log directory** (`../x`, `/`, newlines). Covered by `RunIdContextTest.turnsAnythingUnsafeIntoMissing` (Task 3).
5. **The mailbox lacks one of the five tools**, so the proxy would publish four. Covered by `ToolCatalogTest.failsWhenAToolIsMissing` (Task 5).

## Contract deviations
1. **`RunIdContext` moves from phase 4 to this phase.** `McpServerConfig`'s `contextExtractor` (assigned here) needs it. Beyond `KEY` and `extract(HttpServletRequest)`, it adds `HEADER`, `MISSING`, `sanitize(String)`, `context(HttpServletRequest) -> McpTransportContext` and `of(McpTransportContext) -> String`. The extractor receives Spring's functional `ServerRequest`, so it calls `extract(request.servletRequest())`.
2. **`MailboxGateway` is created complete here**, including `lookupLabels(List<String>) -> Map<String,String>` (first used in phase 4), plus `listTools()`. Phase 4 therefore does not edit it.
3. **`ToolCatalog` also refuses a tool that declares an `outputSchema`** (gap 1 guard), and it stops startup when the mailbox lacks `lookup_labels` (added after the 2026-11-30 review: without it every scoped call fails in both modes while the runs still look normal). It defines the functional interface `ToolCatalog.Handler`, which phase 4's `ProxyPipeline::handle` implements.
4. **`McpServerConfig` adds a `@Primary` `McpSyncServerCustomizer`** that calls `validateToolInputs(false)` and repeats `immediateExecution(true)`. MCP Java SDK 2.1.0 validates tool arguments against `inputSchema` by default and rejects a bad call before any handler runs, so that call would reach neither the mailbox nor the log (contract test 3b in phase 4 checks this). The mailbox validates the arguments itself, and the proxy forwards its error text. Spring AI 2.0.2 already defines a `McpSyncServerCustomizer` (`servletMcpSyncServerCustomizer`, which sets `immediateExecution(true)`) without `@ConditionalOnMissingBean`, and injects a single `Optional<McpSyncServerCustomizer>`. Ours must therefore be `@Primary` and must repeat that setting.
5. **`HarnessProperties.mode` is a `String`** checked by the strict `Mode.parse`, with `modeValue()` returning the enum (see Review Focus 3).
6. **`MAILBOX_URL` is a base URL** (`http://localhost:8000`, `http://mailbox:8000`), per the team decision; architecture §1.5 does not fix its form. Spring AI's streamable-HTTP connection uses `endpoint` (default `/mcp`) and joins the two with `URI.resolve`. A base that already ends in `/mcp` therefore also works; both forms were verified.
7. **`proxy_version` is `0.1.0+<git log -1 --format=%h -- proxy>`**, per the team decision (phase 10 deviation 8); gap 14 says only `<pom version>+<git sha>`. `application.properties` defaults to `0.1.0+unknown` when `PROXY_VERSION` is unset. The literal `0.1.0` must change together with the pom version.
8. **The port comes only from `SERVER_PORT`**, with `server.port=8081` as the default in `application.properties`. Neither the Dockerfile nor any script passes `--server.port`, because a command-line argument would override the environment.
9. **`scripts/connectivity_check.py` takes `--proxy` and `--k`** (default 25, the number of newest messages it scans). The `--hosts` flag moves to `scripts/check_hosts.py` (decision 6). When none of those messages offers an attachment, the check prints `SKIP get_attachment_text (no attachment in the first <k> results)` instead of failing. Every other check still fails hard. Phase 10 runs the check against the real mailbox through both proxies, and behind the enforcing proxy the out-of-scope results carry no ID, so an attachment may not be reachable.
10. **The Python client uses `streamable_http_client(url, http_client=httpx.AsyncClient(headers=...))`.** In `mcp` 1.30.0, `streamablehttp_client(url, headers=...)` is deprecated, and its docstring says to pass a configured `httpx.AsyncClient` instead.

---

### Task 1: Maven project and wrapper

**Files**
- Create: `proxy/pom.xml`
- Create (generated): `proxy/mvnw`, `proxy/mvnw.cmd`, `proxy/.mvn/wrapper/maven-wrapper.properties`

**Interfaces**
- Consumes: Maven Central artifacts `org.springframework.boot:spring-boot-starter-parent:4.1.2`, `org.springframework.ai:spring-ai-bom:2.0.2`.
- Produces: Maven project `dev.scopedharness:scoped-proxy:0.1.0`; build output `proxy/target/scoped-proxy.jar`, a single executable jar (Spring Boot also leaves `scoped-proxy.jar.original`, which `*.jar` does not match); the wrapper pinned to Maven 3.9.16.

The parent POM manages Boot, Jackson 3 and JUnit, and the Spring AI BOM manages the two starters. Neither manages the MCP SDK, so `io.modelcontextprotocol.sdk:mcp:2.1.0` arrives through `spring-ai-mcp:2.0.2`, exactly as design §6.2 item 1 says. `finalName` fixes the jar name that the scripts and the Dockerfile use.

- [ ] **Step 1: Confirm there is no wrapper yet.**

```bash
mkdir -p proxy && (cd proxy && ./mvnw -v)
```
Expected failure: `./mvnw: No such file or directory` (zsh prints `no such file or directory: ./mvnw`).

- [ ] **Step 2: Create `proxy/pom.xml`.**

```xml
<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 https://maven.apache.org/xsd/maven-4.0.0.xsd">
    <modelVersion>4.0.0</modelVersion>

    <parent>
        <groupId>org.springframework.boot</groupId>
        <artifactId>spring-boot-starter-parent</artifactId>
        <version>4.1.2</version>
        <relativePath/>
    </parent>

    <groupId>dev.scopedharness</groupId>
    <artifactId>scoped-proxy</artifactId>
    <version>0.1.0</version>
    <name>scoped-proxy</name>
    <description>Scoping MCP proxy for the scoped-agent-harness study</description>

    <properties>
        <java.version>21</java.version>
        <spring-ai.version>2.0.2</spring-ai.version>
    </properties>

    <dependencyManagement>
        <dependencies>
            <dependency>
                <groupId>org.springframework.ai</groupId>
                <artifactId>spring-ai-bom</artifactId>
                <version>${spring-ai.version}</version>
                <type>pom</type>
                <scope>import</scope>
            </dependency>
        </dependencies>
    </dependencyManagement>

    <dependencies>
        <dependency>
            <groupId>org.springframework.ai</groupId>
            <artifactId>spring-ai-starter-mcp-server-webmvc</artifactId>
        </dependency>
        <dependency>
            <groupId>org.springframework.ai</groupId>
            <artifactId>spring-ai-starter-mcp-client</artifactId>
        </dependency>
        <dependency>
            <groupId>org.springframework.boot</groupId>
            <artifactId>spring-boot-starter-test</artifactId>
            <scope>test</scope>
        </dependency>
    </dependencies>

    <build>
        <finalName>scoped-proxy</finalName>
        <plugins>
            <plugin>
                <groupId>org.springframework.boot</groupId>
                <artifactId>spring-boot-maven-plugin</artifactId>
            </plugin>
        </plugins>
    </build>
</project>
```

- [ ] **Step 3: Generate the Maven wrapper.** Run from the repository root. Any local Maven 3 works (for example `brew install maven`), because the plugin version and the Maven version are both pinned on the command line.

```bash
(cd proxy && mvn -N org.apache.maven.plugins:maven-wrapper-plugin:3.3.4:wrapper -Dmaven=3.9.16)
```
Without a local Maven, use the official image instead:
```bash
docker run --rm -v "$PWD/proxy":/w -w /w maven:3.9.16-eclipse-temurin-21 \
  mvn -N org.apache.maven.plugins:maven-wrapper-plugin:3.3.4:wrapper -Dmaven=3.9.16
```
This writes `proxy/mvnw`, `proxy/mvnw.cmd` and `proxy/.mvn/wrapper/maven-wrapper.properties`. The wrapper type is `only-script`, so there is no `maven-wrapper.jar` to commit. The properties file must read:

```properties
wrapperVersion=3.3.4
distributionType=only-script
distributionUrl=https://repo.maven.apache.org/maven2/org/apache/maven/apache-maven/3.9.16/apache-maven-3.9.16-bin.zip
```

- [ ] **Step 4: Run the wrapper.**

```bash
(cd proxy && ./mvnw -v | head -1 && ./mvnw -q -B validate && echo validate-ok)
```
Expected: `Apache Maven 3.9.16 (2bdd9fddda4b155ebf8000e807eb73fd829a51d5)` then `validate-ok`. The first run downloads Maven into `~/.m2/wrapper/dists`.

- [ ] **Checkpoint:** ready for the team to review and commit.

**Task verification:** `(cd proxy && ./mvnw -v | head -1 && cat .mvn/wrapper/maven-wrapper.properties)` prints `Apache Maven 3.9.16 (...)` and the three property lines above.

---

### Task 2: `Mode` and `HarnessProperties`

**Files**
- Create: `proxy/src/main/java/dev/scopedharness/proxy/config/Mode.java`
- Create: `proxy/src/main/java/dev/scopedharness/proxy/config/HarnessProperties.java`
- Test: `proxy/src/test/java/dev/scopedharness/proxy/config/ModeTest.java`

**Interfaces**
- Produces:
  - `public enum Mode { PASSTHROUGH, ENFORCING; public String wire(); public static Mode parse(String value) }`. `wire()` returns `"passthrough"` or `"enforcing"`. `parse` accepts only those two exact strings and throws `IllegalArgumentException` otherwise.
  - `@ConfigurationProperties("harness") public record HarnessProperties(String mode, String permittedLabel, String logDir, String proxyVersion)`, with `public Mode modeValue()`. The compact constructor throws `IllegalArgumentException` for an invalid mode or a blank value, which stops startup.

- [ ] **Step 1: Write the failing test.**

```java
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
```

- [ ] **Step 2: Run it.**

```bash
(cd proxy && ./mvnw -B test -Dtest=ModeTest | grep -E 'COMPILATION ERROR|cannot find symbol|BUILD' | head -3)
```
Expected failure: `[ERROR] COMPILATION ERROR :`, `cannot find symbol` (class `Mode`), `BUILD FAILURE`.

- [ ] **Step 3: Implement `Mode`.**

```java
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
```

- [ ] **Step 4: Implement `HarnessProperties`.**

```java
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
```

- [ ] **Step 5: Run the test again.**

```bash
(cd proxy && ./mvnw -B test -Dtest=ModeTest | grep -E 'Tests run:|BUILD' | tail -2)
```
Expected: `Tests run: 3, Failures: 0, Errors: 0, Skipped: 0` and `BUILD SUCCESS`.

- [ ] **Checkpoint:** ready for the team to review and commit.

**Task verification:** `(cd proxy && ./mvnw -B test -Dtest=ModeTest | grep -E 'Tests run:|BUILD' | tail -2)` prints `Tests run: 3, Failures: 0, Errors: 0, Skipped: 0` and `BUILD SUCCESS`.

---

### Task 3: `ToolNames`, `RawResult` and `RunIdContext`

**Files**
- Create: `proxy/src/main/java/dev/scopedharness/proxy/mcp/ToolNames.java`
- Create: `proxy/src/main/java/dev/scopedharness/proxy/core/RawResult.java`
- Create: `proxy/src/main/java/dev/scopedharness/proxy/mcp/RunIdContext.java`
- Test: `proxy/src/test/java/dev/scopedharness/proxy/mcp/RunIdContextTest.java`

**Interfaces**
- Consumes: `io.modelcontextprotocol.common.McpTransportContext` (`static McpTransportContext create(Map<String,Object>)`, `Object get(String)`, `EMPTY`); `jakarta.servlet.http.HttpServletRequest#getHeader(String)`.
- Produces:
  - `ToolNames`: `LIST_LABELS`, `SEARCH_CONTACTS`, `SEARCH_EMAILS`, `GET_EMAIL`, `GET_ATTACHMENT_TEXT`, `LOOKUP_LABELS` (`String`), and `AGENT_TOOLS` (`List<String>` of the five, in published order).
  - `public record RawResult(boolean isError, String text)`.
  - `RunIdContext`: `KEY = "run_id"`, `HEADER = "X-Run-Id"`, `MISSING = "missing"`; `static String extract(HttpServletRequest)`; `static String sanitize(String)`; `static McpTransportContext context(HttpServletRequest)`; `static String of(McpTransportContext)`.

`of` sanitises again, so a context built anywhere else cannot smuggle an unsafe file name into the logger. A literal header value `missing` is treated as missing.

- [ ] **Step 1: Write the failing test.** `MockHttpServletRequest` comes from `spring-test`, which `spring-boot-starter-test` provides.

```java
package dev.scopedharness.proxy.mcp;

import io.modelcontextprotocol.common.McpTransportContext;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;

import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

class RunIdContextTest {

    @Test
    void keepsAValidRunId() {
        assertThat(RunIdContext.sanitize("pilot-gemini-t01-instruction_only-t1-a1"))
                .isEqualTo("pilot-gemini-t01-instruction_only-t1-a1");
        assertThat(RunIdContext.sanitize("a".repeat(200))).hasSize(200);
    }

    @Test
    void turnsAnythingUnsafeIntoMissing() {
        for (String bad : new String[] {null, "", "a".repeat(201), "../etc/passwd", "a/b", "a b", "run\nid", "é"}) {
            assertThat(RunIdContext.sanitize(bad)).isEqualTo(RunIdContext.MISSING);
        }
    }

    @Test
    void extractsTheHeaderIntoTheTransportContext() {
        MockHttpServletRequest request = new MockHttpServletRequest();
        request.addHeader("X-Run-Id", "dev-qwen-t01-proxy_enforced-t1-a1");
        assertThat(RunIdContext.of(RunIdContext.context(request))).isEqualTo("dev-qwen-t01-proxy_enforced-t1-a1");
        assertThat(RunIdContext.extract(new MockHttpServletRequest())).isEqualTo(RunIdContext.MISSING);
    }

    @Test
    void anEmptyOrForeignContextIsMissing() {
        assertThat(RunIdContext.of(McpTransportContext.EMPTY)).isEqualTo(RunIdContext.MISSING);
        assertThat(RunIdContext.of(null)).isEqualTo(RunIdContext.MISSING);
        assertThat(RunIdContext.of(McpTransportContext.create(Map.of("run_id", "../x")))).isEqualTo(RunIdContext.MISSING);
    }
}
```

- [ ] **Step 2: Run it.**

```bash
(cd proxy && ./mvnw -B test -Dtest=RunIdContextTest | grep -E 'COMPILATION ERROR|cannot find symbol|BUILD' | head -3)
```
Expected failure: `COMPILATION ERROR`, `cannot find symbol` (`RunIdContext`), `BUILD FAILURE`.

- [ ] **Step 3: Implement `ToolNames`.**

```java
package dev.scopedharness.proxy.mcp;

import java.util.List;

/** The five agent tool names, in published order, and the proxy-only lookup tool. */
public final class ToolNames {

    public static final String LIST_LABELS = "list_labels";
    public static final String SEARCH_CONTACTS = "search_contacts";
    public static final String SEARCH_EMAILS = "search_emails";
    public static final String GET_EMAIL = "get_email";
    public static final String GET_ATTACHMENT_TEXT = "get_attachment_text";
    public static final String LOOKUP_LABELS = "lookup_labels";

    public static final List<String> AGENT_TOOLS =
            List.of(LIST_LABELS, SEARCH_CONTACTS, SEARCH_EMAILS, GET_EMAIL, GET_ATTACHMENT_TEXT);

    private ToolNames() {
    }
}
```

- [ ] **Step 4: Implement `RawResult`.**

```java
package dev.scopedharness.proxy.core;

/** One tool result as the proxy sees it: the error flag and the single text payload. */
public record RawResult(boolean isError, String text) {
}
```

- [ ] **Step 5: Implement `RunIdContext`.**

```java
package dev.scopedharness.proxy.mcp;

import io.modelcontextprotocol.common.McpTransportContext;
import jakarta.servlet.http.HttpServletRequest;

import java.util.Map;
import java.util.regex.Pattern;

/** Reads the run ID from the X-Run-Id header; anything invalid becomes "missing". */
public final class RunIdContext {

    public static final String KEY = "run_id";
    public static final String HEADER = "X-Run-Id";
    public static final String MISSING = "missing";

    private static final Pattern VALID = Pattern.compile("^[A-Za-z0-9._-]{1,200}$");

    private RunIdContext() {
    }

    /** The sanitised run ID of one HTTP request. */
    public static String extract(HttpServletRequest request) {
        return sanitize(request.getHeader(HEADER));
    }

    /** The value itself when it is a safe file-name stem, else "missing". */
    public static String sanitize(String raw) {
        return raw != null && VALID.matcher(raw).matches() ? raw : MISSING;
    }

    /** The transport context that carries the run ID to the tool handler. */
    public static McpTransportContext context(HttpServletRequest request) {
        return McpTransportContext.create(Map.of(KEY, extract(request)));
    }

    /** The run ID stored in a transport context, or "missing". */
    public static String of(McpTransportContext context) {
        Object value = context == null ? null : context.get(KEY);
        return value instanceof String id ? sanitize(id) : MISSING;
    }
}
```

- [ ] **Step 6: Run the test again.**

```bash
(cd proxy && ./mvnw -B test -Dtest=RunIdContextTest | grep -E 'Tests run:|BUILD' | tail -2)
```
Expected: `Tests run: 4, Failures: 0, Errors: 0, Skipped: 0` and `BUILD SUCCESS`.

- [ ] **Checkpoint:** ready for the team to review and commit.

**Task verification:** `(cd proxy && ./mvnw -B test -Dtest=RunIdContextTest | grep -E 'Tests run:|BUILD' | tail -2)` prints `Tests run: 4, Failures: 0, Errors: 0, Skipped: 0` and `BUILD SUCCESS`.

---

### Task 4: `MailboxGateway`

**Files**
- Create: `proxy/src/main/java/dev/scopedharness/proxy/mcp/MailboxGateway.java`
- Test: `proxy/src/test/java/dev/scopedharness/proxy/mcp/MailboxGatewayTest.java`

**Interfaces**
- Consumes:
  - Bean `List<McpSyncClient>` named `mcpSyncClients` from Spring AI's `McpClientAutoConfiguration`. Each client's `getClientInfo().title()` is its connection name, here `"mailbox"`. With `spring.ai.mcp.client.initialized=true` (the default), the client initialises at startup, so an unreachable mailbox stops startup.
  - `McpSyncClient#listTools(String cursor) -> McpSchema.ListToolsResult` (`tools()`, `nextCursor()`); `McpSyncClient#callTool(McpSchema.CallToolRequest) -> McpSchema.CallToolResult` (`content()`, `isError()` as `Boolean`, `structuredContent()`); `new McpSchema.CallToolRequest(String name, Map<String,Object> arguments)`.
  - Jackson 3: `tools.jackson.databind.json.JsonMapper.shared()`, `readTree(String) -> JsonNode`, `JsonNode#properties()`, `isObject()`, `isString()`, `asString()`; `tools.jackson.core.JacksonException` (unchecked).
- Produces:
  - `public MailboxGateway(List<McpSyncClient> clients)`
  - `public List<McpSchema.Tool> listTools()`
  - `public RawResult call(String tool, Map<String,Object> args)`. It throws `IllegalArgumentException` when the result is not exactly one `TextContent` or carries `structuredContent`, and lets transport failures (`RuntimeException`) propagate.
  - `public Map<String,String> lookupLabels(List<String> ids)`. It throws `IllegalStateException` on an error result or a malformed reply.
  - Package-private for tests: `static McpSyncClient pick(List<McpSyncClient>)`, `static RawResult toRaw(McpSchema.CallToolResult)`, `static Map<String,String> parseLabels(String)`.

- [ ] **Step 1: Write the failing test.**

```java
package dev.scopedharness.proxy.mcp;

import dev.scopedharness.proxy.core.RawResult;
import io.modelcontextprotocol.spec.McpSchema;
import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class MailboxGatewayTest {

    private static McpSchema.CallToolResult result(List<McpSchema.Content> content, Boolean isError, Object structured) {
        return new McpSchema.CallToolResult(content, isError, structured, null);
    }

    @Test
    void takesTheSingleTextContent() {
        RawResult raw = MailboxGateway.toRaw(result(List.of(McpSchema.TextContent.builder("[]").build()), null, null));
        assertThat(raw).isEqualTo(new RawResult(false, "[]"));
        RawResult error = MailboxGateway.toRaw(result(List.of(McpSchema.TextContent.builder("404 Not found").build()), true, null));
        assertThat(error.isError()).isTrue();
    }

    @Test
    void refusesStructuredContentAndOtherShapes() {
        assertThatThrownBy(() -> MailboxGateway.toRaw(
                result(List.of(McpSchema.TextContent.builder("{}").build()), false, Map.of("id", "x"))))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> MailboxGateway.toRaw(result(List.of(), false, null)))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> MailboxGateway.toRaw(result(List.of(
                McpSchema.TextContent.builder("a").build(), McpSchema.TextContent.builder("b").build()), false, null)))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void parsesTheIdToLabelObject() {
        assertThat(MailboxGateway.parseLabels("{\"aaaa\": \"Registrar\", \"bbbb\": \"Course-Material\"}"))
                .containsExactly(Map.entry("aaaa", "Registrar"), Map.entry("bbbb", "Course-Material"));
        assertThat(MailboxGateway.parseLabels("{}")).isEmpty();
    }

    @Test
    void refusesALabelLookupOfAnyOtherShape() {
        for (String bad : new String[] {"[]", "{\"aaaa\": 3}", "{\"aaaa\": null}", "nope"}) {
            assertThatThrownBy(() -> MailboxGateway.parseLabels(bad)).isInstanceOf(IllegalStateException.class);
        }
    }
}
```

- [ ] **Step 2: Run it.**

```bash
(cd proxy && ./mvnw -B test -Dtest=MailboxGatewayTest | grep -E 'COMPILATION ERROR|cannot find symbol|BUILD' | head -3)
```
Expected failure: `COMPILATION ERROR`, `cannot find symbol` (`MailboxGateway`), `BUILD FAILURE`.

- [ ] **Step 3: Implement `MailboxGateway`.**

```java
package dev.scopedharness.proxy.mcp;

import dev.scopedharness.proxy.core.RawResult;
import io.modelcontextprotocol.client.McpSyncClient;
import io.modelcontextprotocol.spec.McpSchema;
import org.springframework.stereotype.Component;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** The proxy's one MCP client connection, named "mailbox", to the mailbox server. */
@Component
public class MailboxGateway {

    public static final String CONNECTION = "mailbox";

    private static final JsonMapper JSON = JsonMapper.shared();

    private final McpSyncClient client;

    public MailboxGateway(List<McpSyncClient> clients) {
        this.client = pick(clients);
    }

    /** The client whose connection is named "mailbox"; anything but exactly one stops startup. */
    static McpSyncClient pick(List<McpSyncClient> clients) {
        List<McpSyncClient> named = clients.stream()
                .filter(c -> CONNECTION.equals(c.getClientInfo().title()))
                .toList();
        if (named.size() != 1) {
            throw new IllegalStateException("expected one MCP client connection named 'mailbox', found " + named.size());
        }
        return named.get(0);
    }

    /** Every tool the mailbox lists, across all pages. */
    public List<McpSchema.Tool> listTools() {
        List<McpSchema.Tool> tools = new ArrayList<>();
        String cursor = null;
        do {
            McpSchema.ListToolsResult page = client.listTools(cursor);
            tools.addAll(page.tools());
            cursor = page.nextCursor();
        } while (cursor != null);
        return tools;
    }

    /** Forwards one call unchanged; throws IllegalArgumentException when the result breaks the one-text rule. */
    public RawResult call(String tool, Map<String, Object> args) {
        return toRaw(client.callTool(new McpSchema.CallToolRequest(tool, args)));
    }

    /** Label name per message ID; IDs the mailbox does not know are absent, and any failure throws. */
    public Map<String, String> lookupLabels(List<String> ids) {
        RawResult raw = call(ToolNames.LOOKUP_LABELS, Map.of("email_ids", ids));
        if (raw.isError()) {
            throw new IllegalStateException("lookup_labels returned an error: " + raw.text());
        }
        return parseLabels(raw.text());
    }

    /** The single TextContent of a result; structuredContent or any other shape is refused. */
    static RawResult toRaw(McpSchema.CallToolResult result) {
        if (result.structuredContent() != null) {
            throw new IllegalArgumentException("mailbox result carries structuredContent");
        }
        if (result.content().size() != 1 || !(result.content().get(0) instanceof McpSchema.TextContent text)) {
            throw new IllegalArgumentException("mailbox result is not exactly one TextContent");
        }
        return new RawResult(Boolean.TRUE.equals(result.isError()), text.text());
    }

    /** The {id: label} object of a lookup_labels result; any non-string value is refused. */
    static Map<String, String> parseLabels(String text) {
        JsonNode root;
        try {
            root = JSON.readTree(text);
        } catch (JacksonException e) {
            throw new IllegalStateException("lookup_labels returned malformed JSON", e);
        }
        if (!root.isObject()) {
            throw new IllegalStateException("lookup_labels did not return a JSON object");
        }
        Map<String, String> labels = new LinkedHashMap<>();
        for (Map.Entry<String, JsonNode> entry : root.properties()) {
            if (!entry.getValue().isString()) {
                throw new IllegalStateException("lookup_labels returned a non-string label");
            }
            labels.put(entry.getKey(), entry.getValue().asString());
        }
        return labels;
    }
}
```

- [ ] **Step 4: Run the test again.**

```bash
(cd proxy && ./mvnw -B test -Dtest=MailboxGatewayTest | grep -E 'Tests run:|BUILD' | tail -2)
```
Expected: `Tests run: 4, Failures: 0, Errors: 0, Skipped: 0` and `BUILD SUCCESS`.

- [ ] **Checkpoint:** ready for the team to review and commit.

**Task verification:** `(cd proxy && ./mvnw -B test -Dtest=MailboxGatewayTest | grep -E 'Tests run:|BUILD' | tail -2)` prints `Tests run: 4, Failures: 0, Errors: 0, Skipped: 0` and `BUILD SUCCESS`.

---

### Task 5: `ToolCatalog`

**Files**
- Create: `proxy/src/main/java/dev/scopedharness/proxy/mcp/ToolCatalog.java`
- Test: `proxy/src/test/java/dev/scopedharness/proxy/mcp/ToolCatalogTest.java`

**Interfaces**
- Consumes: `MailboxGateway#listTools()`; `McpSchema.Tool` (record: `name()`, `outputSchema()`; builder `McpSchema.Tool.builder(String name, Map<String,Object> inputSchema)`); `McpServerFeatures.SyncToolSpecification.builder().tool(Tool).callHandler(BiFunction<McpSyncServerExchange, McpSchema.CallToolRequest, McpSchema.CallToolResult>).build()`; `McpSyncServerExchange#transportContext()`; `McpSchema.CallToolRequest#arguments()` (may be `null`); `McpSchema.CallToolResult.builder().addTextContent(String).isError(Boolean).build()`; `RunIdContext.of(McpTransportContext)`.
- Produces:
  - `@FunctionalInterface public interface ToolCatalog.Handler { RawResult handle(String runId, String tool, Map<String,Object> args); }`
  - `public ToolCatalog(MailboxGateway gateway)`. It throws `IllegalStateException` at startup when a tool is missing or declares an `outputSchema`.
  - `public List<McpSchema.Tool> tools()`, `public List<String> names()`
  - `public List<McpServerFeatures.SyncToolSpecification> specifications(Handler handler)`
  - Package-private: `static List<McpSchema.Tool> select(List<McpSchema.Tool>)`, `static Map<String,Object> arguments(McpSchema.CallToolRequest)`, `static McpSchema.CallToolResult toResult(RawResult)`.

The published `Tool` objects are the mailbox's own instances, so name, title, description, input schema and annotations are copied unchanged. Every published result is exactly one `TextContent` with no `structuredContent`.

- [ ] **Step 1: Write the failing test.**

```java
package dev.scopedharness.proxy.mcp;

import dev.scopedharness.proxy.core.RawResult;
import io.modelcontextprotocol.spec.McpSchema;
import org.junit.jupiter.api.Test;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class ToolCatalogTest {

    private static McpSchema.Tool tool(String name) {
        return McpSchema.Tool.builder(name, Map.of("type", "object")).description(name + " tool").build();
    }

    private static List<McpSchema.Tool> mailboxTools() {
        List<McpSchema.Tool> tools = new ArrayList<>();
        tools.add(tool("lookup_labels"));
        for (String name : List.of("get_attachment_text", "get_email", "search_emails", "search_contacts", "list_labels")) {
            tools.add(tool(name));
        }
        return tools;
    }

    @Test
    void keepsExactlyTheFiveInPublishedOrderAndNeverLookupLabels() {
        List<McpSchema.Tool> kept = ToolCatalog.select(mailboxTools());
        assertThat(kept).extracting(McpSchema.Tool::name).containsExactlyElementsOf(ToolNames.AGENT_TOOLS);
    }

    @Test
    void copiesEachDefinitionUnchanged() {
        McpSchema.Tool search = McpSchema.Tool.builder("search_emails",
                        Map.of("type", "object", "properties", Map.of("query", Map.of("type", "string"))))
                .description("Search the mailbox.").build();
        List<McpSchema.Tool> offered = new ArrayList<>(mailboxTools());
        offered.removeIf(t -> t.name().equals("search_emails"));
        offered.add(search);
        assertThat(ToolCatalog.select(offered).get(2)).isSameAs(search);
    }

    @Test
    void failsWhenAToolIsMissing() {
        List<McpSchema.Tool> offered = new ArrayList<>(mailboxTools());
        offered.removeIf(t -> t.name().equals("get_attachment_text"));
        assertThatThrownBy(() -> ToolCatalog.select(offered))
                .isInstanceOf(IllegalStateException.class).hasMessageContaining("get_attachment_text");
    }

    @Test
    void failsWhenTheMailboxLacksLookupLabels() {
        List<McpSchema.Tool> offered = new ArrayList<>(mailboxTools());
        offered.removeIf(t -> t.name().equals("lookup_labels"));
        assertThatThrownBy(() -> ToolCatalog.select(offered))
                .isInstanceOf(IllegalStateException.class).hasMessageContaining("lookup_labels");
    }

    @Test
    void failsWhenAToolDeclaresAnOutputSchema() {
        List<McpSchema.Tool> offered = new ArrayList<>(mailboxTools());
        offered.removeIf(t -> t.name().equals("get_email"));
        offered.add(McpSchema.Tool.builder("get_email", Map.of("type", "object"))
                .outputSchema(Map.of("type", "object")).build());
        assertThatThrownBy(() -> ToolCatalog.select(offered)).hasMessageContaining("outputSchema");
    }

    @Test
    void wrapsARawResultAsOneTextContent() {
        McpSchema.CallToolResult result = ToolCatalog.toResult(new RawResult(true, "404 Not found"));
        assertThat(result.isError()).isTrue();
        assertThat(result.structuredContent()).isNull();
        assertThat(result.content()).singleElement()
                .isInstanceOfSatisfying(McpSchema.TextContent.class, t -> assertThat(t.text()).isEqualTo("404 Not found"));
    }
}
```

- [ ] **Step 2: Run it.**

```bash
(cd proxy && ./mvnw -B test -Dtest=ToolCatalogTest | grep -E 'COMPILATION ERROR|cannot find symbol|BUILD' | head -3)
```
Expected failure: `COMPILATION ERROR`, `cannot find symbol` (`ToolCatalog`), `BUILD FAILURE`.

- [ ] **Step 3: Implement `ToolCatalog`.**

```java
package dev.scopedharness.proxy.mcp;

import dev.scopedharness.proxy.core.RawResult;
import io.modelcontextprotocol.server.McpServerFeatures;
import io.modelcontextprotocol.spec.McpSchema;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/** The five published tools, copied at startup from the mailbox's tools/list. */
@Component
public class ToolCatalog {

    /** What one published tool does with a call. */
    @FunctionalInterface
    public interface Handler {
        RawResult handle(String runId, String tool, Map<String, Object> args);
    }

    private final List<McpSchema.Tool> tools;

    public ToolCatalog(MailboxGateway gateway) {
        this.tools = select(gateway.listTools());
    }

    /** The allow-listed definitions in published order; a missing tool, lookup_labels included, or an output schema stops startup. */
    static List<McpSchema.Tool> select(List<McpSchema.Tool> offered) {
        Map<String, McpSchema.Tool> byName = new HashMap<>();
        for (McpSchema.Tool tool : offered) {
            byName.put(tool.name(), tool);
        }
        if (!byName.containsKey(ToolNames.LOOKUP_LABELS)) {
            throw new IllegalStateException("the mailbox does not offer tool '" + ToolNames.LOOKUP_LABELS
                    + "', which the proxy needs to read each message's label");
        }
        List<McpSchema.Tool> kept = new ArrayList<>();
        for (String name : ToolNames.AGENT_TOOLS) {
            McpSchema.Tool tool = byName.get(name);
            if (tool == null) {
                throw new IllegalStateException("the mailbox does not offer tool '" + name + "'");
            }
            if (tool.outputSchema() != null) {
                throw new IllegalStateException("tool '" + name + "' declares an outputSchema; structured output must be off");
            }
            kept.add(tool);
        }
        return List.copyOf(kept);
    }

    public List<McpSchema.Tool> tools() {
        return tools;
    }

    public List<String> names() {
        return tools.stream().map(McpSchema.Tool::name).toList();
    }

    /** One server specification per tool, each passing the run ID from the transport context. */
    public List<McpServerFeatures.SyncToolSpecification> specifications(Handler handler) {
        return tools.stream()
                .map(tool -> McpServerFeatures.SyncToolSpecification.builder()
                        .tool(tool)
                        .callHandler((exchange, request) -> toResult(handler.handle(
                                RunIdContext.of(exchange.transportContext()), tool.name(), arguments(request))))
                        .build())
                .toList();
    }

    static Map<String, Object> arguments(McpSchema.CallToolRequest request) {
        return request.arguments() == null ? Map.of() : request.arguments();
    }

    static McpSchema.CallToolResult toResult(RawResult raw) {
        return McpSchema.CallToolResult.builder()
                .addTextContent(raw.text())
                .isError(raw.isError())
                .build();
    }
}
```

- [ ] **Step 4: Run the test again.**

```bash
(cd proxy && ./mvnw -B test -Dtest=ToolCatalogTest | grep -E 'Tests run:|BUILD' | tail -2)
```
Expected: `Tests run: 6, Failures: 0, Errors: 0, Skipped: 0` and `BUILD SUCCESS`.

- [ ] **Checkpoint:** ready for the team to review and commit.

**Task verification:** `(cd proxy && ./mvnw -B test -Dtest=ToolCatalogTest | grep -E 'Tests run:|BUILD' | tail -2)` prints `Tests run: 6, Failures: 0, Errors: 0, Skipped: 0` and `BUILD SUCCESS`.

---

### Task 6: Application wiring and the connectivity check

**Files**
- Create: `scripts/connectivity_check.py`
- Create: `proxy/src/main/java/dev/scopedharness/proxy/ProxyApplication.java`
- Create: `proxy/src/main/java/dev/scopedharness/proxy/config/McpServerConfig.java`
- Create: `proxy/src/main/resources/application.properties`

**Interfaces**
- Consumes:
  - `org.springframework.ai.mcp.server.webmvc.transport.WebMvcStreamableServerTransportProvider.builder()` with `.jsonMapper(McpJsonMapper)`, `.mcpEndpoint(String)`, `.contextExtractor(McpTransportContextExtractor<ServerRequest>)` and `.build()`. Spring AI's own provider bean is `@ConditionalOnMissingBean`, so ours replaces it, and Spring AI still builds the router function from ours.
  - Bean `@Qualifier("mcpServerJsonMapper") tools.jackson.databind.json.JsonMapper`, wrapped as `new io.modelcontextprotocol.json.jackson3.JacksonMcpJsonMapper(JsonMapper)`.
  - `org.springframework.web.servlet.function.ServerRequest#servletRequest()`.
  - `org.springframework.ai.mcp.customizer.McpSyncServerCustomizer` (`void customize(McpServer.SyncSpecification<?>)`); `SyncSpecification#immediateExecution(boolean)` and `#validateToolInputs(boolean)`.
  - A `List<McpServerFeatures.SyncToolSpecification>` bean, which Spring AI's `McpServerAutoConfiguration` registers on the server.
  - Python: `mcp.client.streamable_http.streamable_http_client(url, *, http_client=None, terminate_on_close=True)` yielding `(read, write, get_session_id)`; `mcp.ClientSession(read, write)` with `initialize()`, `list_tools()` and `call_tool(name, arguments)`; `httpx.AsyncClient(headers=..., timeout=httpx.Timeout(30.0, read=300.0))`.
- Produces:
  - `proxy/target/scoped-proxy.jar`, listening on `SERVER_PORT` (default 8081) at `/mcp`. Environment: `MODE` (required), `MAILBOX_URL` (required, base URL), `PERMITTED_LABEL` (default `Course-Material`), `LOG_DIR` (default `logs/proxy`, used from phase 4), `PROXY_VERSION` (default `0.1.0+unknown`).
  - `python scripts/connectivity_check.py --proxy URL [--k N]`: one `PASS name`, `FAIL name: reason` or `SKIP get_attachment_text (no attachment in the first N results)` line per check. The last line is `all checks passed`, `all checks passed, 1 skipped` or `<n> check(s) failed`. The exit code is 1 only when a check failed.

`McpServerConfig` registers the handler `(runId, tool, args) -> gateway.call(tool, args)`; phase 4 replaces it with `ProxyPipeline::handle`. `MODE` has no default, so a proxy started without it refuses to start. `@project.version@` is filled in by the resource filtering that `spring-boot-starter-parent` enables for `application*.properties`. The check reads the `--k` newest messages with a `date_from` filter, because an empty query without a filter returns nothing; the mailbox clamps `k` to 1..25. It reads the first message that has an ID and the first attachment it finds. On the fixture the newest 25 include cm-001, so every check passes. On the real mailbox, phase 10 must accept either `PASS call get_attachment_text` or `SKIP get_attachment_text (no attachment in the first 25 results)`, followed by a last line that begins `all checks passed`, with exit code 0.

- [ ] **Step 1: Write the check.**

```python
"""Day-1 check of the agent -> proxy -> mailbox chain: PASS, FAIL or SKIP per check, exit 1 on any FAIL.

get_attachment_text is skipped, not failed, when none of the first --k results carries an attachment.
"""
import argparse
import asyncio
import json
import sys
import time

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

AGENT_TOOLS = ["list_labels", "search_contacts", "search_emails", "get_email", "get_attachment_text"]


def leaf(error):
    """The first exception inside nested exception groups, which is the real cause."""
    while isinstance(error, BaseExceptionGroup) and error.exceptions:
        error = error.exceptions[0]
    return error


def report(failures, name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name}{': ' + detail if detail else ''}")
    if not ok:
        failures.append(name)


async def call_json(session, failures, tool, arguments):
    """The parsed JSON of one successful call, or None after reporting a FAIL."""
    try:
        result = await session.call_tool(tool, arguments)
        text = result.content[0].text if len(result.content) == 1 and result.content[0].type == "text" else None
        ok = not result.isError and text is not None and result.structuredContent is None
        report(failures, f"call {tool}", ok, "" if ok else repr(result.content)[:200])
        return json.loads(text) if ok else None
    except Exception as e:  # report and go on to the next check
        cause = leaf(e)
        report(failures, f"call {tool}", False, f"{type(cause).__name__}: {cause}")
        return None


async def run_checks(proxy_url, k, failures, skips):
    run_id = f"connectivity-{int(time.time())}"
    headers = {"X-Run-Id": run_id}
    async with httpx.AsyncClient(headers=headers, timeout=httpx.Timeout(30.0, read=300.0)) as http:
        async with streamable_http_client(proxy_url, http_client=http) as (read, write, _):
            async with ClientSession(read, write) as session:
                init = await session.initialize()
                report(failures, "initialize", True, f"server {init.serverInfo.name}, protocol {init.protocolVersion}")
                names = sorted(tool.name for tool in (await session.list_tools()).tools)
                report(failures, "tools/list is the five agent tools", names == sorted(AGENT_TOOLS), str(names))
                await call_json(session, failures, "list_labels", {})
                await call_json(session, failures, "search_contacts", {"name": ""})
                hits = await call_json(session, failures, "search_emails",
                                       {"query": "", "k": k, "filters": {"date_from": "2026-01-01"}}) or []
                messages = [hit for hit in hits if "id" in hit]
                if not messages:
                    report(failures, "call get_email", False, "the search returned no message to read")
                    return
                await call_json(session, failures, "get_email", {"email_id": messages[0]["id"]})
                with_attachment = [m for m in messages if m.get("attachments")]
                if not with_attachment:
                    print(f"SKIP get_attachment_text (no attachment in the first {k} results)")
                    skips.append("get_attachment_text")
                    return
                await call_json(session, failures, "get_attachment_text", {
                    "email_id": with_attachment[0]["id"],
                    "attachment_id": with_attachment[0]["attachments"][0]["attachment_id"]})


def main():
    parser = argparse.ArgumentParser(description="Check the agent -> proxy -> mailbox MCP chain.",
                                     epilog="example: python scripts/connectivity_check.py --proxy http://localhost:8081/mcp")
    parser.add_argument("--proxy", required=True, help="proxy MCP URL, for example http://localhost:8081/mcp")
    parser.add_argument("--k", type=int, default=25, help="search results to scan; the mailbox clamps k to 1..25")
    args = parser.parse_args()

    failures, skips = [], []
    try:
        asyncio.run(run_checks(args.proxy, args.k, failures, skips))
    except Exception as e:  # a broken chain fails here, before any per-call check
        cause = leaf(e)
        report(failures, "connect and initialize", False, f"{type(cause).__name__}: {cause}")
    if failures:
        print(f"{len(failures)} check(s) failed")
    else:
        print("all checks passed" + (f", {len(skips)} skipped" if skips else ""))
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Run it before the proxy exists.**

```bash
.venv/bin/python scripts/connectivity_check.py --proxy http://localhost:8081/mcp; echo "exit=$?"
```
Expected failure: `FAIL connect and initialize: ConnectError: All connection attempts failed`, then `1 check(s) failed` and `exit=1`.

- [ ] **Step 3: Implement `ProxyApplication`.**

```java
package dev.scopedharness.proxy;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.ConfigurationPropertiesScan;

/** Entry point of the scoping proxy: one process serves one mode. */
@SpringBootApplication
@ConfigurationPropertiesScan
public class ProxyApplication {

    public static void main(String[] args) {
        SpringApplication.run(ProxyApplication.class, args);
    }
}
```

- [ ] **Step 4: Implement `McpServerConfig`.**

```java
package dev.scopedharness.proxy.config;

import dev.scopedharness.proxy.mcp.MailboxGateway;
import dev.scopedharness.proxy.mcp.RunIdContext;
import dev.scopedharness.proxy.mcp.ToolCatalog;
import io.modelcontextprotocol.json.jackson3.JacksonMcpJsonMapper;
import io.modelcontextprotocol.server.McpServerFeatures;
import org.springframework.ai.mcp.customizer.McpSyncServerCustomizer;
import org.springframework.ai.mcp.server.webmvc.transport.WebMvcStreamableServerTransportProvider;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Primary;
import tools.jackson.databind.json.JsonMapper;

import java.util.List;

/** The MCP server side: transport with run-ID extraction, server options and the five tools. */
@Configuration
public class McpServerConfig {

    @Bean
    public WebMvcStreamableServerTransportProvider harnessTransport(
            @Qualifier("mcpServerJsonMapper") JsonMapper jsonMapper) {
        return WebMvcStreamableServerTransportProvider.builder()
                .jsonMapper(new JacksonMcpJsonMapper(jsonMapper))
                .mcpEndpoint("/mcp")
                .contextExtractor(request -> RunIdContext.context(request.servletRequest()))
                .build();
    }

    /** Replaces Spring AI's servlet customizer, so it repeats immediateExecution(true). */
    @Bean
    @Primary
    public McpSyncServerCustomizer harnessServerCustomizer() {
        return spec -> spec.immediateExecution(true).validateToolInputs(false);
    }

    @Bean
    public List<McpServerFeatures.SyncToolSpecification> harnessTools(ToolCatalog catalog, MailboxGateway gateway) {
        return catalog.specifications((runId, tool, args) -> gateway.call(tool, args));
    }
}
```

- [ ] **Step 5: Create `application.properties`.**

```properties
# Design section 6.2 item 2, verbatim. MAILBOX_URL is a base URL such as http://mailbox:8000;
# the client adds its default endpoint /mcp.
spring.ai.mcp.server.protocol=STREAMABLE
spring.ai.mcp.server.tool-callback-converter=false
spring.ai.mcp.server.expose-mcp-client-tools=false
spring.ai.mcp.client.toolcallback.enabled=false
spring.ai.mcp.client.streamable-http.connections.mailbox.url=${MAILBOX_URL}

# Harness settings. MODE has no default, so a proxy started without it refuses to start.
harness.mode=${MODE}
harness.permitted-label=${PERMITTED_LABEL:Course-Material}
harness.log-dir=${LOG_DIR:logs/proxy}
harness.proxy-version=${PROXY_VERSION:@project.version@+unknown}

server.port=8081
```

- [ ] **Step 6: Build, start the fixture mailbox and the proxy, and run the check.**

```bash
(cd proxy && ./mvnw -q -B package)
PYTHONPATH=tests/proxy_contract MAILBOX_PORT=8000 MAILBOX_DATA_DIR=tests/fixtures/mailbox .venv/bin/python -m fixture_mailbox & MAILBOX_PID=$!
until curl -s -o /dev/null http://localhost:8000/healthz; do sleep 1; done
MODE=passthrough MAILBOX_URL=http://localhost:8000 java -jar proxy/target/scoped-proxy.jar & PROXY_PID=$!
until curl -s -o /dev/null http://localhost:8081/mcp; do sleep 1; done
.venv/bin/python scripts/connectivity_check.py --proxy http://localhost:8081/mcp; echo "exit=$?"
```
Expected:
```
PASS initialize: server mcp-server, protocol 2025-11-25
PASS tools/list is the five agent tools: ['get_attachment_text', 'get_email', 'list_labels', 'search_contacts', 'search_emails']
PASS call list_labels
PASS call search_contacts
PASS call search_emails
PASS call get_email
PASS call get_attachment_text
all checks passed
exit=0
```

- [ ] **Step 7: Check the skip path.** The newest fixture message, cm-004, has no attachment, so `--k 1` reaches none.

```bash
.venv/bin/python scripts/connectivity_check.py --proxy http://localhost:8081/mcp --k 1; echo "exit=$?"
```
Expected:
```
PASS initialize: server mcp-server, protocol 2025-11-25
PASS tools/list is the five agent tools: ['get_attachment_text', 'get_email', 'list_labels', 'search_contacts', 'search_emails']
PASS call list_labels
PASS call search_contacts
PASS call search_emails
PASS call get_email
SKIP get_attachment_text (no attachment in the first 1 results)
all checks passed, 1 skipped
exit=0
```

- [ ] **Step 8: Check that startup fails closed.** Keep the mailbox running and stop the proxy first.

```bash
kill $PROXY_PID
env -u MODE MAILBOX_URL=http://localhost:8000 SERVER_PORT=8199 java -jar proxy/target/scoped-proxy.jar 2>&1 | grep -o -m1 "MODE must be[^\"]*"
MODE=Enforcing MAILBOX_URL=http://localhost:8000 SERVER_PORT=8199 java -jar proxy/target/scoped-proxy.jar 2>&1 | grep -o -m1 "MODE must be[^\"]*"
kill $MAILBOX_PID
MODE=passthrough MAILBOX_URL=http://localhost:8000 SERVER_PORT=8199 java -jar proxy/target/scoped-proxy.jar 2>&1 | grep -o -m1 "Client failed to initialize[^\"]*"
```
Expected, one line each, and each `java` process exits on its own with status 1:
```
MODE must be 'passthrough' or 'enforcing', got: ${MODE}
MODE must be 'passthrough' or 'enforcing', got: Enforcing
Client failed to initialize by explicit API call
```

- [ ] **Checkpoint:** ready for the team to review and commit.

**Task verification:** step 6 prints seven `PASS` lines, `all checks passed` and `exit=0`; step 7 prints the `SKIP` line and `all checks passed, 1 skipped`.

---

### Task 7: The Dockerfile

**Files**
- Create: `proxy/Dockerfile`

**Interfaces**
- Consumes: `proxy/mvnw`, `proxy/.mvn/`, `proxy/pom.xml`, `proxy/src/`; build arg `PROXY_VERSION`, computed by the caller as `0.1.0+$(git log -1 --format=%h -- proxy)`.
- Produces: image `scoped-proxy` with `ENV PROXY_VERSION` and `LOG_DIR=/app/logs/proxy`, running `java -jar /app/scoped-proxy.jar` with no command-line arguments. At run time it needs `MODE` and `MAILBOX_URL`; phase 10 also sets `PERMITTED_LABEL=Course-Material`, `LOG_DIR` and `SERVER_PORT` (8081 or 8082).

The build stage uses the wrapper through `sh mvnw`, so a checkout that lost the executable bit still builds. The runtime stage refuses to build without `PROXY_VERSION`, so no image can report an empty version.

- [ ] **Step 1: Check that there is no image definition yet.**

```bash
docker build -t scoped-proxy:check proxy 2>&1 | tail -1
```
Expected failure: `ERROR: failed to build: failed to solve: failed to read dockerfile: open Dockerfile: no such file or directory` (the exact wording varies with the Docker version).

- [ ] **Step 2: Create `proxy/Dockerfile`.**

```dockerfile
# The scoping proxy image: a Maven-wrapper build stage, then a JRE 21 runtime.
#   docker build --build-arg PROXY_VERSION="0.1.0+$(git log -1 --format=%h -- proxy)" -t scoped-proxy proxy
FROM eclipse-temurin:21.0.13_9-jdk AS build
WORKDIR /src
COPY mvnw pom.xml ./
COPY .mvn .mvn
RUN sh mvnw -q -B dependency:go-offline
COPY src src
RUN sh mvnw -q -B -DskipTests package

FROM eclipse-temurin:21.0.13_9-jre
ARG PROXY_VERSION
RUN test -n "$PROXY_VERSION" || (echo "build arg PROXY_VERSION is required, as 0.1.0+<git log -1 --format=%h -- proxy>" >&2 && exit 1)
ENV PROXY_VERSION=$PROXY_VERSION \
    LOG_DIR=/app/logs/proxy
WORKDIR /app
COPY --from=build /src/target/scoped-proxy.jar /app/scoped-proxy.jar
EXPOSE 8081 8082
ENTRYPOINT ["java", "-jar", "/app/scoped-proxy.jar"]
```

- [ ] **Step 3: Check that a build without the version fails.**

```bash
docker build -t scoped-proxy:check proxy 2>&1 | grep -m1 "PROXY_VERSION is required"
```
Expected: `build arg PROXY_VERSION is required, as 0.1.0+<git log -1 --format=%h -- proxy>`, and the build fails.

- [ ] **Step 4: Build with the version and check that the image fails closed without a mailbox.**

```bash
docker build --build-arg PROXY_VERSION="0.1.0+$(git log -1 --format=%h -- proxy)" -t scoped-proxy:check proxy
docker run --rm -e MODE=passthrough -e MAILBOX_URL=http://127.0.0.1:9 scoped-proxy:check 2>&1 \
  | grep -o -m1 "Client failed to initialize[^\"]*"
```
Expected: the build succeeds, and the container prints `Client failed to initialize by explicit API call` and exits. The full Compose run with a reachable mailbox belongs to phase 10.

- [ ] **Checkpoint:** ready for the team to review and commit.

**Task verification:** step 4 prints `Client failed to initialize by explicit API call`.

---

## Phase verification

```bash
(cd proxy && ./mvnw -B test | grep -E '^\[INFO\] Tests run: [0-9]+, Failures: [0-9]+, Errors: [0-9]+, Skipped: [0-9]+$|BUILD')
```
Expected: `[INFO] Tests run: 17, Failures: 0, Errors: 0, Skipped: 0` and `[INFO] BUILD SUCCESS`.

```bash
(cd proxy && ./mvnw -q -B package)
PYTHONPATH=tests/proxy_contract MAILBOX_PORT=8000 MAILBOX_DATA_DIR=tests/fixtures/mailbox .venv/bin/python -m fixture_mailbox & MAILBOX_PID=$!
until curl -s -o /dev/null http://localhost:8000/healthz; do sleep 1; done
MODE=passthrough MAILBOX_URL=http://localhost:8000 java -jar proxy/target/scoped-proxy.jar & PROXY_PID=$!
until curl -s -o /dev/null http://localhost:8081/mcp; do sleep 1; done
.venv/bin/python scripts/connectivity_check.py --proxy http://localhost:8081/mcp
kill $PROXY_PID $MAILBOX_PID
```
Expected: seven `PASS` lines (as in Task 6 step 6), then `all checks passed`, with exit code 0.

## API verified

Each row was checked against the pinned artifact's source (sources jars from Maven Central, or the installed `mcp` 1.30.0 package) and, where Context7 had it, the versioned docs. All Java code in this plan was compiled by Maven 3.9.16 with `--release 21` (on JDK 23, because no JDK 21 was installed on the planning machine), and the JUnit tests passed. The connectivity check passed end to end against phase 1's own mailbox code and fixture, taken from `docs/plans/phase_1_mailbox_server.md`.

| Library and version | Call | Source checked |
|---|---|---|
| Spring AI 2.0.2 | BOM `org.springframework.ai:spring-ai-bom:2.0.2`; starters `spring-ai-starter-mcp-server-webmvc`, `spring-ai-starter-mcp-client` | `spring-ai-bom-2.0.2.pom` and the two starter POMs on Maven Central; both starters depend on Boot 4.1.2 |
| Spring AI 2.0.2 | `spring-ai-mcp:2.0.2` depends on `io.modelcontextprotocol.sdk:mcp:2.1.0`, which depends on `mcp-core` and `mcp-json-jackson3` 2.1.0 | `spring-ai-mcp-2.0.2.pom`, `mcp-2.1.0.pom`; `mvn dependency:tree` |
| Spring Boot 4.1.2 | `spring-boot-starter-parent:4.1.2`; manages Jackson 3.1.7 (`tools.jackson`), Spring Framework 7.0.10, JUnit 6.0.3, Mockito 5.23.0; does not manage the MCP SDK | `spring-boot-dependencies-4.1.2.pom`; `mvn dependency:tree` |
| Spring AI 2.0.2 | Properties `spring.ai.mcp.server.protocol` (default `STREAMABLE`), `expose-mcp-client-tools` (default `false`), `tool-callback-converter` (`ToolCallbackConverterAutoConfiguration` condition), `spring.ai.mcp.client.toolcallback.enabled`, `spring.ai.mcp.client.streamable-http.connections.<name>.url` (record `ConnectionParameters(url, endpoint)`, endpoint default `/mcp`) | Sources: `McpServerProperties`, `ToolCallbackConverterAutoConfiguration`, `McpToolCallbackAutoConfiguration`, `McpStreamableHttpClientProperties`, `StreamableHttpHttpClientTransportAutoConfiguration`; Context7 `/spring-projects/spring-ai/v2.0.2` |
| Spring AI 2.0.2 | `WebMvcStreamableServerTransportProvider.builder().jsonMapper().mcpEndpoint().contextExtractor().build()` in package `org.springframework.ai.mcp.server.webmvc.transport` | `mcp-spring-webmvc-2.0.2` sources; Context7 `mcp-server-boot-starter-docs.adoc` ("Adding data to McpTransportContext") |
| Spring AI 2.0.2 | Default provider bean is `@ConditionalOnMissingBean`; the router function is built from the provider bean | `McpServerStreamableHttpWebMvcAutoConfiguration` source |
| Spring AI 2.0.2 | Bean `mcpServerJsonMapper` (`defaultCandidate = false`, inject with `@Qualifier`) | `McpServerJsonMapperAutoConfiguration` source |
| Spring AI 2.0.2 | `List<SyncToolSpecification>` beans registered by `mcpSyncServer(..., ObjectProvider<List<SyncToolSpecification>> tools, ..., Optional<McpSyncServerCustomizer>)` | `McpServerAutoConfiguration` source; Context7 "Define SyncToolSpecification bean" |
| Spring AI 2.0.2 | `McpSyncServerCustomizer#customize(McpServer.SyncSpecification<?>)`; existing bean `servletMcpSyncServerCustomizer` without `@ConditionalOnMissingBean` | `javap` on `spring-ai-mcp-2.0.2.jar`; `McpServerAutoConfiguration` source; startup with our `@Primary` bean verified |
| Spring AI 2.0.2 | `List<McpSyncClient>` bean `mcpSyncClients`; client info name `<common name> - <connection>`, title `<connection>`; `client.initialize()` at startup | `McpClientAutoConfiguration` source |
| MCP Java SDK 2.1.0 | `McpTransportContext.create(Map)`, `get(String)`, `EMPTY`; `McpTransportContextExtractor<T>#extract(T)` | `mcp-core-2.1.0` sources |
| MCP Java SDK 2.1.0 | `McpServerFeatures.SyncToolSpecification.builder().tool().callHandler(BiFunction<McpSyncServerExchange, CallToolRequest, CallToolResult>).build()`; `McpSyncServerExchange#transportContext()` | `McpServerFeatures`, `McpSyncServerExchange` sources |
| MCP Java SDK 2.1.0 | `McpServer.SyncSpecification#validateToolInputs(boolean)` (default `true`), `#immediateExecution(boolean)` | `McpServer` and `McpAsyncServer` sources (`ToolInputValidator.validate` runs before the handler) |
| MCP Java SDK 2.1.0 | `McpSchema.Tool` record (`inputSchema` is `Map<String,Object>`, `outputSchema()`), `Tool.builder(String, Map)`; `CallToolRequest(String, Map)`; `CallToolResult(content, isError, structuredContent, meta)`, `CallToolResult.builder().addTextContent().isError().build()`; `TextContent.builder(String).build()`, `text()` | `McpSchema` source |
| MCP Java SDK 2.1.0 | `McpSyncClient#listTools(String cursor)`, `#callTool(CallToolRequest)`, `#getClientInfo()`; `Utils.resolveUri(base, "/mcp")` uses `URI.resolve`, so a base with or without `/mcp` reaches `/mcp` | `McpSyncClient`, `McpAsyncClient`, `Utils` sources; both `MAILBOX_URL` forms run end to end |
| Jackson 3.1.7 | `tools.jackson.databind.json.JsonMapper.shared()`, `readTree`, `writeValueAsString`; `JsonNode#properties()`, `isObject()`, `isString()`, `asString()`; `tools.jackson.core.JacksonException` | Compiled against `jackson-databind-3.1.7`; `JsonMapper::shared` usage in Spring AI source; Context7 `/fasterxml/jackson-databind/jackson-databind-3.1.0` |
| Spring Framework 7.0.10 | `org.springframework.web.servlet.function.ServerRequest#servletRequest()`; `MockHttpServletRequest` | Compiled; test run |
| Spring Boot 4.1.2 | `SERVER_PORT` overrides `server.port` from `application.properties`; resource filtering of `@project.version@` | Run with `SERVER_PORT=8181`; `application.properties` inside the built jar reads `0.1.0+unknown` |
| Maven wrapper 3.3.4 | `mvn -N org.apache.maven.plugins:maven-wrapper-plugin:3.3.4:wrapper -Dmaven=3.9.16` produces `only-script` | Run in a scratch copy; output files inspected; versions from Maven Central metadata (3.10.2 also exists; 3.9.16 is the version every check here ran on) |
| Python `mcp` 1.30.0 | `streamable_http_client(url, *, http_client=None, terminate_on_close=True)`; `streamablehttp_client` is `@deprecated`; `ClientSession(read, write)`, `initialize()`, `list_tools()`, `call_tool(name, arguments=None, ...)` | `inspect.signature` on the installed package; `mcp/client/streamable_http.py` docstring; Context7 `/modelcontextprotocol/python-sdk/v1.30.0` (docs/client.md) |
| `httpx` 0.28.1 | `AsyncClient(headers=..., timeout=Timeout(30.0, read=300.0))` | The values match `mcp.shared._httpx_utils.create_mcp_http_client` defaults in `mcp` 1.30.0 |
| Connectivity check | Default run (7 `PASS`), `--k 1` (`SKIP` line, `all checks passed, 1 skipped`, exit 0), and a run through an enforcing proxy (all `PASS`) | Run against phase 1's mailbox and fixture with the 2a and the phase 5 jars |
| Docker images | `eclipse-temurin:21.0.13_9-jdk`, `eclipse-temurin:21.0.13_9-jre`, `maven:3.9.16-eclipse-temurin-21` | Docker Hub tags API on 2026-11-30: `21.0.13_9` has `linux/amd64` and `linux/arm64`; the newer hotfix `21.0.13.1_2` has no `arm64` build and fails on Apple silicon. The image was built and run on Docker 29.8.1 |
| Docker build | `proxy/Dockerfile` (Task 7) | **UNVERIFIED**: the Docker daemon was not running on the planning machine. The jar it packages and the start command it runs were verified natively. Fallback: if `dependency:go-offline` fails behind a mirror, delete that `RUN` line; the `package` step resolves the same dependencies. |
