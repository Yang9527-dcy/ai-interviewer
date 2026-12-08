#!/usr/bin/env python
"""字段级 F1 评测（阶段二 T2-12 / FR-02 验收）。

运行前提：ai-service 已启动（Mock 或真实模型均可）。
Mock 模式下跑通只证明**管道与评测脚本可用**，真实 F1 必须配置 API Key 后再跑一次——
这一点务必在实验报告里写清楚，否则会被质疑"用假数据得出的指标"。

用法：
    python scripts/eval_extract.py
    python scripts/eval_extract.py --gold dataset/gold --resumes dataset/resumes \
        --ai http://localhost:8000 --token dev-internal-token --out dataset/reports

输出：
    dataset/reports/extract-eval-<时间>.json   逐份明细 + 汇总
    控制台表格                                 每个字段的 P / R / F1
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

DEFAULT_TOKEN = "dev-internal-token"
FIELDS = ("name", "schools", "majors", "skills", "projects")


# --------------------------------------------------------------------- 工具

def normalize(value: str) -> str:
    """比对前的归一化：去空白、去常见分隔符、英文小写。"""
    text = str(value or "").strip().lower()
    for ch in " \t\n\r·-—－_/、，,;；()（）[]【】":
        text = text.replace(ch, "")
    return text


def to_set(values: Any) -> set[str]:
    if values is None:
        return set()
    if isinstance(values, str):
        values = [values]
    return {normalize(v) for v in values if str(v or "").strip()}


def prf(predicted: set[str], gold: set[str]) -> tuple[float, float, float]:
    """精确率 / 召回率 / F1。两边都为空时视为完全正确（避免"空预测"白拿高分）。"""
    if not predicted and not gold:
        return 1.0, 1.0, 1.0
    if not predicted or not gold:
        return 0.0, 0.0, 0.0
    hit = len(predicted & gold)
    precision = hit / len(predicted)
    recall = hit / len(gold)
    f1 = 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)
    return precision, recall, f1


def call_parse(ai_base: str, token: str, path: Path, timeout: int = 180) -> dict[str, Any]:
    """调用 /ai/v1/resume/parse。用标准库，避免评测脚本额外依赖。"""
    payload = json.dumps(
        {
            "fileName": path.name,
            "contentBase64": base64.b64encode(path.read_bytes()).decode("ascii"),
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        f"{ai_base.rstrip('/')}/ai/v1/resume/parse",
        data=payload,
        headers={"Content-Type": "application/json", "X-Internal-Token": token},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        body = json.loads(response.read().decode("utf-8"))
    if body.get("code") != 0:
        raise RuntimeError(f"{body.get('code')}: {body.get('message')}")
    return body.get("data") or {}


def predict_fields(data: dict[str, Any]) -> dict[str, Any]:
    """把解析结果映射到评测字段。"""
    return {
        "name": data.get("name"),
        "schools": [e.get("school") for e in data.get("educations") or [] if e.get("school")],
        "majors": [e.get("major") for e in data.get("educations") or [] if e.get("major")],
        "skills": data.get("skills") or [],
        "projects": [p.get("name") for p in data.get("projects") or [] if p.get("name")],
    }


# --------------------------------------------------------------------- 主流程

def main() -> int:
    parser = argparse.ArgumentParser(description="简历字段级 F1 评测")
    parser.add_argument("--gold", default="dataset/gold", help="人工标注目录（*.json）")
    parser.add_argument("--resumes", default="dataset/resumes", help="简历原件目录")
    parser.add_argument("--ai", default="http://localhost:8000", help="ai-service 地址")
    parser.add_argument("--token", default=DEFAULT_TOKEN, help="内部令牌")
    parser.add_argument("--out", default="dataset/reports", help="报告输出目录")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    gold_dir = repo_root / args.gold
    resume_dir = repo_root / args.resumes
    out_dir = repo_root / args.out

    if not gold_dir.exists():
        print(f"[FAIL] 标注目录不存在：{gold_dir}")
        print("       先按 dataset/README.md 的格式准备标注文件")
        return 2

    gold_files = sorted(gold_dir.glob("*.json"))
    if not gold_files:
        print(f"[FAIL] {gold_dir} 里没有 *.json 标注文件")
        return 2

    out_dir.mkdir(parents=True, exist_ok=True)

    # 累积 TP/FP/FN，便于算 micro 指标
    stats = {field: {"tp": 0.0, "pred": 0.0, "gold": 0.0} for field in FIELDS}
    details: list[dict[str, Any]] = []
    failures = 0

    print(f"共 {len(gold_files)} 份标注，开始评测 -> {args.ai}\n")

    for gold_path in gold_files:
        gold = json.loads(gold_path.read_text(encoding="utf-8"))
        file_name = gold.get("file") or ""
        resume_path = resume_dir / file_name

        record: dict[str, Any] = {"gold": gold_path.name, "file": file_name, "fields": {}}
        if not resume_path.exists():
            record["error"] = f"简历原件不存在：{resume_path}"
            details.append(record)
            failures += 1
            print(f"  [MISS] {file_name}: 原件不存在")
            continue

        started = time.perf_counter()
        try:
            predicted = predict_fields(call_parse(args.ai, args.token, resume_path))
        except (RuntimeError, urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            record["error"] = f"{type(exc).__name__}: {exc}"
            details.append(record)
            failures += 1
            print(f"  [FAIL] {file_name}: {exc}")
            continue

        elapsed_ms = int((time.perf_counter() - started) * 1000)
        record["elapsedMs"] = elapsed_ms

        if elapsed_ms > 15000:
            record["slow"] = True

        for field in FIELDS:
            if field == "name":
                gold_value = {normalize(gold.get("name") or "")} - {""}
                pred_value = {normalize(predicted.get("name") or "")} - {""}
            else:
                gold_value = to_set(gold.get(field))
                pred_value = to_set(predicted.get(field))

            precision, recall, f1 = prf(pred_value, gold_value)
            hit = len(pred_value & gold_value)
            stats[field]["tp"] += hit
            stats[field]["pred"] += len(pred_value)
            stats[field]["gold"] += len(gold_value)

            record["fields"][field] = {
                "predicted": sorted(pred_value),
                "gold": sorted(gold_value),
                "precision": round(precision, 4),
                "recall": round(recall, 4),
                "f1": round(f1, 4),
            }

        mean_f1 = sum(record["fields"][f]["f1"] for f in FIELDS) / len(FIELDS)
        record["meanF1"] = round(mean_f1, 4)
        details.append(record)
        print(f"  [OK]   {file_name}: 字段平均 F1={mean_f1:.3f}（{elapsed_ms}ms）")

    # ------------------------------------------------------------- 汇总
    summary: dict[str, Any] = {}
    print("\n=== 字段级指标 ===")
    print(f"{'字段':<10}{'P':>8}{'R':>8}{'F1':>8}")
    for field in FIELDS:
        item = stats[field]
        if item["pred"] == 0 and item["gold"] == 0:
            precision = recall = f1 = 1.0
        else:
            precision = item["tp"] / item["pred"] if item["pred"] else 0.0
            recall = item["tp"] / item["gold"] if item["gold"] else 0.0
            f1 = 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)
        summary[field] = {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
        }
        print(f"{field:<10}{precision:>8.3f}{recall:>8.3f}{f1:>8.3f}")

    macro_f1 = sum(v["f1"] for v in summary.values()) / len(FIELDS)
    total_tp = sum(v["tp"] for v in stats.values())
    total_pred = sum(v["pred"] for v in stats.values())
    total_gold = sum(v["gold"] for v in stats.values())
    micro_p = total_tp / total_pred if total_pred else 0.0
    micro_r = total_tp / total_gold if total_gold else 0.0
    micro_f1 = 0.0 if micro_p + micro_r == 0 else 2 * micro_p * micro_r / (micro_p + micro_r)

    print(f"\nmacro F1 = {macro_f1:.4f} | micro F1 = {micro_f1:.4f} | 失败 {failures}/{len(gold_files)}")
    print("判据（PRD FR-02）：字段级 F1 ≥ 0.85；若为 Mock 模式结果，不得作为验收依据")

    report = {
        "generatedAt": datetime.now().isoformat(timespec="seconds"),
        "aiBase": args.ai,
        "mockWarning": "若 ai-service 运行在 Mock 模式，本报告仅验证管道，不代表真实模型能力",
        "sampleCount": len(gold_files),
        "failures": failures,
        "macroF1": round(macro_f1, 4),
        "microF1": round(micro_f1, 4),
        "perField": summary,
        "details": details,
    }
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    report_path = out_dir / f"extract-eval-{stamp}.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n报告已写入：{report_path}")

    if failures == len(gold_files):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
