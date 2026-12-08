package com.aiinterviewer.service;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.Map;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

/**
 * 报告计算的纯逻辑测试。
 *
 * <p>加权总分与场景权重是最容易被改坏的两处：改错了分数照样出得来，
 * 只是解释不通。所以单独测。
 */
class ScoringServiceTest {

    @Test
    @DisplayName("加权总分：四维齐全时按权重求和")
    void weightedTotalWithAllDimensions() {
        Map<String, Double> dims = Map.of(
                "knowledge", 4.0, "logic", 3.0, "fit", 5.0, "expression", 2.0);
        Map<String, Double> weights = Map.of(
                "knowledge", 0.30, "logic", 0.25, "fit", 0.35, "expression", 0.10);

        // 4*0.3 + 3*0.25 + 5*0.35 + 2*0.1 = 1.2 + 0.75 + 1.75 + 0.2 = 3.90
        assertEquals(3.90, ScoringService.weightedTotal(dims, weights), 1e-6);
    }

    @Test
    @DisplayName("权重和不为 1 时按实际权重和归一化，而不是直接乘")
    void weightedTotalNormalizesByWeightSum() {
        Map<String, Double> dims = Map.of("knowledge", 4.0, "logic", 2.0);
        Map<String, Double> weights = Map.of("knowledge", 0.6, "logic", 0.2);

        // (4*0.6 + 2*0.2) / 0.8 = 2.8 / 0.8 = 3.5
        assertEquals(3.5, ScoringService.weightedTotal(dims, weights), 1e-6);
    }

    @Test
    @DisplayName("缺失维度按跳过处理，不当作 0 分拉低总分")
    void weightedTotalSkipsMissingDimensions() {
        Map<String, Double> dims = Map.of("knowledge", 4.0, "fit", 4.0);
        Map<String, Double> weights = Map.of(
                "knowledge", 0.30, "logic", 0.25, "fit", 0.35, "expression", 0.10);

        // (4*0.3 + 4*0.35) / 0.65 = 2.6 / 0.65 = 4.0
        assertEquals(4.0, ScoringService.weightedTotal(dims, weights), 1e-6);
    }

    @Test
    @DisplayName("权重全为 0 时返回 0 而不是除零异常")
    void weightedTotalWithZeroWeights() {
        assertEquals(0.0, ScoringService.weightedTotal(Map.of("knowledge", 4.0), Map.of()), 1e-6);
    }

    @Test
    @DisplayName("场景权重符合 PRD §6.2，且各自求和为 1")
    void sceneWeightsMatchSpec() {
        Map<String, Double> screening = ScoringService.weightsForScene("screening");
        assertEquals(0.30, screening.get("knowledge"), 1e-9);
        assertEquals(0.25, screening.get("logic"), 1e-9);
        assertEquals(0.35, screening.get("fit"), 1e-9);
        assertEquals(0.10, screening.get("expression"), 1e-9);
        assertEquals(1.0, screening.values().stream().mapToDouble(Double::doubleValue).sum(), 1e-9);

        Map<String, Double> campus = ScoringService.weightsForScene("campus");
        assertEquals(0.30, campus.get("knowledge"), 1e-9);
        assertEquals(0.30, campus.get("logic"), 1e-9);
        assertEquals(0.20, campus.get("fit"), 1e-9);
        assertEquals(0.20, campus.get("expression"), 1e-9);
        assertEquals(1.0, campus.values().stream().mapToDouble(Double::doubleValue).sum(), 1e-9);
    }

    @Test
    @DisplayName("未知场景回退到招聘初筛权重，而不是抛异常或返回空权重")
    void unknownSceneFallsBackToScreening() {
        Map<String, Double> weights = ScoringService.weightsForScene("unknown-scene");
        assertEquals(ScoringService.weightsForScene("screening"), weights);
        assertTrue(weights.containsKey("fit"));
    }
}
