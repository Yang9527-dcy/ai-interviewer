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
 * 面试报告（对应 {@code interview_report}）。
 *
 * <p>**权重快照必须落库**：权重是可配置的，事后改了配置不能让历史报告的分数解释不了。
 */
@Data
@TableName("interview_report")
public class InterviewReportEntity {

    @TableId(type = IdType.AUTO)
    private Long id;

    private Long sessionId;

    private BigDecimal totalScore;

    /** 四维均分（雷达图直接取这个值，前端不自算） */
    private String dimJson;

    /** 权重快照 */
    private String weightsJson;

    private String strengthsJson;

    private String weaknessesJson;

    private String suggestionsJson;

    private String summary;

    @TableField(value = "created_at", updateStrategy = FieldStrategy.NEVER)
    private LocalDateTime createdAt;

    @TableField(value = "updated_at", updateStrategy = FieldStrategy.NEVER)
    private LocalDateTime updatedAt;
}
