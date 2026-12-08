package com.aiinterviewer.entity;

import java.time.LocalDateTime;

import com.baomidou.mybatisplus.annotation.FieldStrategy;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;

import lombok.Data;

/**
 * 知识片段原文（对应 {@code knowledge_chunk}）。
 *
 * <p>Qdrant 里的向量是**可重建索引**，真正的原文在这里；
 * 两者通过 {@code qdrant_point_id} 关联，换 Embedding 模型时可全量重建。
 */
@Data
@TableName("knowledge_chunk")
public class KnowledgeChunkEntity {

    @TableId(type = IdType.AUTO)
    private Long id;

    private Long docId;

    private Long jobId;

    private String sectionId;

    private String sectionTitle;

    private Integer chunkIndex;

    /** text / table / code / list */
    private String type;

    private String text;

    private Integer charCount;

    private String qdrantPointId;

    @TableField(value = "created_at", updateStrategy = FieldStrategy.NEVER)
    private LocalDateTime createdAt;
}
