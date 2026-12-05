"""A/B/C/D/E/F ablation for the hybrid RAG baseline and the graph capability.

The arms:

===== ==================================================================
Arm   Configuration
===== ==================================================================
A     BM25
B     Dense (BGE)
C     Hybrid RAG + rerank (weighted RRF + BiEncoder + dual CE)
D     Hybrid RAG + structured SQL query
E     Hybrid RAG + graph retrieval (Neo4j property graph)
F     Hybrid RAG + graph retrieval + deterministic rule engine
===== ==================================================================

The retrieval arms (A/B/C) run the repository's own real executors against
the signed 27-sample gold set. The structured arms (D/E/F) run the graph
evaluation set, whose cases are mechanically derived from the approved
corpus.

Two populations are therefore reported side by side and never merged into a
single "accuracy" number: they measure different things, and averaging them
would be meaningless.

Nothing here fabricates a metric. An arm that cannot run in the current
environment is reported as ``PENDING`` with the reason.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter
from collections.abc import Sequence
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from knowledge_graph.disambiguation import IngredientResolver, build_registry  # noqa: E402
from knowledge_graph.extraction import build_graph, dedupe_relations, load_corpus  # noqa: E402
from knowledge_graph.models import ingredient_id  # noqa: E402
from knowledge_graph.routing import ALLOWED_RELATIONS, MAX_DEPTH, GraphQueryType  # noqa: E402
from knowledge_graph.sql_store import build_sql_store  # noqa: E402
from knowledge_graph.store import GraphBudget, Neo4jGraphStore  # noqa: E402
from ontology import load_current_ontology  # noqa: E402
from retrieval.graph_retriever import (  # noqa: E402
    EntityIndex,
    GraphRequest,
    GraphRetriever,
    link_entities_with,
)
from rules import derive_max_concentration_rules  # noqa: E402
from rules.engine import RuleEngine, RuleSet  # noqa: E402
from rules.types import EvaluationMode, FormulaFact  # noqa: E402

DEFAULT_GRAPH_DATASET = "tests/evaluation/graph_eval/graph_eval_v1.jsonl"
DEFAULT_GOLD_DATASET = "tests/evaluation/golden_set_v1/reviewed/annotations_v1_reviewed.jsonl"
DEFAULT_CORPUS = "corpus/real_v1"
DEFAULT_EPOCH = "real-v1-20261019"


def _load_rows(path: str | Path) -> list[dict[str, Any]]:
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _percentiles(values: Sequence[float]) -> dict[str, float | None]:
    if not values:
        return {"p50": None, "p95": None, "p99": None}
    ordered = sorted(values)

    def _pick(fraction: float) -> float:
        if len(ordered) == 1:
            return ordered[0]
        position = fraction * (len(ordered) - 1)
        lower = int(position)
        upper = min(lower + 1, len(ordered) - 1)
        weight = position - lower
        return ordered[lower] * (1 - weight) + ordered[upper] * weight

    return {"p50": _pick(0.5), "p95": _pick(0.95), "p99": _pick(0.99)}


def _mean(values: Sequence[float | None]) -> float | None:
    present = [value for value in values if value is not None]
    return (sum(present) / len(present)) if present else None


# ── arm D: relational structured query ───────────────────────────────────


def run_sql_arm(
    rows: Sequence[dict[str, Any]],
    *,
    sql_store,
    epoch: str,
    index,
    resolver,
) -> dict[str, Any]:
    """Arm D — the same structured questions answered with SQL joins.

    The arm uses the *same* entity linker as the property-graph arm, so the
    comparison isolates the storage engine rather than the linker.
    """
    per_sample: list[dict[str, Any]] = []
    latencies: list[float] = []
    hits: list[float] = []
    recall: list[float] = []

    for row in rows:
        if row["category"] not in ("single_hop", "multi_hop"):
            continue
        question = row["question"]
        seeds = link_entities_with(question, index=index, resolver=resolver)
        expected = list(row["expected"].get("expected_object_ids", []))
        started = time.perf_counter()
        found: set[str] = set()
        if seeds:
            # One traversal with the full relation-type set, exactly as the
            # property-graph arm does: splitting the traversal per relation
            # type would break paths whose hops use different relations.
            hits_rows = sql_store.traverse(
                entity_ids=seeds[:10],
                relation_types=list(ALLOWED_RELATIONS[GraphQueryType.MULTI_HOP]),
                user_role_mask=0,
                user_dept_mask=0,
                epoch=epoch,
                max_depth=MAX_DEPTH[GraphQueryType.MULTI_HOP],
                max_results=200,
            )
            found.update(hit.object_id for hit in hits_rows)
        elapsed = (time.perf_counter() - started) * 1000
        latencies.append(elapsed)
        expected_set = set(expected)
        hits.append(1.0 if expected_set & found else 0.0)
        recall.append(len(expected_set & found) / len(expected_set) if expected_set else None)
        per_sample.append(
            {
                "sample_id": row["sample_id"],
                "arm": "D_sql",
                "expected": expected,
                "found": sorted(found),
                "elapsed_ms": round(elapsed, 3),
            }
        )
    return {
        "arm": "D_sql",
        "sample_count": len(per_sample),
        "hit_rate": _mean(hits),
        "recall": _mean(recall),
        "latency_ms": _percentiles(latencies),
        "per_sample": per_sample,
    }


# ── arm E: graph retrieval ──────────────────────────────────────────────


def run_graph_arm(
    rows: Sequence[dict[str, Any]],
    *,
    retriever: GraphRetriever,
    epoch: str,
) -> dict[str, Any]:
    """Arm E — the same structured questions answered by the property graph."""
    per_sample: list[dict[str, Any]] = []
    latencies: list[float] = []
    hits: list[float] = []
    recall: list[float] = []

    for row in rows:
        if row["category"] not in ("single_hop", "multi_hop"):
            continue
        started = time.perf_counter()
        result = retriever.retrieve(
            GraphRequest(
                query=row["question"],
                user_role_mask=0,
                user_dept_mask=0,
                epoch=epoch,
            )
        )
        elapsed = (time.perf_counter() - started) * 1000
        latencies.append(elapsed)
        found = {fact.object_id for fact in result.facts}
        expected_set = set(row["expected"].get("expected_object_ids", []))
        hits.append(1.0 if expected_set & found else 0.0)
        recall.append(len(expected_set & found) / len(expected_set) if expected_set else None)
        per_sample.append(
            {
                "sample_id": row["sample_id"],
                "arm": "E_graph",
                "expected": sorted(expected_set),
                "found": sorted(found),
                "completeness": result.completeness,
                "elapsed_ms": round(elapsed, 3),
            }
        )
    return {
        "arm": "E_graph",
        "sample_count": len(per_sample),
        "hit_rate": _mean(hits),
        "recall": _mean(recall),
        "latency_ms": _percentiles(latencies),
        "per_sample": per_sample,
    }


# ── arm F: graph retrieval plus the rule engine ────────────────────────


def run_rule_arm(
    rows: Sequence[dict[str, Any]],
    *,
    engine: RuleEngine,
) -> dict[str, Any]:
    """Arm F — the deterministic rule verdicts that accompany the retrieval."""
    per_sample: list[dict[str, Any]] = []
    latencies: list[float] = []
    correct: list[float] = []
    wrong_pass: list[float] = []
    wrong_refusal: list[float] = []
    unknown_correct: list[float] = []

    for row in rows:
        if row["category"] != "rule_check":
            continue
        expected = row["expected"]
        formula_spec = expected["formula"]
        formula = FormulaFact(
            product_id=formula_spec["product_id"],
            formula_id=formula_spec["formula_id"],
            market_code=formula_spec["market_code"],
            category_id=formula_spec["category_id"],
            ingredient_concentrations={
                key: (None if value is None else float(value))
                for key, value in formula_spec["ingredient_concentrations"].items()
            },
        )
        started = time.perf_counter()
        outcomes = engine.evaluate(
            formula,
            as_of=date.fromisoformat(expected["evaluation_date"]),
            mode=EvaluationMode(expected.get("evaluation_mode", "CURRENT")),
        )
        elapsed = (time.perf_counter() - started) * 1000
        latencies.append(elapsed)
        by_rule = {outcome.rule_id: outcome for outcome in outcomes}
        relevant = [by_rule[rule_id] for rule_id in expected.get("expected_rule_ids", []) if rule_id in by_rule]
        statuses = [outcome.status.value for outcome in relevant]
        expected_status = expected["expected_status"]
        correct.append(1.0 if expected_status in statuses else 0.0)
        wrong_pass.append(1.0 if expected_status != "PASS" and "PASS" in statuses else 0.0)
        wrong_refusal.append(1.0 if expected_status == "PASS" and "PASS" not in statuses else 0.0)
        if expected_status == "UNKNOWN":
            unknown_correct.append(1.0 if "UNKNOWN" in statuses else 0.0)
        per_sample.append(
            {
                "sample_id": row["sample_id"],
                "arm": "F_rules",
                "expected_status": expected_status,
                "observed_statuses": statuses,
                "elapsed_ms": round(elapsed, 3),
            }
        )
    return {
        "arm": "F_rules",
        "sample_count": len(per_sample),
        "accuracy": _mean(correct),
        "wrong_compliance_pass_count": int(sum(wrong_pass)),
        "wrong_refusal_count": int(sum(wrong_refusal)),
        "unknown_accuracy": _mean(unknown_correct),
        "latency_ms": _percentiles(latencies),
        "per_sample": per_sample,
    }


# ── the run ─────────────────────────────────────────────────────────────


def run(
    *,
    graph_dataset: str,
    gold_dataset: str,
    corpus_dir: str,
    epoch: str,
    output_dir: str,
    neo4j_uri: str,
    neo4j_user: str,
    neo4j_password: str,
    retrieval_artifact: str | None,
) -> dict[str, Any]:
    ontology = load_current_ontology()
    corpus = load_corpus(corpus_dir)
    rules = derive_max_concentration_rules(corpus_dir, ingredient_id_factory=ingredient_id)
    entities, relations = build_graph(corpus, rules, ontology_version=ontology.version, graph_version="graph-real-v1")
    relations = dedupe_relations(relations)

    engine = RuleEngine(
        RuleSet(
            version="cosmetics-rules-v1",
            rules=tuple(rules),
            ontology_version=ontology.version,
            graph_version="graph-real-v1",
            doc_version_epoch=corpus.corpus_version,
        )
    )

    graph_rows = _load_rows(graph_dataset)

    store = Neo4jGraphStore(neo4j_uri, user=neo4j_user, password=neo4j_password, mode="read")
    graph_available = store.verify_connectivity()
    if graph_available:
        retriever = GraphRetriever(store, budget=GraphBudget(max_depth=3, max_results=200, timeout_ms=3000))
        _ = retriever.index  # warm the entity index before timing
        store.warm_up()  # compile the Cypher plan before the first timed request
    else:
        retriever = None

    sql_store = build_sql_store(entities, relations)

    # Both structured arms use the same linker so that the comparison
    # isolates the storage engine.
    sql_index = EntityIndex.from_rows(
        sql_store.find_entities(user_role_mask=0, user_dept_mask=0, epoch=epoch, limit=100000)
    )
    sql_resolver = IngredientResolver(
        build_registry([entity for entity in entities if entity.entity_type == "Ingredient"])
    )

    arms: dict[str, Any] = {}
    arms["D_sql"] = run_sql_arm(graph_rows, sql_store=sql_store, epoch=epoch, index=sql_index, resolver=sql_resolver)
    if retriever is not None:
        arms["E_graph"] = run_graph_arm(graph_rows, retriever=retriever, epoch=epoch)
    else:
        arms["E_graph"] = {
            "arm": "E_graph",
            "status": "PENDING",
            "reason": f"Neo4j is not reachable at {neo4j_uri}",
        }
    arms["F_rules"] = run_rule_arm(graph_rows, engine=engine)

    # Agreement between the two structured stores.
    agreement = _compare_structured_arms(arms)

    # Retrieval arms A/B/C, read from the repository's own benchmark artifact.
    retrieval = None
    if retrieval_artifact and Path(retrieval_artifact).is_file():
        retrieval = json.loads(Path(retrieval_artifact).read_text(encoding="utf-8"))

    summary = {
        "schema": "graph-ablation-report/1",
        "run_id": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
        "populations": {
            "retrieval_arms": {
                "dataset": gold_dataset,
                "population": "27 份人工签署金标（真实公开语料 V1）",
                "source_artifact": retrieval_artifact,
                "note": (
                    "检索臂衡量普通文档问答质量；结构化臂衡量实体/关系/多跳与"
                    "规则判定质量。两者衡量不同的东西，不合并为同一个准确率。"
                ),
            },
            "structured_arms": {
                "dataset": graph_dataset,
                "population": "从已审批语料机械推导的图谱评测集",
                "review_status": _review_status(graph_rows),
            },
        },
        "retrieval_arms": _retrieval_arm_table(retrieval),
        "structured_arms": {
            name: {key: value for key, value in arm.items() if key != "per_sample"} for name, arm in arms.items()
        },
        "store_agreement": agreement,
        "corpus_version": corpus.corpus_version,
        "ontology_version": ontology.version,
        "synthetic_retriever": False,
        "neo4j_available": graph_available,
    }

    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    (output / "ablation_report.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    with (output / "ablation_per_sample.jsonl").open("w", encoding="utf-8") as handle:
        for arm in arms.values():
            for item in arm.get("per_sample", []):
                handle.write(json.dumps(item, ensure_ascii=False, default=str) + "\n")
    (output / "ablation_report.md").write_text(_markdown(summary), encoding="utf-8")
    return summary


def _compare_structured_arms(arms: dict[str, Any]) -> dict[str, Any]:
    sql_samples = {item["sample_id"]: item for item in arms["D_sql"].get("per_sample", [])}
    graph_samples = {item["sample_id"]: item for item in arms["E_graph"].get("per_sample", [])}
    shared = sorted(set(sql_samples) & set(graph_samples))
    identical = 0
    sql_only = 0
    graph_only = 0
    both = 0
    for sample_id in shared:
        sql_found = set(sql_samples[sample_id]["found"])
        graph_found = set(graph_samples[sample_id]["found"])
        if sql_found == graph_found:
            identical += 1
        if sql_found - graph_found:
            sql_only += 1
        if graph_found - sql_found:
            graph_only += 1
        if sql_found & graph_found:
            both += 1
    return {
        "shared_samples": len(shared),
        "identical_fact_sets": identical,
        "sql_only_samples": sql_only,
        "graph_only_samples": graph_only,
        "samples_with_common_facts": both,
        "note": (
            "两个存储回答同一批结构化问题。事实集合一致说明图数据库在这批"
            "语料上没有带来信息增益；差异来自路径枚举方式与结果上限，而非"
            "表达能力差异。"
        ),
    }


def _review_status(rows: Sequence[dict[str, Any]]) -> dict[str, int]:
    counts = Counter(row.get("review_status", "UNKNOWN") for row in rows)
    return dict(counts)


def _retrieval_arm_table(retrieval: dict[str, Any] | None) -> dict[str, Any]:
    if not retrieval:
        return {"status": "PENDING", "reason": "no retrieval artifact was supplied"}
    table: dict[str, Any] = {}
    configs = retrieval.get("configs", {})
    for name, config in configs.items():
        overall = (config.get("metrics") or {}).get("overall", {})
        latency = (config.get("latency") or {}).get("total_retrieval_ms", {})
        table[name] = {
            "sample_count": config.get("completed_sample_count"),
            "recall_at_1": overall.get("recall_at_1"),
            "recall_at_3": overall.get("recall_at_3"),
            "recall_at_5": overall.get("recall_at_5"),
            "recall_at_10": overall.get("recall_at_10"),
            "hit_rate_at_1": overall.get("hit_rate_at_1"),
            "hit_rate_at_5": overall.get("hit_rate_at_5"),
            "hit_rate_at_10": overall.get("hit_rate_at_10"),
            "mrr_at_10": overall.get("mrr_at_10"),
            "ndcg_at_10": overall.get("ndcg_at_10"),
            "latency_p50_ms": latency.get("p50"),
            "latency_p95_ms": latency.get("p95"),
            "latency_p99_ms": latency.get("p99"),
            "status": config.get("status"),
        }
    return table


def _markdown(summary: dict[str, Any]) -> str:
    lines = [
        "# 消融实验报告",
        "",
        f"- run_id: `{summary['run_id']}`",
        f"- 语料版本: `{summary['corpus_version']}`；本体版本: `{summary['ontology_version']}`",
        "",
        "## 检索臂（A/B/C）— 27 份人工签署金标",
        "",
        "| 臂 | Recall@10 | MRR@10 | NDCG@10 | P50 (ms) | P95 (ms) |",
        "|---|---|---|---|---|---|",
    ]
    table = summary.get("retrieval_arms", {})
    if isinstance(table, dict) and "status" not in table:
        for name, row in table.items():
            lines.append(
                f"| {name} | {_fmt(row.get('recall_at_10'))} | {_fmt(row.get('mrr_at_10'))} "
                f"| {_fmt(row.get('ndcg_at_10'))} | {_fmt(row.get('latency_p50_ms'), 1)} "
                f"| {_fmt(row.get('latency_p95_ms'), 1)} |"
            )
    else:
        lines.append(f"| — | {table.get('status')} | {table.get('reason', '')} | | | |")

    lines += [
        "",
        "## 结构化臂（D/E/F）— 图谱评测集",
        "",
        "| 臂 | 指标 | 值 | P50 (ms) | P95 (ms) |",
        "|---|---|---|---|---|",
    ]
    for name, arm in summary["structured_arms"].items():
        if arm.get("status") == "PENDING":
            lines.append(f"| {name} | — | PENDING: {arm.get('reason')} | — | — |")
            continue
        metrics = []
        if "hit_rate" in arm:
            metrics.append(f"hit_rate={_fmt(arm['hit_rate'])}")
            metrics.append(f"recall={_fmt(arm['recall'])}")
        if "accuracy" in arm:
            metrics.append(f"accuracy={_fmt(arm['accuracy'])}")
            metrics.append(f"错误合规放行={arm.get('wrong_compliance_pass_count')}")
            metrics.append(f"错误拒绝={arm.get('wrong_refusal_count')}")
        latency = arm.get("latency_ms", {})
        lines.append(
            f"| {name} | {'；'.join(metrics)} | | {_fmt(latency.get('p50'), 1)} | {_fmt(latency.get('p95'), 1)} |"
        )

    agreement = summary["store_agreement"]
    lines += [
        "",
        "## 两个结构化存储的一致性",
        "",
        f"- 共同样本: {agreement['shared_samples']}",
        f"- 事实集合完全一致: {agreement['identical_fact_sets']}",
        f"- 仅 SQL 命中: {agreement['sql_only_samples']}；仅图谱命中: {agreement['graph_only_samples']}",
        "",
        "> 样本量小（结构化臂 10 个关系类样本、检索臂 27 个样本），差异不构成统计显著结论。",
        "> 图谱与规则能力只覆盖已建模且已审核的范围，不代表完整法律合规认证。",
        "",
    ]
    return "\n".join(lines)


def _fmt(value: Any, digits: int = 4) -> str:
    if value is None:
        return "null"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 -m benchmarks.graph_ablation",
        description="Run the A/B/C/D/E/F ablation.",
    )
    parser.add_argument("--graph-dataset", default=DEFAULT_GRAPH_DATASET)
    parser.add_argument("--gold-dataset", default=DEFAULT_GOLD_DATASET)
    parser.add_argument("--corpus", default=DEFAULT_CORPUS)
    parser.add_argument("--epoch", default=DEFAULT_EPOCH)
    parser.add_argument("--output-dir", default="artifacts/benchmarks/graph-ablation")
    parser.add_argument(
        "--retrieval-artifact",
        default=None,
        help="retrieval_metrics.json produced by benchmarks.retrieval_benchmark",
    )
    parser.add_argument("--neo4j-uri", default=os.environ.get("NEO4J_URI", "bolt://127.0.0.1:7687"))
    parser.add_argument("--neo4j-user", default=os.environ.get("NEO4J_USER", "neo4j"))
    parser.add_argument("--neo4j-password", default=os.environ.get("NEO4J_PASSWORD", ""))
    args = parser.parse_args(argv)

    summary = run(
        graph_dataset=args.graph_dataset,
        gold_dataset=args.gold_dataset,
        corpus_dir=args.corpus,
        epoch=args.epoch,
        output_dir=args.output_dir,
        neo4j_uri=args.neo4j_uri,
        neo4j_user=args.neo4j_user,
        neo4j_password=args.neo4j_password,
        retrieval_artifact=args.retrieval_artifact,
    )
    print(json.dumps(summary["structured_arms"], ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
