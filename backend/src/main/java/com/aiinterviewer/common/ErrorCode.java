package com.aiinterviewer.common;

/**
 * 错误码表。段位约定见设计书 §8.1：
 * 1xxx 参数 / 2xxx 鉴权 / 3xxx 业务规则 / 4xxx 模型服务 / 5xxx 系统。
 */
public enum ErrorCode {

    SUCCESS(0, "ok", 200),

    PARAM_INVALID(1001, "参数校验失败", 400),
    FILE_UNSUPPORTED(1002, "不支持的文件格式", 400),

    UNAUTHORIZED(2001, "未登录或登录已失效", 401),
    FORBIDDEN(2002, "无权访问该资源", 403),

    STATE_CONFLICT(3001, "当前状态不允许该操作", 409),
    RATE_LIMITED(3002, "请求过于频繁", 429),

    AI_UNAVAILABLE(4001, "模型服务不可用", 502),
    AI_BAD_OUTPUT(4002, "模型输出无法解析", 502),
    AI_TIMEOUT(4003, "模型调用超时", 504),

    INTERNAL_ERROR(5001, "系统内部错误", 500),
    NOT_IMPLEMENTED(5002, "该能力尚未实现", 501);

    private final int code;
    private final String message;
    private final int httpStatus;

    ErrorCode(int code, String message, int httpStatus) {
        this.code = code;
        this.message = message;
        this.httpStatus = httpStatus;
    }

    public int code() {
        return code;
    }

    public String message() {
        return message;
    }

    public int httpStatus() {
        return httpStatus;
    }
}
