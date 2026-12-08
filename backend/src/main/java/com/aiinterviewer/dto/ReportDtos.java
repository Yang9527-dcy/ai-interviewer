package com.aiinterviewer.dto;

import java.util.List;
import java.util.Map;

/** 报告相关的出参视图。 */
public final class ReportDtos {

    private ReportDtos() {
    }

    /** 单题卡片：题干 + 作答摘要 + 四维 + 证据 + 建议 */
    public record QuestionScoreView(
            Long questionId,
            String stem,
            String level,
            String competency,
            String answerExcerpt,
            Map<String, AiDtos.DimensionData> dimensions,
            List<String> keyPointsHit,
            List<String> keyPointsMissed,
            List<String> suggestions,
            String confidence,
            Boolean insufficientInfo,
            Boolean evidenceVerified) {
    }

    public record ReportView(
            Long sessionId,
            Double totalScore,
            Map<String, Double> dimensions,
            Map<String, Double> weights,
            List<String> strengths,
            List<String> weaknesses,
            List<String> suggestions,
            String summary,
            Double scoreStddev,
            Boolean collapsed,
            List<String> warnings,
            List<QuestionScoreView> questions) {
    }
}
