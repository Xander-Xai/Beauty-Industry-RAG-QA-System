#!/usr/bin/env python3
"""Generate the human review workpackage for the graph evaluation set.

The evaluation set is mechanically derived from the approved corpus, so the
labels are checkable — but *derivation is not review*. This script produces
the worksheet a reviewer has to work through, plus the CSV signature table.

Nothing here approves anything: every row keeps ``PENDING_HUMAN_REVIEW`` and
leaves the reviewer fields empty. The reviewer fills them in.

Usage::

    python3 scripts/eval/build_graph_review_workpackage.py \
        --dataset tests/evaluation/graph_eval/graph_eval_v1.jsonl \
        --output-dir tests/evaluation/graph_eval
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

REVIEW_FIELDS = [
    "sample_id",
    "category",
    "question",
    "expected",
    "evidence",
    "derivation",
    "review_decision",
    "reviewer",
    "reviewed_at",
    "expected_corrected",
    "notes",
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 scripts/eval/build_graph_review_workpackage.py",
        description="Build the human review worksheet for the graph evaluation set.",
    )
    parser.add_argument("--dataset", default="tests/evaluation/graph_eval/graph_eval_v1.jsonl")
    parser.add_argument("--output-dir", default="tests/evaluation/graph_eval")
    args = parser.parse_args(argv)

    dataset = Path(args.dataset)
    rows = [json.loads(line) for line in dataset.read_text(encoding="utf-8").splitlines() if line.strip()]
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    workpackage = []
    for row in rows:
        workpackage.append(
            {
                "sample_id": row["sample_id"],
                "category": row["category"],
                "question": row["question"],
                "expected": row["expected"],
                "evidence": row["evidence"],
                "derivation": row["derivation"],
                "review_status": row.get("review_status", "PENDING_HUMAN_REVIEW"),
                "review_decision": "",
                "reviewer": "",
                "reviewed_at": "",
                "expected_corrected": "",
                "notes": row.get("notes", ""),
                "checklist": [
                    "evidence.content_hash 与 corpus/real_v1 中对应文件一致",
                    "expected 指向的实体/条款确实存在于语料中",
                    "问题文本不泄露答案线索之外的信息",
                    "规则类用例的数值与条款来自已审批来源，未被改写",
                    "SYNTHETIC_FIXTURE 用例未被当作业务质量证据",
                ],
            }
        )

    workpackage_path = output_dir / "review_workpackage.jsonl"
    with workpackage_path.open("w", encoding="utf-8") as handle:
        for item in workpackage:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")

    template_path = output_dir / "REVIEW_TEMPLATE.csv"
    with template_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=REVIEW_FIELDS)
        writer.writeheader()
        for item in workpackage:
            writer.writerow(
                {
                    "sample_id": item["sample_id"],
                    "category": item["category"],
                    "question": item["question"],
                    "expected": json.dumps(item["expected"], ensure_ascii=False),
                    "evidence": json.dumps(item["evidence"], ensure_ascii=False),
                    "derivation": item["derivation"],
                    "review_decision": "",
                    "reviewer": "",
                    "reviewed_at": "",
                    "expected_corrected": "",
                    "notes": item["notes"],
                }
            )

    print(
        json.dumps(
            {
                "dataset": str(dataset),
                "workpackage": str(workpackage_path),
                "template": str(template_path),
                "rows": len(workpackage),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
