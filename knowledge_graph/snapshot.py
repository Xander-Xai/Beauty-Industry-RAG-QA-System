"""Graph snapshot build, verification, sealing and epoch consistency.

The lifecycle mirrors the one the vector and full-text indexes already use:

    build -> verify -> seal -> (human) activate

Activation is never automatic. A sealed graph carries a marker that binds it
to the knowledge epoch, so an online process can refuse to serve a graph whose
epoch does not match the epoch it is serving text from.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from knowledge_graph.models import GraphEntity, GraphRelation
from ontology.schema import Ontology, ValidationIssue
from ontology.validator import (
    detect_duplicate_entities,
    detect_duplicate_relations,
    validate_entity,
    validate_relation,
)

SNAPSHOT_SCHEMA = "cosmetics-graph-snapshot/1"


class SnapshotError(RuntimeError):
    """Raised when a snapshot cannot be built or does not verify."""


@dataclass
class SnapshotReport:
    """The outcome of verifying one graph snapshot."""

    graph_version: str
    doc_version_epoch: str
    ontology_version: str
    node_count: int = 0
    relation_count: int = 0
    entity_type_counts: dict[str, int] = field(default_factory=dict)
    relation_type_counts: dict[str, int] = field(default_factory=dict)
    validation_issues: list[ValidationIssue] = field(default_factory=list)
    provenance_coverage: float = 0.0
    reviewed_ratio: float = 0.0
    content_hash: str = ""
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema": SNAPSHOT_SCHEMA,
            "graph_version": self.graph_version,
            "doc_version_epoch": self.doc_version_epoch,
            "ontology_version": self.ontology_version,
            "node_count": self.node_count,
            "relation_count": self.relation_count,
            "entity_type_counts": self.entity_type_counts,
            "relation_type_counts": self.relation_type_counts,
            "validation_issues": [issue.model_dump(mode="json") for issue in self.validation_issues],
            "provenance_coverage": round(self.provenance_coverage, 6),
            "reviewed_ratio": round(self.reviewed_ratio, 6),
            "content_hash": self.content_hash,
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "ok": self.ok,
        }


def _fingerprint(entities: Sequence[GraphEntity], relations: Sequence[GraphRelation]) -> str:
    """Stable SHA-256 over the graph content.

    The fingerprint changes when any node, edge or provenance field changes,
    which is what makes it usable as a cache-invalidation signal and as the
    content digest recorded in the sealed marker.
    """
    entity_payload = sorted(
        (
            entity.entity_id,
            entity.entity_type,
            json.dumps(dict(entity.properties), sort_keys=True, ensure_ascii=False, default=str),
        )
        for entity in entities
    )
    relation_payload = sorted(
        (
            relation.relation_id,
            relation.relation_type,
            relation.subject_id,
            relation.object_id,
            json.dumps(dict(relation.properties), sort_keys=True, ensure_ascii=False, default=str),
        )
        for relation in relations
    )
    blob = json.dumps(
        {"entities": entity_payload, "relations": relation_payload},
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def verify_snapshot(
    entities: Sequence[GraphEntity],
    relations: Sequence[GraphRelation],
    ontology: Ontology,
    *,
    graph_version: str,
    doc_version_epoch: str,
) -> SnapshotReport:
    """Verify that a candidate graph is schema-conformant and fully provenanced.

    A snapshot fails verification when

    * any entity or relation violates the ontology;
    * an entity id or relation id is duplicated;
    * a fact has no provenance (source id, document, content hash);
    * a fact is not reviewed — unreviewed facts may be *present* in a
      candidate build, but they must be counted and reported, and they are
      excluded from the online index by the retrieval filter;
    * the graph claims an epoch other than the one it was built for.
    """
    report = SnapshotReport(
        graph_version=graph_version,
        doc_version_epoch=doc_version_epoch,
        ontology_version=ontology.version,
        node_count=len(entities),
        relation_count=len(relations),
    )

    for entity in entities:
        report.entity_type_counts[entity.entity_type] = report.entity_type_counts.get(entity.entity_type, 0) + 1
        report.validation_issues.extend(
            validate_entity(ontology, entity.entity_type, entity.entity_id, entity.properties)
        )
    for relation in relations:
        report.relation_type_counts[relation.relation_type] = (
            report.relation_type_counts.get(relation.relation_type, 0) + 1
        )
        report.validation_issues.extend(
            validate_relation(
                ontology,
                relation.relation_type,
                relation.subject_type,
                relation.object_type,
                relation.relation_id,
                relation.properties,
            )
        )

    report.validation_issues.extend(
        detect_duplicate_entities((entity.entity_type, entity.entity_id) for entity in entities)
    )
    report.validation_issues.extend(
        detect_duplicate_relations(
            (relation.relation_id, relation.relation_type, relation.subject_id, relation.object_id)
            for relation in relations
        )
    )

    for issue in report.validation_issues:
        report.errors.append(f"{issue.code}: {issue.path}: {issue.message}")

    total_facts = len(entities) + len(relations)
    with_provenance = sum(1 for fact in (*entities, *relations) if _has_provenance(fact))
    report.provenance_coverage = (with_provenance / total_facts) if total_facts else 0.0
    if total_facts and report.provenance_coverage < 1.0:
        report.errors.append(
            f"provenance coverage {report.provenance_coverage:.4f} < 1.0: "
            "every fact must carry a source id, a document and a content hash"
        )

    reviewed = sum(1 for fact in (*entities, *relations) if fact.properties.get("review_status") == "REVIEWED")
    report.reviewed_ratio = (reviewed / total_facts) if total_facts else 0.0
    if total_facts and report.reviewed_ratio < 1.0:
        report.warnings.append(
            f"only {report.reviewed_ratio:.4f} of facts are REVIEWED; "
            "unreviewed facts are excluded from the online index"
        )

    for fact in (*entities, *relations):
        epoch = fact.properties.get("doc_version_epoch")
        if epoch != doc_version_epoch:
            report.errors.append(
                f"fact {fact.entity_id if hasattr(fact, 'entity_id') else fact.relation_id} "
                f"carries epoch {epoch!r} but the snapshot declares {doc_version_epoch!r}"
            )
        ontology_version = fact.properties.get("ontology_version")
        if ontology_version != ontology.version:
            report.errors.append(
                f"fact carries ontology version {ontology_version!r} but the snapshot declares {ontology.version!r}"
            )

    report.content_hash = _fingerprint(entities, relations)
    return report


def _has_provenance(fact: Any) -> bool:
    properties = getattr(fact, "properties", {}) or {}
    required = ("source_id", "doc_id", "content_hash", "provenance")
    return all(bool(properties.get(key)) for key in required)


def detect_stale_facts(
    entities: Sequence[GraphEntity],
    relations: Sequence[GraphRelation],
    *,
    graph_version: str,
) -> list[str]:
    """Relation ids that still carry a superseded graph version.

    Incremental updates retire a fact explicitly rather than letting an old
    edge linger. This function reports the edges that were not refreshed.
    """
    stale: list[str] = []
    for relation in relations:
        version = relation.properties.get("graph_version")
        if version != graph_version:
            stale.append(relation.relation_id)
    return stale


def propagate_permission_change(
    relations: Sequence[GraphRelation],
    *,
    doc_id: str,
    role_mask: int,
    dept_mask: int,
    graph_version: str,
) -> list[GraphRelation]:
    """Return the relations whose permission masks changed for ``doc_id``.

    A permission change on the source document must reach every fact that the
    document supports. The returned relations are the ones that have to be
    rewritten.
    """
    changed: list[GraphRelation] = []
    for relation in relations:
        properties = relation.properties
        if properties.get("doc_id") != doc_id:
            continue
        if properties.get("role_mask") == role_mask and properties.get("dept_mask") == dept_mask:
            continue
        updated = dict(properties)
        updated["role_mask"] = role_mask
        updated["dept_mask"] = dept_mask
        updated["graph_version"] = graph_version
        changed.append(relation.model_copy(update={"properties": updated}))
    return changed


def propagate_document_deletion(
    relations: Sequence[GraphRelation],
    *,
    doc_id: str,
    graph_version: str,
) -> list[GraphRelation]:
    """Return the relations to retire when a source document is deleted.

    A deleted document cannot keep backing facts. The relations are returned
    with their validity window closed at the deletion date rather than being
    silently dropped, so the history stays auditable.
    """
    retired: list[GraphRelation] = []
    for relation in relations:
        if relation.properties.get("doc_id") != doc_id:
            continue
        updated = dict(relation.properties)
        updated["effective_to"] = date.today().isoformat()
        updated["graph_version"] = graph_version
        updated["review_status"] = "REJECTED"
        retired.append(relation.model_copy(update={"properties": updated}))
    return retired


def check_epoch_consistency(
    *,
    graph_epoch: str,
    qdrant_epoch: str | None,
    elasticsearch_epoch: str | None,
) -> tuple[bool, list[str]]:
    """Check that the graph, the vector index and the full-text index agree.

    The three indexes are read together during generation, so a mismatch means
    the retrieval path could combine evidence from different knowledge
    versions. The check fails closed.
    """
    errors: list[str] = []
    if graph_epoch != qdrant_epoch:
        errors.append(f"graph epoch {graph_epoch!r} does not match the Qdrant epoch {qdrant_epoch!r}")
    if graph_epoch != elasticsearch_epoch:
        errors.append(f"graph epoch {graph_epoch!r} does not match the Elasticsearch epoch {elasticsearch_epoch!r}")
    if not graph_epoch or graph_epoch == "default":
        errors.append("graph epoch must be an explicit non-default knowledge version")
    return (not errors, errors)


def build_marker(
    *,
    graph_version: str,
    doc_version_epoch: str,
    ontology_version: str,
    report: SnapshotReport,
) -> dict[str, Any]:
    """The payload recorded in the sealed marker."""
    return {
        "schema": SNAPSHOT_SCHEMA,
        "graph_version": graph_version,
        "doc_version_epoch": doc_version_epoch,
        "ontology_version": ontology_version,
        "content_hash": report.content_hash,
        "node_count": report.node_count,
        "relation_count": report.relation_count,
        "sealed": report.ok,
    }


def read_marker(payload: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """Validate a stored marker, returning ``None`` when it is unusable."""
    if not payload:
        return None
    if payload.get("schema") != SNAPSHOT_SCHEMA:
        return None
    if not payload.get("sealed"):
        return None
    return dict(payload)


def marker_matches(marker: Mapping[str, Any] | None, *, epoch: str, graph_version: str) -> bool:
    """True when the sealed marker matches the epoch and version being served."""
    if not marker:
        return False
    return marker.get("doc_version_epoch") == epoch and marker.get("graph_version") == graph_version


def iter_entity_ids(entities: Iterable[GraphEntity]) -> list[str]:
    return [entity.entity_id for entity in entities]
