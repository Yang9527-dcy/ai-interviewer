package com.aiinterviewer.service;

import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import com.aiinterviewer.client.AiServiceClient;
import com.aiinterviewer.common.ApiException;
import com.aiinterviewer.common.ErrorCode;
import com.aiinterviewer.dto.AiDtos.AiEnvelope;
import com.aiinterviewer.dto.AiDtos.ChunkInfo;
import com.aiinterviewer.dto.AiDtos.IndexData;
import com.aiinterviewer.dto.AiDtos.KbSearchData;
import com.aiinterviewer.entity.JobTemplate;
import com.aiinterviewer.entity.KnowledgeChunkEntity;
import com.aiinterviewer.entity.KnowledgeDocEntity;
import com.aiinterviewer.mapper.KnowledgeChunkEntityMapper;
import com.aiinterviewer.mapper.KnowledgeDocEntityMapper;
import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;

/**
 * 知识库编排（FR-11）。
 *
 * <p>职责划分很明确：**切分与向量化在模型服务，原文与元数据在后端**。
 * 模型服务只回传切片内容，后端负责落 {@code knowledge_chunk}；
 * 这样 Qdrant 始终是"可重建索引"，MySQL 才是主数据。
 */
@Service
public class KnowledgeService {

    private static final Logger log = LoggerFactory.getLogger(KnowledgeService.class);
    private static final Duration INDEX_TIMEOUT = Duration.ofSeconds(180);
    private static final int MAX_TEXT_CHARS = 200_000;

    private final KnowledgeDocEntityMapper docMapper;
    private final KnowledgeChunkEntityMapper chunkMapper;
    private final JobProfileService jobProfileService;
    private final AiServiceClient aiServiceClient;

    public KnowledgeService(KnowledgeDocEntityMapper docMapper,
                            KnowledgeChunkEntityMapper chunkMapper,
                            JobProfileService jobProfileService,
                            AiServiceClient aiServiceClient) {
        this.docMapper = docMapper;
        this.chunkMapper = chunkMapper;
        this.jobProfileService = jobProfileService;
        this.aiServiceClient = aiServiceClient;
    }

    /** 上传并索引一篇知识文档。 */
    public DocView create(long userId, long jobId, String title, String source, String rawText) {
        JobTemplate job = jobProfileService.requireJob(jobId);
        boolean builtin = job.getIsTemplate() != null && job.getIsTemplate() == 1;
        if (!builtin && (job.getUserId() == null || job.getUserId() != userId)) {
            throw new ApiException(ErrorCode.FORBIDDEN, "无权向该岗位添加知识文档");
        }

        String text = rawText == null ? "" : rawText.trim();
        if (text.length() < 50) {
            throw new ApiException(ErrorCode.PARAM_INVALID, "文档内容过短（少于 50 字），无法切片");
        }
        if (text.length() > MAX_TEXT_CHARS) {
            text = text.substring(0, MAX_TEXT_CHARS);
        }

        KnowledgeDocEntity doc = new KnowledgeDocEntity();
        doc.setJobId(jobId);
        doc.setTitle(title == null || title.isBlank() ? "未命名文档" : title.trim());
        doc.setSource(source);
        doc.setStatus(KnowledgeDocEntity.STATUS_INDEXING);
        doc.setChunkCount(0);
        docMapper.insert(doc);

        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("docId", doc.getId());
        payload.put("jobId", jobId);
        payload.put("rawText", text);
        payload.put("docTitle", doc.getTitle());

        try {
            AiEnvelope<IndexData> envelope = aiServiceClient.indexKnowledge(payload).block(INDEX_TIMEOUT);
            if (envelope == null || !envelope.ok() || envelope.data() == null) {
                throw new ApiException(ErrorCode.AI_BAD_OUTPUT,
                        "知识库索引失败：" + (envelope == null ? "无返回" : envelope.message()));
            }

            IndexData data = envelope.data();
            persistChunks(doc.getId(), jobId, data.chunks());

            doc.setStatus(KnowledgeDocEntity.STATUS_SUCCESS);
            doc.setChunkCount(data.chunkCount() == null ? 0 : data.chunkCount());
            doc.setErrorMsg(null);
            docMapper.updateById(doc);

            log.info("知识文档已索引 docId={} jobId={} chunks={}", doc.getId(), jobId, doc.getChunkCount());
            return new DocView(doc.getId(), jobId, doc.getTitle(), doc.getStatus(), doc.getChunkCount(),
                    data.embedded(), data.warnings() == null ? List.of() : data.warnings());
        } catch (ApiException exc) {
            markFailed(doc, exc.getMessage());
            throw exc;
        } catch (RuntimeException exc) {
            markFailed(doc, exc.getMessage());
            throw new ApiException(ErrorCode.AI_UNAVAILABLE, "知识库索引异常：" + exc.getMessage());
        }
    }

