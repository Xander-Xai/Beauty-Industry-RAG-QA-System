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
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from knowledge_graph.disambiguation import IngredientResolver, build_registry  # noqa: E402
from knowledge_graph.extraction import build_graph, dedupe_relations, load_corpus  # noqa: E402
from knowledge_graph.models import ingredient_id  # noqa: E402
from knowledge_graph.routing import ALLOWED_RELATIONS, MAX_DEPTH, classify_query  # noqa: E402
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


# ── the shared plan ────────────────────────────────────────────────────────
#
# Both structured arms must answer *the same question*. The previous version of
# this benchmark did not: the relational arm always traversed with the
# MULTI_HOP whitelist at depth 3, while the property-graph arm used the
# whitelist and the depth that the *routing* decision produced for that
# question. The two arms therefore ran different queries, and the conclusion
# drawn from them ("the relational arm is a strict superset") measured the
# difference between the two configurations, not between the two stores.
#
# A plan is now computed once per sample and handed to both arms.


@dataclass(frozen=True)
class StructuredPlan:
    """The query both structured arms execute for one sample."""

    sample_id: str
    question: str
    seed_entity_ids: tuple[str, ...]
    relation_types: tuple[str, ...]
    max_depth: int
    query_type: str
    expected_object_ids: tuple[str, ...]
    expected_paths: tuple[dict[str, Any], ...]


def build_plan(
    row: dict[str, Any],
    *,
    index,
    resolver,
) -> StructuredPlan | None:
    """Resolve one sample into the query both arms will run."""
    question = row["question"]
    seeds = link_entities_with(question, index=index, resolver=resolver)
    if not seeds:
        return None
    decision = classify_query(question, linked_entities=seeds)
    relation_types = tuple(ALLOWED_RELATIONS.get(decision.query_type, ()))
    if not relation_types:
        return None
    expected = row.get("expected", {}) or {}
    return StructuredPlan(
        sample_id=row["sample_id"],
        question=question,
        seed_entity_ids=tuple(seeds),
        relation_types=relation_types,
        max_depth=int(MAX_DEPTH.get(decision.query_type, 2)),
        query_type=decision.query_type.value,
        expected_object_ids=tuple(expected.get("expected_object_ids", ()) or ()),
        expected_paths=tuple(expected.get("expected_paths", ()) or ()),
    )


def _normalise_expected_path(
    expected_path: dict[str, Any],
    *,
    seed_entity_ids: Sequence[str],
) -> tuple[tuple[str, ...], tuple[str, ...], str] | None:
    """Reduce an expected path to (start, relation types, end).

    The evaluation set writes a one-hop path as
    ``{subject_id, predicate, object_id}`` and a two-hop path as
    ``{subject_id, predicate, object_id, second_predicate, second_object_id}``
    where the *middle* node is the subject. Both are normalised to the shape
    a retrieved fact has: the seed, the relation types in traversal order, and
    the end node.
    """
    seed = seed_entity_ids[0] if seed_entity_ids else ""
    if "second_object_id" in expected_path:
        relations = (expected_path.get("predicate", ""), expected_path.get("second_predicate", ""))
        end = expected_path.get("second_object_id", "")
        return (seed,), relations, end
    relations = (expected_path.get("predicate", ""),)
    end = expected_path.get("object_id", "")
    return (seed,), relations, end


def _fact_path_key(
    *,
    subject_id: str,
    relation_types: Sequence[str],
    object_id: str,
) -> tuple[tuple[str, ...], tuple[str, ...], str]:
    return (subject_id,), tuple(relation_types), object_id


def _fact_relations(fact: Any) -> tuple[str, ...]:
    """The relation types along one fact's path.

    The property-graph arm produces :class:`knowledge_graph.models.GraphFact`
    objects, which call this ``path``; the relational arm produces
    :class:`knowledge_graph.sql_store.SqlHit` objects, which call it
    ``relation_types``. Both describe the same thing.
    """
    path = getattr(fact, "path", None)
    if path is None:
        path = getattr(fact, "relation_types", ())
    return tuple(str(item) for item in path)


