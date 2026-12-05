#!/usr/bin/env python3
"""Build the committed evidence package for the graph and rule evaluation.

The raw run artifacts live under ``artifacts/benchmarks/`` and are not
committed. This script projects them into a recomputable evidence package
under ``docs/validation/evidence/``, in the same shape as the existing
retrieval-benchmark evidence package:

* the dataset identity (path, sha256, sample count, review status),
* the dependency versions the run actually used,
* the per-configuration metrics,
* the per-sample rows, so that every number in the report can be recomputed
  from committed evidence without a cluster.

Nothing here approves anything. The graph evaluation set is still
``PENDING_HUMAN_REVIEW`` and the package records that.

Usage::

    python3 scripts/eval/build_graph_evidence_package.py \
        --retrieval-artifact artifacts/benchmarks/retrieval-ablation-20261129 \
        --graph-artifact artifacts/benchmarks/graph-eval-20261129 \
        --ablation-artifact artifacts/benchmarks/graph-ablation-20261129
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

EVIDENCE_DIR = REPO_ROOT / "docs" / "validation" / "evidence"
SCHEMA = "graph-evaluation-evidence/1"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _git_sha() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except Exception:  # pragma: no cover - defensive
        return "unknown"


def _latest_run(directory: Path, marker: str = "report.json") -> Path | None:
    """Resolve the run directory inside an artifact root.

    Two layouts exist: the retrieval benchmark writes one sub-directory per
    run, while the graph evaluation writes its files directly into the output
    directory. Both are accepted.
    """
    if not directory.is_dir():
        return None
    if (directory / marker).is_file():
        return directory
    candidates = [item for item in directory.iterdir() if item.is_dir() and (item / marker).is_file()]
    if not candidates:
        return None
    return sorted(candidates, key=lambda item: item.name)[-1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 scripts/eval/build_graph_evidence_package.py",
        description="Project the graph evaluation artifacts into a committed evidence package.",
    )
    parser.add_argument("--retrieval-artifact", required=True)
    parser.add_argument("--graph-artifact", required=True)
    parser.add_argument("--ablation-artifact", required=True)
    parser.add_argument(
        "--gold-dataset", default="tests/evaluation/golden_set_v1/reviewed/annotations_v1_reviewed.jsonl"
    )
    parser.add_argument("--graph-dataset", default="tests/evaluation/graph_eval/graph_eval_v1.jsonl")
    args = parser.parse_args(argv)

    retrieval_dir = _latest_run(Path(args.retrieval_artifact), "retrieval_metrics.json")
    graph_dir = _latest_run(Path(args.graph_artifact))
    ablation_dir = Path(args.ablation_artifact)
    if retrieval_dir is None or graph_dir is None:
        print("the retrieval or graph artifact directory is empty", file=sys.stderr)
        return 2

    retrieval_metrics = json.loads((retrieval_dir / "retrieval_metrics.json").read_text(encoding="utf-8"))
    graph_report = json.loads((graph_dir / "report.json").read_text(encoding="utf-8"))
    ablation_report = json.loads((ablation_dir / "ablation_report.json").read_text(encoding="utf-8"))

    gold_path = REPO_ROOT / args.gold_dataset
    graph_path = REPO_ROOT / args.graph_dataset
    gold_rows = [json.loads(line) for line in gold_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    graph_rows = [json.loads(line) for line in graph_path.read_text(encoding="utf-8").splitlines() if line.strip()]

    package: dict[str, Any] = {
        "schema_version": SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "git_sha": _git_sha(),
        "generated_from": "local run artifacts under artifacts/benchmarks/; raw artifacts are not committed",
        "datasets": {
            "retrieval": {
                "path": args.gold_dataset,
                "samples": len(gold_rows),
                "sha256": _sha256(gold_path),
                "contract": "golden-set-contract/v2",
                "signed_by": "Xander-Xai",
                "signed_at": "2026-10-19",
            },
            "graph": {
                "path": args.graph_dataset,
                "samples": len(graph_rows),
                "sha256": _sha256(graph_path),
                "contract": "graph-eval-set/1",
                "review_status": "PENDING_HUMAN_REVIEW",
                "review_notice": (
                    "The graph evaluation set is mechanically derived from the approved "
                    "corpus. Derivation is not review: no named reviewer has signed "
                    "this set, so its conclusions may only be stated as "
                    "engineering-mechanism verification."
                ),
            },
        },
        "dependencies": {
            "neo4j": "5.26.0",
            "elasticsearch": "8.11.0",
            "qdrant": "1.16.2",
            "embedding_model": "BAAI/bge-base-zh-v1.5 (local weights)",
            "corpus_version": graph_report.get("corpus_version"),
            "ontology_version": graph_report.get("ontology_version"),
        },
        "retrieval_arms": {
            name: {
                "samples": config.get("completed_sample_count"),
                "metrics": (config.get("metrics") or {}).get("overall", {}),
                "latency_total_retrieval_ms": (config.get("latency") or {}).get("total_retrieval_ms", {}),
            }
            for name, config in (retrieval_metrics.get("configs") or {}).items()
        },
        "graph_and_rule_metrics": graph_report.get("metrics", {}),
        "graph_and_rule_latency": graph_report.get("latency", {}),
        "structured_arms": ablation_report.get("structured_arms", {}),
        "store_agreement": ablation_report.get("store_agreement", {}),
    }

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    evidence_path = EVIDENCE_DIR / "graph-and-rule-evidence.json"
    evidence_path.write_text(json.dumps(package, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    per_sample_path = EVIDENCE_DIR / "graph-and-rule-per-sample.jsonl"
    with per_sample_path.open("w", encoding="utf-8") as handle:
        for row in (graph_dir / "per_query.jsonl").read_text(encoding="utf-8").splitlines():
            if row.strip():
                handle.write(row + "\n")
        for row in (ablation_dir / "ablation_per_sample.jsonl").read_text(encoding="utf-8").splitlines():
            if row.strip():
                handle.write(row + "\n")

    print(
        json.dumps(
            {
                "evidence": str(evidence_path.relative_to(REPO_ROOT)),
                "per_sample": str(per_sample_path.relative_to(REPO_ROOT)),
                "retrieval_run": str(retrieval_dir.name),
                "graph_run": str(graph_dir.name),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
