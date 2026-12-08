package com.aiinterviewer.controller;

import java.util.List;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.aiinterviewer.common.ApiResult;
import com.aiinterviewer.service.AdminService;
import com.aiinterviewer.service.AdminService.ModelView;
import com.aiinterviewer.service.AdminService.UserView;

/**
 * 管理端：模型配置与账号（FR-13 其余部分）。
 *
 * <p>只读 + 启停账号。模型切换仍由环境变量负责——把"改模型"做成网页按钮看着方便，
 * 但会绕过 .env 的版本留档，实验可复现性反而变差（PRD R14）。
 */
@RestController
@RequestMapping("/api/v1/admin")
public class AdminController {

    private final AdminService adminService;

    public AdminController(AdminService adminService) {
        this.adminService = adminService;
    }

    @GetMapping("/models")
    public ApiResult<List<ModelView>> models() {
        return ApiResult.ok(adminService.listModels());
    }

    @GetMapping("/users")
    public ApiResult<List<UserView>> users() {
        return ApiResult.ok(adminService.listUsers());
    }

    @PostMapping("/users/{id}/status")
    public ApiResult<UserView> setStatus(@PathVariable("id") long id,
                                         @RequestParam("active") boolean active) {
        return ApiResult.ok(adminService.setUserStatus(id, active));
    }
}
