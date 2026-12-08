package com.aiinterviewer.common;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.ResponseEntity;
import org.springframework.validation.FieldError;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.reactive.function.client.WebClientRequestException;
import org.springframework.web.reactive.function.client.WebClientResponseException;

/**
 * 全局异常处理：把异常映射到统一响应体与正确的 HTTP 状态码。
 *
 * <p>前端拿到的是 {@code code} 而不是裸 500，这样“模型服务挂了”和“参数写错了”
 * 能被区分开——这是排错成本的关键。
 */
@RestControllerAdvice
public class GlobalExceptionHandler {

    private static final Logger log = LoggerFactory.getLogger(GlobalExceptionHandler.class);

    @ExceptionHandler(ApiException.class)
    public ResponseEntity<ApiResult<Object>> handleApi(ApiException ex) {
        ErrorCode code = ex.getErrorCode();
        if (code.httpStatus() >= 500) {
            log.error("业务异常 code={} msg={}", code.code(), ex.getMessage(), ex);
        } else {
            log.warn("业务异常 code={} msg={}", code.code(), ex.getMessage());
        }
        return ResponseEntity.status(code.httpStatus())
                .body(new ApiResult<>(code.code(), ex.getMessage(), ex.getData(), ApiResult.currentTraceId()));
    }

    @ExceptionHandler(MethodArgumentNotValidException.class)
    public ResponseEntity<ApiResult<Object>> handleValidation(MethodArgumentNotValidException ex) {
        String detail = ex.getBindingResult().getFieldErrors().stream()
                .map(this::describeFieldError)
                .reduce((a, b) -> a + "; " + b)
                .orElse("参数不合法");
        log.warn("参数校验失败: {}", detail);
        return ResponseEntity.status(ErrorCode.PARAM_INVALID.httpStatus())
                .body(ApiResult.fail(ErrorCode.PARAM_INVALID, "参数校验失败：" + detail));
    }

    @ExceptionHandler(WebClientResponseException.class)
    public ResponseEntity<ApiResult<Object>> handleAiResponse(WebClientResponseException ex) {
        log.error("模型服务返回异常 status={} body={}", ex.getStatusCode().value(), ex.getResponseBodyAsString());
        return ResponseEntity.status(ErrorCode.AI_UNAVAILABLE.httpStatus())
                .body(ApiResult.fail(ErrorCode.AI_UNAVAILABLE,
                        "模型服务返回错误：" + ex.getStatusCode().value()));
    }

    @ExceptionHandler(WebClientRequestException.class)
    public ResponseEntity<ApiResult<Object>> handleAiUnreachable(WebClientRequestException ex) {
        log.error("模型服务不可达: {}", ex.getMessage());
        return ResponseEntity.status(ErrorCode.AI_UNAVAILABLE.httpStatus())
                .body(ApiResult.fail(ErrorCode.AI_UNAVAILABLE, "模型服务不可达，请检查 ai-service 是否已启动"));
    }

    @ExceptionHandler(Exception.class)
    public ResponseEntity<ApiResult<Object>> handleOthers(Exception ex) {
        log.error("未处理异常", ex);
        return ResponseEntity.status(ErrorCode.INTERNAL_ERROR.httpStatus())
                .body(ApiResult.fail(ErrorCode.INTERNAL_ERROR, ErrorCode.INTERNAL_ERROR.message()));
    }

    private String describeFieldError(FieldError error) {
        return error.getField() + ": " + error.getDefaultMessage();
    }
}
