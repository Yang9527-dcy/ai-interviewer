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
 * 逐题逐维得分（对应 {@code score_detail}）。
 *
 * <p>设计书 §7.3 特意把它独立成表而不是塞进 answer 的 JSON：
 * 这样才能按维度做聚合查询与统计作图（雷达图的四轴数值就是从这里 GROUP BY 出来的）。
 */
@Data
@TableName("score_detail")
public class ScoreDetailEntity {

    @TableId(type = IdType.AUTO)
    private Long id;

    private Long sessionId;

    private Long questionId;

    /** knowledge / logic / fit / expression */
    private String dim;

    /** 模型原始分 */
    private BigDecimal rawScore;

    /** 校准后分数（阶段四留空，校准接入后写入） */
    private BigDecimal calibratedScore;

    /** 证据引用（JSON 数组字符串） */
    private String evidenceJson;

    private String reason;

    /** high / medium / low */
    private String confidence;

    // ---- 人工覆核（FR-12）：rawScore 永不修改，覆核单独落列 ----
    /** 人工覆核分 */
    private BigDecimal reviewScore;

    private String reviewNote;

    private Long reviewerId;

    private LocalDateTime reviewedAt;

    @TableField(value = "created_at", updateStrategy = FieldStrategy.NEVER)
    private LocalDateTime createdAt;
}
