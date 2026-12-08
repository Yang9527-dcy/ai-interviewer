package com.aiinterviewer.service;

import java.time.Duration;
import java.time.LocalDateTime;
import java.util.ArrayList;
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
import com.aiinterviewer.dto.AiDtos.FollowupData;
import com.aiinterviewer.dto.AiDtos.QuestionDto;
import com.aiinterviewer.dto.AiDtos.QuestionSetData;
import com.aiinterviewer.dto.AiDtos.ResumeFields;
import com.aiinterviewer.dto.InterviewDtos.AnswerOutcome;
import com.aiinterviewer.dto.InterviewDtos.QuestionView;
import com.aiinterviewer.dto.InterviewDtos.SessionView;
import com.aiinterviewer.dto.InterviewDtos.StartView;
import com.aiinterviewer.entity.AnswerEntity;
import com.aiinterviewer.entity.InterviewSession;
import com.aiinterviewer.entity.InterviewTurn;
import com.aiinterviewer.entity.JobCompetency;
import com.aiinterviewer.entity.JobTemplate;
import com.aiinterviewer.entity.QuestionEntity;
import com.aiinterviewer.mapper.AnswerEntityMapper;
import com.aiinterviewer.mapper.InterviewSessionMapper;
import com.aiinterviewer.mapper.InterviewTurnMapper;
import com.aiinterviewer.mapper.QuestionEntityMapper;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;

/**
 * 面试会话状态机（FR-06 + FR-07 的业务侧）。
 *
 * <p><b>状态存在哪</b>：权威副本在 Redis（{@link SessionStore}），数据库只存快照。
 * 原因是状态迁移是高频小写入，且天然需要 2 小时过期语义。
 *
 * <p><b>幂等</b>：作答提交用 {@code 题目 + 作答内容} 的摘要作为幂等键。
 * 前端因网络重试重复提交同一份答案时，直接返回当前状态而不推进状态机——
 * 这是"刷新/重连不丢状态"能成立的前提。
 *
 * <p><b>超时</b>：单题 5 分钟无输入自动跳过并标注（FR-06）。超时在**读取状态时惰性判定**，
 * 不引入定时任务：单人演示场景下定时任务属于多余复杂度。
 */
@Service
public class InterviewSessionService {

    private static final Logger log = LoggerFactory.getLogger(InterviewSessionService.class);

    private static final Duration AI_TIMEOUT = Duration.ofSeconds(90);

    private final InterviewSessionMapper sessionMapper;
    private final QuestionEntityMapper questionMapper;
    private final InterviewTurnMapper turnMapper;
    private final AnswerEntityMapper answerMapper;
    private final SessionStore sessionStore;
    private final JobProfileService jobProfileService;
    private final ResumeService resumeService;
    private final AiServiceClient aiServiceClient;
    private final KnowledgeService knowledgeService;
    private final ObjectMapper objectMapper;

    /** RAG 开关与召回数：关掉后出题提示词不带任何知识依据，保证对比实验只改一个变量 */
    @org.springframework.beans.factory.annotation.Value("${app.rag.enabled:true}")
    private boolean ragEnabled;

    @org.springframework.beans.factory.annotation.Value("${app.rag.top-k:4}")
    private int ragTopK;

    public InterviewSessionService(InterviewSessionMapper sessionMapper,
                                   QuestionEntityMapper questionMapper,
                                   InterviewTurnMapper turnMapper,
                                   AnswerEntityMapper answerMapper,
                                   SessionStore sessionStore,
                                   JobProfileService jobProfileService,
                                   ResumeService resumeService,
                                   AiServiceClient aiServiceClient,
                                   KnowledgeService knowledgeService,
                                   ObjectMapper objectMapper) {
        this.sessionMapper = sessionMapper;
        this.questionMapper = questionMapper;
        this.turnMapper = turnMapper;
        this.answerMapper = answerMapper;
        this.sessionStore = sessionStore;
        this.jobProfileService = jobProfileService;
        this.resumeService = resumeService;
        this.aiServiceClient = aiServiceClient;
        this.knowledgeService = knowledgeService;
        this.objectMapper = objectMapper;
    }

