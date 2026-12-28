"""Graph retrieval path for the cosmetics RAG system.

The retriever answers the questions that a flat text index answers badly:
"which clause covers this ingredient", "what is the limit and where does it
come from", "show the evidence chain".

Design commitments:

* **Bounded.** Traversal depth, result count, candidate count and execution
  time are all capped by the adapter, and the relation types that may be
  traversed are whitelisted per query type.
* **Authorised twice.** The authorisation predicate is part of the Cypher
  query, and the returned facts are re-checked in Python against the same
  predicate the rest of the system uses
  (:func:`common.auth.is_document_authorized`). A fact that fails either
  check is dropped.
* **Typed output.** The result is a
  :class:`knowledge_graph.models.GraphRetrievalResult`. It is handed to the
  pipeline next to the flat recall list, never inside it, so a CrossEncoder
  score cannot drop a rule verdict or a path.
* **Fail closed on the graph, degrade honestly elsewhere.** When the graph
  database is unavailable the retriever reports the degradation and returns
  an empty result; it never fabricates a fact.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from common.auth import is_document_authorized
from common.release_contract import rule_engine_capability_enabled
from knowledge_graph.disambiguation import (
    IngredientResolver,
    build_registry,
    is_generic_name,
)
from knowledge_graph.models import GraphFact, GraphRetrievalResult, RuleFinding
from knowledge_graph.routing import (
    ALLOWED_RELATIONS,
    MAX_DEPTH,
    GraphQueryType,
    RouteDecision,
    candidate_mentions,
    classify_query,
)
from knowledge_graph.store import GraphBudget, GraphStoreError, Neo4jGraphStore

logger = logging.getLogger(__name__)

#: Entity types the linker indexes.
LINKABLE_TYPES: tuple[str, ...] = (
    "Ingredient",
    "Regulation",
    "RegulationClause",
    "ProductCategory",
    "Market",
    "RestrictionRule",
)


@dataclass
class EntityIndex:
    """A label -> entity id index built from the graph.

    A label can map to **several** entity ids: the approved corpus contains
    real collisions (``CI 42090`` occurs three times, ``神经酰胺 EOP`` twice).
    The index therefore never collapses them, and the linker never picks one
    of them by itself — an ambiguous label is reported as ambiguous instead.
    """

    by_type: dict[str, dict[str, list[str]]] = field(default_factory=dict)
    labels: dict[str, list[str]] = field(default_factory=dict)
    #: Case-folded label lookup, so that a mention that differs only in case
    #: or surrounding whitespace resolves in one dictionary probe.
    folded: dict[str, dict[str, list[str]]] = field(default_factory=dict)

    @classmethod
    def from_rows(cls, rows: Iterable[Mapping[str, Any]]) -> EntityIndex:
        index = cls()
        for row in rows:
            node_type = str(row.get("node_type", ""))
            entity_id = str(row.get("entity_id", ""))
            label = str(row.get("label", "") or "")
            if not entity_id:
                continue
            table = index.by_type.setdefault(node_type, {})
            bucket = table.setdefault(label, [])
            if entity_id not in bucket:
                bucket.append(entity_id)
            folded_table = index.folded.setdefault(node_type, {})
            folded_bucket = folded_table.setdefault(label.strip().lower(), [])
            if entity_id not in folded_bucket:
                folded_bucket.append(entity_id)
            if entity_id not in index.labels.setdefault(node_type, []):
                index.labels[node_type].append(entity_id)
        return index

    def find(self, node_type: str, needle: str) -> list[str]:
        """Every entity id whose label matches ``needle``.

        An empty list means "no match"; more than one means "ambiguous".
        """
        table = self.by_type.get(node_type, {})
        if needle in table:
            return list(table[needle])
        folded = self.folded.get(node_type, {}).get(needle.strip().lower())
        if folded:
            return list(folded)
        return []

    def size(self) -> int:
        return sum(len(values) for values in self.labels.values())

    def ambiguous_labels(self) -> dict[str, list[str]]:
        """Labels that more than one entity shares."""
        result: dict[str, list[str]] = {}
        for node_type, table in self.by_type.items():
            for label, entity_ids in table.items():
                if len(entity_ids) > 1:
                    result[f"{node_type}:{label}"] = list(entity_ids)
        return result


@dataclass
class GraphRequest:
    """One graph retrieval request."""

    query: str
    user_role_mask: int
    user_dept_mask: int
    epoch: str
    as_of: str | None = None
    max_depth: int | None = None
    max_results: int | None = None


def link_entities_with(
    query: str,
    *,
    index: EntityIndex,
    resolver: IngredientResolver,
    max_candidates: int = 50,
) -> list[str]:
    """Resolve the entities a question mentions.

    Only entities that exist in the store are returned. The linker never
    merges two entities on name similarity alone; see
    :mod:`knowledge_graph.disambiguation`.

    The function is deliberately store-agnostic so that the property-graph
    arm and the relational arm of the ablation are compared on the *store*,
    not on two different linkers.
    """
    linked: list[str] = []
    seen: set[str] = set()
    for mention in candidate_mentions(query):
        entity_id = _match_label(mention, index=index, resolver=resolver)
        if entity_id and entity_id not in seen:
            seen.add(entity_id)
            linked.append(entity_id)
        if len(linked) >= max_candidates:
            break
    return linked


def _match_label(
    mention: str,
    *,
    index: EntityIndex,
    resolver: IngredientResolver,
) -> str | None:
    """Resolve one mention to exactly one entity, or nothing.

    A label that several entities share is *not* resolved: the linker
    refuses to pick one, because the corpus really does contain different
    rows with the same name and picking the first of them would silently
    merge them.
    """
    for node_type in LINKABLE_TYPES:
        if node_type == "Ingredient":
            continue
        matches = index.find(node_type, mention)
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            logger.debug(
                "ambiguous graph mention %r for %s (%d candidates); not resolved",
                mention,
                node_type,
                len(matches),
            )
            continue
    # Ingredient names are matched through the dedicated resolver, which
    # understands the catalogue's generic-name markers and refuses to
    # merge rows that merely share a name. The cheap lookup is used first
    # so that the online path does not run the full resolution for every
    # candidate substring of the question.
    records, _basis = resolver.lookup(mention)
    if not records:
        return None
    if len(records) > 1:
        logger.debug(
            "ambiguous ingredient mention %r (%d candidates); not resolved",
            mention,
            len(records),
        )
        return None
    record = records[0]
    if is_generic_name(record.zh_name):
        return None
    return record.entity_id


class GraphRetriever:
    """Retrieve typed facts from the cosmetics property graph."""

    def __init__(
        self,
        store: Neo4jGraphStore,
        *,
        budget: GraphBudget | None = None,
        index: EntityIndex | None = None,
    ):
        self._store = store
        self._budget = budget or GraphBudget()
        self._index = index
        self._resolver: IngredientResolver | None = None

    # ── index ─────────────────────────────────────────────────────────

    @property
    def index(self) -> EntityIndex:
        if self._index is None:
            self._index = self._load_index()
        return self._index

    def _load_index(self) -> EntityIndex:
        rows = self._store.load_linkable_entities(limit=100000)
        return EntityIndex.from_rows(rows)

    def refresh_index(self) -> EntityIndex:
        """Reload the entity index after a graph rebuild."""
        self._index = self._load_index()
        return self._index

    @property
    def resolver(self) -> IngredientResolver:
        if self._resolver is None:
            rows = [
                row for row in self._store.load_linkable_entities(limit=100000) if row.get("node_type") == "Ingredient"
            ]
            entities = [_RowEntity(row) for row in rows]
            self._resolver = IngredientResolver(build_registry(entities))
        return self._resolver

    # ── linking ───────────────────────────────────────────────────────

    def link_entities(self, query: str) -> list[str]:
        """Resolve the entities a question mentions.

        Only entities that exist in the graph are returned. The linker never
        merges two entities on name similarity alone; see
        :mod:`knowledge_graph.disambiguation`.
        """
        return link_entities_with(
            query,
            index=self.index,
            resolver=self.resolver,
            max_candidates=self._budget.max_candidates,
        )

    # ── routing ───────────────────────────────────────────────────────

    def route(self, query: str, *, has_formula_context: bool = False) -> RouteDecision:
        """Classify a query, tolerating an unavailable graph database.

        A graph outage must not raise into the request path: the pipeline
        falls back to the ordinary document path, and any task that genuinely
        depends on the graph reports that it cannot be confirmed.
        """
        try:
            linked = self.link_entities(query)
        except GraphStoreError as exc:
            logger.warning("graph entity linking failed: %s", type(exc).__name__)
            return RouteDecision(
                GraphQueryType.NONE,
                (f"graph store unavailable: {type(exc).__name__}",),
                (),
                degraded=True,
                degraded_reason=f"graph_store_error:{type(exc).__name__}",
            )
        return classify_query(query, linked_entities=linked, has_formula_context=has_formula_context)

    # ── retrieval ─────────────────────────────────────────────────────

    def retrieve(self, request: GraphRequest) -> GraphRetrievalResult:
        """Run one bounded, authorised graph retrieval."""
        started = time.perf_counter()
        decision = self.route(request.query)
        result = GraphRetrievalResult(
            doc_version_epoch=request.epoch,
        )
        if decision.degraded:
            # The graph could not be reached at all. That is a degradation,
            # not a "no answer": a task that depends on the graph must say so
            # instead of quietly answering as if the graph had been consulted.
            result.degraded = True
            result.degraded_reason = decision.degraded_reason
            result.elapsed_ms = (time.perf_counter() - started) * 1000
            return result
        if not decision.uses_graph:
            result.elapsed_ms = (time.perf_counter() - started) * 1000
            return result

        relation_types = ALLOWED_RELATIONS.get(decision.query_type, ())
        if not relation_types:
            result.elapsed_ms = (time.perf_counter() - started) * 1000
            return result

        depth = request.max_depth or MAX_DEPTH.get(decision.query_type, self._budget.max_depth)
        budget = GraphBudget(
            max_depth=min(depth, self._budget.max_depth),
            max_results=request.max_results or self._budget.max_results,
            timeout_ms=self._budget.timeout_ms,
            max_candidates=self._budget.max_candidates,
        )

        try:
            rows = self._store.traverse(
                entity_ids=decision.matched_entities,
                relation_types=list(relation_types),
                user_role_mask=request.user_role_mask,
                user_dept_mask=request.user_dept_mask,
                epoch=request.epoch,
                budget=budget,
                as_of=request.as_of,
                direction="both",
            )
        except GraphStoreError as exc:
            logger.warning("graph traversal failed: %s", type(exc).__name__)
            result.degraded = True
            result.degraded_reason = f"graph_store_error:{type(exc).__name__}"
            result.elapsed_ms = (time.perf_counter() - started) * 1000
            return result

        facts: list[GraphFact] = []
        for row in rows:
            fact = self._row_to_fact(row, request)
            if fact is None:
                continue
            facts.append(fact)

        result.facts = facts
        result.entity_ids = list(decision.matched_entities)
        result.path_count = len(facts)
        result.max_hops = max((fact.hop_count for fact in facts), default=0)
        result.truncated = len(rows) >= budget.max_results
        result.completeness = "TRUNCATED" if result.truncated else "COMPLETE"
        result.elapsed_ms = (time.perf_counter() - started) * 1000
        return result

    # ── internals ─────────────────────────────────────────────────────

    def _row_to_fact(self, row: Mapping[str, Any], request: GraphRequest) -> GraphFact | None:
        subject_id = str(row.get("subject_id", ""))
        object_id = str(row.get("object_id", ""))
        object_properties = row.get("object_properties") or {}
        subject_label = str(row.get("subject_label", "") or subject_id)
        object_label = str(row.get("object_label", "") or object_id)
        relation_types = [str(item) for item in (row.get("relation_types") or [])]
        source_ids = [str(item) for item in (row.get("source_ids") or [])]
        content_hashes = [str(item) for item in (row.get("content_hashes") or [])]

        metadata = {
            "role_mask": object_properties.get("role_mask"),
            "dept_mask": object_properties.get("dept_mask"),
        }
        if not is_document_authorized(metadata, request.user_role_mask, request.user_dept_mask):
            # Second authorisation check: the Cypher predicate is the primary
            # boundary, this is the backstop that makes a mistake in one of
            # them fail closed rather than leak. Missing or malformed masks
            # are not defaulted to the public sentinel.
            return None

        evidence_chunk_ids = _as_id_tuple(object_properties.get("chunk_id"))
        evidence_doc_ids = _as_id_tuple(object_properties.get("doc_id"))
        try:
            confidence = Decimal(str(object_properties.get("confidence", "1")))
        except Exception:  # pragma: no cover - defensive
            confidence = Decimal("0")

        return GraphFact(
            fact_id=f"{subject_id}|{','.join(relation_types)}|{object_id}",
            subject_id=subject_id,
            subject_type="",
            subject_label=subject_label,
            predicate=relation_types[-1] if relation_types else "",
            object_id=object_id,
            object_type=str(row.get("object_type", "")),
            object_label=object_label,
            path=tuple(relation_types),
            hop_count=int(row.get("depth", 1) or 1),
            evidence_chunk_ids=evidence_chunk_ids,
            evidence_doc_ids=evidence_doc_ids,
            provenance={
                "source_ids": source_ids,
                "content_hashes": content_hashes,
            },
            confidence=confidence,
            role_mask=metadata["role_mask"],
            dept_mask=metadata["dept_mask"],
            extra={"object_properties": dict(object_properties)},
        )


def _as_id_tuple(value: Any) -> tuple[str, ...]:
    """Normalise an evidence id that may be a string or a list of strings."""
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,) if value else ()
    if isinstance(value, list | tuple | set):
        return tuple(str(item) for item in value if item)
    return (str(value),)


class _RowEntity:
    """Adapter that lets the disambiguation registry read graph rows."""

    def __init__(self, row: Mapping[str, Any]):
        self.entity_id = str(row.get("entity_id", ""))
        properties = dict(row.get("properties") or {})
        self.properties = properties


class RuleEngineDisabled(RuntimeError):
    """Raised when a deterministic rule check is attempted while the capability is off."""


@dataclass
class RuleCheckService:
    """Run the deterministic rule engine against a formula fact.

    This is the **online-facing** entry point to the rule engine. It is gated:
    the capability is closed by default, the industrial profile refuses it
    outright, and a caller that reaches it while the capability is off gets an
    error rather than a verdict.

    The offline benchmark paths (``benchmarks/graph_retrieval.py``,
    ``benchmarks/graph_ablation.py``) drive :class:`rules.engine.RuleEngine`
    directly and are deliberately not gated by the online switch — they are
    experiments, not a service.
    """

    engine: Any
    #: When true, a missing rule set must not silently produce "no problem".
    fail_closed: bool = True

    def check(self, formula: Any, *, as_of: Any = None, mode: Any = None) -> list[RuleFinding]:
        from rules.types import EvaluationMode

        if not rule_engine_capability_enabled():
            raise RuleEngineDisabled(
                "the deterministic rule engine is not an admitted online capability; "
                "see docs/decisions/ADR-002-knowledge-graph.md"
            )

        outcomes = self.engine.evaluate(
            formula,
            as_of=as_of,
            mode=mode or EvaluationMode.CURRENT,
        )
        return [
            RuleFinding(
                rule_id=outcome.rule_id,
                rule_title=outcome.rule_title,
                status=outcome.status.value,
                reason=outcome.reason,
                regulation_version=outcome.regulation_version,
                authority_level=outcome.authority_level.value,
                is_compliance_determination=outcome.is_compliance_determination,
                clause_refs=tuple(outcome.clause_refs),
                matched_conditions=tuple(outcome.matched_conditions),
                missing_data=tuple(outcome.missing_data),
                reasoning=tuple(outcome.reasoning),
                input_facts=dict(outcome.input_facts),
            )
            for outcome in outcomes
        ]


__all__ = [
    "EntityIndex",
    "GraphRequest",
    "GraphRetriever",
    "LINKABLE_TYPES",
    "RuleCheckService",
    "RuleEngineDisabled",
]
