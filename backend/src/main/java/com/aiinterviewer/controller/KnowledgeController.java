package com.aiinterviewer.controller;

import java.util.List;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.aiinterviewer.common.ApiResult;
import com.aiinterviewer.service.KnowledgeService;
import com.aiinterviewer.service.KnowledgeService.DocView;

import cn.dev33.satoken.stp.StpUtil;

/**
 * 知识库管理（FR-11）。
 *
 * <p>当前为同步索引：单篇文档（≤200k 字）在本机切分+向量化通常是秒级。
 * 异步任务接口（设计书 §8.3）等真正需要批量导入时再上，避免提前引入任务状态机。
 */
@RestController
@RequestMapping("/api/v1/kb")
public class KnowledgeController {

    private final KnowledgeService knowledgeService;

    public KnowledgeController(KnowledgeService knowledgeService) {
        this.knowledgeService = knowledgeService;
    }

    public record CreateRequest(
            @NotNull(message = "jobId 不能为空") Long jobId,
            @NotBlank(message = "title 不能为空") @Size(max = 255) String title,
            @Size(max = 255) String source,
            @NotBlank(message = "rawText 不能为空") String rawText) {
    }

    @PostMapping("/documents")
    public ApiResult<DocView> create(@Valid @RequestBody CreateRequest request) {
        long userId = StpUtil.getLoginIdAsLong();
        return ApiResult.ok(knowledgeService.create(
                userId, request.jobId(), request.title(), request.source(), request.rawText()));
    }

    @GetMapping("/documents")
    public ApiResult<List<DocView>> list(@RequestParam(name = "jobId", required = false) Long jobId) {
        long userId = StpUtil.getLoginIdAsLong();
        return ApiResult.ok(knowledgeService.list(userId, jobId));
    }

    @DeleteMapping("/documents/{id}")
    public ApiResult<Void> delete(@PathVariable("id") long id) {
        long userId = StpUtil.getLoginIdAsLong();
        knowledgeService.delete(userId, id);
        return ApiResult.ok();
    }
}
