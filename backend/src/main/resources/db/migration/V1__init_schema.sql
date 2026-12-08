-- =============================================================================
-- V1 · 初始化 17 张业务表（对应设计书 §7.1 表清单）
-- 约定：
--   1. 空库启动即自动建表，零人工 SQL；已执行的脚本不得修改（Flyway 校验和）。
--   2. 字符集统一 utf8mb4 / utf8mb4_general_ci。
--   3. JSON 列不给默认值（MySQL 8 限制），一律允许 NULL。
-- =============================================================================

-- 1. 用户与角色
CREATE TABLE sys_user (
    id            BIGINT       NOT NULL AUTO_INCREMENT COMMENT '主键',
    username      VARCHAR(64)  NOT NULL COMMENT '登录名',
    password_hash VARCHAR(128) NOT NULL COMMENT 'BCrypt 哈希',
    display_name  VARCHAR(64)  NOT NULL COMMENT '显示名',
    role          VARCHAR(16)  NOT NULL DEFAULT 'CANDIDATE' COMMENT 'CANDIDATE/INTERVIEWER/ADMIN',
    status        TINYINT      NOT NULL DEFAULT 1 COMMENT '1 启用 0 停用',
    last_login_at DATETIME     NULL COMMENT '最近登录时间',
    created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_sys_user_username (username)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_general_ci COMMENT ='用户与角色';

-- 2. 简历文件元数据
CREATE TABLE resume_file (
    id            BIGINT       NOT NULL AUTO_INCREMENT,
    user_id       BIGINT       NOT NULL COMMENT '所属用户',
    original_name VARCHAR(255) NOT NULL COMMENT '原始文件名',
    file_hash     CHAR(64)     NOT NULL COMMENT '内容 SHA-256，用于去重',
    file_size     BIGINT       NOT NULL COMMENT '字节数',
    mime_type     VARCHAR(64)  NOT NULL,
    storage_path  VARCHAR(512) NOT NULL COMMENT '按哈希命名的本地路径',
    status        VARCHAR(16)  NOT NULL DEFAULT 'PENDING' COMMENT 'PENDING/PARSING/SUCCESS/FAILED',
    error_msg     VARCHAR(512) NULL,
    created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_resume_file_hash (user_id, file_hash),
    KEY idx_resume_file_user (user_id, created_at)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_general_ci COMMENT ='简历文件元数据';

-- 3. 简历结构化结果
CREATE TABLE resume_profile (
    id               BIGINT      NOT NULL AUTO_INCREMENT,
    resume_id        BIGINT      NOT NULL,
    raw_text         MEDIUMTEXT  NULL COMMENT '清洗后全文',
    masked_text      MEDIUMTEXT  NULL COMMENT '脱敏后全文，用于外部调用',
    structured_json  JSON        NULL COMMENT '6 类字段 + source_span',
    parse_pipeline   VARCHAR(16) NULL COMMENT 'text_layer/layout/ocr/docx',
    field_confidence JSON        NULL COMMENT '字段级置信度',
    warnings         JSON        NULL COMMENT '解析告警（OCR 可疑块等）',
    created_at       DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at       DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_resume_profile_resume (resume_id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_general_ci COMMENT ='简历结构化结果';

-- 4. 岗位模板
CREATE TABLE job_template (
    id           BIGINT       NOT NULL AUTO_INCREMENT,
    user_id      BIGINT       NOT NULL COMMENT '创建者',
    job_name     VARCHAR(128) NOT NULL,
    duty_summary VARCHAR(255) NULL COMMENT '职责摘要（≤120 字）',
    jd_text      TEXT         NULL COMMENT '原始 JD 文本',
    scene        VARCHAR(16)  NOT NULL DEFAULT 'screening' COMMENT 'screening/campus',
    is_template  TINYINT      NOT NULL DEFAULT 0 COMMENT '1 表示内置模板',
    created_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_job_template_user (user_id, created_at)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_general_ci COMMENT ='岗位模板';

-- 5. 岗位能力项
CREATE TABLE job_competency (
    id             BIGINT        NOT NULL AUTO_INCREMENT,
    job_id         BIGINT        NOT NULL,
    name           VARCHAR(64)   NOT NULL COMMENT '能力项名称',
    weight         DECIMAL(5, 4) NOT NULL DEFAULT 0.0000 COMMENT '归一化后权重',
    raw_weight     TINYINT       NOT NULL DEFAULT 3 COMMENT '原始 1~5',
    focus          VARCHAR(255)  NULL COMMENT '考察要点',
    expected_level TINYINT       NOT NULL DEFAULT 3 COMMENT '期望水平 1~5',
    sort_no        INT           NOT NULL DEFAULT 0,
    created_at     DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_job_competency_job (job_id, sort_no)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_general_ci COMMENT ='岗位能力项';

-- 6. 人岗匹配结果
CREATE TABLE match_result (
    id            BIGINT      NOT NULL AUTO_INCREMENT,
    resume_id     BIGINT      NOT NULL,
    job_id        BIGINT      NOT NULL,
    score         INT         NOT NULL DEFAULT 0 COMMENT '整体匹配分 0~100',
    coverage_json JSON        NULL COMMENT '各能力项覆盖度',
    gaps_json     JSON        NULL COMMENT '3 条关键差距',
    reason        TEXT        NULL COMMENT '匹配理由',
    created_at    DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_match_result_pair (resume_id, job_id, created_at)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_general_ci COMMENT ='人岗匹配结果';

-- 7. 题目（题库题与生成题）
CREATE TABLE question (
    id                BIGINT      NOT NULL AUTO_INCREMENT,
    job_id            BIGINT      NULL COMMENT '所属岗位，空表示通用题库',
    session_id        BIGINT      NULL COMMENT '生成时所属会话',
    level             VARCHAR(8)  NOT NULL DEFAULT 'L1' COMMENT 'L1/L2/L3',
    competency        VARCHAR(64) NULL COMMENT '考察能力项',
    stem              TEXT        NOT NULL COMMENT '题干',
    key_points        JSON        NULL COMMENT '参考要点 3~5 条',
    scoring_focus     TEXT        NULL COMMENT '评分关注点',
    suggested_seconds INT         NOT NULL DEFAULT 120,
    source            VARCHAR(16) NOT NULL DEFAULT 'GENERATED' COMMENT 'BANK/GENERATED',
    created_at        DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_question_job (job_id, level),
    KEY idx_question_session (session_id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_general_ci COMMENT ='题目';

-- 8. 面试会话
CREATE TABLE interview_session (
    id               BIGINT      NOT NULL AUTO_INCREMENT,
    user_id          BIGINT      NOT NULL,
    resume_id        BIGINT      NULL,
    job_id           BIGINT      NOT NULL,
    scene            VARCHAR(16) NOT NULL DEFAULT 'screening' COMMENT 'screening/campus',
    state            VARCHAR(24) NOT NULL DEFAULT 'READY'
                     COMMENT 'READY/ASKING/WAITING_ANSWER/EVALUATING/FOLLOWUP_DECIDING/COMPLETED/ABORTED',
    current_seq      INT         NOT NULL DEFAULT 0,
    followup_depth   INT         NOT NULL DEFAULT 0,
    total_questions  INT         NOT NULL DEFAULT 8,
    weights_json     JSON        NULL COMMENT '本场四维权重快照，报告必须回显',
    started_at       DATETIME    NULL,
    finished_at      DATETIME    NULL,
    created_at       DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at       DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_session_user (user_id, created_at),
    KEY idx_session_state (state)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_general_ci COMMENT ='面试会话';

-- 9. 对话轮次
CREATE TABLE interview_turn (
    id          BIGINT      NOT NULL AUTO_INCREMENT,
    session_id  BIGINT      NOT NULL,
    seq         INT         NOT NULL COMMENT '轮次序号',
    role        VARCHAR(16) NOT NULL COMMENT 'interviewer/candidate',
    question_id BIGINT      NULL,
    content     TEXT        NOT NULL,
    is_followup TINYINT     NOT NULL DEFAULT 0,
    created_at  DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_turn_session_seq (session_id, seq)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_general_ci COMMENT ='对话轮次';

-- 10. 作答记录
CREATE TABLE answer (
    id              BIGINT      NOT NULL AUTO_INCREMENT,
    session_id      BIGINT      NOT NULL,
    question_id     BIGINT      NOT NULL,
    turn_id         BIGINT      NULL,
    content         TEXT        NULL COMMENT '作答原文',
    input_mode      VARCHAR(8)  NOT NULL DEFAULT 'TEXT' COMMENT 'TEXT/VOICE',
    elapsed_ms      INT         NOT NULL DEFAULT 0,
    is_skipped      TINYINT     NOT NULL DEFAULT 0 COMMENT '超时跳过的作答标记',
    insufficient    TINYINT     NOT NULL DEFAULT 0 COMMENT '信息不足保护标记',
    created_at      DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_answer_session (session_id, question_id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_general_ci COMMENT ='作答记录';

-- 11. 逐题逐维得分（独立存表，便于按维度聚合统计）
CREATE TABLE score_detail (
    id               BIGINT        NOT NULL AUTO_INCREMENT,
    session_id       BIGINT        NOT NULL,
    question_id      BIGINT        NOT NULL,
    dim              VARCHAR(16)   NOT NULL COMMENT 'knowledge/logic/fit/expression',
    raw_score        DECIMAL(3, 1) NULL COMMENT '模型原始分',
    calibrated_score DECIMAL(3, 1) NULL COMMENT '校准后分数',
    evidence_json    JSON          NULL COMMENT '证据引用（原文片段）',
    reason           TEXT          NULL COMMENT '扣分理由',
    confidence       VARCHAR(8)    NOT NULL DEFAULT 'medium' COMMENT 'high/medium/low',
    created_at       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_score_detail_dim (session_id, question_id, dim),
    KEY idx_score_detail_dim (dim)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_general_ci COMMENT ='逐题逐维得分';

-- 12. 面试报告
CREATE TABLE interview_report (
    id              BIGINT        NOT NULL AUTO_INCREMENT,
    session_id      BIGINT        NOT NULL,
    total_score     DECIMAL(4, 2) NULL COMMENT '加权总分',
    dim_json        JSON          NULL COMMENT '四维均分（雷达图取此值）',
    weights_json    JSON          NULL COMMENT '权重快照',
    strengths_json  JSON          NULL COMMENT 'Top3 优势',
    weaknesses_json JSON          NULL COMMENT 'Top3 短板',
    suggestions_json JSON         NULL COMMENT '3~5 条改进建议',
    summary         TEXT          NULL,
    created_at      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_report_session (session_id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_general_ci COMMENT ='面试报告';

-- 13. 知识文档
CREATE TABLE knowledge_doc (
    id              BIGINT       NOT NULL AUTO_INCREMENT,
    job_id          BIGINT       NOT NULL COMMENT '所属岗位，检索时用于隔离',
    title           VARCHAR(255) NOT NULL,
    source          VARCHAR(255) NULL COMMENT '来源与许可说明',
    embedding_model VARCHAR(64)  NULL COMMENT '向量化所用模型，换模型必须全量重建',
    status          VARCHAR(16)  NOT NULL DEFAULT 'PENDING' COMMENT 'PENDING/INDEXING/SUCCESS/FAILED',
    chunk_count     INT          NOT NULL DEFAULT 0,
    error_msg       VARCHAR(512) NULL,
    created_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_knowledge_doc_job (job_id, status)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_general_ci COMMENT ='知识文档';

-- 14. 知识片段（原文存 MySQL，向量存 Qdrant，二者以 point id 关联）
CREATE TABLE knowledge_chunk (
    id              BIGINT       NOT NULL AUTO_INCREMENT,
    doc_id          BIGINT       NOT NULL,
    job_id          BIGINT       NOT NULL,
    section_id      VARCHAR(64)  NULL COMMENT '所属节编号，用于“小到大”上下文扩展',
    section_title   VARCHAR(255) NULL COMMENT '标题面包屑',
    chunk_index     INT          NOT NULL DEFAULT 0,
    type            VARCHAR(16)  NOT NULL DEFAULT 'text' COMMENT 'text/table/code/list',
    text            TEXT         NOT NULL,
    char_count      INT          NOT NULL DEFAULT 0,
    qdrant_point_id VARCHAR(64)  NULL,
    created_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_knowledge_chunk_doc (doc_id, chunk_index),
    KEY idx_knowledge_chunk_job (job_id),
    KEY idx_knowledge_chunk_section (section_id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_general_ci COMMENT ='知识片段';

-- 15. 提示词模板（版本化，改动免重启）
CREATE TABLE prompt_template (
    id         BIGINT       NOT NULL AUTO_INCREMENT,
    code       VARCHAR(64)  NOT NULL COMMENT '模板标识，如 scoring.dimension',
    version    VARCHAR(32)  NOT NULL COMMENT '版本号',
    content    MEDIUMTEXT   NOT NULL,
    is_active  TINYINT      NOT NULL DEFAULT 0 COMMENT '同一 code 只允许一个激活版本',
    remark     VARCHAR(255) NULL,
    created_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_prompt_code_version (code, version),
    KEY idx_prompt_code_active (code, is_active)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_general_ci COMMENT ='提示词模板';

-- 16. 模型与供应商配置（按任务类型分主备，改配置免重新部署）
CREATE TABLE model_config (
    id          BIGINT        NOT NULL AUTO_INCREMENT,
    task_type   VARCHAR(32)   NOT NULL COMMENT 'resume.parse/job.profile/match/question/followup/score/report/embedding',
    provider    VARCHAR(32)   NOT NULL COMMENT 'primary/backup',
    base_url    VARCHAR(255)  NULL,
    model       VARCHAR(64)   NULL,
    temperature DECIMAL(3, 2) NOT NULL DEFAULT 0.30,
    max_tokens  INT           NULL,
    priority    TINYINT       NOT NULL DEFAULT 1 COMMENT '1 主 2 备',
    is_active   TINYINT       NOT NULL DEFAULT 1,
    remark      VARCHAR(255)  NULL,
    created_at  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_model_config_task (task_type, provider)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_general_ci COMMENT ='模型与供应商配置';

-- 17. 模型调用记录（计量、对账、可复现）
CREATE TABLE llm_call_log (
    id             BIGINT        NOT NULL AUTO_INCREMENT,
    session_id     BIGINT        NULL,
    task_type      VARCHAR(32)   NOT NULL,
    provider       VARCHAR(32)   NOT NULL,
    model          VARCHAR(64)   NULL,
    model_version  VARCHAR(64)   NULL COMMENT '响应中的版本标识，用于可复现（PRD R14）',
    prompt_version VARCHAR(32)   NULL,
    in_tokens      INT           NOT NULL DEFAULT 0,
    out_tokens     INT           NOT NULL DEFAULT 0,
    cost_est       DECIMAL(10, 4) NOT NULL DEFAULT 0.0000,
    latency_ms     INT           NOT NULL DEFAULT 0,
    first_token_ms INT           NULL,
    status         VARCHAR(16)   NOT NULL DEFAULT 'success' COMMENT 'success/failed/mocked/degraded',
    trace_id       VARCHAR(32)   NULL,
    created_at     DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_llm_log_created (created_at),
    KEY idx_llm_log_task (task_type, created_at),
    KEY idx_llm_log_session (session_id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_general_ci COMMENT ='模型调用记录';
