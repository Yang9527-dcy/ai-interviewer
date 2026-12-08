package com.aiinterviewer.service;

import java.math.BigDecimal;
import java.time.Duration;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.Comparator;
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
import com.aiinterviewer.dto.AiDtos.DimensionData;
import com.aiinterviewer.dto.AiDtos.ReportData;
import com.aiinterviewer.dto.AiDtos.ScoreData;
import com.aiinterviewer.dto.ReportDtos.QuestionScoreView;
import com.aiinterviewer.dto.ReportDtos.ReviewEntry;
import com.aiinterviewer.dto.ReportDtos.ReportView;
import com.aiinterviewer.entity.AnswerEntity;
import com.aiinterviewer.entity.InterviewReportEntity;
import com.aiinterviewer.entity.InterviewSession;
import com.aiinterviewer.entity.QuestionEntity;
import com.aiinterviewer.entity.ScoreDetailEntity;
import com.aiinterviewer.mapper.AnswerEntityMapper;
import com.aiinterviewer.mapper.InterviewReportEntityMapper;
import com.aiinterviewer.mapper.InterviewSessionMapper;
import com.aiinterviewer.mapper.QuestionEntityMapper;
import com.aiinterviewer.mapper.ScoreDetailEntityMapper;
import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;

/**
 * 评分与报告编排（FR-09 / FR-10 / FR-14 的业务侧）。
 *
 * <p>流程：取会话 → 逐题（有作答的题）调评分 → 落 {@code score_detail}（按维度拆行）
 * → 调一次报告聚合 → 落 {@code interview_report}。
 *
 * <p>三条纪律：
 * <ol>
 *   <li><b>幂等</b>：重复生成先清掉本会话旧的 score_detail 与报告，避免同一题出现两份分数；</li>
 *   <li><b>不因单题失败而整场失败</b>：某题评分调用失败就跳过并记 warning，
 *       只要有一题成功就继续出报告；</li>
 *   <li><b>权重快照落库</b>：权重可配置，事后改配置不能让历史报告的分数无法解释。</li>
 * </ol>
 */
@Service
public class ScoringService {

    private static final Logger log = LoggerFactory.getLogger(ScoringService.class);

    private static final Duration SCORE_TIMEOUT = Duration.ofSeconds(60);
    private static final Duration REPORT_TIMEOUT = Duration.ofSeconds(90);

    /** 场景 → 四维权重（PRD §6.2，权重存配置表，这里先按场景给默认值） */
    private static final Map<String, Map<String, Double>> SCENE_WEIGHTS = Map.of(
            "screening", Map.of("knowledge", 0.30, "logic", 0.25, "fit", 0.35, "expression", 0.10),
            "campus", Map.of("knowledge", 0.30, "logic", 0.30, "fit", 0.20, "expression", 0.20)
    );

    private final InterviewSessionMapper sessionMapper;
    private final QuestionEntityMapper questionMapper;
    private final AnswerEntityMapper answerMapper;
    private final ScoreDetailEntityMapper scoreDetailMapper;
    private final InterviewReportEntityMapper reportMapper;
    private final AiServiceClient aiServiceClient;
    private final ObjectMapper objectMapper;

    public ScoringService(InterviewSessionMapper sessionMapper,
                          QuestionEntityMapper questionMapper,
                          AnswerEntityMapper answerMapper,
                          ScoreDetailEntityMapper scoreDetailMapper,
                          InterviewReportEntityMapper reportMapper,
                          AiServiceClient aiServiceClient,
                          ObjectMapper objectMapper) {
        this.sessionMapper = sessionMapper;
        this.questionMapper = questionMapper;
        this.answerMapper = answerMapper;
        this.scoreDetailMapper = scoreDetailMapper;
        this.reportMapper = reportMapper;
        this.aiServiceClient = aiServiceClient;
        this.objectMapper = objectMapper;
    }

    // ------------------------------------------------------------------ 生成

