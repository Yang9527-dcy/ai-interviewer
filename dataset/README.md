# dataset · 实验数据

**本目录只放公开模板与自制虚构数据，禁止放入任何真实求职者简历。**（PRD §7.1 / §10.4）

`dataset/raw/`、`dataset/uploads/` 已在 `.gitignore` 中排除，不会被提交。

## 目录结构

```
dataset/
├── resumes/          简历原件（PDF/DOCX，脱敏后入库）
├── gold/             人工标注真值（每份简历一个同名 .json）
├── reports/          评测报告输出（eval_extract.py 生成）
└── bench/            时延采样 CSV（latency_probe.ps1 生成）
```

## 标注文件格式（`dataset/gold/*.json`）

```json
{
  "file": "resume-01.pdf",
  "name": "张三",
  "schools": ["北京大学"],
  "majors": ["计算机科学与技术"],
  "skills": ["Java", "Redis", "Spring Boot"],
  "projects": ["智能面试系统"]
}
```

约定：

- `file` 必须与 `dataset/resumes/` 下的文件名**完全一致**（含扩展名）。
- **没有的字段写 `null` 或空数组，不要省略**——省略与"标注为空"在统计上必须等价，
  但显式写出来能避免后续误判成"漏标"。
- 姓名允许写化名（本来也要求脱敏）。
- 技能只放具体技术名词，不要把整句职责放进来（否则 F1 会被噪声拉低且无意义）。

## 规模要求

| 数据 | 规模 | 用途 |
| --- | --- | --- |
| 简历原件 | ≥ 20 份（≥ 3 种版式，含 ≥ 8 份扫描件） | FR-01 / FR-02 评测 |
| 人工标注 | 与原件一一对应 | 字段级 F1 |

**先标 5 份把口径定下来再扩**。标注口径不一致比样本少危害更大。

## 跑评测

```bash
# 1. 起 ai-service（未配 Key 时是 Mock 模式）
cd ai-service && uvicorn app.main:app --port 8000

# 2. 评测
python scripts/eval_extract.py

# 指定目录与地址
python scripts/eval_extract.py --gold dataset/gold --resumes dataset/resumes \
    --ai http://localhost:8000 --token dev-internal-token
```

输出：控制台字段级 P/R/F1 表 + `dataset/reports/extract-eval-<时间>.json`。

> **Mock 模式下的评测结果只能证明管道与脚本可用**，不能作为 FR-02 的验收依据。
> 真实 F1 必须配置 `LLM_PRIMARY_API_KEY` 后重跑，并在论文中注明模型名与运行日期
> （PRD R14：模型静默升级会让实验不可复现）。

## 实验数据格式（三组实验）

### 专家评分标注（E2 核心实验）`dataset/experts/labels.json`

```json
{
  "cases": [
    {
      "id": "A01",
      "question": "JVM 分代回收为什么这样设计？",
      "answer": "……候选人的原始作答……",
      "keyPoints": ["朝生夕死假设", "复制算法取舍"],
      "expert": { "knowledge": 4.0, "logic": 3.5, "fit": 4.0, "expression": 4.5 }
    }
  ]
}
```

约定：

- `expert` 是 3 名评审双盲打分的**均值**，保留 0.5 档；
- **校准集与测试集必须物理分开**（建议 25 份校准 / 15 份测试），否则 ICC 会虚高；
- 一致性实验 `n ≥ 40` 是可辩护下限，样本更少要在论文里承认统计效力不足。

### RAG 对比案例（E1）`dataset/rag/cases.json`

```json
{
  "cases": [
    {
      "id": "R01",
      "jobId": 1,
      "docId": 1,
      "title": "Java 后端面试知识要点",
      "knowledgeText": "……用于入库的知识文档全文……",
      "jobProfile": { "jobName": "后端开发", "competencies": [ … ] },
      "resume": { "skills": ["Java"], "projects": [] },
      "scene": "screening"
    }
  ]
}
```

脚本会自动把 `knowledgeText` 入库、检索、再分别在"有/无知识依据"下生成题库。

### 追问标注（E3 / T3-10）`dataset/answers/followup.json`

```json
{
  "cases": [
    {
      "id": "F01",
      "question": "……题目……",
      "answer": "……作答……",
      "competency": "Java 并发",
      "keyPoints": ["…"],
      "followupDepth": 0,
      "askedFollowups": [],
      "previousTypes": [],
      "humanShouldFollowup": true,
      "humanType": "deepen"
    }
  ]
}
```

约定：样本要覆盖"该追问 / 不该追问 / 边界 / 跑题"四类，否则一致率会被多数类拉高。

## 跑实验

```bash
# E2 评分阶梯（核心实验）
python scripts/exp_ladder.py --tiers L0,L1,L2,L3,L4

# E1 RAG 开/关（会生成一份待专家填写的评分表）
python scripts/exp_rag.py --cases dataset/rag/cases.json

# E3 追问一致率
python scripts/exp_followup.py --samples dataset/answers/followup.json
```

> 三份脚本都只做**机械对比与指标计算**；凡涉及"知识正确性""面试有效性"的判断，
> 一律输出待评表由人填写——模型自评不能作为论文证据。