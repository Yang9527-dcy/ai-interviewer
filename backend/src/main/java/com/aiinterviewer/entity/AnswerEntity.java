package com.aiinterviewer.entity;

import java.time.LocalDateTime;

import com.baomidou.mybatisplus.annotation.FieldStrategy;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;

import lombok.Data;

/** 作答记录（对应 {@code answer}）。 */
@Data
@TableName("answer")
public class AnswerEntity {

    public static final String MODE_TEXT = "TEXT";
    public static final String MODE_VOICE = "VOICE";

    @TableId(type = IdType.AUTO)
    private Long id;

    private Long sessionId;

    private Long questionId;

    private Long turnId;

    private String content;

    /** TEXT / VOICE */
    private String inputMode;

    private Integer elapsedMs;

    /** 超时跳过的作答标记 */
    private Integer isSkipped;

    /** 信息不足保护标记（阶段四评分时写入） */
    private Integer insufficient;

    @TableField(value = "created_at", updateStrategy = FieldStrategy.NEVER)
    private LocalDateTime createdAt;
}