    public ReportView generate(long userId, long sessionId) {
        InterviewSession session = requireOwned(userId, sessionId);

        List<QuestionEntity> questions = questionMapper.selectList(
                new LambdaQueryWrapper<QuestionEntity>()
                        .eq(QuestionEntity::getSessionId, sessionId)
                        .orderByAsc(QuestionEntity::getId));
        if (questions.isEmpty()) {
            throw new ApiException(ErrorCode.STATE_CONFLICT, "该会话没有任何题目");
        }

        Map<String, Double> weights = SCENE_WEIGHTS.getOrDefault(
                session.getScene() == null ? "screening" : session.getScene(),
                SCENE_WEIGHTS.get("screening"));

        List<String> warnings = new ArrayList<>();
        List<ScoreData> scores = new ArrayList<>();
        List<QuestionScoreView> cards = new ArrayList<>();

        // 幂等：先清掉本会话旧结果，避免同一题出现两份分数
        scoreDetailMapper.delete(new LambdaQueryWrapper<ScoreDetailEntity>()
                .eq(ScoreDetailEntity::getSessionId, sessionId));

        for (QuestionEntity question : questions) {
            AnswerEntity answer = latestAnswer(sessionId, question.getId());
            if (answer == null || answer.getContent() == null || answer.getContent().isBlank()) {
                continue;
            }

            ScoreData data = scoreOne(question, answer, warnings);
            if (data == null) {
                continue;
            }
            scores.add(data);
            persistDetails(sessionId, question.getId(), data);
            cards.add(toCard(question, answer, data));
        }

        if (scores.isEmpty()) {
            throw new ApiException(ErrorCode.AI_BAD_OUTPUT,
                    "所有题目都没有可用的作答或评分失败，无法生成报告");
        }

        ReportData reportData = aggregate(sessionId, scores, weights, warnings);

        InterviewReportEntity entity = saveReport(sessionId, reportData, weights);
        log.info("报告已生成 sessionId={} 题数={} 总分={}", sessionId, scores.size(), entity.getTotalScore());

        return new ReportView(
                sessionId,
                reportData.totalScore(),
                reportData.dimensions(),
                reportData.weights() == null ? weights : reportData.weights(),
                reportData.strengths(),
                reportData.weaknesses(),
                reportData.suggestions(),
                reportData.summary(),
                reportData.scoreStddev(),
                reportData.collapsed(),
                warnings,
                cards);
    }

    /** 读取已生成的报告。没有就提示先生成，不隐式触发（避免一次 GET 打十几次模型）。 */
    public ReportView get(long userId, long sessionId) {
        requireOwned(userId, sessionId);
        InterviewReportEntity entity = findReport(sessionId);
        if (entity == null) {
            throw new ApiException(ErrorCode.STATE_CONFLICT, "报告尚未生成，请先调用生成接口");
        }

        List<ScoreDetailEntity> details = scoreDetailMapper.selectList(
                new LambdaQueryWrapper<ScoreDetailEntity>()
                        .eq(ScoreDetailEntity::getSessionId, sessionId)
                        .orderByAsc(ScoreDetailEntity::getQuestionId)
                        .orderByAsc(ScoreDetailEntity::getDim));

        List<QuestionScoreView> cards = buildCardsFromDetails(sessionId, details);

        return new ReportView(
                sessionId,
                entity.getTotalScore() == null ? 0.0 : entity.getTotalScore().doubleValue(),
                readMap(entity.getDimJson()),
                readMap(entity.getWeightsJson()),
                readList(entity.getStrengthsJson()),
                readList(entity.getWeaknessesJson()),
                readList(entity.getSuggestionsJson()),
                entity.getSummary(),
                null,
                null,
                List.of(),
                cards);
    }

    // ------------------------------------------------------------------ 内部

    private InterviewSession requireOwned(long userId, long sessionId) {
        InterviewSession session = sessionMapper.selectById(sessionId);
        if (session == null || session.getUserId() == null || session.getUserId() != userId) {
            throw new ApiException(ErrorCode.FORBIDDEN, "会话不存在或无权访问");
        }
        return session;
    }

    private AnswerEntity latestAnswer(long sessionId, long questionId) {
        List<AnswerEntity> answers = answerMapper.selectList(
                new LambdaQueryWrapper<AnswerEntity>()
                        .eq(AnswerEntity::getSessionId, sessionId)
                        .eq(AnswerEntity::getQuestionId, questionId)
                        .orderByDesc(AnswerEntity::getId));
        return answers.isEmpty() ? null : answers.get(0);
    }

