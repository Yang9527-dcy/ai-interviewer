package com.aiinterviewer.entity;

import java.time.LocalDateTime;

import com.baomidou.mybatisplus.annotation.FieldStrategy;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;

import lombok.Data;

/**
 * 简历结构化结果（对应 {@code resume_profile}）。
 *
 * <p>JSON 列在 Java 侧以字符串承载：写入前用 Jackson 序列化，读取后按需反序列化。
 * 好处是 schema 演进不需要改表；代价是无法用 SQL 直接查字段——本项目的查询只按
 * resume_id，因此这个取舍成立。
 */
@Data
@TableName("resume_profile")
public class ResumeProfileEntity {

    @TableId(type = IdType.AUTO)
    private Long id;

    private Long resumeId;

    /** 清洗后全文（不外发） */
    private String rawText;

    /** 脱敏后全文（用于外部调用） */
    private String maskedText;

    /** 6 类字段 + source_span */
    private String structuredJson;

    private String parsePipeline;

    private String fieldConfidence;

    private String warnings;

    @TableField(value = "created_at", updateStrategy = FieldStrategy.NEVER)
    private LocalDateTime createdAt;

    @TableField(value = "updated_at", updateStrategy = FieldStrategy.NEVER)
    private LocalDateTime updatedAt;
}
