package com.aiinterviewer.dto;

import java.time.LocalDateTime;

/** 会话记录列表项（FR-12）。 */
public record RecordItem(
        Long sessionId,
        Long jobId,
        String jobName,
        String scene,
        String state,
        Integer totalQuestions,
        Long answeredCount,
        Double totalScore,
        Boolean hasReport,
        LocalDateTime createdAt,
        LocalDateTime finishedAt) {
}