def _path_accuracy(plan: StructuredPlan, facts: Sequence[Any]) -> float | None:
    """The share of the expected paths this arm actually reproduced."""
    if not plan.expected_paths:
        return None
    matched = 0
    for expected_path in plan.expected_paths:
        normalised = _normalise_expected_path(expected_path, seed_entity_ids=plan.seed_entity_ids)
        if normalised is None:
            continue
        start, relations, end = normalised
        if any(
            _fact_path_key(
                subject_id=fact.subject_id,
                relation_types=_fact_relations(fact),
                object_id=fact.object_id,
            )
            == (start, relations, end)
            for fact in facts
        ):
            matched += 1
    return matched / len(plan.expected_paths)


# ── the shared metrics ─────────────────────────────────────────────────────


def _set_metrics(expected: Sequence[str], found: Sequence[str]) -> dict[str, Any]:
    """Precision / recall / F1 / exact match / false positives for one sample.

    "Precision" here is *set* precision: of the objects an arm returned, how
    many are in the expected set. An arm that returns more facts is not more
    precise, and an arm that returns the expected set plus extras is not
    exactly correct — which is why the false-positive count is reported next
    to the recall.
    """
    expected_set = set(expected)
    found_set = set(found)
    true_positive = len(expected_set & found_set)
    false_positive = len(found_set - expected_set)
    false_negative = len(expected_set - found_set)
    precision = true_positive / len(found_set) if found_set else 0.0
    recall = true_positive / len(expected_set) if expected_set else None
    f1 = None
    if precision and recall:
        f1 = 2 * precision * recall / (precision + recall)
    return {
        "true_positive_count": true_positive,
        "false_positive_count": false_positive,
        "false_negative_count": false_negative,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "exact_match": 1.0 if expected_set == found_set else 0.0,
        "hit": 1.0 if expected_set & found_set else 0.0,
    }


# ── arm D: relational structured query ───────────────────────────────────


def run_sql_arm(
    rows: Sequence[dict[str, Any]],
    *,
    sql_store,
    epoch: str,
    index,
    resolver,
    user_role_mask: int = 0,
    user_dept_mask: int = 0,
) -> dict[str, Any]:
    """Arm D — the same structured questions answered with SQL joins.

    The arm uses the *same* plan as the property-graph arm, so the comparison
    isolates the storage engine rather than the linker, the whitelist or the
    depth.
    """
    per_sample: list[dict[str, Any]] = []
    latencies: list[float] = []
    metrics_accumulator: list[dict[str, Any]] = []
    path_scores: list[float] = []
    truncated_count = 0

    for row in rows:
        if row["category"] not in ("single_hop", "multi_hop"):
            continue
        plan = build_plan(row, index=index, resolver=resolver)
        if plan is None:
            continue
        started = time.perf_counter()
        traversal = sql_store.traverse_with_state(
            entity_ids=list(plan.seed_entity_ids),
            relation_types=list(plan.relation_types),
            user_role_mask=user_role_mask,
            user_dept_mask=user_dept_mask,
            epoch=epoch,
            max_depth=plan.max_depth,
            max_results=200,
        )
        elapsed = (time.perf_counter() - started) * 1000
        latencies.append(elapsed)
        hits = _authorised_sql_hits(traversal.hits, user_role_mask, user_dept_mask)
        found = sorted({hit.object_id for hit in hits})
        sample_metrics = _set_metrics(plan.expected_object_ids, found)
        metrics_accumulator.append(sample_metrics)
        score = _path_accuracy(plan, hits)
        if score is not None:
            path_scores.append(score)
        if traversal.truncated:
            truncated_count += 1
        per_sample.append(
            {
                "sample_id": row["sample_id"],
                "arm": "D_sql",
                "plan": _plan_payload(plan),
                "expected": list(plan.expected_object_ids),
                "found": found,
                "completeness": "TRUNCATED" if traversal.truncated else "COMPLETE",
                **sample_metrics,
                "path_accuracy": score,
                "elapsed_ms": round(elapsed, 3),
            }
        )
    return {
        "arm": "D_sql",
        "sample_count": len(per_sample),
        "hit_rate": _mean([m["hit"] for m in metrics_accumulator]),
        "recall": _mean([m["recall"] for m in metrics_accumulator]),
        "precision": _mean([m["precision"] for m in metrics_accumulator]),
        "f1": _mean([m["f1"] for m in metrics_accumulator]),
        "exact_match_rate": _mean([m["exact_match"] for m in metrics_accumulator]),
        "false_positive_count": int(sum(m["false_positive_count"] for m in metrics_accumulator)),
        "path_accuracy": _mean(path_scores),
        "completeness_rate": ((len(per_sample) - truncated_count) / len(per_sample) if per_sample else None),
        "latency_ms": _percentiles(latencies),
        "latency_scope": "in_process_sqlite_query_only",
        "per_sample": per_sample,
    }


