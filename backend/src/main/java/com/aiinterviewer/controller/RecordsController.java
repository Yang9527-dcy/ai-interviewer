package com.aiinterviewer.controller;

import java.util.List;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.aiinterviewer.common.ApiResult;
import com.aiinterviewer.dto.RecordItem;
import com.aiinterviewer.service.RecordsService;

import cn.dev33.satoken.stp.StpUtil;

/**
 * 会话记录（FR-12）。覆核留到阶段五后半，先提供列表。
 */
@RestController
@RequestMapping("/api/v1/records")
public class RecordsController {

    private final RecordsService recordsService;

    public RecordsController(RecordsService recordsService) {
        this.recordsService = recordsService;
    }

    @GetMapping
    public ApiResult<List<RecordItem>> list(@RequestParam(name = "limit", required = false) Integer limit) {
        long userId = StpUtil.getLoginIdAsLong();
        return ApiResult.ok(recordsService.list(userId, limit));
    }
}
