-- =============================================================================
-- V2 · 种子数据：模型配置（对应设计书 §4.3.1 的模型分工表）
-- 说明：只种“哪个任务用主/备、温度多少”，具体 base_url / model 名由环境变量与
--       管理端覆盖，避免把某一家的模型名写死在库里。
-- =============================================================================

INSERT INTO model_config (task_type, provider, base_url, model, temperature, max_tokens, priority, remark) VALUES
('resume.parse',  'primary', NULL, NULL, 0.10, 2000, 1, '简历结构化解析'),
('job.profile',   'primary', NULL, NULL, 0.20, 2000, 1, '岗位画像抽取'),
('match',         'primary', NULL, NULL, 0.30, 1500, 1, '人岗匹配'),
('question',      'primary', NULL, NULL, 0.80, 3000, 1, '题库生成'),
('followup',      'primary', NULL, NULL, 0.70, 600,  1, '动态追问'),
('score',         'primary', NULL, NULL, 0.20, 1200, 1, '四维评分'),
('report',        'primary', NULL, NULL, 0.40, 2000, 1, '报告生成'),
('resume.parse',  'backup',  NULL, NULL, 0.10, 2000, 2, '备用供应商'),
('score',         'backup',  NULL, NULL, 0.20, 1200, 2, '备用供应商'),
('report',        'backup',  NULL, NULL, 0.40, 2000, 2, '备用供应商');
