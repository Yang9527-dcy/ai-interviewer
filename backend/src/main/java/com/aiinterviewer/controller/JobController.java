package com.aiinterviewer.controller;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import com.aiinterviewer.common.ApiResult;
import com.aiinterviewer.dto.AiDtos.JobView;
import com.aiinterviewer.service.JobProfileService;

import cn.dev33.satoken.stp.StpUtil;

/**
 * 岗位画像（FR-03）。
 */
@RestController
@RequestMapping("/api/v1/job")
public class JobController {

    private final JobProfileService jobProfileService;

    public JobController(JobProfileService jobProfileService) {
        this.jobProfileService = jobProfileService;
    }

    public record JobCreateRequest(
            @NotBlank(message = "jdText 不能为空") @Size(max = 20000) String jdText,
            @Size(max = 16) String scene) {
    }

    @PostMapping
    public ApiResult<JobView> create(@Valid @RequestBody JobCreateRequest request) {
        long userId = StpUtil.getLoginIdAsLong();
        return ApiResult.ok(jobProfileService.create(userId, request.jdText(), request.scene()));
    }

    @GetMapping("/{id}")
    public ApiResult<JobView> get(@PathVariable("id") long id) {
        long userId = StpUtil.getLoginIdAsLong();
        return ApiResult.ok(jobProfileService.get(userId, id));
    }
}
