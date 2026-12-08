package com.aiinterviewer.service;

import java.util.ArrayList;
import java.util.List;

import org.springframework.stereotype.Service;

import com.aiinterviewer.dto.RecordItem;
import com.aiinterviewer.entity.AnswerEntity;
import com.aiinterviewer.entity.InterviewReportEntity;
import com.aiinterviewer.entity.InterviewSession;
import com.aiinterviewer.entity.JobTemplate;
import com.aiinterviewer.mapper.AnswerEntityMapper;
import com.aiinterviewer.mapper.InterviewReportEntityMapper;
import com.aiinterviewer.mapper.InterviewSessionMapper;
import com.aiinterviewer.mapper.JobTemplateMapper;
import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;

/**
 * 会话记录列表（FR-12）。
 *
 * <p>只做列表，不做详情聚合：详情页直接复用报告接口与面试页——
 * 再写一套"记录详情"的数据组装，等于把同样的信息维护两遍。
 */
@Service
public class RecordsService {

    private static final int DEFAULT_LIMIT = 50;

    private final InterviewSessionMapper sessionMapper;
    private final AnswerEntityMapper answerMapper;
    private final InterviewReportEntityMapper reportMapper;
    private final JobTemplateMapper jobTemplateMapper;

    public RecordsService(InterviewSessionMapper sessionMapper,
                          AnswerEntityMapper answerMapper,
                          InterviewReportEntityMapper reportMapper,
                          JobTemplateMapper jobTemplateMapper) {
        this.sessionMapper = sessionMapper;
        this.answerMapper = answerMapper;
        this.reportMapper = reportMapper;
        this.jobTemplateMapper = jobTemplateMapper;
    }

    public List<RecordItem> list(long userId, Integer limit) {
        int size = limit == null ? DEFAULT_LIMIT : Math.max(1, Math.min(200, limit));

        List<InterviewSession> sessions = sessionMapper.selectList(
                new LambdaQueryWrapper<InterviewSession>()
                        .eq(InterviewSession::getUserId, userId)
                        .orderByDesc(InterviewSession::getId)
                        .last("limit " + size));

        List<RecordItem> items = new ArrayList<>(sessions.size());
        for (InterviewSession session : sessions) {
            JobTemplate job = session.getJobId() == null ? null : jobTemplateMapper.selectById(session.getJobId());
            Long answered = answerMapper.selectCount(
                    new LambdaQueryWrapper<AnswerEntity>()
                            .eq(AnswerEntity::getSessionId, session.getId()));

            InterviewReportEntity report = reportMapper.selectOne(
                    new LambdaQueryWrapper<InterviewReportEntity>()
                            .eq(InterviewReportEntity::getSessionId, session.getId())
                            .last("limit 1"));

            items.add(new RecordItem(
                    session.getId(),
                    session.getJobId(),
                    job == null ? null : job.getJobName(),
                    session.getScene(),
                    session.getState(),
                    session.getTotalQuestions(),
                    answered == null ? 0L : answered,
                    report == null || report.getTotalScore() == null ? null : report.getTotalScore().doubleValue(),
                    report != null,
                    session.getCreatedAt(),
                    session.getFinishedAt()));
        }
        return items;
    }
}
