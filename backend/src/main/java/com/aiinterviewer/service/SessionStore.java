package com.aiinterviewer.service;

import java.time.Duration;
import java.util.Optional;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Component;

import com.aiinterviewer.common.ApiException;
import com.aiinterviewer.common.ErrorCode;
import com.fasterxml.jackson.databind.ObjectMapper;

/**
 * 会话状态的 Redis 存取。
 *
 * <p>键：``iv:session:{sessionId}``，TTL 2 小时（设计书 §5.2）。
 * 刷新页面或短暂断线可恢复，靠的就是这份状态。
 */
@Component
public class SessionStore {

    private static final Logger log = LoggerFactory.getLogger(SessionStore.class);
    private static final String PREFIX = "iv:session:";
    private static final Duration TTL = Duration.ofHours(2);

    private final StringRedisTemplate redis;
    private final ObjectMapper objectMapper;

    public SessionStore(StringRedisTemplate redis, ObjectMapper objectMapper) {
        this.redis = redis;
        this.objectMapper = objectMapper;
    }

    public Optional<SessionState> load(long sessionId) {
        String raw = redis.opsForValue().get(PREFIX + sessionId);
        if (raw == null || raw.isBlank()) {
            return Optional.empty();
        }
        try {
            return Optional.ofNullable(objectMapper.readValue(raw, SessionState.class));
        } catch (Exception exc) {
            log.warn("会话状态反序列化失败 sessionId={} reason={}", sessionId, exc.getMessage());
            redis.delete(PREFIX + sessionId);
            return Optional.empty();
        }
    }

    public SessionState loadOrThrow(long sessionId) {
        return load(sessionId).orElseThrow(
                () -> new ApiException(ErrorCode.STATE_CONFLICT, "会话不存在或已过期（有效期 2 小时）"));
    }

    public void save(SessionState state) {
        try {
            String payload = objectMapper.writeValueAsString(state);
            redis.opsForValue().set(PREFIX + state.getSessionId(), payload, TTL);
        } catch (Exception exc) {
            throw new ApiException(ErrorCode.INTERNAL_ERROR, "会话状态保存失败：" + exc.getMessage());
        }
    }

    public void delete(long sessionId) {
        redis.delete(PREFIX + sessionId);
    }
}