    // ------------------------------------------------------------------ 开始

    public StartView start(long userId, long resumeId, long jobId, String scene, Integer questionCount) {
        JobTemplate job = jobProfileService.requireJob(jobId);
        List<JobCompetency> competencies = jobProfileService.loadCompetencies(jobId);
        if (competencies.isEmpty()) {
            throw new ApiException(ErrorCode.STATE_CONFLICT, "该岗位没有能力项，无法开始面试");
        }
        ResumeFields fields = resumeService.loadFields(resumeId);

        int count = SessionRules.clampQuestionCount(questionCount);
        String effectiveScene = (scene == null || scene.isBlank()) ? JobTemplate.SCENE_SCREENING : scene;

        // RAG：按岗位检索知识片段，拼成带编号的上下文注入出题提示词。
        // 检索失败只降级为「无知识依据」，绝不让出题失败。
        String knowledgeContext = knowledgeService.retrieveContext(
                jobId, buildKnowledgeQuery(job, competencies), ragEnabled, ragTopK);

        AiEnvelope<QuestionSetData> envelope = aiServiceClient
                .generateQuestions(jobPayload(job, competencies), fields, effectiveScene, count, knowledgeContext)
                .block(AI_TIMEOUT);
        if (envelope == null) {
            throw new ApiException(ErrorCode.AI_UNAVAILABLE, "模型服务没有返回结果");
        }
        if (!envelope.ok() || envelope.data().questions() == null || envelope.data().questions().isEmpty()) {
            throw new ApiException(ErrorCode.AI_BAD_OUTPUT,
                    "题库生成失败：" + (envelope.message() == null ? "无有效题目" : envelope.message()));
        }

        InterviewSession session = new InterviewSession();
        session.setUserId(userId);
        session.setResumeId(resumeId);
        session.setJobId(jobId);
        session.setScene(effectiveScene);
        session.setState(InterviewSession.STATE_ASKING);
        session.setCurrentSeq(0);
        session.setFollowupDepth(0);
        session.setTotalQuestions(envelope.data().questions().size());
        session.setStartedAt(LocalDateTime.now());
        sessionMapper.insert(session);

        List<QuestionEntity> saved = persistQuestions(jobId, session.getId(), envelope.data().questions());
        if (saved.isEmpty()) {
            throw new ApiException(ErrorCode.AI_BAD_OUTPUT, "题库生成结果为空");
        }

        SessionState state = new SessionState();
        state.setSessionId(session.getId());
        state.setUserId(userId);
        state.setJobId(jobId);
        state.setResumeId(resumeId);
        state.setState(InterviewSession.STATE_ASKING);
        state.setCurrentIndex(0);
        state.setQuestionIds(new ArrayList<>(saved.stream().map(QuestionEntity::getId).toList()));
        state.setStartedAt(LocalDateTime.now());
        state.setUpdatedAt(LocalDateTime.now());
        sessionStore.save(state);

        log.info("面试会话已创建 sessionId={} userId={} 题数={}", session.getId(), userId, saved.size());

        List<String> warnings = new ArrayList<>(
                envelope.data().warnings() == null ? List.of() : envelope.data().warnings());
        if (ragEnabled && knowledgeContext.isBlank()) {
            warnings.add("未检索到知识依据（知识库为空或相关度不足），本次出题仅依据岗位画像与简历");
        }

        return new StartView(
                session.getId(), state.getState(), saved.size(), 0, toView(saved.get(0)),
                effectiveScene, warnings);
    }

    // ------------------------------------------------------------------ 查询

    public SessionView state(long userId, long sessionId) {
        SessionState state = requireOwned(userId, sessionId);
        maybeSkipTimeout(state);
        return toSessionView(state);
    }

    /** 供 SSE 端点使用：返回会话状态与当前题目。 */
    public SessionState requireState(long userId, long sessionId) {
        SessionState state = requireOwned(userId, sessionId);
        maybeSkipTimeout(state);
        return state;
    }

    public QuestionView currentQuestionView(SessionState state) {
        QuestionEntity entity = currentQuestion(state);
        return entity == null ? null : toView(entity);
    }

    // ------------------------------------------------------------------ 作答

