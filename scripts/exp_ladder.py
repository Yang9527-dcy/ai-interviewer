#!/usr/bin/env python
"""E2 评分增强阶梯实验（L0→L4）。**这是本课题的核心实验。**

一句话：在同一批作答上，逐级打开评分增强项，看 ICC 与 MAE 怎么变。

档位（与 ai-service 的 tier 参数一一对应）：
    L0 纯 rubric 直接打分
    L1 + 两阶段（要点抽取）与证据强制
    L2 + 边界 Few-shot
    L3 + 多次采样取中位
    L4 + 分数校准（需 CALIBRATION_PATH 指向已拟合校准器）

**纪律**（三令五申，因为这是最容易做假的地方）：
1. 校准器必须用**另一批**数据拟合。同一批数据拟合再测试，ICC 会被虚高；
2. 每个档位都要记录分数分布标准差，< 0.6 说明评分坍缩，这组数字作废；
3. 无论结果好坏都如实报告——某档没提升就写"无显著收益"。

用法：
    python scripts/exp_ladder.py
    python scripts/exp_ladder.py --tiers L0,L1,L2,L3 --limit 20
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from statistics import mean, pstdev

sys.path.insert(0, str(Path(__file__).resolve().parent))
from stats import summarize  # noqa: E402

DIMENSIONS = ("knowledge", "logic", "fit", "expression")
DEFAULT_TOKEN = "dev-internal-token"
ALL_TIERS = ("L0", "L1", "L2", "L3", "L4")


def post_json(url: str, payload: dict, token: str, timeout: int = 180) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Internal-Token": token},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        return json.loads(response.read().decode("utf-8"))


def load_cases(path: Path, limit: int | None) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    cases = data.get("cases") if isinstance(data, dict) else data
    if not isinstance(cases, list) or not cases:
        raise SystemExit(f"[FAIL] {path} 里没有 cases")
    return cases[:limit] if limit else cases


def main() -> int:
    parser = argparse.ArgumentParser(description="E2 评分增强阶梯实验")
    parser.add_argument("--labels", default="dataset/experts/labels.json", help="专家评分标注")
    parser.add_argument("--ai", default="http://localhost:8000")
    parser.add_argument("--token", default=DEFAULT_TOKEN)
    parser.add_argument("--out", default="dataset/reports")
    parser.add_argument("--tiers", default=",".join(ALL_TIERS))
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()

    repo = Path(__file__).resolve().parent.parent
    labels_path = repo / args.labels
    if not labels_path.exists():
        print(f"[FAIL] 标注文件不存在：{labels_path}")
        print("       格式见 dataset/README.md 的「专家评分标注」一节")
        return 2

    cases = load_cases(labels_path, args.limit)
    tiers = [tier.strip().upper() for tier in args.tiers.split(",") if tier.strip()]
    print(f"样本 {len(cases)} 条，档位 {tiers}\n")

    report: dict = {
        "generatedAt": datetime.now().isoformat(timespec="seconds"),
        "labels": str(args.labels),
        "sampleCount": len(cases),
        "tiers": {},
        "warning": "校准器必须用独立数据拟合；否则 L4 结果不可信",
    }

    for tier in tiers:
        print(f"=== {tier} ===")
        per_dim_system: dict[str, list[float]] = {dim: [] for dim in DIMENSIONS}
        per_dim_expert: dict[str, list[float]] = {dim: [] for dim in DIMENSIONS}
        all_scores: list[float] = []
        failures = 0
        started = time.perf_counter()

        for case in cases:
            expert = case.get("expert") or {}
            payload = {
                "questionId": str(case.get("id") or ""),
                "question": case.get("question") or "",
                "answer": case.get("answer") or "",
                "keyPoints": case.get("keyPoints") or [],
                "sampleTimes": 1,
                "tier": tier,
            }
            try:
                body = post_json(f"{args.ai.rstrip('/')}/ai/v1/score", payload, args.token)
                if body.get("code") != 0:
                    raise RuntimeError(body.get("message"))
                data = body.get("data") or {}
                dims = data.get("dimensions") or {}
                for dim in DIMENSIONS:
                    value = (dims.get(dim) or {}).get("score")
                    if value is None or expert.get(dim) is None:
                        continue
                    per_dim_system[dim].append(float(value))
                    per_dim_expert[dim].append(float(expert[dim]))
                    all_scores.append(float(value))
            except (RuntimeError, urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                failures += 1
                print(f"  [FAIL] {case.get('id')}: {exc}")

        elapsed = round(time.perf_counter() - started, 1)
        tier_report: dict = {"failures": failures, "elapsedSec": elapsed, "dimensions": {}}

        pooled_pred: list[float] = []
        pooled_gold: list[float] = []
        for dim in DIMENSIONS:
            if len(per_dim_system[dim]) < 3:
                tier_report["dimensions"][dim] = {"note": "样本不足，未计算"}
                continue
            metrics = summarize(per_dim_system[dim], per_dim_expert[dim])
            tier_report["dimensions"][dim] = metrics
            pooled_pred.extend(per_dim_system[dim])
            pooled_gold.extend(per_dim_expert[dim])

        if pooled_pred:
            tier_report["pooled"] = summarize(pooled_pred, pooled_gold)
        if all_scores:
            tier_report["scoreStddev"] = round(pstdev(all_scores), 4) if len(all_scores) > 1 else 0.0
            tier_report["collapsed"] = tier_report["scoreStddev"] < 0.6
            tier_report["meanScore"] = round(mean(all_scores), 3)

        report["tiers"][tier] = tier_report
        pooled = tier_report.get("pooled") or {}
        print(
            "  pooled: ICC=%.3f MAE=%.3f QWK=%.3f ±1=%.2f  标准差=%.2f 耗时=%.1fs 失败=%d"
            % (
                pooled.get("icc2k", 0.0),
                pooled.get("mae", 0.0),
                pooled.get("qwk", 0.0),
                pooled.get("withinOne", 0.0),
                tier_report.get("scoreStddev", 0.0),
                elapsed,
                failures,
            )
        )
        if tier_report.get("collapsed"):
            print("  [WARN] 分数分布标准差 < 0.6，疑似评分坍缩，该档数据不可用")
        print()

    out_dir = repo / args.out
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = out_dir / f"e2-ladder-{stamp}.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=== 汇总 ===")
    print(f"{'档位':<6}{'ICC':>8}{'MAE':>8}{'QWK':>8}{'±1':>8}")
    for tier, data in report["tiers"].items():
        pooled = data.get("pooled") or {}
        print(
            f"{tier:<6}{pooled.get('icc2k', 0):>8.3f}{pooled.get('mae', 0):>8.3f}"
            f"{pooled.get('qwk', 0):>8.3f}{pooled.get('withinOne', 0):>8.2f}"
        )
    print(f"\n报告已写入：{out_path}")
    print("判据（PRD G2）：ICC(2,k) ≥ 0.70、MAE ≤ 1.0；标准差 ≥ 0.6")
    return 0


if __name__ == "__main__":
    sys.exit(main())
