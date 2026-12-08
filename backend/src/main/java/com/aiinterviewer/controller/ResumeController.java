package com.aiinterviewer.controller;

import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

import com.aiinterviewer.common.ApiResult;
import com.aiinterviewer.dto.AiDtos.ResumeView;
import com.aiinterviewer.service.ResumeService;

import cn.dev33.satoken.stp.StpUtil;

/**
 * 简历上传与读取（FR-01 / FR-02）。
 *
 * <p>上传是同步接口：单份简历解析目标 ≤ 15s（PRD FR-01）。
 * 异步任务化留给阶段三与知识库索引一起做，避免现在多一套任务状态机。
 */
@RestController
@RequestMapping("/api/v1/resume")
public class ResumeController {

    private final ResumeService resumeService;

    public ResumeController(ResumeService resumeService) {
        this.resumeService = resumeService;
    }

    @PostMapping(value = "/upload", consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    public ApiResult<ResumeView> upload(@RequestParam("file") MultipartFile file) {
        long userId = StpUtil.getLoginIdAsLong();
        return ApiResult.ok(resumeService.upload(userId, file));
    }

    @GetMapping("/{id}/profile")
    public ApiResult<ResumeView> profile(@PathVariable("id") long id) {
        long userId = StpUtil.getLoginIdAsLong();
        return ApiResult.ok(resumeService.getProfile(userId, id));
    }
}
