package com.aiinterviewer.common;

/**
 * 业务异常。由 {@link GlobalExceptionHandler} 统一转成响应体。
 */
public class ApiException extends RuntimeException {

    private final ErrorCode errorCode;
    private final transient Object data;

    public ApiException(ErrorCode errorCode) {
        super(errorCode.message());
        this.errorCode = errorCode;
        this.data = null;
    }

    public ApiException(ErrorCode errorCode, String message) {
        super(message);
        this.errorCode = errorCode;
        this.data = null;
    }

    public ApiException(ErrorCode errorCode, String message, Object data) {
        super(message);
        this.errorCode = errorCode;
        this.data = data;
    }

    public ErrorCode getErrorCode() {
        return errorCode;
    }

    public Object getData() {
        return data;
    }

    public static ApiException notImplemented(String feature) {
        return new ApiException(ErrorCode.NOT_IMPLEMENTED, feature + " 尚未实现");
    }
}
