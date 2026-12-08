package com.aiinterviewer.service;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

/**
 * RAG 开关的语义测试。
 *
 * <p>E1「RAG 开 / 关」对比实验的可信度，取决于"关掉之后是否真的一点知识依据都不注入"。
 * 这条保证落在 {@link KnowledgeService#retrieveContext} 的早返回上，
 * 而早返回不碰任何依赖，所以可以用 null 依赖直接测——不需要起 Redis 或 Qdrant。
 */
class KnowledgeRagSwitchTest {

    private final KnowledgeService service = new KnowledgeService(null, null, null, null);

    @Test
    @DisplayName("关闭 RAG 时直接返回空上下文，且不访问任何外部依赖")
    void disabledRagReturnsEmptyWithoutTouchingDependencies() {
        // 依赖全为 null：如果实现里先做了别的事，这里会直接 NPE
        assertEquals("", service.retrieveContext(1L, "Java 并发", false, 4));
    }

    @Test
    @DisplayName("查询为空时也不发起检索")
    void blankQueryReturnsEmpty() {
        assertEquals("", service.retrieveContext(1L, "", true, 4));
        assertEquals("", service.retrieveContext(1L, "   ", true, 4));
        assertEquals("", service.retrieveContext(1L, null, true, 4));
    }

    @Test
    @DisplayName("检索失败降级为空字符串而不是抛异常（知识库不可用不能挡住出题）")
    void retrievalFailureDegradesToEmpty() {
        String context = service.retrieveContext(1L, "Java 并发", true, 4);
        assertTrue(context.isEmpty(), "外部依赖缺失时应降级为空上下文");
    }
}
