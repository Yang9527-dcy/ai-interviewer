package com.aiinterviewer.common;

import java.util.UUID;

import org.slf4j.MDC;

/**
 * 统一响应体：{@code {code, message, data, traceId}}（设计书 §8.1）。
 */
public record ApiResult<T>(int code, String message, T data, String traceId) {

    public static final String MDC_TRACE_ID = "traceId";

    public static <T> ApiResult<T> ok(T data) {
        return new ApiResult<>(0, "ok", data, currentTraceId());
    }

    public static <T> ApiResult<T> ok() {
        return ok(null);
    }

    public static <T> ApiResult<T> fail(ErrorCode error, String message) {
        return new ApiResult<>(error.code(), message == null ? error.message() : message, null, currentTraceId());
    }

    public static <T> ApiResult<T> fail(int code, String message) {
        return new ApiResult<>(code, message, null, currentTraceId());
    }

    public static String currentTraceId() {
        String traceId = MDC.get(MDC_TRACE_ID);
        return traceId == null ? "-" : traceId;
    }

    public static String newTraceId() {
        return UUID.randomUUID().toString().replace("-", "").substring(0, 16);
    }
}