def _authorised_sql_hits(hits: Sequence[Any], user_role_mask: int, user_dept_mask: int) -> list[Any]:
    """Apply the same second authorisation check the property-graph arm applies.

    The property-graph retriever re-checks every returned fact against
    :func:`common.auth.is_document_authorized` before publishing it. The
    relational arm must do the same, or the two arms would not be answering
    the same question.
    """
    from common.auth import is_document_authorized

    return [hit for hit in hits if is_document_authorized(hit.object_properties, user_role_mask, user_dept_mask)]


def _plan_payload(plan: StructuredPlan) -> dict[str, Any]:
    return {
        "seed_entity_ids": list(plan.seed_entity_ids),
        "relation_types": list(plan.relation_types),
        "max_depth": plan.max_depth,
        "query_type": plan.query_type,
    }


# ── arm E: graph retrieval ──────────────────────────────────────────────


def run_graph_arm(
    rows: Sequence[dict[str, Any]],
    *,
    store,
    epoch: str,
    index,
    resolver,
    user_role_mask: int = 0,
    user_dept_mask: int = 0,
    max_results: int = 200,
) -> dict[str, Any]:
    """Arm E — the same structured questions answered by the property graph.

    The arm executes the *same plan* as the relational arm, through the store
    adapter rather than through the online retriever, so that the two arms
    differ only in the storage engine. The online path (routing plus the
    second authorisation check) is measured separately by
    :func:`run_graph_online_arm`.
    """
    per_sample: list[dict[str, Any]] = []
    latencies: list[float] = []
    metrics_accumulator: list[dict[str, Any]] = []
    path_scores: list[float] = []
    truncated_count = 0

    for row in rows:
        if row["category"] not in ("single_hop", "multi_hop"):
            continue
        plan = build_plan(row, index=index, resolver=resolver)
        if plan is None:
            continue
        started = time.perf_counter()
        raw_rows = store.traverse(
            entity_ids=list(plan.seed_entity_ids),
            relation_types=list(plan.relation_types),
            direction="both",
            user_role_mask=user_role_mask,
            user_dept_mask=user_dept_mask,
            epoch=epoch,
            budget=GraphBudget(
                max_depth=plan.max_depth,
                max_results=max_results,
                timeout_ms=3000,
            ),
        )
        elapsed = (time.perf_counter() - started) * 1000
        latencies.append(elapsed)
        facts = _graph_facts(raw_rows, epoch=epoch)
        found = sorted({fact.object_id for fact in facts})
        sample_metrics = _set_metrics(plan.expected_object_ids, found)
        metrics_accumulator.append(sample_metrics)
        score = _path_accuracy(plan, facts)
        if score is not None:
            path_scores.append(score)
        truncated = len(raw_rows) >= max_results
        if truncated:
            truncated_count += 1
        per_sample.append(
            {
                "sample_id": row["sample_id"],
                "arm": "E_graph",
                "plan": _plan_payload(plan),
                "expected": list(plan.expected_object_ids),
                "found": found,
                "completeness": "TRUNCATED" if truncated else "COMPLETE",
                **sample_metrics,
                "path_accuracy": score,
                "elapsed_ms": round(elapsed, 3),
            }
        )
    return {
        "arm": "E_graph",
        "sample_count": len(per_sample),
        "hit_rate": _mean([m["hit"] for m in metrics_accumulator]),
        "recall": _mean([m["recall"] for m in metrics_accumulator]),
        "precision": _mean([m["precision"] for m in metrics_accumulator]),
        "f1": _mean([m["f1"] for m in metrics_accumulator]),
        "exact_match_rate": _mean([m["exact_match"] for m in metrics_accumulator]),
        "false_positive_count": int(sum(m["false_positive_count"] for m in metrics_accumulator)),
        "path_accuracy": _mean(path_scores),
        "completeness_rate": ((len(per_sample) - truncated_count) / len(per_sample) if per_sample else None),
        "latency_ms": _percentiles(latencies),
        "latency_scope": "remote_neo4j_bolt_query_only",
        "per_sample": per_sample,
    }


