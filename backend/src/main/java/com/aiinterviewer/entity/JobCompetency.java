package com.aiinterviewer.entity;

import java.math.BigDecimal;
import java.time.LocalDateTime;

import com.baomidou.mybatisplus.annotation.FieldStrategy;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;

import lombok.Data;

@Data
@TableName("job_competency")
public class JobCompetency {

    @TableId(type = IdType.AUTO)
    private Long id;

    private Long jobId;

    private String name;

    /** 归一化权重（0~1，同一岗位求和为 1） */
    private BigDecimal weight;

    /** 模型给出的原始重要度 1~5 */
    private Integer rawWeight;

    private String focus;

    private Integer expectedLevel;

    private Integer sortNo;

    @TableField(value = "created_at", updateStrategy = FieldStrategy.NEVER)
    private LocalDateTime createdAt;
}
