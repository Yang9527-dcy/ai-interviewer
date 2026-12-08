#!/usr/bin/env python
"""E1 RAG 开 / 关对比实验（FR-11 验收）。

机械部分脚本做，判断部分留给人：
1. 同一岗位、同一主题，分别在有/无知识依据下生成题库（这就是 E1 的控制变量）；
2. 输出两组题目、与知识库的术语覆盖率、以及**专家评分表 CSV**；
3. 知识正确性提升与专家认可率的结论由专家打分得出——**脚本不替专家下结论**。

为什么不让模型自评：让出题的模型给自己出的题打"知识正确性"分，几乎必然高分，
这个数字写进论文会被直接质疑。

用法：
    python scripts/exp_rag.py --cases dataset/rag/cases.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

DEFAULT_TOKEN = "dev-internal-token"


def post_json(url: str, payload: dict, token: str, timeout: int = 240) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Internal-Token": token},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        return json.loads(response.read().decode("utf-8"))


def load_cases(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    cases = data.get("cases") if isinstance(data, dict) else data
    if not isinstance(cases, list) or not cases:
        raise SystemExit(f"[FAIL] {path} 里没有 cases")
    return cases


def post_multipart(url: str, payload: dict, token: str, timeout: int = 60) -> dict:
    return post_json(url, payload, token, timeout)


def term_coverage(stems: list[str], knowledge: str) -> float:
    """题目与知识库的术语重合度：只作辅助信号，不能替代专家判断。"""
    terms = {token.lower() for token in re.findall(r"[A-Za-z][A-Za-z0-9+#.]{2,}", knowledge)}
    if not terms:
        return 0.0
    text = " ".join(stems).lower()
    hit = sum(1 for term in terms if term in text)
    return round(hit / len(terms), 4)


def main() -> int:
    parser = argparse.ArgumentParser(description="E1 RAG 开/关对比实验")
    parser.add_argument("--cases", default="dataset/rag/cases.json")
    parser.add_argument("--ai", default="http://localhost:8000")
    parser.add_argument("--token", default=DEFAULT_TOKEN)
    parser.add_argument("--out", default="dataset/reports")
    parser.add_argument("--question-count", type=int, default=6)
    args = parser.parse_args()

    repo = Path(__file__).resolve().parent.parent
    cases_path = repo / args.cases
    if not cases_path.exists():
        print(f"[FAIL] 案例文件不存在：{cases_path}")
        print("       格式见 dataset/README.md 的「RAG 对比案例」一节")
        return 2

    cases = load_cases(cases_path)
    out_dir = repo / args.out
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")

    results = []
    rating_rows = ["case_id,config,question_no,stem,knowledge_correct_1to5,professional_1to5,note"]

    for case in cases:
        case_id = case.get("id") or "case"
        job = case.get("jobProfile") or {}
        resume = case.get("resume") or {}
        knowledge = case.get("knowledgeText") or ""

        # 先把知识落进知识库（幂等：同 doc_id 覆盖写）
        context = ""
        if knowledge:
            try:
                index_body = post_multipart(
                    f"{args.ai.rstrip('/')}/ai/v1/kb/index",
                    {
                        "docId": case.get("docId") or abs(hash(case_id)) % 100000,
                        "jobId": case.get("jobId") or abs(hash(case_id)) % 100000,
                        "rawText": knowledge,
                        "docTitle": case.get("title") or case_id,
                    },
                    args.token,
                )
                if index_body.get("code") != 0:
                    print(f"  [WARN] {case_id} 知识索引失败：{index_body.get('message')}")
                else:
                    search_body = post_json(
                        f"{args.ai.rstrip('/')}/ai/v1/kb/search",
                        {
                            "query": f"{job.get('jobName', '')} {knowledge[:20]}".strip(),
                            "jobId": case.get("jobId") or abs(hash(case_id)) % 100000,
                            "topK": 4,
                        },
                        args.token,
                    )
                    if search_body.get("code") == 0:
                        context = (search_body.get("data") or {}).get("context") or ""
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                print(f"  [WARN] {case_id} 知识库不可用：{exc}")

        for config, knowledge_context in (("rag_off", ""), ("rag_on", context)):
            payload = {
                "jobProfile": job,
                "resume": resume,
                "scene": case.get("scene") or "screening",
                "questionCount": args.question_count,
                "knowledgeContext": knowledge_context,
            }
            try:
                body = post_json(f"{args.ai.rstrip('/')}/ai/v1/question/generate", payload, args.token)
                if body.get("code") != 0:
                    raise RuntimeError(body.get("message"))
                data = body.get("data") or {}
            except (RuntimeError, urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                print(f"  [FAIL] {case_id}/{config}: {exc}")
                results.append({"caseId": case_id, "config": config, "error": str(exc)})
                continue

            questions = data.get("questions") or []
            stems = [q.get("stem") or "" for q in questions]
            coverage = term_coverage(stems, knowledge) if knowledge else 0.0
            results.append(
                {
                    "caseId": case_id,
                    "config": config,
                    "knowledgeChars": len(knowledge_context),
                    "questionCount": len(questions),
                    "duplicateRate": data.get("duplicateRate"),
                    "distribution": data.get("distribution"),
                    "termCoverage": coverage,
                    "questions": questions,
                }
            )
            for index, stem in enumerate(stems, start=1):
                rating_rows.append(f'{case_id},{config},{index},"{stem.replace(chr(34), chr(39))}",,,')
            print(f"  {case_id}/{config}: 题目 {len(questions)} 道，术语覆盖 {coverage:.2%}")

    report = {
        "generatedAt": datetime.now().isoformat(timespec="seconds"),
        "sampleCount": len(cases),
        "note": "本报告只含机械对比与待评表；知识正确性提升与专家认可率须由专家打分得出",
        "results": results,
    }
    report_path = out_dir / f"e1-rag-{stamp}.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    rating_path = out_dir / f"e1-rating-sheet-{stamp}.csv"
    rating_path.write_text("\n".join(rating_rows), encoding="utf-8")

    print(f"\n对比结果：{report_path}")
    print(f"专家评分表：{rating_path}")
    print("判据（FR-11）：知识正确性提升 ≥ 0.3 分，或专家认可率提升 ≥ 15%")
    print("注意：专家评分表必须由人填，且填写时**不知道**哪组开了 RAG（双盲）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
