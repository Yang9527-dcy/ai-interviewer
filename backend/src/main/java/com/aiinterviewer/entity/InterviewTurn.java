package com.aiinterviewer.entity;

import java.time.LocalDateTime;

import com.baomidou.mybatisplus.annotation.FieldStrategy;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;

import lombok.Data;

/** 对话轮次（对应 {@code interview_turn}）。 */
@Data
@TableName("interview_turn")
public class InterviewTurn {

    public static final String ROLE_INTERVIEWER = "interviewer";
    public static final String ROLE_CANDIDATE = "candidate";

    @TableId(type = IdType.AUTO)
    private Long id;

    private Long sessionId;

    private Integer seq;

    /** interviewer / candidate */
    private String role;

    private Long questionId;

    private String content;

    private Integer isFollowup;

    @TableField(value = "created_at", updateStrategy = FieldStrategy.NEVER)
    private LocalDateTime createdAt;
}