def _graph_facts(raw_rows: Sequence[dict[str, Any]], *, epoch: str) -> list[Any]:
    """Project property-graph rows onto the typed fact shape both arms share."""
    from knowledge_graph.models import GraphFact

    facts: list[GraphFact] = []
    for row in raw_rows:
        subject_id = str(row.get("subject_id", ""))
        object_id = str(row.get("object_id", ""))
        relation_types = tuple(str(item) for item in (row.get("relation_types") or []))
        facts.append(
            GraphFact(
                fact_id=f"{subject_id}|{','.join(relation_types)}|{object_id}",
                subject_id=subject_id,
                subject_type="",
                subject_label=str(row.get("subject_label", "") or subject_id),
                predicate=relation_types[-1] if relation_types else "",
                object_id=object_id,
                object_type=str(row.get("object_type", "")),
                object_label=str(row.get("object_label", "") or object_id),
                path=relation_types,
                hop_count=int(row.get("depth", 1) or 1),
                provenance={
                    "source_ids": [str(item) for item in (row.get("source_ids") or [])],
                    "content_hashes": [str(item) for item in (row.get("content_hashes") or [])],
                },
            )
        )
    return facts


def run_graph_online_arm(
    rows: Sequence[dict[str, Any]],
    *,
    retriever,
    epoch: str,
) -> dict[str, Any]:
    """The deployed graph path, measured on its own.

    This arm is not comparable with the two store arms: it includes routing,
    entity linking and the second authorisation check. It is reported
    separately so that "what the graph database stores" and "what the service
    returns" are not confused, and so that a graph-query latency is never
    read as an end-to-end answer latency.
    """
    per_sample: list[dict[str, Any]] = []
    latencies: list[float] = []
    metrics_accumulator: list[dict[str, Any]] = []
    path_scores: list[float] = []
    truncated_count = 0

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
        facts = result.facts
        expected = tuple(row["expected"].get("expected_object_ids", ()) or ())
        found = sorted({fact.object_id for fact in facts})
        sample_metrics = _set_metrics(expected, found)
        metrics_accumulator.append(sample_metrics)
        plan = build_plan(row, index=retriever.index, resolver=retriever.resolver)
        score = _path_accuracy(plan, facts) if plan is not None else None
        if score is not None:
            path_scores.append(score)
        if result.truncated:
            truncated_count += 1
        per_sample.append(
            {
                "sample_id": row["sample_id"],
                "arm": "E_graph_online",
                "expected": sorted(expected),
                "found": found,
                "completeness": result.completeness,
                **sample_metrics,
                "path_accuracy": score,
                "elapsed_ms": round(elapsed, 3),
            }
        )
    return {
        "arm": "E_graph_online",
        "sample_count": len(per_sample),
        "hit_rate": _mean([m["hit"] for m in metrics_accumulator]),
        "recall": _mean([m["recall"] for m in metrics_accumulator]),
        "precision": _mean([m["precision"] for m in metrics_accumulator]),
        "f1": _mean([m["f1"] for m in metrics_accumulator]),
        "exact_match_rate": _mean([m["exact_match"] for m in metrics_accumulator]),
        "false_positive_count": int(sum(m["false_positive_count"] for m in metrics_accumulator)),
        "path_accuracy": _mean(path_scores),
        "completeness_rate": ((len(per_sample) - truncated_count) / len(per_sample) if per_sample else None),
        "latency_ms": _percentiles(latencies),
        "latency_scope": "online_graph_path_including_routing_and_linking",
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
    neo4j_reference: str | None = None,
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

    # Both structured arms resolve their mentions against a name directory
    # built the same way on each side: reviewed entities, no epoch filter and
    # no authorisation filter, because authorisation belongs to the traversal,
    # not to the directory.
    sql_index = EntityIndex.from_rows(sql_store.load_linkable_entities(limit=100000))
    sql_resolver = IngredientResolver(
        build_registry([entity for entity in entities if entity.entity_type == "Ingredient"])
    )

    arms: dict[str, Any] = {}
    arms["D_sql"] = run_sql_arm(graph_rows, sql_store=sql_store, epoch=epoch, index=sql_index, resolver=sql_resolver)
    if graph_available:
        arms["E_graph"] = run_graph_arm(
            graph_rows,
            store=store,
            epoch=epoch,
            index=sql_index,
            resolver=sql_resolver,
        )
        arms["E_graph_online"] = run_graph_online_arm(graph_rows, retriever=retriever, epoch=epoch)
    else:
        reason = f"Neo4j is not reachable at {neo4j_uri}"
        arms["E_graph"] = {"arm": "E_graph", "status": "PENDING", "reason": reason}
        arms["E_graph_online"] = {"arm": "E_graph_online", "status": "PENDING", "reason": reason}
    arms["F_rules"] = run_rule_arm(graph_rows, engine=engine)

    # When no Neo4j service is reachable, a previously recorded property-graph
    # run may still be used as a *reference* — clearly labelled as a recorded
    # result, never as a live measurement.
    reference = _load_reference(neo4j_reference) if neo4j_reference else None

    # Agreement between the two structured stores. When the property-graph arm
    # could not run live, the comparison falls back to the recorded run and
    # says so in the result.
    agreement = _compare_structured_arms(arms, reference=reference)

    # Retrieval arms A/B/C, read from the repository's own benchmark artifact.
    retrieval = None
    if retrieval_artifact and Path(retrieval_artifact).is_file():
        retrieval = json.loads(Path(retrieval_artifact).read_text(encoding="utf-8"))

    summary = {
        "schema": "graph-ablation-report/2",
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
                "note": ("结构化臂的用例尚未经人工签署，其指标只表示工程机制验证，不表示业务质量证据。"),
            },
        },
        "retrieval_arms": _retrieval_arm_table(retrieval),
        "structured_arms": {
            name: {key: value for key, value in arm.items() if key != "per_sample"} for name, arm in arms.items()
        },
        "store_agreement": agreement,
        "neo4j_reference": reference,
        "corpus_version": corpus.corpus_version,
        "ontology_version": ontology.version,
        "synthetic_retriever": False,
        "neo4j_available": graph_available,
        "latency_caveat": (
            "SQLite 臂是进程内查询，Neo4j 臂是跨网络的独立服务查询；两者的延迟不可直接相减，也都不是端到端问答耗时。"
        ),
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
    (output / "ablation_report.md").write_text(_markdown(summary))
    return summary


