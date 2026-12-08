package com.aiinterviewer.entity;

import java.time.LocalDateTime;

import com.baomidou.mybatisplus.annotation.FieldStrategy;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;

import lombok.Data;

/**
 * 提示词模板（对应 {@code prompt_template}）。
 *
 * <p>同一 {@code code} 允许多个版本，但**只能有一个 is_active=1**。
 * 运行时按 code 取激活版本推给模型服务缓存，改动无需重启（FR-13）。
 */
@Data
@TableName("prompt_template")
public class PromptTemplateEntity {

    @TableId(type = IdType.AUTO)
    private Long id;

    private String code;

    private String version;

    private String content;

    private Integer isActive;

    private String remark;

    @TableField(value = "created_at", updateStrategy = FieldStrategy.NEVER)
    private LocalDateTime createdAt;
}
