package com.aiinterviewer.dto;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;

/**
 * 与模型服务（FastAPI）之间的数据结构。
 *
 * <p>全部用 record：接口契约是 camelCase，Jackson 默认按字段名反序列化，
 * 与 {@code docs/api/ai-service.yaml} 一一对应。字段名改了必须同步改契约。
 */
public final class AiDtos {

    private AiDtos() {
    }

    /** 统一响应体：{code, message, data, traceId} */
    public record AiEnvelope<T>(int code, String message, T data, String traceId) {
        public boolean ok() {
            return code == 0 && data != null;
        }
    }

    public record Span(Integer start, Integer end) {
    }

    public record Education(String school, String degree, String major, String period, Span sourceSpan) {
    }

    public record Project(String name, String role, List<String> stack, List<String> highlights, Span sourceSpan) {
    }

    public record Work(String company, String title, String period, List<String> highlights, Span sourceSpan) {
    }

    public record MaskInfo(Map<String, Integer> hits, Integer total, List<String> residuals, Boolean clean) {
    }

    /** OCR 置信度分布。纯文本层解析时为 null——"没走 OCR"与"OCR 很准"必须能区分。 */
    public record OcrStats(
            Integer blockCount,
            Integer suspiciousCount,
            Double avgConfidence,
            Double minConfidence,
            Double lowConfidenceRatio) {
    }

    /** 简历解析结果 */
    public record ResumeParseData(
            String pipeline,
            Integer pages,
            Integer charCount,
            String text,
            List<String> warnings,
            MaskInfo mask,
            OcrStats ocr,
            String name,
            String contact,
            List<Education> educations,
            List<String> skills,
            List<Project> projects,
            List<Work> works) {
    }

    public record Competency(String name, Integer rawWeight, BigDecimal weight, String focus, Integer expectedLevel) {
    }

    /**
     * 只含 6 类字段与溯源位置的简历主体——落库进 {@code resume_profile.structured_json} 的就是它。
     * 拆出来是为了让"缓存命中"时能直接反序列化，不必再拼一遍。
     */
    public record ResumeFields(
            String name,
            String contact,
            List<Education> educations,
            List<String> skills,
            List<Project> projects,
            List<Work> works) {
    }

    /** 岗位画像结果 */
    public record JobProfileData(
            String jobName,
            String dutySummary,
            List<Competency> competencies,
            List<String> pitfalls,
            List<String> warnings) {
    }

    public record Coverage(String competency, String level, String reason) {
    }

    /** 生成的一道题（questionId 由模型服务分配，Q01 起） */
    public record QuestionDto(
            String questionId,
            String stem,
            String level,
            String competency,
            List<String> keyPoints,
            String scoringFocus,
            Integer suggestedSeconds) {
    }

    public record QuestionSetData(
            List<QuestionDto> questions,
            List<String> warnings,
            Double duplicateRate,
            Map<String, Integer> distribution) {
    }

    /** 追问判定结果 */
    public record FollowupData(
            Boolean shouldFollowup,
            String type,
            String question,
            String reason,
            Double answerQuality,
            List<String> signals,
            String forcedStop) {
    }

    // ------------------------------------------------------- 阶段四：评分

    /** 单维得分。``evidence`` 必须是候选人回答的逐字片段。 */
    public record DimensionData(Double score, List<String> evidence, String reason) {
    }

    public record ScoreData(
            String questionId,
            Map<String, DimensionData> dimensions,
            List<String> keyPointsHit,
            List<String> keyPointsMissed,
            List<String> suggestions,
            String confidence,
            Boolean insufficientInfo,
            Boolean evidenceVerified,
            Integer samples,
            Double scoreSpread) {
    }

    public record ReportData(
            Double totalScore,
            Map<String, Double> dimensions,
            List<String> strengths,
            List<String> weaknesses,
            List<String> suggestions,
            String summary,
            Map<String, Double> weights,
            Double scoreStddev,
            Boolean collapsed) {
    }

    // ------------------------------------------------------- 阶段五：知识库

    /** 切片信息：模型服务回传，后端落 knowledge_chunk（原文存 MySQL）。 */
    public record ChunkInfo(
            String pointId,
            String sectionId,
            String sectionTitle,
            Integer chunkIndex,
            String type,
            String text,
            Integer charCount) {
    }

    public record IndexData(
            Integer docId,
            Integer jobId,
            Integer chunkCount,
            Integer embedded,
            Integer skipped,
            List<String> warnings,
            List<ChunkInfo> chunks,
            Integer elapsedMs) {
    }

    public record KbChunk(
            String pointId,
            Integer docId,
            Integer jobId,
            String sectionId,
            String sectionTitle,
            String text,
            Double score,
            Double vectorScore,
            Double keywordScore,
            Double rrfScore,
            Double relevance,
            String source) {
    }

    public record KbSearchData(
            String query,
            Integer jobId,
            List<KbChunk> chunks,
            String context,
            Integer contextChars,
            List<String> warnings,
            Integer elapsedMs) {
    }

    /** 人岗匹配结果 */
    public record MatchData(Integer score, List<Coverage> coverage, List<String> gaps, String reason) {
    }

    // ------------------------------------------------------------------ 出参

    /** 简历视图：含原文，供前端做字段高亮（sourceSpan 的坐标基准） */
    public record ResumeView(
            Long resumeId,
            String status,
            String originalName,
            String pipeline,
            Integer pages,
            String text,
            List<String> warnings,
            MaskInfo mask,
            OcrStats ocr,
            String name,
            String contact,
            List<Education> educations,
            List<String> skills,
            List<Project> projects,
            List<Work> works) {
    }

    public record JobView(
            Long jobId,
            String jobName,
            String dutySummary,
            String scene,
            List<Competency> competencies,
            List<String> pitfalls,
            List<String> warnings) {
    }

    public record MatchView(
            Long matchId,
            Long resumeId,
            Long jobId,
            Integer score,
            List<Coverage> coverage,
            List<String> gaps,
            String reason) {
    }
}
