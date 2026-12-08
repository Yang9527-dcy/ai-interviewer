package com.aiinterviewer.entity;

import java.math.BigDecimal;
import java.time.LocalDateTime;

import com.baomidou.mybatisplus.annotation.FieldStrategy;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;

import lombok.Data;

/**
 * 模型与供应商配置（对应 {@code model_config}）。
 *
 * <p>按 {@code taskType} 区分任务、按 {@code provider} 区分主备。
 * 当前只提供只读视图：真正切换模型靠环境变量（`LLM_PRIMARY_*`），
 * 库里的这张表用于记录"各任务应该用什么温度/上限"，也是论文里模型分工表的出处。
 */
@Data
@TableName("model_config")
public class ModelConfigEntity {

    @TableId(type = IdType.AUTO)
    private Long id;

    /** resume.parse / job.profile / match / question / followup / score / report / embedding */
    private String taskType;

    /** primary / backup */
    private String provider;

    private String baseUrl;

    private String model;

    private BigDecimal temperature;

    private Integer maxTokens;

    /** 1 主 2 备 */
    private Integer priority;

    private Integer isActive;

    private String remark;

    @TableField(value = "created_at", updateStrategy = FieldStrategy.NEVER)
    private LocalDateTime createdAt;
}
