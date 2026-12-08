package com.aiinterviewer.entity;

import java.time.LocalDateTime;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;

import lombok.Data;

/**
 * 用户与角色。对应 {@code sys_user}（由 Flyway V1 创建）。
 */
@Data
@TableName("sys_user")
public class SysUser {

    public static final String ROLE_CANDIDATE = "CANDIDATE";
    public static final String ROLE_INTERVIEWER = "INTERVIEWER";
    public static final String ROLE_ADMIN = "ADMIN";

    @TableId(type = IdType.AUTO)
    private Long id;

    private String username;

    /** BCrypt 哈希，绝不存明文 */
    private String passwordHash;

    private String displayName;

    /** CANDIDATE / INTERVIEWER / ADMIN */
    private String role;

    /** 1 启用 0 停用 */
    private Integer status;

    private LocalDateTime lastLoginAt;

    @TableField(value = "created_at", updateStrategy = com.baomidou.mybatisplus.annotation.FieldStrategy.NEVER)
    private LocalDateTime createdAt;

    @TableField(value = "updated_at", updateStrategy = com.baomidou.mybatisplus.annotation.FieldStrategy.NEVER)
    private LocalDateTime updatedAt;
}
