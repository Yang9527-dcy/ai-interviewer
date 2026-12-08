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
import com.aiinterviewer.dto.AiDtos.MatchData;
import com.aiinterviewer.dto.AiDtos.MatchView;
import com.aiinterviewer.dto.AiDtos.ResumeFields;
import com.aiinterviewer.entity.JobCompetency;
import com.aiinterviewer.entity.JobTemplate;
import com.aiinterviewer.entity.MatchResultEntity;
import com.aiinterviewer.entity.ResumeFile;
import com.aiinterviewer.mapper.MatchResultEntityMapper;
import com.aiinterviewer.mapper.ResumeFileMapper;
import com.fasterxml.jackson.databind.ObjectMapper;

/**
 * 人岗匹配（FR-04）。
 *
 * <p>分工：覆盖率与差距由模型判断，**分数由模型服务里的固定公式算**，
 * 这里只负责组装请求、落库与回显。这样同一输入两次调用不会差出十几分。
 */
@Service
public class MatchService {

    private static final Logger log = LoggerFactory.getLogger(MatchService.class);
    private static final Duration AI_TIMEOUT = Duration.ofSeconds(120);

    private final ResumeFileMapper resumeFileMapper;
    private final MatchResultEntityMapper matchResultMapper;
    private final ResumeService resumeService;
    private final JobProfileService jobProfileService;
    private final AiServiceClient aiServiceClient;
    private final ObjectMapper objectMapper;

    public MatchService(ResumeFileMapper resumeFileMapper,
                        MatchResultEntityMapper matchResultMapper,
                        ResumeService resumeService,
                        JobProfileService jobProfileService,
                        AiServiceClient aiServiceClient,
                        ObjectMapper objectMapper) {
        this.resumeFileMapper = resumeFileMapper;
        this.matchResultMapper = matchResultMapper;
        this.resumeService = resumeService;
        this.jobProfileService = jobProfileService;
        this.aiServiceClient = aiServiceClient;
        this.objectMapper = objectMapper;
    }

    public MatchView match(long userId, long resumeId, long jobId) {
        ResumeFile resume = resumeFileMapper.selectById(resumeId);
        if (resume == null || resume.getUserId() == null || resume.getUserId() != userId) {
            throw new ApiException(ErrorCode.FORBIDDEN, "简历不存在或无权访问");
        }
        if (!ResumeFile.STATUS_SUCCESS.equals(resume.getStatus())) {
            throw new ApiException(ErrorCode.STATE_CONFLICT, "简历尚未解析完成，无法匹配");
        }

        JobTemplate job = jobProfileService.requireJob(jobId);
        List<JobCompetency> competencies = jobProfileService.loadCompetencies(jobId);
        if (competencies.isEmpty()) {
            throw new ApiException(ErrorCode.STATE_CONFLICT, "该岗位没有能力项，无法匹配");
        }

        ResumeFields fields = resumeService.loadFields(resumeId);
        Map<String, Object> jobPayload = buildJobPayload(job, competencies);

        AiEnvelope<MatchData> envelope = aiServiceClient.match(fields, jobPayload).block(AI_TIMEOUT);
        if (envelope == null) {
            throw new ApiException(ErrorCode.AI_UNAVAILABLE, "模型服务没有返回结果");
        }
        if (!envelope.ok()) {
            throw new ApiException(ErrorCode.AI_BAD_OUTPUT,
                    "人岗匹配失败：" + (envelope.message() == null ? "未知错误" : envelope.message()));
        }

        MatchData data = envelope.data();
        MatchResultEntity entity = new MatchResultEntity();
        entity.setResumeId(resumeId);
        entity.setJobId(jobId);
        entity.setScore(data.score() == null ? 0 : data.score());
        entity.setCoverageJson(toJson(data.coverage()));
        entity.setGapsJson(toJson(data.gaps()));
        entity.setReason(data.reason());
        matchResultMapper.insert(entity);

        log.info("人岗匹配完成 resumeId={} jobId={} score={} matchId={}",
                resumeId, jobId, entity.getScore(), entity.getId());

        return new MatchView(entity.getId(), resumeId, jobId, entity.getScore(),
                data.coverage(), data.gaps(), data.reason());
    }

    private Map<String, Object> buildJobPayload(JobTemplate job, List<JobCompetency> competencies) {
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("jobName", job.getJobName());
        payload.put("dutySummary", job.getDutySummary());
        payload.put("competencies", competencies.stream().map(c -> {
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("name", c.getName());
            item.put("rawWeight", c.getRawWeight());
            item.put("weight", c.getWeight());
            item.put("focus", c.getFocus());
            item.put("expectedLevel", c.getExpectedLevel());
            return item;
        }).toList());
        return payload;
    }

    private String toJson(Object value) {
        try {
            return objectMapper.writeValueAsString(value == null ? List.of() : value);
        } catch (Exception exc) {
            throw new ApiException(ErrorCode.INTERNAL_ERROR, "序列化失败：" + exc.getMessage());
        }
    }
}
