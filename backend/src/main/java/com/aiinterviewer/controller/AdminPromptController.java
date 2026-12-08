package com.aiinterviewer.controller;

import java.util.List;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.aiinterviewer.common.ApiException;
import com.aiinterviewer.common.ApiResult;
import com.aiinterviewer.common.ErrorCode;
import com.aiinterviewer.entity.SysUser;
import com.aiinterviewer.mapper.SysUserMapper;
import com.aiinterviewer.service.PromptService;
import com.aiinterviewer.service.PromptService.PromptView;

import cn.dev33.satoken.stp.StpUtil;

/**
 * 管理端：提示词版本管理（FR-13）。
 *
 * <p>只允许 ADMIN 角色访问。这里用手工角色校验而不是 Sa-Token 的
 * {@code checkRole}：项目没有实现 StpInterface，硬套 checkRole 反而会静默放行。
 */
@RestController
@RequestMapping("/api/v1/admin/prompts")
public class AdminPromptController {

    private final PromptService promptService;
    private final SysUserMapper userMapper;

    public AdminPromptController(PromptService promptService, SysUserMapper userMapper) {
        this.promptService = promptService;
        this.userMapper = userMapper;
    }

    public record SaveRequest(
            @NotBlank(message = "code 不能为空") String code,
            String version,
            @NotBlank(message = "content 不能为空") String content,
            String remark,
            Boolean activate) {
    }

    @GetMapping
    public ApiResult<List<PromptView>> list() {
        requireAdmin();
        return ApiResult.ok(promptService.list());
    }

    @PostMapping
    public ApiResult<PromptView> save(@Valid @RequestBody SaveRequest request) {
        requireAdmin();
        return ApiResult.ok(promptService.saveVersion(
                request.code(), request.version(), request.content(), request.remark(),
                Boolean.TRUE.equals(request.activate())));
    }

    @PostMapping("/{code}/activate")
    public ApiResult<Integer> activate(@PathVariable("code") String code,
                                       @RequestParam("version") String version) {
        requireAdmin();
        return ApiResult.ok(promptService.activate(code, version));
    }

    @PostMapping("/push")
    public ApiResult<Integer> push() {
        requireAdmin();
        return ApiResult.ok(promptService.pushActivePrompts());
    }

    private void requireAdmin() {
        long userId = StpUtil.getLoginIdAsLong();
        SysUser user = userMapper.selectById(userId);
        if (user == null || !SysUser.ROLE_ADMIN.equals(user.getRole())) {
            throw new ApiException(ErrorCode.FORBIDDEN, "该操作仅管理员可用");
        }
    }
}
