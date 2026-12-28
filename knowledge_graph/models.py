"""Typed data contracts for the cosmetics knowledge graph.

Two things are modelled explicitly here because the retrieval contract depends
on them:

``GraphEntity`` / ``GraphRelation``
    The schema-conformant shape of a node and an edge. Every one of them
    carries the source/provenance envelope declared by the ontology.

``GraphFact`` / ``RuleFinding``
    The *typed* payloads that travel next to the flat recall list. They are
    never folded into the ranking path: a CrossEncoder score cannot reorder a
    rule verdict, and a rule verdict cannot be dropped because it ranked low.

The canonical fact model is a **typed edge with a provenance envelope**, not a
reified assertion node. Neo4j stores several relationships between the same
pair of nodes, so the same business fact can be asserted by several sources,
under different permission masks and under different regulation versions
without any of them overwriting the others. The trade-off against a reified
``(:Fact)`` node is recorded in ``docs/decisions/ADR-002-knowledge-graph.md``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

# ── identifier helpers ──────────────────────────────────────────────────
#
# Entity ids are stable, human-traceable strings derived from the corpus
# logical id or from a catalogue key. They never contain the corpus version,
# so a re-published corpus keeps the same ids and the graph can be updated
# incrementally instead of rebuilt from scratch.


def ingredient_id(catalogue_no: str) -> str:
    return f"ingredient:nmpa-used-2021:{catalogue_no}"


def regulation_id(slug: str) -> str:
    return f"regulation:{slug}"


def clause_id(regulation_slug: str, ordinal: str) -> str:
    return f"clause:{regulation_slug}:{ordinal}"


def category_id(kind: str) -> str:
    return f"category:{kind}"


def market_id(code: str) -> str:
    return f"market:{code}"


def rule_id(catalogue_no: str, category_kind: str) -> str:
    return f"rule:nmpa-used-2021:{catalogue_no}:{category_kind}"


# ── graph records ───────────────────────────────────────────────────────


class GraphEntity(BaseModel):
    """One schema-conformant graph node."""

    model_config = ConfigDict(frozen=True)

    entity_id: str
    entity_type: str
    properties: Mapping[str, Any] = Field(default_factory=dict)

    def prop(self, name: str, default: Any = None) -> Any:
        return self.properties.get(name, default)


class GraphRelation(BaseModel):
    """One schema-conformant, provenance-carrying graph edge."""

    model_config = ConfigDict(frozen=True)

    relation_id: str
    relation_type: str
    subject_id: str
    object_id: str
    subject_type: str
    object_type: str
    properties: Mapping[str, Any] = Field(default_factory=dict)

    def prop(self, name: str, default: Any = None) -> Any:
        return self.properties.get(name, default)


@dataclass(frozen=True)
class Provenance:
    """Where a fact came from and how it was produced."""

    source_id: str
    doc_id: str
    chunk_id: str | None
    content_hash: str
    provenance: str
    extraction_method: str
    confidence: Decimal
    review_status: str
    ontology_version: str
    graph_version: str
    doc_version_epoch: str

    def envelope(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "doc_id": self.doc_id,
            "chunk_id": self.chunk_id,
            "content_hash": self.content_hash,
            "provenance": self.provenance,
            "extraction_method": self.extraction_method,
            "confidence": str(self.confidence),
            "review_status": self.review_status,
            "ontology_version": self.ontology_version,
            "graph_version": self.graph_version,
            "doc_version_epoch": self.doc_version_epoch,
        }


class GraphFact(BaseModel):
    """A retrieved fact with its full path and evidence.

    This is the typed contract that the graph retrieval path hands to the
    pipeline. It is deliberately separate from ``RecallResult``: the flat list
    is ranked, this one is not.
    """

    model_config = ConfigDict(frozen=True)

    fact_id: str
    subject_id: str
    subject_type: str
    subject_label: str
    predicate: str
    object_id: str
    object_type: str
    object_label: str
    path: tuple[str, ...] = ()
    hop_count: int = 0
    evidence_chunk_ids: tuple[str, ...] = ()
    evidence_doc_ids: tuple[str, ...] = ()
    provenance: Mapping[str, Any] = Field(default_factory=dict)
    confidence: Decimal = Decimal("0")
    role_mask: int = 0
    dept_mask: int = 0
    extra: Mapping[str, Any] = Field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


class RuleFinding(BaseModel):
    """A rule evaluation carried alongside the retrieval evidence."""

    model_config = ConfigDict(frozen=True)

    rule_id: str
    rule_title: str
    status: str
    reason: str
    regulation_version: str
    authority_level: str
    is_compliance_determination: bool = False
    clause_refs: tuple[str, ...] = ()
    matched_conditions: tuple[str, ...] = ()
    missing_data: tuple[str, ...] = ()
    reasoning: tuple[str, ...] = ()
    input_facts: Mapping[str, Any] = Field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


@dataclass
class GraphRetrievalResult:
    """The typed output of one graph retrieval request."""

    facts: list[GraphFact] = field(default_factory=list)
    rule_findings: list[RuleFinding] = field(default_factory=list)
    entity_ids: list[str] = field(default_factory=list)
    truncated: bool = False
    completeness: str = "COMPLETE"
    path_count: int = 0
    max_hops: int = 0
    elapsed_ms: float = 0.0
    degraded: bool = False
    degraded_reason: str = ""
    graph_version: str = ""
    doc_version_epoch: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "facts": [fact.as_dict() for fact in self.facts],
            "rule_findings": [finding.as_dict() for finding in self.rule_findings],
            "entity_ids": list(self.entity_ids),
            "truncated": self.truncated,
            "completeness": self.completeness,
            "path_count": self.path_count,
            "max_hops": self.max_hops,
            "elapsed_ms": self.elapsed_ms,
            "degraded": self.degraded,
            "degraded_reason": self.degraded_reason,
            "graph_version": self.graph_version,
            "doc_version_epoch": self.doc_version_epoch,
        }


def permission_of(metadata: Mapping[str, Any] | None) -> tuple[int, int]:
    """Extract the (role_mask, dept_mask) pair from a metadata mapping."""
    if not isinstance(metadata, Mapping):
        return (0, 0)
    role = metadata.get("role_mask")
    dept = metadata.get("dept_mask")
    role_int = role if role.__class__ is int else 0
    dept_int = dept if dept.__class__ is int else 0
    return (role_int, dept_int)


def sequence_to_tuple(values: Sequence[Any] | None) -> tuple[Any, ...]:
    return tuple(values or ())
