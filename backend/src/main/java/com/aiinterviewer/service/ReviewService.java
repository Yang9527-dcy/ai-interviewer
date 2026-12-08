package com.aiinterviewer.service;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDateTime;
import java.util.List;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import com.aiinterviewer.common.ApiException;
import com.aiinterviewer.common.ErrorCode;
import com.aiinterviewer.dto.ReportDtos.ReviewEntry;
import com.aiinterviewer.entity.InterviewSession;
import com.aiinterviewer.entity.ScoreDetailEntity;
import com.aiinterviewer.entity.SysUser;
import com.aiinterviewer.mapper.InterviewSessionMapper;
import com.aiinterviewer.mapper.ScoreDetailEntityMapper;
import com.aiinterviewer.mapper.SysUserMapper;
import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;

/**
 * 面试官覆核（FR-12）。
 *
 * <p>规矩很简单但必须守住：**原分不可变**。
 * 覆核结果写进独立列（review_score / review_note / reviewer_id / reviewed_at），
 * raw_score 永远保留模型原始分。这样"这个分是谁改成多少"永远查得到，
 * 也让论文里的评分实验数据不会被人工覆核污染。
 */
@Service
public class ReviewService {

    private static final Logger log = LoggerFactory.getLogger(ReviewService.class);
    private static final String[] DIMENSIONS = {"knowledge", "logic", "fit", "expression"};

    private final ScoreDetailEntityMapper scoreDetailMapper;
    private final InterviewSessionMapper sessionMapper;
    private final SysUserMapper userMapper;

    public ReviewService(ScoreDetailEntityMapper scoreDetailMapper,
                         InterviewSessionMapper sessionMapper,
                         SysUserMapper userMapper) {
        this.scoreDetailMapper = scoreDetailMapper;
        this.sessionMapper = sessionMapper;
        this.userMapper = userMapper;
    }

    /** 覆核某题的某个维度。仅面试官 / 管理员可操作。 */
    public ReviewEntry review(long userId, long sessionId, long questionId,
                              String dim, Double score, String note) {
        SysUser reviewer = requireReviewer(userId);
        if (dim == null || dim.isBlank()) {
            throw new ApiException(ErrorCode.PARAM_INVALID, "dim 不能为空");
        }
        String dimension = dim.trim().toLowerCase();
        if (!List.of(DIMENSIONS).contains(dimension)) {
            throw new ApiException(ErrorCode.PARAM_INVALID, "未知维度：" + dim);
        }
        if (score == null || score < 1.0 || score > 5.0) {
            throw new ApiException(ErrorCode.PARAM_INVALID, "覆核分必须在 1.0~5.0 之间");
        }

        requireSession(sessionId);

        ScoreDetailEntity row = scoreDetailMapper.selectOne(
                new LambdaQueryWrapper<ScoreDetailEntity>()
                        .eq(ScoreDetailEntity::getSessionId, sessionId)
                        .eq(ScoreDetailEntity::getQuestionId, questionId)
                        .eq(ScoreDetailEntity::getDim, dimension)
                        .last("limit 1"));
        if (row == null) {
            throw new ApiException(ErrorCode.PARAM_INVALID, "该题该维度没有评分记录，无法覆核");
        }

        // 取到 0.5 档
        BigDecimal reviewed = BigDecimal.valueOf(Math.round(score * 2) / 2.0)
                .setScale(1, RoundingMode.HALF_UP);
        row.setReviewScore(reviewed);
        row.setReviewNote(note == null ? null : note.substring(0, Math.min(500, note.length())));
        row.setReviewerId(userId);
        row.setReviewedAt(LocalDateTime.now());
        scoreDetailMapper.updateById(row);

        log.info("覆核已记录 session={} question={} dim={} raw={} review={} reviewer={}",
                sessionId, questionId, dimension, row.getRawScore(), reviewed, userId);

        return new ReviewEntry(dimension, toDouble(row.getRawScore()), reviewed.doubleValue(),
                row.getReviewNote(), userId, reviewer.getDisplayName(), row.getReviewedAt());
    }

    /** 列出某会话的全部覆核记录。 */
    public List<ReviewEntry> list(long userId, long sessionId) {
        SysUser reviewer = requireReviewer(userId);
        requireSession(sessionId);
        return scoreDetailMapper.selectList(
                        new LambdaQueryWrapper<ScoreDetailEntity>()
                                .eq(ScoreDetailEntity::getSessionId, sessionId)
                                .isNotNull(ScoreDetailEntity::getReviewScore)
                                .orderByAsc(ScoreDetailEntity::getQuestionId))
                .stream()
                .map(row -> new ReviewEntry(
                        row.getDim(), toDouble(row.getRawScore()), toDouble(row.getReviewScore()),
                        row.getReviewNote(), row.getReviewerId(), reviewer.getDisplayName(), row.getReviewedAt()))
                .toList();
    }

    private SysUser requireReviewer(long userId) {
        SysUser user = userMapper.selectById(userId);
        if (user == null) {
            throw new ApiException(ErrorCode.UNAUTHORIZED, "账号不存在");
        }
        boolean allowed = SysUser.ROLE_ADMIN.equals(user.getRole())
                || SysUser.ROLE_INTERVIEWER.equals(user.getRole());
        if (!allowed) {
            throw new ApiException(ErrorCode.FORBIDDEN, "仅面试官或管理员可以覆核评分");
        }
        return user;
    }

    private void requireSession(long sessionId) {
        InterviewSession session = sessionMapper.selectById(sessionId);
        if (session == null) {
            throw new ApiException(ErrorCode.PARAM_INVALID, "会话不存在");
        }
    }

    private static Double toDouble(BigDecimal value) {
        return value == null ? null : value.doubleValue();
    }
}
