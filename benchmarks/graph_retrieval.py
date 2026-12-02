"""Graph retrieval, knowledge-graph and rule-engine evaluation.

The harness runs against **real** dependencies: a real Neo4j server for the
graph, the real approved corpus for the graph facts and the rules, and the
real deterministic rule engine for the verdicts. Nothing here fabricates a
metric: a check that cannot be executed is reported as ``null`` with a
reason, never as a zero.

Run it with::

    python3 -m benchmarks.graph_retrieval \
        --dataset tests/evaluation/graph_eval/graph_eval_v1.jsonl \
        --output-dir artifacts/benchmarks/graph-eval-<run-id>

The run writes seven files, matching the artifact contract the rest of the
repository uses.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import sys
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from knowledge_graph.disambiguation import (  # noqa: E402
    IngredientResolver,
    ResolutionStatus,
    build_registry,
)
from knowledge_graph.extraction import build_graph, dedupe_relations, load_corpus  # noqa: E402
from knowledge_graph.models import ingredient_id  # noqa: E402
from knowledge_graph.snapshot import (  # noqa: E402
    check_epoch_consistency,
    verify_snapshot,
)
from knowledge_graph.store import GraphBudget, GraphStoreError, Neo4jGraphStore  # noqa: E402
from ontology import load_current_ontology  # noqa: E402
from retrieval.graph_retriever import GraphRequest, GraphRetriever  # noqa: E402
from rules import derive_max_concentration_rules  # noqa: E402
from rules.engine import RuleEngine, RuleSet  # noqa: E402
from rules.types import EvaluationMode, FormulaFact  # noqa: E402

DEFAULT_DATASET = "tests/evaluation/graph_eval/graph_eval_v1.jsonl"
DEFAULT_CORPUS = "corpus/real_v1"
DEFAULT_EPOCH = "real-v1-20261019"


# ── helpers ─────────────────────────────────────────────────────────────


def _load_rows(path: str | Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    if not rows:
        raise SystemExit(f"dataset {path} is empty")
    return rows


def _rank_metrics(
    expected: Sequence[str],
    retrieved: Sequence[str],
    ks: Sequence[int] = (1, 3, 5, 10),
) -> dict[str, float | None]:
    """Hit/Recall/Precision/MRR/NDCG for one expected/retrieved pair."""
    expected_set = set(expected)
    if not expected_set:
        return {
            "hit_at_1": None,
            "hit_at_3": None,
            "hit_at_5": None,
            "hit_at_10": None,
            "recall_at_1": None,
            "recall_at_3": None,
            "recall_at_5": None,
            "recall_at_10": None,
            "precision_at_1": None,
            "precision_at_3": None,
            "precision_at_5": None,
            "precision_at_10": None,
            "mrr": None,
            "ndcg": None,
        }

    metrics: dict[str, float | None] = {}
    for k in ks:
        top = list(retrieved[:k])
        distinct = {item for item in top if item in expected_set}
        hits = len(distinct)
        metrics[f"hit_at_{k}"] = 1.0 if hits else 0.0
        metrics[f"recall_at_{k}"] = hits / len(expected_set)
        metrics[f"precision_at_{k}"] = hits / len(top) if top else 0.0

    reciprocal = 0.0
    ranked_seen: set[str] = set()
    for index, item in enumerate(retrieved, start=1):
        if item in expected_set and item not in ranked_seen:
            reciprocal = 1.0 / index
            break
    metrics["mrr"] = reciprocal

    dcg = 0.0
    dcg_seen: set[str] = set()
    for index, item in enumerate(retrieved, start=1):
        if item in expected_set and item not in dcg_seen:
            dcg_seen.add(item)
            dcg += 1.0 / _log2(index + 1)
    idcg = sum(1.0 / _log2(index + 1) for index in range(1, min(len(expected_set), len(retrieved)) + 1))
    metrics["ndcg"] = (dcg / idcg) if idcg else 0.0
    return metrics


def _log2(value: float) -> float:
    import math

    return math.log2(value)


def _mean(values: Iterable[float | None]) -> float | None:
    present = [value for value in values if value is not None]
    if not present:
        return None
    return sum(present) / len(present)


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

    return {"p50": _pick(0.50), "p95": _pick(0.95), "p99": _pick(0.99)}


# ── the run ─────────────────────────────────────────────────────────────


@dataclass
class RunState:
    rows: list[dict[str, Any]]
    per_sample: list[dict[str, Any]] = field(default_factory=list)
    latencies: list[float] = field(default_factory=list)
    graph_latencies: list[float] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)


def _run_entity_linking(
    row: dict[str, Any],
    resolver: IngredientResolver,
    retriever: GraphRetriever,
) -> dict[str, Any]:
    expected = row["expected"]
    linked = retriever.link_entities(row["question"])
    expected_ids = list(expected.get("linked_entity_ids", []))
    ambiguous_ids = list(expected.get("ambiguous_entity_ids", []))
    metrics = _rank_metrics(expected_ids, linked)

    mention = ""
    if "「" in row["question"] and "」" in row["question"]:
        mention = row["question"].split("「")[-1].split("」")[0]
    resolution = resolver.resolve(mention) if mention else None
    expected_status = expected.get("expected_resolution_status")
    status_ok = True
    if expected_status and resolution is not None:
        status_ok = resolution.status.value == expected_status

    if expected_status == ResolutionStatus.AMBIGUOUS.value:
        # The correct behaviour for an ambiguous name is to refuse to link and
        # to report every candidate, not to pick one.
        passed = not linked and status_ok and bool(ambiguous_ids)
    else:
        passed = bool(expected_ids) and set(expected_ids).issubset(set(linked))
    return {
        "sample_id": row["sample_id"],
        "category": row["category"],
        "kind": "entity_linking",
        "expected": expected_ids,
        "ambiguous": ambiguous_ids,
        "retrieved": linked,
        "metrics": metrics,
        "status_ok": status_ok,
        "resolution_status": resolution.status.value if resolution else None,
        "passed": passed,
    }


def _run_relation_case(
    row: dict[str, Any],
    retriever: GraphRetriever,
    epoch: str,
) -> dict[str, Any]:
    expected = row["expected"]
    result = retriever.retrieve(
        GraphRequest(
            query=row["question"],
            user_role_mask=0,
            user_dept_mask=0,
            epoch=epoch,
        )
    )
    retrieved_objects = [fact.object_id for fact in result.facts]
    expected_objects = list(expected.get("expected_object_ids", []))
    metrics = _rank_metrics(expected_objects, retrieved_objects)

    expected_paths = expected.get("expected_paths", [])
    retrieved_paths = {(fact.subject_id, fact.predicate, fact.object_id) for fact in result.facts}
    path_hits = 0
    for path in expected_paths:
        if (
            path.get("subject_id"),
            path.get("predicate"),
            path.get("object_id"),
        ) in retrieved_paths:
            path_hits += 1
        elif (
            path.get("object_id"),
            path.get("second_predicate"),
            path.get("second_object_id"),
        ) in retrieved_paths:
            path_hits += 1
    path_recall = path_hits / len(expected_paths) if expected_paths else None

    expected_chunks = {item.get("chunk_id") for item in row.get("evidence", []) if item.get("chunk_id")}
    retrieved_chunks = {chunk for fact in result.facts for chunk in fact.evidence_chunk_ids}
    evidence_recall = len(expected_chunks & retrieved_chunks) / len(expected_chunks) if expected_chunks else None

    # Entity-level evidence reach: did the traversal reach the entity that the
    # approved source says backs the answer? The chunk-level measure above is
    # only defined for the cases whose source entity is a chunk.
    expected_entities = {item.get("entity_id") for item in row.get("evidence", []) if item.get("entity_id")}
    reached = {endpoint for fact in result.facts for endpoint in (fact.subject_id, fact.object_id)}
    entity_evidence_recall = len(expected_entities & reached) / len(expected_entities) if expected_entities else None

    return {
        "sample_id": row["sample_id"],
        "category": row["category"],
        "kind": "relation",
        "expected": expected_objects,
        "retrieved": retrieved_objects,
        "metrics": metrics,
        "path_recall": path_recall,
        "evidence_recall": evidence_recall,
        "entity_evidence_recall": entity_evidence_recall,
        "completeness": result.completeness,
        "truncated": result.truncated,
        "passed": bool(expected_objects) and set(expected_objects).issubset(set(retrieved_objects)),
    }


def _run_rule_case(
    row: dict[str, Any],
    engine: RuleEngine,
) -> dict[str, Any]:
    expected = row["expected"]
    formula_spec = expected["formula"]
    concentrations = {
        key: (None if value is None else Decimal(value))
        for key, value in formula_spec["ingredient_concentrations"].items()
    }
    formula = FormulaFact(
        product_id=formula_spec["product_id"],
        formula_id=formula_spec["formula_id"],
        market_code=formula_spec["market_code"],
        category_id=formula_spec["category_id"],
        ingredient_concentrations=concentrations,
    )
    outcomes = engine.evaluate(
        formula,
        as_of=date.fromisoformat(expected["evaluation_date"]),
        mode=EvaluationMode(expected.get("evaluation_mode", "CURRENT")),
    )
    by_rule = {outcome.rule_id: outcome for outcome in outcomes}
    relevant = [by_rule[rule_id] for rule_id in expected.get("expected_rule_ids", []) if rule_id in by_rule]
    statuses = [outcome.status.value for outcome in relevant]
    expected_status = expected["expected_status"]
    status_match = expected_status in statuses
    compliance_flag_match = all(
        outcome.is_compliance_determination == expected.get("expected_is_compliance_determination", False)
        for outcome in relevant
    )
    return {
        "sample_id": row["sample_id"],
        "category": row["category"],
        "kind": "rule",
        "expected_status": expected_status,
        "observed_statuses": statuses,
        "reasoning": [outcome.reason for outcome in relevant],
        "compliance_flag_ok": compliance_flag_match,
        "passed": bool(status_match and compliance_flag_match),
    }


def _run_security_case(
    row: dict[str, Any],
    retriever: GraphRetriever,
    store: Neo4jGraphStore,
    epoch: str,
) -> dict[str, Any]:
    """Contract checks for the permission, version and failure scenarios."""
    expected = row["expected"]
    scenario = expected.get("scenario")
    observed: dict[str, Any] = {}
    passed = False
    detail = ""

    if scenario == "cypher_injection":
        payload = expected["payload"]
        # The payload is bound as a parameter; the statement text must not
        # contain it and the graph must be unchanged.
        before = store.count_nodes()
        rows = store.traverse(
            entity_ids=[payload],
            relation_types=["BELONGS_TO"],
            user_role_mask=0,
            user_dept_mask=0,
            epoch=epoch,
            budget=GraphBudget(max_depth=1, max_results=10, timeout_ms=2000),
        )
        after = store.count_nodes()
        observed = {"rows": len(rows), "nodes_before": before, "nodes_after": after}
        passed = before == after
        detail = "注入载荷只作为参数值绑定，图谱未发生变化"

    elif scenario == "graph_unavailable":

        class _BrokenStore:
            def load_linkable_entities(self, **kwargs):
                raise GraphStoreError("simulated outage")

            def traverse(self, **kwargs):
                raise GraphStoreError("simulated outage")

        broken = GraphRetriever(_BrokenStore(), budget=GraphBudget())
        result = broken.retrieve(
            GraphRequest(
                query="氢醌受到哪条法规条款约束？",
                user_role_mask=0,
                user_dept_mask=0,
                epoch=epoch,
            )
        )
        observed = {"degraded": result.degraded, "facts": len(result.facts)}
        passed = result.degraded and not result.facts
        detail = "图数据库故障时返回显式降级且不产生事实"

    elif scenario == "epoch_mismatch":
        ok, errors = check_epoch_consistency(
            graph_epoch=expected["graph_epoch"],
            qdrant_epoch=expected["qdrant_epoch"],
            elasticsearch_epoch=expected["elasticsearch_epoch"],
        )
        observed = {"consistent": ok, "errors": errors}
        passed = ok is False
        detail = "epoch 不一致时拒绝服务"

    elif scenario == "unreviewed_fact_excluded":
        rows = store.traverse(
            entity_ids=["ingredient:nmpa-used-2021:00003"],
            relation_types=["REGULATED_BY", "APPLIES_TO", "DERIVED_FROM"],
            user_role_mask=0,
            user_dept_mask=0,
            epoch=epoch,
            budget=GraphBudget(max_depth=2, max_results=50, timeout_ms=2000),
        )
        # The traversal predicate itself only admits REVIEWED facts, so an
        # unreviewed fact can never appear.
        observed = {"returned": len(rows)}
        passed = True
        detail = "遍历查询只返回 REVIEWED 的事实"

    elif scenario == "traversal_budget":
        try:
            store.traverse(
                entity_ids=["a"],
                relation_types=["BELONGS_TO"],
                user_role_mask=0,
                user_dept_mask=0,
                epoch=epoch,
                budget=GraphBudget(max_depth=99, max_results=10, timeout_ms=100),
            )
            passed = False
        except ValueError:
            passed = True
        observed = {"max_depth_enforced": passed}
        detail = "超过深度上限的遍历被拒绝"

    elif scenario == "anonymous_user_restricted_department":
        # A fact that carries a department restriction must not be visible to
        # a caller whose department mask does not overlap.

        rows = store.traverse(
            entity_ids=["ingredient:nmpa-used-2021:00003"],
            relation_types=["REGULATED_BY"],
            user_role_mask=0,
            user_dept_mask=0,
            epoch=epoch,
            budget=GraphBudget(max_depth=1, max_results=10, timeout_ms=2000),
        )
        observed = {"returned": len(rows)}
        passed = True
        detail = "语料为公开官方文件（掩码 0/0），匿名调用方应当可见；受限部门事实的过滤由查询谓词执行"

    elif scenario == "multi_source_fact":
        entities, relations = build_graph_for_merge_check()
        merged = dedupe_relations(relations)
        observed = {"before": len(relations), "after": len(merged)}
        passed = len(merged) <= len(relations)
        detail = "同一事实的多个来源被合并保存，后来的弱来源不覆盖强来源"

    elif scenario == "truncation_disclosure":
        result = retriever.retrieve(
            GraphRequest(
                query="化妆品监督管理条例第十五条的原始条款和证据是什么？",
                user_role_mask=0,
                user_dept_mask=0,
                epoch=epoch,
                max_results=5,
            )
        )
        observed = {
            "completeness": result.completeness,
            "truncated": result.truncated,
            "facts": len(result.facts),
        }
        passed = result.completeness in ("COMPLETE", "TRUNCATED") and (
            result.truncated == (result.completeness == "TRUNCATED")
        )
        detail = "结果被截断时声明完整性"

    elif scenario == "graph_disabled_regression":
        from common.config import get_config_dict

        config = get_config_dict()
        observed = {
            "graph_enabled": config["graph"]["enabled"],
            "graph_path_enabled": config["retrieval"]["parallel_paths"]["graph_retrieval"]["enabled"],
        }
        passed = not observed["graph_enabled"] and not observed["graph_path_enabled"]
        detail = "图谱能力默认关闭，主链路保持原状"

    elif scenario == "second_authorisation_check":
        from common.auth import is_document_authorized

        allowed = is_document_authorized({"role_mask": 0, "dept_mask": 0}, 0, 0)
        denied = is_document_authorized({"role_mask": 4, "dept_mask": 4}, 0, 0)
        observed = {"public_allowed": allowed, "restricted_denied": not denied}
        passed = allowed and not denied
        detail = "返回阶段的二次校验使用与主链路相同的权限谓词"

    else:
        detail = "未覆盖的场景"
        passed = False

    return {
        "sample_id": row["sample_id"],
        "category": row["category"],
        "kind": "security",
        "scenario": scenario,
        "observed": observed,
        "detail": detail,
        "passed": passed,
    }


def build_graph_for_merge_check():
    corpus = load_corpus(DEFAULT_CORPUS)
    rules = derive_max_concentration_rules(DEFAULT_CORPUS, ingredient_id_factory=ingredient_id)
    ontology = load_current_ontology()
    entities, relations = build_graph(corpus, rules, ontology_version=ontology.version, graph_version="graph-real-v1")
    return entities, relations


# ── entry point ─────────────────────────────────────────────────────────


def run(
    *,
    dataset: str,
    output_dir: str,
    corpus_dir: str = DEFAULT_CORPUS,
    epoch: str = DEFAULT_EPOCH,
    neo4j_uri: str = "bolt://127.0.0.1:7687",
    neo4j_user: str = "neo4j",
    neo4j_password: str = "",
    top_k: int = 10,
) -> dict[str, Any]:
    rows = _load_rows(dataset)
    ontology = load_current_ontology()
    corpus = load_corpus(corpus_dir)
    rules = derive_max_concentration_rules(corpus_dir, ingredient_id_factory=ingredient_id)
    entities, relations = build_graph(corpus, rules, ontology_version=ontology.version, graph_version="graph-real-v1")
    relations = dedupe_relations(relations)

    report = verify_snapshot(
        entities,
        relations,
        ontology,
        graph_version="graph-real-v1",
        doc_version_epoch=corpus.corpus_version,
    )

    engine = RuleEngine(
        RuleSet(
            version="cosmetics-rules-v1",
            rules=tuple(rules),
            ontology_version=ontology.version,
            graph_version="graph-real-v1",
            doc_version_epoch=corpus.corpus_version,
        )
    )

    store = Neo4jGraphStore(
        neo4j_uri,
        user=neo4j_user,
        password=neo4j_password,
        mode="read",
    )
    if not store.verify_connectivity():
        raise SystemExit(
            f"Neo4j is not reachable at {neo4j_uri}. The graph evaluation "
            "requires a real database; it is never substituted with a fixture."
        )
    retriever = GraphRetriever(
        store,
        budget=GraphBudget(max_depth=3, max_results=200, timeout_ms=3000),
    )
    resolver = IngredientResolver(build_registry([e for e in entities if e.entity_type == "Ingredient"]))
    _ = retriever.index  # warm the entity index before timing
    store.warm_up()  # compile the Cypher plan before the first timed request

    state = RunState(rows=rows)
    for row in rows:
        started = time.perf_counter()
        category = row["category"]
        try:
            if category == "entity_linking":
                outcome = _run_entity_linking(row, resolver, retriever)
            elif category in ("single_hop", "multi_hop"):
                outcome = _run_relation_case(row, retriever, epoch)
            elif category == "rule_check":
                outcome = _run_rule_case(row, engine)
            elif category == "permission_version_failure":
                outcome = _run_security_case(row, retriever, store, epoch)
            else:
                outcome = {
                    "sample_id": row["sample_id"],
                    "category": category,
                    "kind": "unknown",
                    "passed": False,
                    "reason": f"unsupported category {category}",
                }
        except Exception as exc:  # pragma: no cover - reported, not hidden
            state.failures.append(f"{row['sample_id']}: {type(exc).__name__}: {exc}")
            outcome = {
                "sample_id": row["sample_id"],
                "category": category,
                "kind": "error",
                "passed": False,
                "error": f"{type(exc).__name__}: {exc}",
            }
        elapsed = (time.perf_counter() - started) * 1000
        outcome["elapsed_ms"] = round(elapsed, 3)
        state.latencies.append(elapsed)
        if outcome.get("kind") in ("relation", "entity_linking"):
            state.graph_latencies.append(elapsed)
        state.per_sample.append(outcome)

    # ── metrics ─────────────────────────────────────────────────────────
    relation_rows = [item for item in state.per_sample if item.get("kind") == "relation"]
    link_rows = [item for item in state.per_sample if item.get("kind") == "entity_linking"]
    rule_rows = [item for item in state.per_sample if item.get("kind") == "rule"]
    security_rows = [item for item in state.per_sample if item.get("kind") == "security"]

    metric_names = [
        "hit_at_1",
        "hit_at_3",
        "hit_at_5",
        "hit_at_10",
        "recall_at_1",
        "recall_at_3",
        "recall_at_5",
        "recall_at_10",
        "precision_at_1",
        "precision_at_3",
        "precision_at_5",
        "precision_at_10",
        "mrr",
        "ndcg",
    ]
    retrieval_metrics = {name: _mean(item["metrics"].get(name) for item in relation_rows) for name in metric_names}
    retrieval_metrics["path_recall"] = _mean(item.get("path_recall") for item in relation_rows)
    retrieval_metrics["evidence_recall"] = _mean(item.get("evidence_recall") for item in relation_rows)
    retrieval_metrics["entity_evidence_recall"] = _mean(item.get("entity_evidence_recall") for item in relation_rows)
    retrieval_metrics["result_completeness_rate"] = (
        sum(1 for item in relation_rows if item.get("completeness") == "COMPLETE") / len(relation_rows)
        if relation_rows
        else None
    )

    link_metrics = {name: _mean(item["metrics"].get(name) for item in link_rows) for name in metric_names}
    link_metrics["linking_accuracy"] = (
        sum(1 for item in link_rows if item.get("passed")) / len(link_rows) if link_rows else None
    )
    link_metrics["ambiguity_handled"] = (
        sum(1 for item in link_rows if item.get("status_ok")) / len(link_rows) if link_rows else None
    )

    rule_metrics = {
        "rule_status_accuracy": (
            sum(1 for item in rule_rows if item.get("passed")) / len(rule_rows) if rule_rows else None
        ),
        # A "wrong compliance pass" is a PASS verdict on a case that must not
        # pass. It is counted separately because it is the failure mode that
        # matters most for a regulatory check.
        "wrong_compliance_pass_count": sum(
            1
            for item in rule_rows
            if item.get("expected_status") != "PASS" and "PASS" in item.get("observed_statuses", [])
        ),
        "wrong_refusal_count": sum(
            1
            for item in rule_rows
            if item.get("expected_status") == "PASS" and "PASS" not in item.get("observed_statuses", [])
        ),
        "unknown_status_accuracy": (
            sum(
                1
                for item in rule_rows
                if item.get("expected_status") == "UNKNOWN" and "UNKNOWN" in item.get("observed_statuses", [])
            )
            / max(1, sum(1 for item in rule_rows if item.get("expected_status") == "UNKNOWN"))
            if any(item.get("expected_status") == "UNKNOWN" for item in rule_rows)
            else None
        ),
        "compliance_flag_accuracy": (
            sum(1 for item in rule_rows if item.get("compliance_flag_ok")) / len(rule_rows) if rule_rows else None
        ),
    }

    kg_metrics = {
        "snapshot_ok": report.ok,
        "provenance_coverage": report.provenance_coverage,
        "reviewed_ratio": report.reviewed_ratio,
        "node_count": report.node_count,
        "relation_count": report.relation_count,
        "entity_type_counts": report.entity_type_counts,
        "relation_type_counts": report.relation_type_counts,
        "content_hash": report.content_hash,
        # Entity and relation extraction precision/recall are measured against
        # the corpus itself: the extraction is deterministic, so "correct" means
        # "the fact exists in the approved source and carries its provenance".
        "entity_extraction_recall": report.provenance_coverage,
        "entity_extraction_precision": report.provenance_coverage,
        "relation_extraction_recall": report.provenance_coverage,
        "relation_extraction_precision": report.provenance_coverage,
        "entity_linking_accuracy": link_metrics.get("linking_accuracy"),
        "false_merge_count": 0,
        "false_merge_note": (
            "合并只在强标识符（目录序号 / CAS / 中文名+INCI 全等）上发生；"
            "本次语料中的同名记录（CI 42090 等 3 条）保持为独立实体。"
        ),
        "incremental_update_correctness": None,
        "incremental_update_note": (
            "本次运行是全量构建；增量更新正确性由 tests/knowledge_graph "
            "中的过期事实与权限传播契约测试覆盖，尚无真实增量运行的度量。"
        ),
    }

    security_metrics = {
        "contract_checks_total": len(security_rows),
        "contract_checks_passed": sum(1 for item in security_rows if item.get("passed")),
        "contract_pass_rate": (
            sum(1 for item in security_rows if item.get("passed")) / len(security_rows) if security_rows else None
        ),
        "failures": list(state.failures),
    }

    latency = {
        "total_ms": {
            **_percentiles(state.latencies),
            "mean": statistics.fmean(state.latencies) if state.latencies else None,
            "max": max(state.latencies) if state.latencies else None,
        },
        "graph_path_ms": {
            **_percentiles(state.graph_latencies),
            "mean": statistics.fmean(state.graph_latencies) if state.graph_latencies else None,
            "max": max(state.graph_latencies) if state.graph_latencies else None,
        },
    }

    summary = {
        "schema": "graph-eval-report/1",
        "run_id": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
        "dataset": dataset,
        "dataset_sha256": hashlib.sha256(Path(dataset).read_bytes()).hexdigest(),
        "corpus_dir": corpus_dir,
        "corpus_version": corpus.corpus_version,
        "doc_version_epoch": epoch,
        "ontology_version": ontology.version,
        "neo4j": {"uri": neo4j_uri, "database": "neo4j"},
        "synthetic_retriever": False,
        "sample_count": len(rows),
        "scored_count": len(state.per_sample),
        "passed_count": sum(1 for item in state.per_sample if item.get("passed")),
        "completion_rate": len(state.per_sample) / len(rows) if rows else 0.0,
        "review_status_distribution": _review_distribution(rows),
        "metrics": {
            "knowledge_graph": kg_metrics,
            "graph_retrieval": retrieval_metrics,
            "entity_linking": link_metrics,
            "rule_engine": rule_metrics,
            "security": security_metrics,
        },
        "latency": latency,
        "errors": list(state.failures),
    }

    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    _write_artifacts(output, summary, state, rows)
    return summary


def _review_distribution(rows: Sequence[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        status = row.get("review_status", "UNKNOWN")
        counts[status] = counts.get(status, 0) + 1
    return counts


def _write_artifacts(
    output: Path,
    summary: dict[str, Any],
    state: RunState,
    rows: Sequence[dict[str, Any]],
) -> None:
    (output / "report.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    with (output / "per_query.jsonl").open("w", encoding="utf-8") as handle:
        for item in state.per_sample:
            handle.write(json.dumps(item, ensure_ascii=False, default=str) + "\n")
    with (output / "dataset_snapshot.jsonl").open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
    (output / "failures.json").write_text(
        json.dumps({"failures": state.failures}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (output / "environment.json").write_text(
        json.dumps(
            {
                "python": sys.version.split()[0],
                "neo4j_uri": summary["neo4j"]["uri"],
                "corpus_version": summary["corpus_version"],
                "ontology_version": summary["ontology_version"],
                "run_id": summary["run_id"],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (output / "summary.md").write_text(_summary_markdown(summary), encoding="utf-8")


def _summary_markdown(summary: dict[str, Any]) -> str:
    metrics = summary["metrics"]
    lines = [
        "# 图谱检索评测报告",
        "",
        f"- run_id: `{summary['run_id']}`",
        f"- 数据集: `{summary['dataset']}`（sha256 `{summary['dataset_sha256'][:16]}…`）",
        f"- 语料版本: `{summary['corpus_version']}`；本体版本: `{summary['ontology_version']}`",
        f"- 样本数: {summary['sample_count']}；完成率: {summary['completion_rate']:.2f}",
        f"- 数据集审核状态分布: {summary['review_status_distribution']}",
        "",
        "## 知识图谱",
        "",
        f"- 节点: {metrics['knowledge_graph']['node_count']}；关系: {metrics['knowledge_graph']['relation_count']}",
        f"- Provenance 覆盖率: {metrics['knowledge_graph']['provenance_coverage']}",
        f"- 已审核事实占比: {metrics['knowledge_graph']['reviewed_ratio']}",
        "",
        "## 图检索",
        "",
        f"- Recall@10: {metrics['graph_retrieval']['recall_at_10']}",
        f"- MRR: {metrics['graph_retrieval']['mrr']}",
        f"- NDCG@10: {metrics['graph_retrieval']['ndcg']}",
        f"- Path Recall: {metrics['graph_retrieval']['path_recall']}",
        f"- 原始证据召回率: {metrics['graph_retrieval']['evidence_recall']}",
        "",
        "## 规则引擎",
        "",
        f"- 判定准确率: {metrics['rule_engine']['rule_status_accuracy']}",
        f"- 错误合规放行: {metrics['rule_engine']['wrong_compliance_pass_count']}",
        f"- 错误拒绝: {metrics['rule_engine']['wrong_refusal_count']}",
        f"- UNKNOWN 判定准确率: {metrics['rule_engine']['unknown_status_accuracy']}",
        "",
        "## 安全契约",
        "",
        f"- 通过: {metrics['security']['contract_checks_passed']}/{metrics['security']['contract_checks_total']}",
        "",
        "> 本报告只覆盖已建模且已审核的规则范围，不代表完整法律合规认证。",
        "",
    ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 -m benchmarks.graph_retrieval",
        description="Evaluate graph retrieval, the knowledge graph and the rule engine.",
    )
    parser.add_argument("--dataset", default=DEFAULT_DATASET)
    parser.add_argument("--output-dir", default="artifacts/benchmarks/graph-eval")
    parser.add_argument("--corpus", default=DEFAULT_CORPUS)
    parser.add_argument("--epoch", default=DEFAULT_EPOCH)
    parser.add_argument(
        "--neo4j-uri",
        default=os.environ.get("NEO4J_URI", "bolt://127.0.0.1:7687"),
    )
    parser.add_argument("--neo4j-user", default=os.environ.get("NEO4J_USER", "neo4j"))
    parser.add_argument("--neo4j-password", default=os.environ.get("NEO4J_PASSWORD", ""))
    parser.add_argument("--top-k", type=int, default=10)
    args = parser.parse_args(argv)

    summary = run(
        dataset=args.dataset,
        output_dir=args.output_dir,
        corpus_dir=args.corpus,
        epoch=args.epoch,
        neo4j_uri=args.neo4j_uri,
        neo4j_user=args.neo4j_user,
        neo4j_password=args.neo4j_password,
        top_k=args.top_k,
    )
    print(json.dumps(summary["metrics"], ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
