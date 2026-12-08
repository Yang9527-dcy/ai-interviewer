package com.aiinterviewer.service;

import java.time.LocalDateTime;

import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;

import com.aiinterviewer.common.ApiException;
import com.aiinterviewer.common.ErrorCode;
import com.aiinterviewer.entity.SysUser;
import com.aiinterviewer.mapper.SysUserMapper;
import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;

import cn.dev33.satoken.stp.StpUtil;

/**
 * 登录与账号服务。
 */
@Service
public class AuthService {

    private final SysUserMapper userMapper;
    private final PasswordEncoder passwordEncoder;

    public AuthService(SysUserMapper userMapper, PasswordEncoder passwordEncoder) {
        this.userMapper = userMapper;
        this.passwordEncoder = passwordEncoder;
    }

    /**
     * 账密登录。失败一律返回同一句提示，避免用户名枚举。
     */
    public LoginResult login(String username, String rawPassword) {
        SysUser user = userMapper.selectOne(
                new LambdaQueryWrapper<SysUser>().eq(SysUser::getUsername, username));
        if (user == null || !passwordEncoder.matches(rawPassword, user.getPasswordHash())) {
            throw new ApiException(ErrorCode.UNAUTHORIZED, "用户名或密码错误");
        }
        if (user.getStatus() == null || user.getStatus() != 1) {
            throw new ApiException(ErrorCode.FORBIDDEN, "账号已停用");
        }

        StpUtil.login(user.getId());
        user.setLastLoginAt(LocalDateTime.now());
        userMapper.updateById(user);

        return new LoginResult(
                StpUtil.getTokenName(),
                StpUtil.getTokenValue(),
                user.getId(),
                user.getUsername(),
                user.getDisplayName(),
                user.getRole());
    }

    public void logout() {
        if (StpUtil.isLogin()) {
            StpUtil.logout();
        }
    }

    public SysUser currentUser() {
        long userId = StpUtil.getLoginIdAsLong();
        SysUser user = userMapper.selectById(userId);
        if (user == null) {
            throw new ApiException(ErrorCode.UNAUTHORIZED, "账号不存在或已被删除");
        }
        return user;
    }

    public record LoginResult(String tokenName, String tokenValue, Long userId,
                              String username, String displayName, String role) {
    }
}