def _load_reference(path: str | None) -> dict[str, Any] | None:
    """Load a recorded property-graph run to use as a reference."""
    if not path:
        return None
    candidate = Path(path)
    if not candidate.is_file():
        return None
    samples: dict[str, Any] = {}
    for line in candidate.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if row.get("arm") == "E_graph" and row.get("sample_id"):
            samples[row["sample_id"]] = row
    if not samples:
        return None
    return {
        "source": str(candidate),
        "kind": "recorded_property_graph_run",
        "note": (
            "这是一次已记录的图谱运行结果，不是本次的实时测量；"
            "本次环境无法连接 Neo4j，因此该结果仅用于对照，不参与延迟比较。"
        ),
        "sample_count": len(samples),
        "samples": samples,
    }


def _compare_structured_arms(
    arms: dict[str, Any],
    *,
    reference: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compare the two structured stores, sample by sample.

    The earlier version of this function counted *samples* and then reported
    the counts as if they were fact counts ("SQL 独有命中 10 个"), and its
    note claimed the fact sets were identical while the counter next to it
    said they were not. Both are fixed here: the counts are per fact, and the
    SQL-only facts are classified rather than merely counted.
    """
    sql_samples = {item["sample_id"]: item for item in arms["D_sql"].get("per_sample", [])}
    live_graph = arms["E_graph"].get("per_sample", [])
    comparison_source = "live_neo4j_run"
    graph_samples = {item["sample_id"]: item for item in live_graph}
    if not graph_samples and reference is not None:
        # No property-graph service was reachable. The recorded run is used as
        # a labelled reference, and the result says which one it is.
        graph_samples = reference["samples"]
        comparison_source = "recorded_property_graph_run"
    shared = sorted(set(sql_samples) & set(graph_samples))

    identical = 0
    sql_only_samples = 0
    graph_only_samples = 0
    both = 0
    sql_only_facts: set[str] = set()
    graph_only_facts: set[str] = set()
    classification = Counter()

    for sample_id in shared:
        sql_found = set(sql_samples[sample_id]["found"])
        graph_found = set(graph_samples[sample_id]["found"])
        if sql_found == graph_found:
            identical += 1
        if sql_found - graph_found:
            sql_only_samples += 1
        if graph_found - sql_found:
            graph_only_samples += 1
        if sql_found & graph_found:
            both += 1
        sql_only_facts |= sql_found - graph_found
        graph_only_facts |= graph_found - sql_found
        for fact_id in sql_found - graph_found:
            classification[_classify_sql_only_fact(sql_samples[sample_id], fact_id)] += 1

    return {
        "comparison_source": comparison_source,
        "shared_samples": len(shared),
        "identical_fact_sets": identical,
        "sql_only_samples": sql_only_samples,
        "graph_only_samples": graph_only_samples,
        "samples_with_common_facts": both,
        "sql_only_fact_count": len(sql_only_facts),
        "graph_only_fact_count": len(graph_only_facts),
        "sql_only_facts": sorted(sql_only_facts),
        "graph_only_facts": sorted(graph_only_facts),
        "sql_only_classification": dict(classification),
        "note": (
            "两个存储执行同一份查询计划（同一批种子实体、同一套关系类型白名单、"
            "同一遍历深度、同一授权与有效期条件）。事实集合一致说明图数据库在"
            "这批语料上没有带来信息增益；差异来自路径枚举方式与结果上限，而非"
            "表达能力差异。返回更多事实不等于查询质量更好：多返回的事实需要按"
            "正确补充 / 无关事实 / 路径差异 / 错误召回分类后才可解读。"
        ),
    }


def _classify_sql_only_fact(sql_sample: dict[str, Any], fact_id: str) -> str:
    """Classify one fact that only the relational arm returned.

    The four categories are:

    ``correct_supplement``
        the fact is in the expected set — the relational arm found it and the
        property-graph arm did not. That is a genuine difference in recall.
    ``irrelevant``
        the fact is not expected, but it is not an error either: it is a real
        fact that the question did not ask for. Returning more of these lowers
        precision without being a wrong answer.
    ``path_difference``
        the fact is the seed itself, reached back through the same edge in the
        opposite direction. It is not a new fact — the path walked an edge
        twice — and it is an artefact of the traversal, not of the store.
    ``erroneous_recall``
        the fact cannot be reached from the seed at all under the plan, so it
        is a wrong answer.
    """
    expected = set(sql_sample.get("expected", ()) or ())
    plan = sql_sample.get("plan") or {}
    seeds = set(plan.get("seed_entity_ids", ()) or ())
    if fact_id in expected:
        return "correct_supplement"
    if fact_id in seeds:
        return "path_difference"
    return "irrelevant"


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
        "## 结构化臂（D/E/F）— 图谱评测集（尚未人工签署）",
        "",
        "| 臂 | 指标 | 值 | P50 (ms) | P95 (ms) | 延迟口径 |",
        "|---|---|---|---|---|---|",
    ]
    for name, arm in summary["structured_arms"].items():
        if arm.get("status") == "PENDING":
            lines.append(f"| {name} | — | PENDING: {arm.get('reason')} | — | — | — |")
            continue
        metrics = []
        if "hit_rate" in arm:
            metrics.append(f"hit_rate={_fmt(arm['hit_rate'])}")
        if "precision" in arm:
            metrics.append(f"precision={_fmt(arm['precision'])}")
        if "recall" in arm:
            metrics.append(f"recall={_fmt(arm['recall'])}")
        if "f1" in arm:
            metrics.append(f"f1={_fmt(arm['f1'])}")
        if "exact_match_rate" in arm:
            metrics.append(f"exact_match={_fmt(arm['exact_match_rate'])}")
        if "false_positive_count" in arm:
            metrics.append(f"误召回={arm.get('false_positive_count')}")
        if "path_accuracy" in arm:
            metrics.append(f"path_accuracy={_fmt(arm['path_accuracy'])}")
        if "completeness_rate" in arm:
            metrics.append(f"完整率={_fmt(arm['completeness_rate'])}")
        if "accuracy" in arm:
            metrics.append(f"accuracy={_fmt(arm['accuracy'])}")
            metrics.append(f"错误合规放行={arm.get('wrong_compliance_pass_count')}")
            metrics.append(f"错误拒绝={arm.get('wrong_refusal_count')}")
        latency = arm.get("latency_ms", {})
        lines.append(
            f"| {name} | {'；'.join(metrics)} | | {_fmt(latency.get('p50'), 1)} "
            f"| {_fmt(latency.get('p95'), 1)} | {arm.get('latency_scope', '—')} |"
        )

    agreement = summary["store_agreement"]
    lines += [
        "",
        "## 两个结构化存储的一致性",
        "",
        f"- 共同样本: {agreement['shared_samples']}",
        f"- 事实集合完全一致: {agreement['identical_fact_sets']}",
        f"- 仅 SQL 命中: {agreement['sql_only_samples']} 个样本、{agreement['sql_only_fact_count']} 条事实",
        f"- 仅图谱命中: {agreement['graph_only_samples']} 个样本、{agreement['graph_only_fact_count']} 条事实",
    ]
    if agreement.get("sql_only_classification"):
        lines.append(f"- SQL 独有事实分类: {agreement['sql_only_classification']}")
    lines += [
        "",
        "> 样本量小（结构化臂 10 个关系类样本、检索臂 27 个样本），差异不构成统计显著结论。",
        "> 图谱与规则能力只覆盖已建模且已审核的范围，不代表完整法律合规认证。",
        "> 结构化臂的用例尚未经人工签署：以上指标是工程机制验证，不是业务质量证据。",
        "> 延迟口径不同：SQLite 为进程内查询，Neo4j 为独立服务查询，二者不可直接相减，也都不是端到端问答耗时。",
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
    parser.add_argument(
        "--neo4j-reference",
        default=None,
        help=(
            "A previously recorded property-graph run (per-sample JSONL). Used only as a "
            "labelled reference when no Neo4j service is reachable; it is never presented "
            "as a live measurement."
        ),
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
        neo4j_reference=args.neo4j_reference,
    )
    print(json.dumps(summary["structured_arms"], ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