    public AnswerOutcome submitAnswer(long userId, long sessionId,
                                      String questionCode, String answer, String inputMode) {
        SessionState state = requireOwned(userId, sessionId);
        maybeSkipTimeout(state);
        if (state.completed()) {
            return completedOutcome(state);
        }

        String digest = SessionRules.digestOf(questionCode, answer);

        if (digest.equals(state.getLastAnswerDigest())
                && !InterviewSession.STATE_WAITING_ANSWER.equals(state.getState())) {
            // 网络重试：同一份作答不推进状态机，直接回当前状态
            log.info("重复提交已忽略 sessionId={} question={}", sessionId, questionCode);
            return currentOutcome(state, true);
        }

        if (!SessionRules.canAcceptAnswer(state.getState())) {
            throw new ApiException(ErrorCode.STATE_CONFLICT, "当前状态不允许提交作答：" + state.getState());
        }

        QuestionEntity question = currentQuestion(state);
        if (question == null) {
            throw new ApiException(ErrorCode.STATE_CONFLICT, "会话中没有当前题目");
        }

        persistAnswerAndTurn(state, question, answer, inputMode);
        state.setLastAnswerDigest(digest);
        state.setAnsweredCount(state.getAnsweredCount() + 1);
        state.setState(InterviewSession.STATE_FOLLOWUP_DECIDING);
        touch(state);

        FollowupData decision = requestFollowup(state, question, answer);
        if (Boolean.TRUE.equals(decision.shouldFollowup()) && decision.question() != null
                && !decision.question().isBlank()) {
            return applyFollowup(state, question, decision);
        }

        return advance(state, decision);
    }

    public SessionView finish(long userId, long sessionId) {
        SessionState state = requireOwned(userId, sessionId);
        if (!state.completed()) {
            state.setState(InterviewSession.STATE_COMPLETED);
            touch(state);
            updateSessionRow(state);
        }
        return toSessionView(state);
    }

    // ------------------------------------------------------------------ 内部

    private SessionState requireOwned(long userId, long sessionId) {
        SessionState state = sessionStore.loadOrThrow(sessionId);
        if (state.getUserId() != userId) {
            // 与简历一致：不区分"不存在"与"不是你的"
            throw new ApiException(ErrorCode.FORBIDDEN, "会话不存在或无权访问");
        }
        return state;
    }

    private void maybeSkipTimeout(SessionState state) {
        if (!InterviewSession.STATE_WAITING_ANSWER.equals(state.getState())) {
            return;
        }
        if (!SessionRules.isTimedOut(state.getUpdatedAt(), LocalDateTime.now())) {
            return;
        }


        QuestionEntity question = currentQuestion(state);
        log.warn("单题超时自动跳过 sessionId={} index={}", state.getSessionId(), state.getCurrentIndex());
        if (question != null) {
            AnswerEntity skipped = new AnswerEntity();
            skipped.setSessionId(state.getSessionId());
            skipped.setQuestionId(question.getId());
            skipped.setContent(null);
            skipped.setInputMode(AnswerEntity.MODE_TEXT);
            skipped.setElapsedMs(0);
            skipped.setIsSkipped(1);
            skipped.setInsufficient(1);
            answerMapper.insert(skipped);
        }
        advance(state, null);
    }

    private FollowupData requestFollowup(SessionState state, QuestionEntity question, String answer) {
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("questionId", String.valueOf(question.getId()));
        payload.put("questionStem", question.getStem());
        payload.put("competency", question.getCompetency());
        payload.put("answer", answer);
        payload.put("keyPoints", readKeyPoints(question.getKeyPoints()));
        payload.put("followupDepth", state.getFollowupDepth());
        payload.put("askedFollowups", state.getAskedFollowups());
        payload.put("previousTypes", state.getPreviousTypes());

        AiEnvelope<FollowupData> envelope = aiServiceClient.followup(payload).block(AI_TIMEOUT);
        if (envelope == null || !envelope.ok() || envelope.data() == null) {
            // 追问判定失败不应中断面试：按"不追问"继续下一题
            log.warn("追问判定失败，按不追问处理 sessionId={} reason={}",
                    state.getSessionId(), envelope == null ? "无返回" : envelope.message());
            return new FollowupData(false, null, "", "追问判定不可用", 0.0, List.of(), "");
        }
        return envelope.data();
    }