    public List<DocView> list(long userId, Long jobId) {
        List<KnowledgeDocEntity> docs = docMapper.selectList(
                new LambdaQueryWrapper<KnowledgeDocEntity>()
                        .eq(jobId != null, KnowledgeDocEntity::getJobId, jobId)
                        .orderByDesc(KnowledgeDocEntity::getId)
                        .last("limit 100"));

        return docs.stream()
                .map(doc -> new DocView(doc.getId(), doc.getJobId(), doc.getTitle(), doc.getStatus(),
                        doc.getChunkCount(), null, List.of()))
                .toList();
    }

    public void delete(long userId, long docId) {
        KnowledgeDocEntity doc = docMapper.selectById(docId);
        if (doc == null) {
            throw new ApiException(ErrorCode.PARAM_INVALID, "文档不存在");
        }
        JobTemplate job = jobProfileService.requireJob(doc.getJobId());
        boolean builtin = job.getIsTemplate() != null && job.getIsTemplate() == 1;
        if (!builtin && (job.getUserId() == null || job.getUserId() != userId)) {
            throw new ApiException(ErrorCode.FORBIDDEN, "无权删除该文档");
        }

        chunkMapper.delete(new LambdaQueryWrapper<KnowledgeChunkEntity>()
                .eq(KnowledgeChunkEntity::getDocId, docId));
        docMapper.deleteById(docId);
        log.info("知识文档已删除 docId={}（注意：Qdrant 向量需通过重建索引清理）", docId);
    }

    /** 供出题/评分取知识上下文（ragEnabled 关闭时直接返回空，保证 RAG 开关只改一个变量）。 */
    public String retrieveContext(long jobId, String query, boolean ragEnabled, int topK) {
        if (!ragEnabled) {
            return "";
        }
        if (query == null || query.isBlank()) {
            return "";
        }
        try {
            Map<String, Object> payload = new LinkedHashMap<>();
            payload.put("query", query);
            payload.put("jobId", jobId);
            payload.put("topK", topK);
            AiEnvelope<KbSearchData> envelope = aiServiceClient.searchKnowledge(payload).block(Duration.ofSeconds(15));
            if (envelope == null || !envelope.ok() || envelope.data() == null) {
                log.warn("知识检索未返回结果 jobId={} reason={}", jobId,
                        envelope == null ? "无返回" : envelope.message());
                return "";
            }
            String context = envelope.data().context();
            if (envelope.data().warnings() != null && !envelope.data().warnings().isEmpty()) {
                log.info("知识检索告警 jobId={} {}", jobId, envelope.data().warnings());
            }
            return context == null ? "" : context;
        } catch (RuntimeException exc) {
            // 知识库挂了不能挡住出题：降级为无知识依据
            log.warn("知识检索失败，本次不使用知识依据 jobId={} reason={}", jobId, exc.getMessage());
            return "";
        }
    }

    private void persistChunks(long docId, long jobId, List<ChunkInfo> chunks) {
        chunkMapper.delete(new LambdaQueryWrapper<KnowledgeChunkEntity>()
                .eq(KnowledgeChunkEntity::getDocId, docId));
        if (chunks == null) {
            return;
        }
        for (ChunkInfo info : chunks) {
            KnowledgeChunkEntity entity = new KnowledgeChunkEntity();
            entity.setDocId(docId);
            entity.setJobId(jobId);
            entity.setSectionId(info.sectionId());
            entity.setSectionTitle(info.sectionTitle());
            entity.setChunkIndex(info.chunkIndex());
            entity.setType(info.type());
            entity.setText(info.text());
            entity.setCharCount(info.charCount());
            entity.setQdrantPointId(info.pointId());
            chunkMapper.insert(entity);
        }
    }

    private void markFailed(KnowledgeDocEntity doc, String message) {
        doc.setStatus(KnowledgeDocEntity.STATUS_FAILED);
        doc.setErrorMsg(message == null ? null : message.substring(0, Math.min(500, message.length())));
        docMapper.updateById(doc);
        log.warn("知识文档索引失败 docId={} reason={}", doc.getId(), message);
    }

    /** 文档视图（列表与创建共用）。 */
    public record DocView(
            Long docId,
            Long jobId,
            String title,
            String status,
            Integer chunkCount,
            Integer embedded,
            List<String> warnings) {
    }
}
