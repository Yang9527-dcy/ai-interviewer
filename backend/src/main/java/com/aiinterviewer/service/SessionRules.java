package com.aiinterviewer.service;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Duration;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.List;

/**
 * 会话状态机里的**纯逻辑**。
 *
 * <p>抽出来单独放的目的很实际：这些规则（能不能提交、是否超时、题数钳制、幂等键）
 * 最容易出错，也最不需要数据库与 Redis 就能验证。放在这里可以直接被单元测试覆盖，
 * 而不是塞在 Service 里靠人工阅读。
 */
public final class SessionRules {

    public static final int MIN_QUESTIONS = 6;
    public static final int MAX_QUESTIONS = 14;
    public static final int DEFAULT_QUESTIONS = 8;

    /** 单题作答超时（FR-06：5 分钟无输入自动跳过） */
    public static final Duration ANSWER_TIMEOUT = Duration.ofMinutes(5);

    private SessionRules() {
    }

    /**
     * 当前状态是否允许提交作答。
     *
     * <p>ASKING 也算可提交：题目已就绪但前端可能还没把流播完，此时作答是合法竞态，
     * 不该因为"没等流结束"而拒绝用户。
     */
    public static boolean canAcceptAnswer(String state) {
        return "ASKING".equals(state) || "WAITING_ANSWER".equals(state);
    }

    /** 是否已超过单题作答时限。 */
    public static boolean isTimedOut(LocalDateTime updatedAt, LocalDateTime now) {
        if (updatedAt == null || now == null) {
            return false;
        }
        return !updatedAt.plus(ANSWER_TIMEOUT).isAfter(now);
    }

    /** 幂等键：题目 + 作答内容的 SHA-256 前 32 位十六进制。 */
    public static String digestOf(String questionCode, String answer) {
        String raw = (questionCode == null ? "" : questionCode) + "|" + (answer == null ? "" : answer);
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            byte[] hash = digest.digest(raw.getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(hash).substring(0, 32);
        } catch (Exception exc) {
            // SHA-256 不存在时退化为 hashCode，保证功能不中断（JDK 一定支持，这里只是防御）
            return Integer.toHexString(raw.hashCode());
        }
    }

    /** 题数钳制到 6~14；未指定时取默认 8。 */
    public static int clampQuestionCount(Integer requested) {
        if (requested == null) {
            return DEFAULT_QUESTIONS;
        }
        return Math.max(MIN_QUESTIONS, Math.min(MAX_QUESTIONS, requested));
    }

    /** 把文本按固定长度切片，供前端逐字渲染。 */
    public static List<String> chunk(String text, int size) {
        List<String> chunks = new ArrayList<>();
        if (text == null || text.isEmpty() || size <= 0) {
            return chunks;
        }
        for (int i = 0; i < text.length(); i += size) {
            chunks.add(text.substring(i, Math.min(text.length(), i + size)));
        }
        return chunks;
    }

    /** 最小 JSON 字符串转义（SSE 数据里只出现字符串与数字）。 */
    public static String escapeJson(String text) {
        if (text == null) {
            return "";
        }
        return text.replace("\\", "\\\\")
                .replace("\"", "\\\"")
                .replace("\n", "\\n")
                .replace("\r", "\\r")
                .replace("\t", "\\t");
    }
}