    private AnswerOutcome applyFollowup(SessionState state, QuestionEntity question, FollowupData decision) {
        state.setFollowupDepth(state.getFollowupDepth() + 1);
        if (state.getAskedFollowups().size() < 20) {
            state.getAskedFollowups().add(decision.question());
        }
        if (decision.type() != null && !decision.type().isBlank()) {
            state.getPreviousTypes().add(decision.type());
        }
        state.setPendingFollowup(decision.question());
        state.setState(InterviewSession.STATE_WAITING_ANSWER);
        touch(state);

        // 追问也要落成轮次，否则回放时看不到问过什么
        InterviewTurn turn = new InterviewTurn();
        turn.setSessionId(state.getSessionId());
        turn.setSeq(nextSeq(state.getSessionId()));
        turn.setRole(InterviewTurn.ROLE_INTERVIEWER);
        turn.setQuestionId(question.getId());
        turn.setContent(decision.question());
        turn.setIsFollowup(1);
        turnMapper.insert(turn);

        log.info("追问已生成 sessionId={} type={} depth={}",
                state.getSessionId(), decision.type(), state.getFollowupDepth());

        return new AnswerOutcome(
                state.getSessionId(), state.getState(), true, decision.type(), decision.question(),
                decision.answerQuality(), decision.signals() == null ? List.of() : decision.signals(),
                decision.forcedStop(), null, false, false);
    }

    private AnswerOutcome advance(SessionState state, FollowupData decision) {
        state.setFollowupDepth(0);
        state.setPendingFollowup("");
        state.setCurrentIndex(state.getCurrentIndex() + 1);
        state.setLastAnswerDigest("");

        if (state.getCurrentIndex() >= state.totalQuestions()) {
            state.setState(InterviewSession.STATE_COMPLETED);
            touch(state);
            updateSessionRow(state);
            log.info("面试已结束 sessionId={} 作答数={}", state.getSessionId(), state.getAnsweredCount());
            return completedOutcome(state);
        }

        state.setState(InterviewSession.STATE_WAITING_ANSWER);
        touch(state);
        QuestionEntity next = currentQuestion(state);
        return new AnswerOutcome(
                state.getSessionId(), state.getState(), false, null, "",
                decision == null ? null : decision.answerQuality(),
                decision == null || decision.signals() == null ? List.of() : decision.signals(),
                decision == null ? "" : decision.forcedStop(),
                next == null ? null : toView(next), false, false);
    }

    private AnswerOutcome currentOutcome(SessionState state, boolean idempotent) {
        QuestionEntity question = currentQuestion(state);
        return new AnswerOutcome(
                state.getSessionId(), state.getState(), false, null, state.getPendingFollowup(),
                null, List.of(), idempotent ? "重复提交，已忽略" : "",
                question == null ? null : toView(question),
                state.completed(), false);
    }

    private AnswerOutcome completedOutcome(SessionState state) {
        return new AnswerOutcome(
                state.getSessionId(), state.getState(), false, null, "",
                null, List.of(), "面试已结束", null, true, false);
    }

    /** 检索查询：岗位名 + 前三个能力项。不送整段 JD，避免查询过长导致召回发虚。 */
    private String buildKnowledgeQuery(JobTemplate job, List<JobCompetency> competencies) {
        StringBuilder builder = new StringBuilder(job.getJobName() == null ? "" : job.getJobName());
        competencies.stream().limit(3).forEach(item -> {
            if (item.getName() != null) {
                builder.append(' ').append(item.getName());
            }
        });
        return builder.toString().trim();
    }

    private QuestionEntity currentQuestion(SessionState state) {
        List<Long> ids = state.getQuestionIds();
        if (ids == null || state.getCurrentIndex() < 0 || state.getCurrentIndex() >= ids.size()) {
            return null;
        }
        return questionMapper.selectById(ids.get(state.getCurrentIndex()));
    }

