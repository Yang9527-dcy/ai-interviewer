package com.aiinterviewer.client;

import java.util.Map;

import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.MediaType;
import org.springframework.http.codec.ServerSentEvent;
import org.springframework.stereotype.Component;
import org.springframework.web.reactive.function.client.WebClient;

import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

import com.aiinterviewer.dto.AiDtos.AiEnvelope;
import com.aiinterviewer.dto.AiDtos.JobProfileData;
import com.aiinterviewer.dto.AiDtos.MatchData;
import com.aiinterviewer.dto.AiDtos.ResumeParseData;

/**
 * 模型服务客户端。所有对 FastAPI 的调用都从这里出去，便于统一加令牌、超时与埋点。
 */
@Component
public class AiServiceClient {

    private static final ParameterizedTypeReference<ServerSentEvent<String>> SSE_TYPE =
            new ParameterizedTypeReference<>() {
            };

    private final WebClient client;

    public AiServiceClient(@Qualifier("aiServiceWebClient") WebClient client) {
        this.client = client;
    }

    /**
     * 流式链路自检：把下游 SSE 原样透传给浏览器。
     *
     * <p>注意 {@code retrieve()} 之后是惰性的——只有被订阅时才真正发起请求。
     */
    public Flux<ServerSentEvent<String>> echoStream(String text) {
        return client.post()
                .uri("/ai/v1/echo-stream")
                .contentType(MediaType.APPLICATION_JSON)
                .accept(MediaType.TEXT_EVENT_STREAM)
                .bodyValue(Map.of("text", text, "taskType", "echo"))
                .retrieve()
                .bodyToFlux(SSE_TYPE);
    }

    /** 模型服务健康状态（含 mock/real、依赖情况）。 */
    public Mono<Map<String, Object>> health() {
        return client.get()
                .uri("/health")
                .accept(MediaType.APPLICATION_JSON)
                .retrieve()
                .bodyToMono(new ParameterizedTypeReference<Map<String, Object>>() {
                });
    }

    /** 层间令牌与模型连通性自检。 */
    public Mono<Map<String, Object>> ping() {
        return client.post()
                .uri("/ai/v1/ping")
                .contentType(MediaType.APPLICATION_JSON)
                .bodyValue(Map.of("echo", "ping"))
                .retrieve()
                .bodyToMono(new ParameterizedTypeReference<Map<String, Object>>() {
                });
    }

    // ------------------------------------------------------- 阶段二：解析与匹配

    /** 简历结构化解析。内容以 base64 传输，避免 multipart 跨层二次编码。 */
    public Mono<AiEnvelope<ResumeParseData>> parseResume(String fileName, String contentBase64) {
        return client.post()
                .uri("/ai/v1/resume/parse")
                .contentType(MediaType.APPLICATION_JSON)
                .bodyValue(Map.of("fileName", fileName, "contentBase64", contentBase64))
                .retrieve()
                .bodyToMono(new ParameterizedTypeReference<AiEnvelope<ResumeParseData>>() {
                });
    }

    /** 岗位画像抽取。 */
    public Mono<AiEnvelope<JobProfileData>> jobProfile(String jdText) {
        return client.post()
                .uri("/ai/v1/job/profile")
                .contentType(MediaType.APPLICATION_JSON)
                .bodyValue(Map.of("jdText", jdText))
                .retrieve()
                .bodyToMono(new ParameterizedTypeReference<AiEnvelope<JobProfileData>>() {
                });
    }

    /**
     * 人岗匹配。请求体直接沿用契约结构，避免这里再定义一层视图模型。
     */
    public Mono<AiEnvelope<MatchData>> match(Object resume, Object jobProfile) {
        return client.post()
                .uri("/ai/v1/match")
                .contentType(MediaType.APPLICATION_JSON)
                .bodyValue(Map.of("resume", resume, "jobProfile", jobProfile))
                .retrieve()
                .bodyToMono(new ParameterizedTypeReference<AiEnvelope<MatchData>>() {
                });
    }
}
