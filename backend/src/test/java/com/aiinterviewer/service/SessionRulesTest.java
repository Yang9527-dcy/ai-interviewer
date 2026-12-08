package com.aiinterviewer.service;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.time.Duration;
import java.time.LocalDateTime;
import java.util.List;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

/**
 * 会话状态机纯逻辑测试。
 *
 * <p>这些用例不依赖数据库与 Redis，``mvn test`` 直接可跑——
 * 状态机的判定规则应该是可穷举验证的，而不是只能靠"跑一遍面试看看"。
 */
class SessionRulesTest {

    @Test
    @DisplayName("只有 ASKING / WAITING_ANSWER 允许提交作答")
    void canAcceptAnswerOnlyInAnswerableStates() {
        assertTrue(SessionRules.canAcceptAnswer("ASKING"));
        assertTrue(SessionRules.canAcceptAnswer("WAITING_ANSWER"));
        assertFalse(SessionRules.canAcceptAnswer("FOLLOWUP_DECIDING"));
        assertFalse(SessionRules.canAcceptAnswer("EVALUATING"));
        assertFalse(SessionRules.canAcceptAnswer("COMPLETED"));
        assertFalse(SessionRules.canAcceptAnswer("ABORTED"));
        assertFalse(SessionRules.canAcceptAnswer(null));
    }

    @Test
    @DisplayName("单题 5 分钟未作答判定为超时")
    void timeoutAfterFiveMinutes() {
        LocalDateTime updated = LocalDateTime.of(2026, 1, 1, 10, 0);
        assertFalse(SessionRules.isTimedOut(updated, updated.plusMinutes(4)));
        // 正好 5 分钟按超时处理（边界取"到达即超时"，避免边界上无限等待）
        assertTrue(SessionRules.isTimedOut(updated, updated.plusMinutes(5)));
        assertTrue(SessionRules.isTimedOut(updated, updated.plusMinutes(30)));
        assertFalse(SessionRules.isTimedOut(null, updated));
    }

    @Test
    @DisplayName("幂等键对相同输入稳定、对不同输入相异")
    void digestIsStableAndDiscriminating() {
        String a = SessionRules.digestOf("Q01", "我用了 Redis");
        String b = SessionRules.digestOf("Q01", "我用了 Redis");
        String c = SessionRules.digestOf("Q01", "我用了 MySQL");
        String d = SessionRules.digestOf("Q02", "我用了 Redis");

        assertEquals(a, b, "同一份作答必须得到同一个幂等键，否则重试会推进状态机两次");
        assertNotEquals(a, c);
        assertNotEquals(a, d);
        assertEquals(32, a.length());
    }

    @Test
    @DisplayName("题数钳制在 6~14，未指定时取 8")
    void questionCountIsClamped() {
        assertEquals(8, SessionRules.clampQuestionCount(null));
        assertEquals(6, SessionRules.clampQuestionCount(1));
        assertEquals(6, SessionRules.clampQuestionCount(6));
        assertEquals(12, SessionRules.clampQuestionCount(12));
        assertEquals(14, SessionRules.clampQuestionCount(50));
        assertEquals(14, SessionRules.clampQuestionCount(14));
    }

    @Test
    @DisplayName("题干切片不丢字、不越界")
    void chunkCoversWholeText() {
        String text = "这是一道用于验证切片正确性的题目，长度明显超过一个切片单位。";
        List<String> chunks = SessionRules.chunk(text, 12);
        assertEquals(text, String.join("", chunks));
        assertTrue(chunks.size() > 1);
        assertTrue(chunks.stream().allMatch(c -> c.length() <= 12));

        assertTrue(SessionRules.chunk("", 12).isEmpty());
        assertTrue(SessionRules.chunk(null, 12).isEmpty());
        assertTrue(SessionRules.chunk("abc", 0).isEmpty());
    }

    @Test
    @DisplayName("JSON 转义不会让引号或换行破坏报文")
    void jsonEscapeHandlesSpecialChars() {
        assertEquals("a\\\"b", SessionRules.escapeJson("a\"b"));
        assertEquals("line1\\nline2", SessionRules.escapeJson("line1\nline2"));
        assertEquals("back\\\\slash", SessionRules.escapeJson("back\\slash"));
        assertEquals("", SessionRules.escapeJson(null));
        // 超时阈值与文档一致
        assertEquals(Duration.ofMinutes(5), SessionRules.ANSWER_TIMEOUT);
    }
}