    private ScoreData scoreOne(QuestionEntity question, AnswerEntity answer, List<String> warnings) {
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("questionId", String.valueOf(question.getId()));
        payload.put("question", question.getStem());
        payload.put("answer", answer.getContent());
        payload.put("keyPoints", readList(question.getKeyPoints()));
        // 关键题多采样、普通题单次：这里先统一单次，成本与阶段三的调用预算对齐
        payload.put("sampleTimes", 1);

        try {
            AiEnvelope<ScoreData> envelope = aiServiceClient.score(payload).block(SCORE_TIMEOUT);
            if (envelope == null || !envelope.ok() || envelope.data() == null) {
                warnings.add("题目 " + question.getId() + " 评分失败：" +
                        (envelope == null ? "无返回" : envelope.message()));
                return null;
            }
            return envelope.data();
        } catch (RuntimeException exc) {
            // 单题失败不拖垮整场
            warnings.add("题目 " + question.getId() + " 评分异常：" + exc.getMessage());
            log.warn("单题评分失败 questionId={} reason={}", question.getId(), exc.getMessage());
            return null;
        }
    }

    private void persistDetails(long sessionId, long questionId, ScoreData data) {
        if (data.dimensions() == null) {
            return;
        }
        for (Map.Entry<String, DimensionData> entry : data.dimensions().entrySet()) {
            DimensionData dim = entry.getValue();
            if (dim == null) {
                continue;
            }
            ScoreDetailEntity entity = new ScoreDetailEntity();
            entity.setSessionId(sessionId);
            entity.setQuestionId(questionId);
            entity.setDim(entry.getKey());
            entity.setRawScore(BigDecimal.valueOf(dim.score() == null ? 0.0 : dim.score()));
            entity.setCalibratedScore(null);
            entity.setEvidenceJson(toJson(dim.evidence()));
            entity.setReason(dim.reason());
            entity.setConfidence(data.confidence() == null ? "medium" : data.confidence());
            scoreDetailMapper.insert(entity);
        }
    }

    private ReportData aggregate(long sessionId, List<ScoreData> scores,
                                 Map<String, Double> weights, List<String> warnings) {
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("sessionId", String.valueOf(sessionId));
        payload.put("weights", weights);
        payload.put("scores", scores);

        AiEnvelope<ReportData> envelope = aiServiceClient.report(payload).block(REPORT_TIMEOUT);
        if (envelope == null || !envelope.ok() || envelope.data() == null) {
            throw new ApiException(ErrorCode.AI_BAD_OUTPUT,
                    "报告聚合失败：" + (envelope == null ? "无返回" : envelope.message()));
        }
        if (Boolean.TRUE.equals(envelope.data().collapsed())) {
            warnings.add("评分分布标准差偏低，疑似评分坍缩，请检查样本与模型输出");
        }
        return envelope.data();
    }

    private InterviewReportEntity saveReport(long sessionId, ReportData data, Map<String, Double> weights) {
        InterviewReportEntity entity = findReport(sessionId);
        boolean isNew = entity == null;
        if (isNew) {
            entity = new InterviewReportEntity();
            entity.setSessionId(sessionId);
        }
        entity.setTotalScore(BigDecimal.valueOf(data.totalScore() == null ? 0.0 : data.totalScore()));
        entity.setDimJson(toJson(data.dimensions()));
        entity.setWeightsJson(toJson(data.weights() == null ? weights : data.weights()));
        entity.setStrengthsJson(toJson(data.strengths()));
        entity.setWeaknessesJson(toJson(data.weaknesses()));
        entity.setSuggestionsJson(toJson(data.suggestions()));
        entity.setSummary(data.summary());

        if (isNew) {
            reportMapper.insert(entity);
        } else {
            reportMapper.updateById(entity);
        }
        return entity;
    }

    private InterviewReportEntity findReport(long sessionId) {
        List<InterviewReportEntity> rows = reportMapper.selectList(
                new LambdaQueryWrapper<InterviewReportEntity>()
                        .eq(InterviewReportEntity::getSessionId, sessionId)
                        .last("limit 1"));
        return rows.isEmpty() ? null : rows.get(0);
    }

    private QuestionScoreView toCard(QuestionEntity question, AnswerEntity answer, ScoreData data) {
        String content = answer.getContent() == null ? "" : answer.getContent();
        String excerpt = content.length() <= 160 ? content : content.substring(0, 160) + "…";
        return new QuestionScoreView(
                question.getId(),
                question.getStem(),
                question.getLevel(),
                question.getCompetency(),
                excerpt,
                data.dimensions(),
                data.keyPointsHit(),
                data.keyPointsMissed(),
                data.suggestions(),
                data.confidence(),
                data.insufficientInfo(),
                data.evidenceVerified(),
                List.of());
    }

