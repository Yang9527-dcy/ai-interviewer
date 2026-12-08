# 基于大模型技术的智能面试系统

本科毕业设计项目工作区。

## 文档

| 文档 | 说明 |
| --- | --- |
| [01-PRD-智能面试系统.md](docs/01-PRD-智能面试系统.md) | 产品需求文档：问题定义、范围分级、功能需求、评分量表、数据需求、评估方案、风险与交付物 |
| [02-系统设计说明书.md](docs/02-系统设计说明书.md) | 系统设计：技术选型与论证、分层设计、关键算法设计、数据库与接口设计、部署与非功能设计 |
| [03-开发任务分解.md](docs/03-开发任务分解.md) | 分阶段开发任务书：环境实测结论、五个阶段的施工单与出口判据、关键路径（不含排期） |

## 体系结构

```
浏览器（Vue 3 + Element Plus，语音由浏览器原生能力承担）
    │  REST + SSE
Spring Boot（鉴权、会话状态机、持久化、调用编排、用量计量）
    │  内网 REST
FastAPI（文档解析与 OCR、清洗与切片、检索与重排、提示词组装、评分与校准）
    │
云端大模型 / 云端 Embedding        MySQL · Redis · Qdrant
```

模型访问统一经单一网关出网，负责路由、重试、熔断、幂等、计量与降级。

## 技术要点

| 类别 | 方案 |
| --- | --- |
| 大模型 | 云端 OpenAI 兼容接口，主备双供应商，配置驱动切换 |
| 向量库 | Qdrant 单容器，HNSW（m=16 / ef_construct=128） |
| Embedding | 云端 text-embedding-v3，1024 维，Cosine |
| 文档解析 | PyMuPDF 文本层 → 版面顺序恢复 → RapidOCR 兜底 |
| 知识处理 | 规则清洗 + 结构感知切片（300–500 字 / 重叠 60–80 字）+ 小到大上下文扩展 |
| 检索 | 向量 20 + 关键词 20 → RRF 融合 → 阈值 0.35 → 重排取 4 |
| 评分 | 两阶段（要点抽取 → 分维打分）+ 证据强制 + 边界样例 + 多次采样 + 分数校准 |
| 语音 | 浏览器 `SpeechRecognition` / `speechSynthesis`，音频不出端 |
| 部署 | Docker Compose（MySQL / Redis / Qdrant）或混合部署 |

## 目录

```
docs/        文档与接口契约
docker/      docker-compose 配置
backend/     Spring Boot 业务服务
ai-service/  FastAPI 模型服务
web/         Vue 3 前端
dataset/     脱敏数据与实验数据
scripts/     启动 / 评测 / 造数脚本
```

## 实施顺序

1. 冻结接口契约 `docs/api/ai-service.yaml`，前后端并行开发
2. 搭建三端脚手架与 Docker Compose，打通"浏览器 → Spring Boot → FastAPI → 云端模型"的流式链路
3. 建表 SQL（Flyway）与 Qdrant 集合初始化
4. 文档解析与清洗切片管道（含 OCR 兜底）
5. 知识库入库与检索链路
6. 题库生成、多轮对话与追问
7. 四维评分、校准与报告
8. 专家评分集采集与一致性实验
