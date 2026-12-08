package com.aiinterviewer.entity;

import java.time.LocalDateTime;

import com.baomidou.mybatisplus.annotation.FieldStrategy;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;

import lombok.Data;

/**
 * 面试会话（对应 {@code interview_session}）。
 *
 * <p>状态机的**权威副本在 Redis**（见 {@code SessionStore}），这张表保存落库快照：
 * 便于列表查询、断线后重建、以及 Redis 过期后的兜底展示。
 */
@Data
@TableName("interview_session")
public class InterviewSession {

    public static final String STATE_READY = "READY";
    public static final String STATE_ASKING = "ASKING";
    public static final String STATE_WAITING_ANSWER = "WAITING_ANSWER";
    public static final String STATE_EVALUATING = "EVALUATING";
    public static final String STATE_FOLLOWUP_DECIDING = "FOLLOWUP_DECIDING";
    public static final String STATE_COMPLETED = "COMPLETED";
    public static final String STATE_ABORTED = "ABORTED";

    @TableId(type = IdType.AUTO)
    private Long id;

    private Long userId;

    private Long resumeId;

    private Long jobId;

    /** screening / campus */
    private String scene;

    private String state;

    private Integer currentSeq;

    private Integer followupDepth;

    private Integer totalQuestions;

    /** 本场四维权重快照，报告必须回显 */
    private String weightsJson;

    private LocalDateTime startedAt;

    private LocalDateTime finishedAt;

    @TableField(value = "created_at", updateStrategy = FieldStrategy.NEVER)
    private LocalDateTime createdAt;

    @TableField(value = "updated_at", updateStrategy = FieldStrategy.NEVER)
    private LocalDateTime updatedAt;
}