    /** GET 报告时从 score_detail 重建逐题卡片（不存冗余 JSON，省一张表的空间）。 */
    private List<QuestionScoreView> buildCardsFromDetails(long sessionId, List<ScoreDetailEntity> details) {
        Map<Long, Map<String, DimensionData>> byQuestion = new LinkedHashMap<>();
        for (ScoreDetailEntity detail : details) {
            byQuestion.computeIfAbsent(detail.getQuestionId(), key -> new LinkedHashMap<>())
                    .put(detail.getDim(), new DimensionData(
                            detail.getRawScore() == null ? null : detail.getRawScore().doubleValue(),
                            readList(detail.getEvidenceJson()),
                            detail.getReason()));
        }

        List<QuestionScoreView> cards = new ArrayList<>();
        for (Map.Entry<Long, Map<String, DimensionData>> entry : byQuestion.entrySet()) {
            QuestionEntity question = questionMapper.selectById(entry.getKey());
            if (question == null) {
                continue;
            }
            AnswerEntity answer = latestAnswer(sessionId, entry.getKey());
            String content = answer == null || answer.getContent() == null ? "" : answer.getContent();
            String excerpt = content.length() <= 160 ? content : content.substring(0, 160) + "…";
            String confidence = details.stream()
                    .filter(d -> d.getQuestionId().equals(entry.getKey()))
                    .map(ScoreDetailEntity::getConfidence)
                    .filter(c -> c != null)
                    .findFirst()
                    .orElse("medium");
            List<ReviewEntry> reviews = details.stream()
                    .filter(d -> d.getQuestionId().equals(entry.getKey()) && d.getReviewScore() != null)
                    .map(d -> new ReviewEntry(
                            d.getDim(),
                            d.getRawScore() == null ? null : d.getRawScore().doubleValue(),
                            d.getReviewScore() == null ? null : d.getReviewScore().doubleValue(),
                            d.getReviewNote(),
                            d.getReviewerId(),
                            null,
                            d.getReviewedAt()))
                    .toList();
            cards.add(new QuestionScoreView(
                    entry.getKey(), question.getStem(), question.getLevel(), question.getCompetency(),
                    excerpt, entry.getValue(), List.of(), List.of(), List.of(), confidence, null, null, reviews));
        }
        cards.sort(Comparator.comparing(QuestionScoreView::questionId));
        return cards;
    }

    private String toJson(Object value) {
        try {
            return objectMapper.writeValueAsString(value == null ? List.of() : value);
        } catch (Exception exc) {
            throw new ApiException(ErrorCode.INTERNAL_ERROR, "序列化失败：" + exc.getMessage());
        }
    }

    private List<String> readList(String json) {
        if (json == null || json.isBlank()) {
            return List.of();
        }
        try {
            List<String> parsed = objectMapper.readValue(json, new TypeReference<List<String>>() {
            });
            return parsed == null ? List.of() : parsed;
        } catch (Exception exc) {
            log.warn("JSON 数组反序列化失败：{}", exc.getMessage());
            return List.of();
        }
    }

    private Map<String, Double> readMap(String json) {
        if (json == null || json.isBlank()) {
            return Map.of();
        }
        try {
            Map<String, Double> parsed = objectMapper.readValue(json, new TypeReference<Map<String, Double>>() {
            });
            return parsed == null ? Map.of() : parsed;
        } catch (Exception exc) {
            log.warn("JSON 对象反序列化失败：{}", exc.getMessage());
            return Map.of();
        }
    }

    /** 纯函数：按权重算总分，供测试与报告校验使用。 */
    public static double weightedTotal(Map<String, Double> dimensions, Map<String, Double> weights) {
        double total = 0.0;
        double weightSum = 0.0;
        for (Map.Entry<String, Double> entry : weights.entrySet()) {
            Double value = dimensions.get(entry.getKey());
            if (value == null) {
                continue;
            }
            total += value * entry.getValue();
            weightSum += entry.getValue();
        }
        if (weightSum <= 0) {
            return 0.0;
        }
        return Math.round(total / weightSum * 100.0) / 100.0;
    }

    public static Map<String, Double> weightsForScene(String scene) {
        return SCENE_WEIGHTS.getOrDefault(scene == null ? "screening" : scene, SCENE_WEIGHTS.get("screening"));
    }

    public static LocalDateTime now() {
        return LocalDateTime.now();
    }
}
