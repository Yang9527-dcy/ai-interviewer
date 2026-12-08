-- =============================================================================
-- V5 · 评分覆核字段（FR-12）
--
-- 覆核要求「改前 / 改后 / 改者 / 时间」四项留痕，且**原分不可变**。
-- 所以采用"新增覆核列"而不是覆盖 raw_score：
--   raw_score        模型原始分（永不修改，可复现）
--   calibrated_score 校准后分数（阶段四预留）
--   review_score     人工覆核分（面试官改分）
-- 三者并存，报告里同时可见，才能回答"这个分是谁改的、改成多少"。
--
-- 仍然只加列不加表：PRD 复杂度红线是 17 张表，当前已顶格。
-- =============================================================================

ALTER TABLE score_detail
    ADD COLUMN review_score DECIMAL(3, 1) NULL COMMENT '人工覆核分' AFTER calibrated_score,
    ADD COLUMN review_note VARCHAR(500) NULL COMMENT '覆核意见' AFTER review_score,
    ADD COLUMN reviewer_id BIGINT NULL COMMENT '覆核人 userId' AFTER review_note,
    ADD COLUMN reviewed_at DATETIME NULL COMMENT '覆核时间' AFTER reviewer_id;
