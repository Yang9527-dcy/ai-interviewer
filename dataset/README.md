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
