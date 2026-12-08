package com.aiinterviewer.service;

import java.time.Duration;
import java.util.Base64;
import java.util.List;
import java.util.Map;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.web.multipart.MultipartFile;

import com.aiinterviewer.client.AiServiceClient;
import com.aiinterviewer.common.ApiException;
import com.aiinterviewer.common.ErrorCode;
import com.aiinterviewer.dto.AiDtos.AiEnvelope;
import com.aiinterviewer.dto.AiDtos.ResumeFields;
import com.aiinterviewer.dto.AiDtos.ResumeParseData;
import com.aiinterviewer.dto.AiDtos.ResumeView;
import com.aiinterviewer.entity.ResumeFile;
import com.aiinterviewer.entity.ResumeProfileEntity;
import com.aiinterviewer.mapper.ResumeFileMapper;
import com.aiinterviewer.mapper.ResumeProfileEntityMapper;
import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;

/**
 * 简历上传与解析编排（FR-01 / FR-02 的业务侧）。
 *
 * <p>流程：校验 → 落盘(哈希命名) → 同用户哈希去重 → 调模型服务解析 → 落库 → 返回含原文的视图。
 *
 * <p><b>为什么不在整个方法上加 {@code @Transactional}</b>：中间有一次 90 秒量级的模型调用，
 * 长事务会一直占着数据库连接。这里改为"短事务 + 状态字段"：先把 resume_file 置为 PARSING，
 * 解析完成后更新为 SUCCESS/FAILED。中途失败留下 FAILED 记录，便于重试与排查。
 */
@Service
public class ResumeService {

    private static final Logger log = LoggerFactory.getLogger(ResumeService.class);
    private static final Duration AI_TIMEOUT = Duration.ofSeconds(120);

    private final ResumeFileMapper resumeFileMapper;
    private final ResumeProfileEntityMapper profileMapper;
    private final AiServiceClient aiServiceClient;
    private final FileStorageService storage;
    private final ObjectMapper objectMapper;

    public ResumeService(ResumeFileMapper resumeFileMapper,
                         ResumeProfileEntityMapper profileMapper,
                         AiServiceClient aiServiceClient,
                         FileStorageService storage,
                         ObjectMapper objectMapper) {
        this.resumeFileMapper = resumeFileMapper;
        this.profileMapper = profileMapper;
        this.aiServiceClient = aiServiceClient;
        this.storage = storage;
        this.objectMapper = objectMapper;
    }

    /** 上传并解析。同一用户重复上传同一份文件会直接命中缓存，不重复调用模型。 */
    public ResumeView upload(long userId, MultipartFile file) {
        FileStorageService.StoredFile stored = storage.store(file);

        ResumeFile existing = resumeFileMapper.selectOne(new LambdaQueryWrapper<ResumeFile>()
                .eq(ResumeFile::getUserId, userId)
                .eq(ResumeFile::getFileHash, stored.hash())
                .last("limit 1"));

        if (existing != null && ResumeFile.STATUS_SUCCESS.equals(existing.getStatus())) {
            ResumeProfileEntity cached = findProfile(existing.getId());
            if (cached != null) {
                log.info("命中哈希去重 userId={} resumeId={}", userId, existing.getId());
                return viewFromColumns(existing, cached);
            }
        }

        ResumeFile record = existing != null ? existing : new ResumeFile();
        if (existing == null) {
            record.setUserId(userId);
            record.setOriginalName(stored.originalName());
            record.setFileHash(stored.hash());
            record.setFileSize(stored.size());
            record.setMimeType(mimeOf(stored.extension()));
            record.setStoragePath(stored.relativePath());
            record.setStatus(ResumeFile.STATUS_PARSING);
            resumeFileMapper.insert(record);
        } else {
            record.setStatus(ResumeFile.STATUS_PARSING);
            record.setErrorMsg(null);
            resumeFileMapper.updateById(record);
        }

        try {
            String base64 = Base64.getEncoder().encodeToString(stored.content());
            AiEnvelope<ResumeParseData> envelope = aiServiceClient
                    .parseResume(stored.originalName(), base64)
                    .block(AI_TIMEOUT);

            if (envelope == null) {
                throw new ApiException(ErrorCode.AI_UNAVAILABLE, "模型服务没有返回结果");
            }
            if (!envelope.ok()) {
                throw new ApiException(ErrorCode.AI_BAD_OUTPUT,
                        "简历解析失败：" + (envelope.message() == null ? "未知错误" : envelope.message()));
            }

            ResumeParseData data = envelope.data();
            saveProfile(record.getId(), data);
            record.setStatus(ResumeFile.STATUS_SUCCESS);
            record.setErrorMsg(null);
            resumeFileMapper.updateById(record);

            return buildView(record, data);
        } catch (ApiException exc) {
            markFailed(record, exc.getMessage());
            throw exc;
        } catch (RuntimeException exc) {
            markFailed(record, exc.getMessage());
            throw new ApiException(ErrorCode.AI_UNAVAILABLE, "调用模型服务失败：" + exc.getMessage());
        }
    }

