package com.aiinterviewer.dto;

import java.util.List;

/** 面试会话相关的出参视图。字段名与前端约定一致（camelCase）。 */
public final class InterviewDtos {

    private InterviewDtos() {
    }

    public record QuestionView(
            Long id,
            String code,
            String stem,
            String level,
            String competency,
            List<String> keyPoints,
            String scoringFocus,
            Integer suggestedSeconds) {
    }

    public record StartView(
            Long sessionId,
            String state,
            int totalQuestions,
            int currentIndex,
            QuestionView question,
            String scene,
            List<String> warnings) {
    }

    public record SessionView(
            Long sessionId,
            String state,
            int answeredCount,
            int totalQuestions,
            int currentIndex,
            int followupDepth,
            QuestionView question,
            boolean completed,
            String pendingFollowup) {
    }

    public record AnswerOutcome(
            Long sessionId,
            String state,
            boolean followup,
            String followupType,
            String followupQuestion,
            Double answerQuality,
            List<String> signals,
            String stopReason,
            QuestionView nextQuestion,
            boolean completed,
            boolean skipped) {
    }
}
