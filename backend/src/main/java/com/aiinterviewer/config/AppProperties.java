package com.aiinterviewer.config;

import org.springframework.boot.context.properties.ConfigurationProperties;

/**
 * 应用配置。全部来自环境变量，缺省值保证“零配置可启动”。
 */
@ConfigurationProperties(prefix = "app")
public record AppProperties(String internalToken, AiService aiService, Security security) {

    public AppProperties {
        if (internalToken == null || internalToken.isBlank()) {
            internalToken = "dev-internal-token";
        }
        if (aiService == null) {
            aiService = new AiService("http://localhost:8000", 60, 5);
        }
        if (security == null) {
            security = new Security(false);
        }
    }

    public record AiService(String baseUrl, int timeoutSeconds, int connectTimeoutSeconds) {
        public AiService {
            if (baseUrl == null || baseUrl.isBlank()) {
                baseUrl = "http://localhost:8000";
            }
            if (timeoutSeconds <= 0) {
                timeoutSeconds = 60;
            }
            if (connectTimeoutSeconds <= 0) {
                connectTimeoutSeconds = 5;
            }
        }
    }

    public record Security(boolean allowRegister) {
    }
}