    /** 读取某一份简历的结构化结果（含原文，前端据此做高亮）。 */
    public ResumeView getProfile(long userId, long resumeId) {
        ResumeFile record = resumeFileMapper.selectById(resumeId);
        if (record == null || record.getUserId() == null || record.getUserId() != userId) {
            // 刻意不区分"不存在"与"不是你的"，避免用 ID 探测他人简历
            throw new ApiException(ErrorCode.FORBIDDEN, "简历不存在或无权访问");
        }
        if (!ResumeFile.STATUS_SUCCESS.equals(record.getStatus())) {
            throw new ApiException(ErrorCode.STATE_CONFLICT, "该简历尚未解析完成，当前状态：" + record.getStatus());
        }
        ResumeProfileEntity profile = findProfile(resumeId);
        if (profile == null) {
            throw new ApiException(ErrorCode.STATE_CONFLICT, "该简历没有结构化结果");
        }
        return viewFromColumns(record, profile);
    }

    // ------------------------------------------------------------------ 内部

    private ResumeProfileEntity findProfile(long resumeId) {
        return profileMapper.selectOne(new LambdaQueryWrapper<ResumeProfileEntity>()
                .eq(ResumeProfileEntity::getResumeId, resumeId)
                .last("limit 1"));
    }

    private void saveProfile(long resumeId, ResumeParseData data) {
        ResumeFields fields = new ResumeFields(
                data.name(), data.contact(), data.educations(), data.skills(), data.projects(), data.works());

        ResumeProfileEntity profile = findProfile(resumeId);
        boolean isNew = profile == null;
        if (isNew) {
            profile = new ResumeProfileEntity();
            profile.setResumeId(resumeId);
        }
        profile.setRawText(data.text());
        profile.setMaskedText(null); // 脱敏文本只在校验与调用时使用，不落库，减少 PII 面
        profile.setStructuredJson(toJson(fields));
        profile.setParsePipeline(data.pipeline());
        profile.setWarnings(toJson(data.warnings() == null ? List.of() : data.warnings()));

        if (isNew) {
            profileMapper.insert(profile);
        } else {
            profileMapper.updateById(profile);
        }
    }

    private void markFailed(ResumeFile record, String message) {
        record.setStatus(ResumeFile.STATUS_FAILED);
        record.setErrorMsg(truncate(message, 500));
        resumeFileMapper.updateById(record);
        log.warn("简历解析失败 resumeId={} reason={}", record.getId(), message);
    }

    private ResumeView buildView(ResumeFile record, ResumeParseData data) {
        return new ResumeView(
                record.getId(), record.getStatus(), record.getOriginalName(),
                data.pipeline(), data.pages(), data.text(),
                data.warnings(), data.mask(), data.ocr(),
                data.name(), data.contact(),
                data.educations(), data.skills(), data.projects(), data.works());
    }

    /** 缓存命中路径：从库里重建视图（mask 信息不落库，这里为 null）。 */
    private ResumeView viewFromColumns(ResumeFile record, ResumeProfileEntity profile) {
        ResumeFields fields = fromJson(profile.getStructuredJson(), new TypeReference<ResumeFields>() {
        });
        List<String> warnings = readWarnings(profile.getWarnings());
        if (fields == null) {
            fields = new ResumeFields(null, null, List.of(), List.of(), List.of(), List.of());
        }
        return new ResumeView(
                record.getId(), record.getStatus(), record.getOriginalName(),
                profile.getParsePipeline(), null, profile.getRawText(),
                warnings, null, null,
                fields.name(), fields.contact(),
                fields.educations(), fields.skills(), fields.projects(), fields.works());
    }

    private List<String> readWarnings(String json) {
        if (json == null || json.isBlank()) {
            return List.of();
        }
        List<String> parsed = fromJson(json, new TypeReference<List<String>>() {
        });
        return parsed == null ? List.of() : parsed;
    }

    private String toJson(Object value) {
        try {
            return objectMapper.writeValueAsString(value);
        } catch (Exception exc) {
            throw new ApiException(ErrorCode.INTERNAL_ERROR, "序列化失败：" + exc.getMessage());
        }
    }

    private <T> T fromJson(String json, TypeReference<T> type) {
        if (json == null || json.isBlank()) {
            return null;
        }
        try {
            return objectMapper.readValue(json, type);
        } catch (Exception exc) {
            log.warn("反序列化失败：{}", exc.getMessage());
            return null;
        }
    }

    private static String mimeOf(String extension) {
        return switch (extension) {
            case "pdf" -> "application/pdf";
            case "docx" -> "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
            default -> "application/octet-stream";
        };
    }

    private static String truncate(String text, int max) {
        if (text == null) {
            return null;
        }
        return text.length() <= max ? text : text.substring(0, max);
    }

    /** 供其他服务读取结构化字段。 */
    public ResumeFields loadFields(long resumeId) {
        ResumeProfileEntity profile = findProfile(resumeId);
        if (profile == null) {
            throw new ApiException(ErrorCode.STATE_CONFLICT, "该简历没有结构化结果");
        }
        ResumeFields fields = fromJson(profile.getStructuredJson(), new TypeReference<ResumeFields>() {
        });
        return fields == null ? new ResumeFields(null, null, List.of(), List.of(), List.of(), List.of()) : fields;
    }

    /** 供监控与调试：当前上传根目录。 */
    public Map<String, Object> storageInfo() {
        return Map.of("root", storage.root().toString());
    }
}
