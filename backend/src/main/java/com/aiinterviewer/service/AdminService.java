package com.aiinterviewer.service;

import java.util.List;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import com.aiinterviewer.common.ApiException;
import com.aiinterviewer.common.ErrorCode;
import com.aiinterviewer.entity.ModelConfigEntity;
import com.aiinterviewer.entity.SysUser;
import com.aiinterviewer.mapper.ModelConfigEntityMapper;
import com.aiinterviewer.mapper.SysUserMapper;
import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;

import cn.dev33.satoken.stp.StpUtil;

/**
 * 管理端只读视图与管理动作（FR-13 的其余部分）。
 *
 * <p>为什么只做只读 + 启停用户，不做岗位模板 CRUD：
 * 单用户毕业设计里，模板 CRUD 的维护成本高于实际收益；
 * 而"当前各任务用哪个模型、温度多少""系统里有哪些用户"这类信息，
 * 在排错和答辩演示时是真的会被问到，所以补上。
 */
@Service
public class AdminService {

    private static final Logger log = LoggerFactory.getLogger(AdminService.class);

    private final ModelConfigEntityMapper modelConfigMapper;
    private final SysUserMapper userMapper;

    public AdminService(ModelConfigEntityMapper modelConfigMapper, SysUserMapper userMapper) {
        this.modelConfigMapper = modelConfigMapper;
        this.userMapper = userMapper;
    }

    /** 当前登录用户必须是 ADMIN。两个管理端控制器共用这一处校验。 */
    public SysUser requireAdmin() {
        long userId = StpUtil.getLoginIdAsLong();
        SysUser user = userMapper.selectById(userId);
        if (user == null || !SysUser.ROLE_ADMIN.equals(user.getRole())) {
            throw new ApiException(ErrorCode.FORBIDDEN, "该操作仅管理员可用");
        }
        return user;
    }

    public List<ModelView> listModels() {
        requireAdmin();
        return modelConfigMapper.selectList(
                        new LambdaQueryWrapper<ModelConfigEntity>()
                                .orderByAsc(ModelConfigEntity::getTaskType)
                                .orderByAsc(ModelConfigEntity::getPriority))
                .stream()
                .map(row -> new ModelView(
                        row.getId(),
                        row.getTaskType(),
                        row.getProvider(),
                        row.getModel(),
                        row.getBaseUrl() == null ? null : maskUrl(row.getBaseUrl()),
                        row.getTemperature() == null ? null : row.getTemperature().doubleValue(),
                        row.getMaxTokens(),
                        row.getPriority(),
                        row.getIsActive() != null && row.getIsActive() == 1,
                        row.getRemark()))
                .toList();
    }

    public List<UserView> listUsers() {
        requireAdmin();
        return userMapper.selectList(
                        new LambdaQueryWrapper<SysUser>().orderByAsc(SysUser::getId))
                .stream()
                .map(row -> new UserView(
                        row.getId(), row.getUsername(), row.getDisplayName(), row.getRole(),
                        row.getStatus() != null && row.getStatus() == 1, row.getLastLoginAt()))
                .toList();
    }

    /** 启用 / 停用账号。不允许停用自己，避免把自己锁在门外。 */
    public UserView setUserStatus(long targetUserId, boolean active) {
        SysUser admin = requireAdmin();
        if (admin.getId() != null && admin.getId() == targetUserId && !active) {
            throw new ApiException(ErrorCode.STATE_CONFLICT, "不能停用当前登录的账号");
        }
        SysUser target = userMapper.selectById(targetUserId);
        if (target == null) {
            throw new ApiException(ErrorCode.PARAM_INVALID, "账号不存在");
        }
        target.setStatus(active ? 1 : 0);
        userMapper.updateById(target);
        log.info("账号状态已变更 userId={} status={} by={}", targetUserId, target.getStatus(), admin.getId());
        return new UserView(target.getId(), target.getUsername(), target.getDisplayName(),
                target.getRole(), active, target.getLastLoginAt());
    }

    /** base_url 里可能带 key 查询参数，展示时把敏感段打码。 */
    private String maskUrl(String url) {
        return url.replaceAll("(?i)(key|token|secret)=([^&]+)", "$1=***");
    }

    public record ModelView(
            Long id,
            String taskType,
            String provider,
            String model,
            String baseUrl,
            Double temperature,
            Integer maxTokens,
            Integer priority,
            Boolean active,
            String remark) {
    }

    public record UserView(
            Long id,
            String username,
            String displayName,
            String role,
            Boolean active,
            java.time.LocalDateTime lastLoginAt) {
    }
}
