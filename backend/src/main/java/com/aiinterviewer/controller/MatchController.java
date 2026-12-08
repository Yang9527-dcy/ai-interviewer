package com.aiinterviewer.controller;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotNull;

import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import com.aiinterviewer.common.ApiResult;
import com.aiinterviewer.dto.AiDtos.MatchView;
import com.aiinterviewer.service.MatchService;

import cn.dev33.satoken.stp.StpUtil;

/**
 * 人岗匹配（FR-04）。
 */
@RestController
@RequestMapping("/api/v1/match")
public class MatchController {

    private final MatchService matchService;

    public MatchController(MatchService matchService) {
        this.matchService = matchService;
    }

    public record MatchRequest(
            @NotNull(message = "resumeId 不能为空") Long resumeId,
            @NotNull(message = "jobId 不能为空") Long jobId) {
    }

    @PostMapping
    public ApiResult<MatchView> match(@Valid @RequestBody MatchRequest request) {
        long userId = StpUtil.getLoginIdAsLong();
        return ApiResult.ok(matchService.match(userId, request.resumeId(), request.jobId()));
    }
}
