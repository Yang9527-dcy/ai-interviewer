package com.aiinterviewer.controller;

import java.time.Duration;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

import org.springframework.http.MediaType;
import org.springframework.http.codec.ServerSentEvent;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import com.aiinterviewer.common.ApiResult;
import com.aiinterviewer.dto.InterviewDtos.AnswerOutcome;
import com.aiinterviewer.dto.InterviewDtos.QuestionView;
import com.aiinterviewer.dto.InterviewDtos.SessionView;
import com.aiinterviewer.dto.InterviewDtos.StartView;
import com.aiinterviewer.service.InterviewSessionService;
import com.aiinterviewer.service.SessionRules;

import cn.dev33.satoken.stp.StpUtil;
import reactor.core.publisher.Flux;

/**
 * 面试会话接口（FR-06 / FR-07）。
 *
 * <p>SSE 端点返回的是 {@link ServerSentEvent} 序列：Spring MVC 会逐条 flush，
 * 不做攒批。前端用 fetch + ReadableStream 解析（EventSource 带不了令牌）。
 */
@RestController
@RequestMapping("/api/v1/interview")
public class InterviewController {

    /** 把题干切成小片，让前端能真正"逐字"渲染，而不是一次性出完 */
    private static final int CHUNK_SIZE = 12;

    private final InterviewSessionService sessionService;

    public InterviewController(InterviewSessionService sessionService) {
        this.sessionService = sessionService;
    }

    public record StartRequest(
            @NotNull(message = "resumeId 不能为空") Long resumeId,
            @NotNull(message = "jobId 不能为空") Long jobId,
            @Size(max = 16) String scene,
            Integer questionCount) {
    }

    public record AnswerRequest(
            @NotBlank(message = "questionCode 不能为空") String questionCode,
            @NotBlank(message = "answer 不能为空") @Size(max = 5000) String answer,
            @Size(max = 8) String inputMode) {
    }

    @PostMapping("/start")
    public ApiResult<StartView> start(@Valid @RequestBody StartRequest request) {
        long userId = StpUtil.getLoginIdAsLong();
        return ApiResult.ok(sessionService.start(
                userId, request.resumeId(), request.jobId(), request.scene(), request.questionCount()));
    }

    @GetMapping("/{sid}")
    public ApiResult<SessionView> state(@PathVariable("sid") long sid) {
        long userId = StpUtil.getLoginIdAsLong();
        return ApiResult.ok(sessionService.state(userId, sid));
    }

    @PostMapping("/{sid}/answer")
    public ApiResult<AnswerOutcome> answer(@PathVariable("sid") long sid, @Valid @RequestBody AnswerRequest request) {
        long userId = StpUtil.getLoginIdAsLong();
        return ApiResult.ok(sessionService.submitAnswer(
                userId, sid, request.questionCode(), request.answer(), request.inputMode()));
    }

    @PostMapping("/{sid}/finish")
    public ApiResult<SessionView> finish(@PathVariable("sid") long sid) {
        long userId = StpUtil.getLoginIdAsLong();
        return ApiResult.ok(sessionService.finish(userId, sid));
    }

    /**
     * 流式获取当前题目（SSE）。
     *
     * <p>事件顺序：``meta`` → ``state`` → ``question`` → ``token``* → （可选 ``done``）。
     * 题目文本在开始面试时已由模型生成并落库，这里**不再调用模型**重复生成——
     * 既省钱又避免"同一次面试两次生成题目不一致"。
     */
    @GetMapping(value = "/{sid}/stream", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public Flux<ServerSentEvent<String>> stream(@PathVariable("sid") long sid) {
        long userId = StpUtil.getLoginIdAsLong();
        SessionView view = sessionService.state(userId, sid);

        List<ServerSentEvent<String>> events = new ArrayList<>();
        events.add(sse("meta", Map.of(
                "traceId", ApiResult.currentTraceId(),
                "sessionId", sid,
                "serverTime", System.currentTimeMillis())));
        events.add(sse("state", Map.of(
                "state", view.state(),
                "currentIndex", view.currentIndex(),
                "totalQuestions", view.totalQuestions(),
                "followupDepth", view.followupDepth(),
                "completed", view.completed())));

        QuestionView question = view.question();
        String pendingFollowup = view.pendingFollowup();

        if (question != null) {
            Map<String, Object> questionEvent = new LinkedHashMap<>();
            questionEvent.put("questionId", question.id());
            questionEvent.put("stem", question.stem());
            questionEvent.put("level", question.level());
            questionEvent.put("competency", question.competency());
            questionEvent.put("suggestedSeconds", question.suggestedSeconds());
            questionEvent.put("isFollowup", false);
            events.add(sse("question", questionEvent));
            for (String chunk : SessionRules.chunk(question.stem(), CHUNK_SIZE)) {
                events.add(sse("token", Map.of("t", chunk)));
            }
        }

        if (pendingFollowup != null && !pendingFollowup.isBlank()) {
            Map<String, Object> followupEvent = new LinkedHashMap<>();
            followupEvent.put("stem", pendingFollowup);
            followupEvent.put("isFollowup", true);
            events.add(sse("question", followupEvent));
            for (String chunk : SessionRules.chunk(pendingFollowup, CHUNK_SIZE)) {
                events.add(sse("token", Map.of("t", chunk)));
            }
        }

        events.add(sse("done", Map.of("reason", "turn_end")));

        // 心跳：长连接下防止中间层因空闲超时断开
        return Flux.concat(Flux.fromIterable(events))
                .timeout(Duration.ofSeconds(120))
                .onErrorResume(ex -> Flux.just(sse("error", Map.of(
                        "code", 5001,
                        "message", "流式传输中断：" + ex.getMessage()))));
    }

    private ServerSentEvent<String> sse(String event, Map<String, Object> data) {
        return ServerSentEvent.<String>builder()
                .event(event)
                .data(toJson(data))
                .build();
    }


    private String toJson(Map<String, Object> data) {
        StringBuilder builder = new StringBuilder("{");
        boolean first = true;
        for (Map.Entry<String, Object> entry : data.entrySet()) {
            if (!first) {
                builder.append(',');
            }
            first = false;
            builder.append('"').append(entry.getKey()).append("\":");
            Object value = entry.getValue();
            if (value == null) {
                builder.append("null");
            } else if (value instanceof Number || value instanceof Boolean) {
                builder.append(value);
            } else {
                builder.append('"').append(SessionRules.escapeJson(String.valueOf(value))).append('"');
            }
        }
        return builder.append('}').toString();
    }

}
