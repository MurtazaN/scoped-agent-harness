package dev.scopedharness.proxy.config;

import dev.scopedharness.proxy.core.ProxyPipeline;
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
    public List<McpServerFeatures.SyncToolSpecification> harnessTools(ToolCatalog catalog, ProxyPipeline pipeline) {
        return catalog.specifications(pipeline::handle);
    }
}
