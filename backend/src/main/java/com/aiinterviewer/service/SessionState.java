package com.aiinterviewer.service;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;

import lombok.Data;

/**
 * 面试会话状态（Redis 里的权威副本）。
 *
 * <p>为什么状态放 Redis 而不是数据库：状态迁移是高频小写入（每次作答都要改），
 * 且天然带过期语义——2 小时没动的会话就该被回收。数据库只存快照用于列表与兜底。
 *
 * <p>``lastAnswerDigest`` 是幂等键：前端因网络重试重复提交同一份作答时，
 * 不能让它把状态机推进两次。
 */
@Data
public class SessionState {

    private long sessionId;

    private long userId;

    private long jobId;

    private long resumeId;

    /** 与 {@link com.aiinterviewer.entity.InterviewSession} 的状态常量一致 */
    private String state;

    /** 当前题序（0 基） */
    private int currentIndex;

    private int followupDepth;

    private List<Long> questionIds = new ArrayList<>();

    /** 已问过的追问，用于语义去重 */
    private List<String> askedFollowups = new ArrayList<>();

    /** 追问类型序列，用于"同类型连续 ≤2 次"判定 */
    private List<String> previousTypes = new ArrayList<>();

    /** 待播报的追问内容（前端下次拉流时展示） */
    private String pendingFollowup = "";

    /** 幂等键：题目 + 作答内容的摘要 */
    private String lastAnswerDigest = "";

    private int answeredCount;

    private LocalDateTime startedAt;

    private LocalDateTime updatedAt;

    public boolean completed() {
        return "COMPLETED".equals(state) || "ABORTED".equals(state);
    }

    public int totalQuestions() {
        return questionIds == null ? 0 : questionIds.size();
    }
}
