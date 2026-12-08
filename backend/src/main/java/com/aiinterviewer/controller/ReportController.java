package com.aiinterviewer.controller;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import com.aiinterviewer.common.ApiResult;
import com.aiinterviewer.dto.ReportDtos.ReportView;
import com.aiinterviewer.service.ScoringService;

import cn.dev33.satoken.stp.StpUtil;

/**
 * 报告接口（FR-10）。
 *
 * <p>生成与读取分开：生成要打十几次模型调用，绝不能挂在 GET 上——
 * 否则前端重渲染一次就烧一轮 token。GET 只读已落库的报告。
 */
@RestController
@RequestMapping("/api/v1/report")
public class ReportController {

    private final ScoringService scoringService;

    public ReportController(ScoringService scoringService) {
        this.scoringService = scoringService;
    }

    @PostMapping("/{sid}/generate")
    public ApiResult<ReportView> generate(@PathVariable("sid") long sid) {
        long userId = StpUtil.getLoginIdAsLong();
        return ApiResult.ok(scoringService.generate(userId, sid));
    }

    @GetMapping("/{sid}")
    public ApiResult<ReportView> get(@PathVariable("sid") long sid) {
        long userId = StpUtil.getLoginIdAsLong();
        return ApiResult.ok(scoringService.get(userId, sid));
    }
}
