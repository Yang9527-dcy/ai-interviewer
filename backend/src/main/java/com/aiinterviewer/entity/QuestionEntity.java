package com.aiinterviewer.entity;

import java.time.LocalDateTime;

import com.baomidou.mybatisplus.annotation.FieldStrategy;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;

import lombok.Data;

/**
 * 题目（对应 {@code question} 表）。题库题与按会话生成的题共用一张表：
 * 会话结束时 {@code session_id} 有值，题库题为空。
 */
@Data
@TableName("question")
public class QuestionEntity {

    @TableId(type = IdType.AUTO)
    private Long id;

    private Long jobId;

    private Long sessionId;

    /** L1 / L2 / L3 */
    private String level;

    private String competency;

    private String stem;

    /** 参考要点（JSON 数组字符串） */
    private String keyPoints;

    private String scoringFocus;

    private Integer suggestedSeconds;

    /** BANK / GENERATED */
    private String source;

    @TableField(value = "created_at", updateStrategy = FieldStrategy.NEVER)
    private LocalDateTime createdAt;
}