    private void persistAnswerAndTurn(SessionState state, QuestionEntity question, String answer, String inputMode) {
        InterviewTurn turn = new InterviewTurn();
        turn.setSessionId(state.getSessionId());
        turn.setSeq(nextSeq(state.getSessionId()));
        turn.setRole(InterviewTurn.ROLE_CANDIDATE);
        turn.setQuestionId(question.getId());
        turn.setContent(answer == null ? "" : answer);
        turn.setIsFollowup(state.getFollowupDepth() > 0 ? 1 : 0);
        turnMapper.insert(turn);

        AnswerEntity entity = new AnswerEntity();
        entity.setSessionId(state.getSessionId());
        entity.setQuestionId(question.getId());
        entity.setTurnId(turn.getId());
        entity.setContent(answer);
        entity.setInputMode(AnswerEntity.MODE_VOICE.equalsIgnoreCase(inputMode)
                ? AnswerEntity.MODE_VOICE : AnswerEntity.MODE_TEXT);
        entity.setElapsedMs(0);
        entity.setIsSkipped(0);
        entity.setInsufficient(answer != null && answer.trim().length() < 15 ? 1 : 0);
        answerMapper.insert(entity);
    }

    private int nextSeq(long sessionId) {
        Long count = turnMapper.selectCount(
                new com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper<InterviewTurn>()
                        .eq(InterviewTurn::getSessionId, sessionId));
        return (count == null ? 0 : count.intValue()) + 1;
    }

    private void updateSessionRow(SessionState state) {
        InterviewSession row = sessionMapper.selectById(state.getSessionId());
        if (row == null) {
            return;
        }
        row.setState(state.getState());
        row.setCurrentSeq(state.getCurrentIndex());
        row.setFollowupDepth(state.getFollowupDepth());
        if (state.completed() && row.getFinishedAt() == null) {
            row.setFinishedAt(LocalDateTime.now());
        }
        sessionMapper.updateById(row);
    }

    private void touch(SessionState state) {
        state.setUpdatedAt(LocalDateTime.now());
        sessionStore.save(state);
        updateSessionRow(state);
    }

    private List<QuestionEntity> persistQuestions(long jobId, long sessionId, List<QuestionDto> questions) {
        List<QuestionEntity> saved = new ArrayList<>();
        for (QuestionDto dto : questions) {
            QuestionEntity entity = new QuestionEntity();
            entity.setJobId(jobId);
            entity.setSessionId(sessionId);
            entity.setLevel(dto.level() == null ? "L1" : dto.level());
            entity.setCompetency(dto.competency());
            entity.setStem(dto.stem());
            entity.setKeyPoints(toJson(dto.keyPoints() == null ? List.of() : dto.keyPoints()));
            entity.setScoringFocus(dto.scoringFocus());
            entity.setSuggestedSeconds(dto.suggestedSeconds() == null ? 120 : dto.suggestedSeconds());
            entity.setSource("GENERATED");
            questionMapper.insert(entity);
            saved.add(entity);
        }
        return saved;
    }

    private Map<String, Object> jobPayload(JobTemplate job, List<JobCompetency> competencies) {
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

    private QuestionView toView(QuestionEntity entity) {
        return new QuestionView(
                entity.getId(), null, entity.getStem(), entity.getLevel(), entity.getCompetency(),
                readKeyPoints(entity.getKeyPoints()), entity.getScoringFocus(), entity.getSuggestedSeconds());
    }

    private SessionView toSessionView(SessionState state) {
        QuestionEntity current = currentQuestion(state);
        return new SessionView(
                state.getSessionId(), state.getState(), state.getAnsweredCount(), state.totalQuestions(),
                state.getCurrentIndex(), state.getFollowupDepth(),
                current == null ? null : toView(current), state.completed(), state.getPendingFollowup());
    }

    private List<String> readKeyPoints(String json) {
        if (json == null || json.isBlank()) {
            return List.of();
        }
        try {
            List<String> parsed = objectMapper.readValue(json, new TypeReference<List<String>>() {
            });
            return parsed == null ? List.of() : parsed;
        } catch (Exception exc) {
            log.warn("参考要点反序列化失败：{}", exc.getMessage());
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

}
