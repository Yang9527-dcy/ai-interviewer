package com.aiinterviewer.controller;

import java.util.List;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotNull;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.aiinterviewer.common.ApiResult;
import com.aiinterviewer.dto.RecordItem;
import com.aiinterviewer.dto.ReportDtos.ReviewEntry;
import com.aiinterviewer.service.RecordsService;
import com.aiinterviewer.service.ReviewService;

import cn.dev33.satoken.stp.StpUtil;

/**
 * 会话记录（FR-12）。覆核留到阶段五后半，先提供列表。
 */
@RestController
@RequestMapping("/api/v1/records")
public class RecordsController {

    private final RecordsService recordsService;
    private final ReviewService reviewService;

    public RecordsController(RecordsService recordsService, ReviewService reviewService) {
        this.recordsService = recordsService;
        this.reviewService = reviewService;
    }

    public record ReviewRequest(
            @NotNull(message = "questionId 不能为空") Long questionId,
            @NotNull(message = "dim 不能为空") String dim,
            @NotNull(message = "score 不能为空") Double score,
            String note) {
    }

    @GetMapping
    public ApiResult<List<RecordItem>> list(@RequestParam(name = "limit", required = false) Integer limit) {
        long userId = StpUtil.getLoginIdAsLong();
        return ApiResult.ok(recordsService.list(userId, limit));
    }

    /** 覆核某题某维度：原分保留，覆核分与意见单独落列（FR-12）。 */
    @PostMapping("/{sid}/review")
    public ApiResult<ReviewEntry> review(@PathVariable("sid") long sid,
                                         @Valid @RequestBody ReviewRequest request) {
        long userId = StpUtil.getLoginIdAsLong();
        return ApiResult.ok(reviewService.review(
                userId, sid, request.questionId(), request.dim(), request.score(), request.note()));
    }

    /** 列出本会话已有的覆核记录。 */
    @GetMapping("/{sid}/reviews")
    public ApiResult<List<ReviewEntry>> reviews(@PathVariable("sid") long sid) {
        long userId = StpUtil.getLoginIdAsLong();
        return ApiResult.ok(reviewService.list(userId, sid));
    }
}
