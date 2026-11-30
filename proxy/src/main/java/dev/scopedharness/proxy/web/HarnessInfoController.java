package dev.scopedharness.proxy.web;

import dev.scopedharness.proxy.config.HarnessProperties;
import dev.scopedharness.proxy.mcp.ToolCatalog;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.LinkedHashMap;
import java.util.Map;

/** GET /harness/info, which the runner checks before each batch. */
@RestController
public class HarnessInfoController {

    private final HarnessProperties properties;
    private final ToolCatalog catalog;

    public HarnessInfoController(HarnessProperties properties, ToolCatalog catalog) {
        this.properties = properties;
        this.catalog = catalog;
    }

    @GetMapping("/harness/info")
    public Map<String, Object> info() {
        Map<String, Object> info = new LinkedHashMap<>();
        info.put("mode", properties.modeValue().wire());
        info.put("permitted_label", properties.permittedLabel());
        info.put("proxy_version", properties.proxyVersion());
        info.put("tools", catalog.names());
        return info;
    }
}
