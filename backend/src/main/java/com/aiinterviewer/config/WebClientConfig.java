package com.aiinterviewer.config;

import java.time.Duration;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.client.reactive.ReactorClientHttpConnector;
import org.springframework.web.reactive.function.client.WebClient;

import io.netty.channel.ChannelOption;
import reactor.netty.http.client.HttpClient;

/**
 * 访问模型服务（FastAPI）的 WebClient。
 *
 * <p>统一在此注入层间令牌 {@code X-Internal-Token}；业务代码不得自行拼 header，
 * 否则令牌一改就得改一片。
 */
@Configuration
public class WebClientConfig {

    public static final String INTERNAL_TOKEN_HEADER = "X-Internal-Token";

    @Bean
    public WebClient aiServiceWebClient(AppProperties properties) {
        AppProperties.AiService cfg = properties.aiService();

        HttpClient httpClient = HttpClient.create()
                .option(ChannelOption.CONNECT_TIMEOUT_MILLIS, cfg.connectTimeoutSeconds() * 1000)
                // 流式接口的首 token 与整体时长都可能超过默认值：给足余量
                .responseTimeout(Duration.ofSeconds(cfg.timeoutSeconds()));

        return WebClient.builder()
                .baseUrl(cfg.baseUrl())
                .defaultHeader(INTERNAL_TOKEN_HEADER, properties.internalToken())
                .clientConnector(new ReactorClientHttpConnector(httpClient))
                .build();
    }
}
