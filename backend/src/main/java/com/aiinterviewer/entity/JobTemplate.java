package com.aiinterviewer.entity;

import java.time.LocalDateTime;

import com.baomidou.mybatisplus.annotation.FieldStrategy;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;

import lombok.Data;

@Data
@TableName("job_template")
public class JobTemplate {

    public static final String SCENE_SCREENING = "screening";
    public static final String SCENE_CAMPUS = "campus";

    @TableId(type = IdType.AUTO)
    private Long id;

    private Long userId;

    private String jobName;

    private String dutySummary;

    private String jdText;

    /** 不适合该岗位的典型回答特征（JSON 数组字符串，V3 迁移新增列） */
    private String pitfalls;

    /** screening / campus */
    private String scene;

    /** 1 表示内置模板（非用户创建） */
    private Integer isTemplate;

    @TableField(value = "created_at", updateStrategy = FieldStrategy.NEVER)
    private LocalDateTime createdAt;

    @TableField(value = "updated_at", updateStrategy = FieldStrategy.NEVER)
    private LocalDateTime updatedAt;
}
