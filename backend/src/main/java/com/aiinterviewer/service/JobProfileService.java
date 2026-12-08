package com.aiinterviewer.service;

import java.math.BigDecimal;
import java.time.Duration;
import java.util.List;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import com.aiinterviewer.client.AiServiceClient;
import com.aiinterviewer.common.ApiException;
import com.aiinterviewer.common.ErrorCode;
import com.aiinterviewer.dto.AiDtos.AiEnvelope;
import com.aiinterviewer.dto.AiDtos.Competency;
import com.aiinterviewer.dto.AiDtos.JobProfileData;
import com.aiinterviewer.dto.AiDtos.JobView;
import com.aiinterviewer.entity.JobCompetency;
import com.aiinterviewer.entity.JobTemplate;
import com.aiinterviewer.mapper.JobCompetencyMapper;
import com.aiinterviewer.mapper.JobTemplateMapper;
import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;

/**
 * 岗位画像的创建与读取（FR-03）。
 *
 * <p>能力项与岗位分表存储：能力项单独成行，便于后续按能力项做题库与评分统计；
 * 权重由模型服务归一化后返回，这里只负责原样落库，**不在 Java 侧重算**——
 * 两处各算一遍必然会在四舍五入上打架，报告里的百分比就会对不上。
 */
@Service
public class JobProfileService {

    private static final Logger log = LoggerFactory.getLogger(JobProfileService.class);
    private static final Duration AI_TIMEOUT = Duration.ofSeconds(90);

    private final JobTemplateMapper jobTemplateMapper;
    private final JobCompetencyMapper competencyMapper;
    private final AiServiceClient aiServiceClient;
    private final ObjectMapper objectMapper;

    public JobProfileService(JobTemplateMapper jobTemplateMapper,
                             JobCompetencyMapper competencyMapper,
                             AiServiceClient aiServiceClient,
                             ObjectMapper objectMapper) {
        this.jobTemplateMapper = jobTemplateMapper;
        this.competencyMapper = competencyMapper;
        this.aiServiceClient = aiServiceClient;
        this.objectMapper = objectMapper;
    }

    /** 从 JD 文本生成岗位画像并落库。 */
    public JobView create(long userId, String jdText, String scene) {
        String text = jdText == null ? "" : jdText.trim();
        if (text.length() < 20) {
            throw new ApiException(ErrorCode.PARAM_INVALID, "JD 内容过短（少于 20 字），无法抽取能力项");
        }

        AiEnvelope<JobProfileData> envelope = aiServiceClient.jobProfile(text).block(AI_TIMEOUT);
        if (envelope == null) {
            throw new ApiException(ErrorCode.AI_UNAVAILABLE, "模型服务没有返回结果");
        }
        if (!envelope.ok()) {
            throw new ApiException(ErrorCode.AI_BAD_OUTPUT,
                    "岗位画像抽取失败：" + (envelope.message() == null ? "未知错误" : envelope.message()));
        }

        JobProfileData data = envelope.data();
        if (data.competencies() == null || data.competencies().isEmpty()) {
            throw new ApiException(ErrorCode.AI_BAD_OUTPUT, "模型未产出任何能力项，请补充 JD 细节后重试");
        }

        JobTemplate job = new JobTemplate();
        job.setUserId(userId);
        job.setJobName(blankToDefault(data.jobName(), "未命名岗位"));
        job.setDutySummary(data.dutySummary());
        job.setJdText(text);
        job.setScene(blankToDefault(scene, JobTemplate.SCENE_SCREENING));
        job.setIsTemplate(0);
        jobTemplateMapper.insert(job);

        int sortNo = 0;
        for (Competency item : data.competencies()) {
            JobCompetency entity = new JobCompetency();
            entity.setJobId(job.getId());
            entity.setName(item.name());
            entity.setWeight(item.weight() == null ? BigDecimal.ZERO : item.weight());
            entity.setRawWeight(item.rawWeight() == null ? 3 : item.rawWeight());
            entity.setFocus(item.focus());
            entity.setExpectedLevel(item.expectedLevel() == null ? 3 : item.expectedLevel());
            entity.setSortNo(sortNo++);
            competencyMapper.insert(entity);
        }

        // 避坑项没有独立表，随岗位行一起存（V3 迁移新增的 pitfalls 列）
        jobTemplateMapper.update(null, new LambdaUpdateWrapper<JobTemplate>()
                .eq(JobTemplate::getId, job.getId())
                .set(JobTemplate::getPitfalls, toJson(data.pitfalls())));

        log.info("岗位画像已创建 jobId={} competencies={}", job.getId(), data.competencies().size());
        return new JobView(job.getId(), job.getJobName(), job.getDutySummary(), job.getScene(),
                data.competencies(), data.pitfalls(), data.warnings());
    }

    /** 读取岗位画像。 */
    public JobView get(long userId, long jobId) {
        JobTemplate job = jobTemplateMapper.selectById(jobId);
        if (job == null) {
            throw new ApiException(ErrorCode.PARAM_INVALID, "岗位不存在");
        }
        // 内置模板(isTemplate=1)对所有用户可见，用户自建岗位仅本人可见
        boolean isBuiltin = job.getIsTemplate() != null && job.getIsTemplate() == 1;
        if (!isBuiltin && (job.getUserId() == null || job.getUserId() != userId)) {
            throw new ApiException(ErrorCode.FORBIDDEN, "无权访问该岗位");
        }

        List<JobCompetency> entities = competencyMapper.selectList(new LambdaQueryWrapper<JobCompetency>()
                .eq(JobCompetency::getJobId, jobId)
                .orderByAsc(JobCompetency::getSortNo));

        List<Competency> competencies = entities.stream()
                .map(e -> new Competency(e.getName(), e.getRawWeight(), e.getWeight(), e.getFocus(), e.getExpectedLevel()))
                .toList();

        return new JobView(job.getId(), job.getJobName(), job.getDutySummary(), job.getScene(),
                competencies, readPitfalls(job.getPitfalls()), List.of());
    }

    /** 给匹配服务用：只取能力项实体。 */
    public List<JobCompetency> loadCompetencies(long jobId) {
        return competencyMapper.selectList(new LambdaQueryWrapper<JobCompetency>()
                .eq(JobCompetency::getJobId, jobId)
                .orderByAsc(JobCompetency::getSortNo));
    }

    public JobTemplate requireJob(long jobId) {
        JobTemplate job = jobTemplateMapper.selectById(jobId);
        if (job == null) {
            throw new ApiException(ErrorCode.PARAM_INVALID, "岗位不存在");
        }
        return job;
    }

    private List<String> readPitfalls(String json) {
        if (json == null || json.isBlank()) {
            return List.of();
        }
        try {
            List<String> parsed = objectMapper.readValue(json, new TypeReference<List<String>>() {
            });
            return parsed == null ? List.of() : parsed;
        } catch (Exception exc) {
            log.warn("避坑项反序列化失败：{}", exc.getMessage());
            return List.of();
        }
    }

    private String toJson(Object value) {
        try {
            return objectMapper.writeValueAsString(value);
        } catch (Exception exc) {
            throw new ApiException(ErrorCode.INTERNAL_ERROR, "序列化失败：" + exc.getMessage());
        }
    }

    private static String blankToDefault(String value, String fallback) {
        return value == null || value.isBlank() ? fallback : value.trim();
    }
}
