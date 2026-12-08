#!/usr/bin/env python
"""E3 / T3-10 追问判定一致率实验（FR-07 验收）。

做法：给一批**人工标注过"该不该追问"**的作答样本，跑系统判定，算一致率。
这不是"模型自评"，而是与人判断对齐——PRD 的验收口径就是"与人工判断一致率 ≥ 75%"。

关键纪律：
- 样本要覆盖四类情形（该追问 / 不该追问 / 边界 / 跑题），否则一致率会被多数类拉高；
- 不一致的样本必须原样输出，便于逐条分析原因，而不是只报一个百分比。

用法：
    python scripts/exp_followup.py --samples dataset/answers/followup.json
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path

DEFAULT_TOKEN = "dev-internal-token"


def post_json(url: str, payload: dict, token: str, timeout: int = 120) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Internal-Token": token},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        return json.loads(response.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="追问判定一致率实验")
    parser.add_argument("--samples", default="dataset/answers/followup.json")
    parser.add_argument("--ai", default="http://localhost:8000")
    parser.add_argument("--token", default=DEFAULT_TOKEN)
    parser.add_argument("--out", default="dataset/reports")
    args = parser.parse_args()

    repo = Path(__file__).resolve().parent.parent
    samples_path = repo / args.samples
    if not samples_path.exists():
        print(f"[FAIL] 样本文件不存在：{samples_path}")
        print("       格式见 dataset/README.md 的「追问标注」一节")
        return 2

    payload = json.loads(samples_path.read_text(encoding="utf-8"))
    cases = payload.get("cases") if isinstance(payload, dict) else payload
    if not isinstance(cases, list) or not cases:
        raise SystemExit("[FAIL] 样本为空")

    rows = []
    agree = 0
    usable = 0
    tp = fp = fn = tn = 0
    type_agree = 0
    type_total = 0
    mismatches = []

    for case in cases:
        body = {
            "questionId": case.get("id") or "",
            "questionStem": case.get("question") or "",
            "competency": case.get("competency") or "",
            "answer": case.get("answer") or "",
            "keyPoints": case.get("keyPoints") or [],
            "followupDepth": int(case.get("followupDepth") or 0),
            "askedFollowups": case.get("askedFollowups") or [],
            "previousTypes": case.get("previousTypes") or [],
        }
        try:
            response = post_json(f"{args.ai.rstrip('/')}/ai/v1/interview/followup", body, args.token)
            if response.get("code") != 0:
                raise RuntimeError(response.get("message"))
            data = response.get("data") or {}
        except (RuntimeError, urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            print(f"  [FAIL] {case.get('id')}: {exc}")
            continue

        system_flag = bool(data.get("shouldFollowup"))
        human_flag = bool(case.get("humanShouldFollowup"))
        system_type = data.get("type")
        human_type = case.get("humanType")

        usable += 1
        if system_flag == human_flag:
            agree += 1
        else:
            mismatches.append(
                {
                    "id": case.get("id"),
                    "humanShouldFollowup": human_flag,
                    "systemShouldFollowup": system_flag,
                    "humanType": human_type,
                    "systemType": system_type,
                    "signals": data.get("signals"),
                    "forcedStop": data.get("forcedStop"),
                    "answerPreview": (case.get("answer") or "")[:80],
                }
            )

        if human_flag and system_flag:
            tp += 1
        elif not human_flag and system_flag:
            fp += 1
        elif human_flag and not system_flag:
            fn += 1
        else:
            tn += 1

        if human_flag and system_flag and human_type:
            type_total += 1
            if system_type == human_type:
                type_agree += 1

        rows.append(
            {
                "id": case.get("id"),
                "human": human_flag,
                "system": system_flag,
                "systemType": system_type,
                "humanType": human_type,
                "quality": data.get("answerQuality"),
            }
        )

    if usable == 0:
        print("[FAIL] 没有一条样本获得有效结果，检查 ai-service 是否已启动")
        return 1

    rate = agree / usable
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    type_rate = type_agree / type_total if type_total else 0.0

    report = {
        "generatedAt": datetime.now().isoformat(timespec="seconds"),
        "sampleCount": len(cases),
        "usable": usable,
        "agreementRate": round(rate, 4),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "typeAgreement": round(type_rate, 4),
        "confusion": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
        "labelDistribution": dict(Counter("should" if c.get("humanShouldFollowup") else "should_not" for c in cases)),
        "mismatches": mismatches,
        "rows": rows,
    }

    out_dir = repo / args.out
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = out_dir / f"e3-followup-{stamp}.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n样本 {usable}/{len(cases)} 条有效")
    print(f"一致率 = {rate:.2%}  精确率 = {precision:.2%}  召回率 = {recall:.2%}")
    print(f"追问类型一致率 = {type_rate:.2%}（{type_agree}/{type_total}）")
    print(f"混淆矩阵 TP={tp} FP={fp} FN={fn} TN={tn}")
    if mismatches:
        print(f"\n不一致样本 {len(mismatches)} 条（前 5 条）：")
        for item in mismatches[:5]:
            print(
                f"  - {item['id']}: 人工={'该问' if item['humanShouldFollowup'] else '不该问'}"
                f" 系统={'该问' if item['systemShouldFollowup'] else '不该问'}"
                f" 系统类型={item['systemType']} 信号={item['signals']}"
            )
    print(f"\n报告已写入：{out_path}")
    print("判据（FR-07）：与人工判断一致率 ≥ 75%；重复追问率 = 0")
    return 0


if __name__ == "__main__":
    sys.exit(main())
