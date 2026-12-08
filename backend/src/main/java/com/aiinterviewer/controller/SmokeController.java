package com.aiinterviewer.controller;

import java.util.LinkedHashMap;
import java.util.Map;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

import org.springframework.http.MediaType;
import org.springframework.http.codec.ServerSentEvent;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import com.aiinterviewer.client.AiServiceClient;
import com.aiinterviewer.common.ApiResult;

import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

/**
 * 阶段一的链路自检端点。
 *
 * <p>这些接口**不需要登录**（见 {@code SaTokenConfig} 的排除规则），
 * 因为它们是“服务起没起来”的判据，必须在没有账号的情况下可用。
 * 阶段二起，真正的业务接口一律要求登录。
 */
@RestController
@RequestMapping("/api/v1/test")
public class SmokeController {

    private final AiServiceClient aiServiceClient;

    public SmokeController(AiServiceClient aiServiceClient) {
        this.aiServiceClient = aiServiceClient;
    }

    public record EchoRequest(@NotBlank(message = "text 不能为空") @Size(max = 2000) String text) {
    }

    /**
     * 全链流式自检：浏览器 → 本接口 → FastAPI → 云端模型 → 逐字回传。
     */
    @PostMapping(value = "/stream", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public Flux<ServerSentEvent<String>> stream(@Valid @RequestBody EchoRequest request) {
        return aiServiceClient.echoStream(request.text());
    }

    /** 模型服务健康快照（透传 /health）。 */
    @GetMapping("/ai-health")
    public Mono<ApiResult<Map<String, Object>>> aiHealth() {
        return aiServiceClient.health().map(ApiResult::ok);
    }

    /** 层间令牌与模型连通性。 */
    @GetMapping("/ai-ping")
    public Mono<ApiResult<Map<String, Object>>> aiPing() {
        return aiServiceClient.ping().map(ApiResult::ok);
    }

    /** 业务层自身存活（不依赖任何下游），供前端与自检脚本快速区分“谁挂了”。 */
    @GetMapping("/alive")
    public ApiResult<Map<String, Object>> alive() {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("service", "backend");
        body.put("ok", true);
        return ApiResult.ok(body);
    }
}
