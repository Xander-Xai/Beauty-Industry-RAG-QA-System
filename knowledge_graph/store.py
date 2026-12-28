"""Neo4j storage adapter for the cosmetics knowledge graph.

Design notes that matter for safety:

* **Every value reaches Cypher as a parameter.** There is no string
  interpolation of user- or corpus-derived values into a query, so a
  malicious document title cannot become Cypher syntax.
* **Online is read-only.** The service account used by the retrieval path is
  provisioned with ``READ`` only; the ingestion path uses a separate account
  with write access. The adapter therefore takes an explicit ``mode`` and
  refuses to run a write in read-only mode.
* **Facts carry their own permission and validity metadata**, so an
  authorisation filter is part of the query, not a post-hoc Python filter that
  could be forgotten.
* **Traversal is bounded.** Depth, result count and execution time are
  enforced by the adapter, not by the caller remembering to bound them.

The adapter talks to Neo4j through the official ``neo4j`` driver only. It
does not use ``neo4j-graphrag``: that package requires the 6.x driver and its
knowledge-graph builder is LLM-driven, which conflicts with the requirement
that unverified model output never reaches the production graph.
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from knowledge_graph.models import GraphEntity, GraphRelation

logger = logging.getLogger(__name__)

#: Hard ceiling on traversal depth. The depth is a validated integer, not a
#: user-supplied value, but the ceiling is what keeps a mistaken caller from
#: turning a single query into a graph-wide scan.
MAX_TRAVERSAL_DEPTH = 8

#: Node types that may not appear as an *intermediate* node of a path.
#:
#: A market, a product category and a regulation are hubs: the catalogue
#: regulation alone reaches 127 ingredients, and a product category reaches
#: every rule written for it. Allowing a path to pass *through* one of them
#: turns a two-hop question into a fan-out over the whole graph. They are
#: still valid path *endpoints*, so the fact "this ingredient is regulated by
#: this regulation" is still returned.
HUB_NODE_TYPES: tuple[str, ...] = ("Regulation", "ProductCategory", "Market")

#: Query templates. Parameters are always bound, never interpolated.
CONSTRAINTS: tuple[str, ...] = (
    "CREATE CONSTRAINT kg_entity_id IF NOT EXISTS FOR (n:GraphEntity) REQUIRE n.entity_id IS UNIQUE",
    "CREATE CONSTRAINT kg_node_type_id IF NOT EXISTS FOR (n:GraphNode) REQUIRE (n.node_type, n.entity_id) IS UNIQUE",
    "CREATE CONSTRAINT kg_relation_id IF NOT EXISTS FOR ()-[r:GRAPH_RELATION]-() REQUIRE r.relation_id IS UNIQUE",
)

INDEXES: tuple[str, ...] = (
    "CREATE INDEX kg_node_type IF NOT EXISTS FOR (n:GraphNode) ON (n.node_type)",
    "CREATE INDEX kg_node_entity_id IF NOT EXISTS FOR (n:GraphNode) ON (n.entity_id)",
    "CREATE INDEX kg_node_epoch IF NOT EXISTS FOR (n:GraphNode) ON (n.doc_version_epoch)",
    "CREATE INDEX kg_node_label IF NOT EXISTS FOR (n:GraphNode) ON (n.label)",
    "CREATE INDEX kg_node_name IF NOT EXISTS FOR (n:GraphNode) ON (n.label)",
    "CREATE INDEX kg_rel_type IF NOT EXISTS FOR ()-[r:GRAPH_RELATION]-() ON (r.relation_type)",
    "CREATE INDEX kg_rel_subject IF NOT EXISTS FOR ()-[r:GRAPH_RELATION]-() ON (r.subject_id)",
    "CREATE INDEX kg_rel_object IF NOT EXISTS FOR ()-[r:GRAPH_RELATION]-() ON (r.object_id)",
)

#: Properties that are stored on the node itself rather than inside the
#: opaque property bag, so that they are indexable and filterable.
INDEXED_NODE_PROPERTIES: tuple[str, ...] = (
    "entity_id",
    "node_type",
    "label",
    "review_status",
    "doc_version_epoch",
    "graph_version",
    "ontology_version",
    "role_mask",
    "dept_mask",
)

#: Properties stored on the relationship itself.
INDEXED_REL_PROPERTIES: tuple[str, ...] = (
    "relation_id",
    "relation_type",
    "subject_id",
    "object_id",
    "review_status",
    "doc_version_epoch",
    "graph_version",
    "ontology_version",
    "role_mask",
    "dept_mask",
    "effective_from",
    "effective_to",
    "source_id",
    "content_hash",
)


class GraphStoreError(RuntimeError):
    """Raised when the graph store cannot satisfy a request."""


class GraphStoreUnavailable(GraphStoreError):
    """Raised when the graph database itself is not reachable."""


class ReadOnlyViolation(GraphStoreError):
    """Raised when a write is attempted through a read-only adapter."""


@dataclass
class GraphBudget:
    """Resource budget for one graph request."""

    max_depth: int = 2
    max_results: int = 200
    timeout_ms: int = 800
    max_candidates: int = 50

    def as_dict(self) -> dict[str, int]:
        return {
            "max_depth": self.max_depth,
            "max_results": self.max_results,
            "timeout_ms": self.timeout_ms,
            "max_candidates": self.max_candidates,
        }


@dataclass
class WriteReport:
    """What one ingestion run wrote."""

    nodes_written: int = 0
    relations_written: int = 0
    batches: int = 0
    elapsed_ms: float = 0.0
    graph_version: str = ""
    doc_version_epoch: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "nodes_written": self.nodes_written,
            "relations_written": self.relations_written,
            "batches": self.batches,
            "elapsed_ms": round(self.elapsed_ms, 3),
            "graph_version": self.graph_version,
            "doc_version_epoch": self.doc_version_epoch,
        }


@dataclass
class GraphNode:
    """A stored node, with the labels the graph uses."""

    entity_id: str
    node_type: str
    label: str
    properties: dict[str, Any] = field(default_factory=dict)


def _is_admin_mask(user_role_mask: Any) -> bool:
    """True when the caller's role mask is the configured administrator."""
    try:
        from common.auth import is_admin_role_mask

        return is_admin_role_mask(_to_int(user_role_mask))
    except Exception:  # pragma: no cover - defensive
        return False


def mask_bits(mask: Any) -> list[int]:
    """The indices of the set bits of a uint32 permission mask.

    Cypher has no bitwise operator, so the graph stores the mask as the list
    of its set bit positions. A list intersection is exactly the bitwise AND
    that :func:`common.auth.is_allowed` performs, and it is expressed in the
    query rather than in Python so that unauthorised rows never leave the
    database.
    """
    value = _to_int(mask)
    if value <= 0:
        return []
    return [index for index in range(32) if value & (1 << index)]


def _to_int(value: Any, default: int = 0) -> int:
    if value.__class__ is int:
        return value
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return default


def _to_decimal_str(value: Any) -> str:
    if value is None:
        return ""
    return str(value)


class Neo4jGraphStore:
    """Neo4j property-graph store for the cosmetics knowledge graph."""

    def __init__(
        self,
        uri: str,
        *,
        user: str,
        password: str,
        database: str = "neo4j",
        mode: str = "read",
        driver: Any | None = None,
    ):
        if mode not in ("read", "write"):
            raise ValueError("mode must be 'read' or 'write'")
        self._uri = uri
        self._user = user
        self._password = password
        self._database = database
        self._mode = mode
        self._driver = driver
        self._owns_driver = driver is None

    # ── lifecycle ─────────────────────────────────────────────────────

    @property
    def driver(self) -> Any:
        if self._driver is None:
            try:
                from neo4j import GraphDatabase
            except ImportError as exc:  # pragma: no cover - dependency guard
                raise GraphStoreUnavailable(
                    "the neo4j driver is not installed; graph retrieval is unavailable"
                ) from exc
            self._driver = GraphDatabase.driver(self._uri, auth=(self._user, self._password))
        return self._driver

    def close(self) -> None:
        if self._driver is not None and self._owns_driver:
            self._driver.close()
        self._driver = None

    def __enter__(self) -> Neo4jGraphStore:
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()

    def warm_up(self) -> bool:
        """Compile the retrieval plan before the first user request.

        The first execution of a Cypher statement pays the plan compilation
        cost. On this graph that was measured at roughly 850 ms, which would
        otherwise land inside the first user's latency budget. The warm-up
        runs the same statement shape with an empty subject list.
        """
        try:
            self.traverse(
                entity_ids=["__warmup__"],
                relation_types=["BELONGS_TO"],
                user_role_mask=0,
                user_dept_mask=0,
                epoch="__warmup__",
                budget=GraphBudget(max_depth=1, max_results=1, timeout_ms=2000),
            )
            return True
        except Exception:
            logger.debug("graph warm-up failed", exc_info=True)
            return False

    def verify_connectivity(self) -> bool:
        """True when the database answers a trivial query."""
        try:
            self.driver.verify_connectivity()
            return True
        except Exception as exc:
            logger.warning("Neo4j connectivity check failed: %s", type(exc).__name__)
            return False

    def _assert_writable(self) -> None:
        if self._mode != "write":
            raise ReadOnlyViolation("this graph store is read-only; writes require the dedicated offline account")

    # ── schema ────────────────────────────────────────────────────────

    def ensure_schema(self) -> None:
        """Create the uniqueness constraints and indexes the graph relies on."""
        self._assert_writable()
        with self._session() as session:
            for statement in CONSTRAINTS + INDEXES:
                session.run(statement).consume()

    # ── writes ────────────────────────────────────────────────────────

    def write_entities(self, entities: Sequence[GraphEntity], *, batch_size: int = 250) -> int:
        """Upsert node entities. Returns the number of nodes written."""
        self._assert_writable()
        written = 0
        statement = """
        UNWIND $rows AS row
        MERGE (n:GraphNode:GraphEntity {entity_id: row.entity_id})
        SET n.node_type = row.node_type,
            n.label = row.label,
            n.review_status = row.review_status,
            n.doc_version_epoch = row.doc_version_epoch,
            n.graph_version = row.graph_version,
            n.ontology_version = row.ontology_version,
            n.role_mask = row.role_mask,
            n.dept_mask = row.dept_mask,
            n.role_bits = row.role_bits,
            n.dept_bits = row.dept_bits,
            n.properties_json = row.properties_json
        """
        rows = [self._entity_row(entity) for entity in entities]
        for batch in _batched(rows, batch_size):
            self._run_write(statement, {"rows": batch})
            written += len(batch)
        return written

    def write_relations(self, relations: Sequence[GraphRelation], *, batch_size: int = 250) -> int:
        """Upsert relation assertions. Returns the number of relations written."""
        self._assert_writable()
        statement = """
        UNWIND $rows AS row
        MATCH (s:GraphNode {entity_id: row.subject_id})
        MATCH (o:GraphNode {entity_id: row.object_id})
        MERGE (s)-[r:GRAPH_RELATION {relation_id: row.relation_id}]->(o)
        SET r.relation_type = row.relation_type,
            r.subject_id = row.subject_id,
            r.object_id = row.object_id,
            r.review_status = row.review_status,
            r.doc_version_epoch = row.doc_version_epoch,
            r.graph_version = row.graph_version,
            r.ontology_version = row.ontology_version,
            r.role_mask = row.role_mask,
            r.dept_mask = row.dept_mask,
            r.role_bits = row.role_bits,
            r.dept_bits = row.dept_bits,
            r.effective_from = row.effective_from,
            r.effective_to = row.effective_to,
            r.source_id = row.source_id,
            r.content_hash = row.content_hash,
            r.properties_json = row.properties_json
        """
        rows = [self._relation_row(relation) for relation in relations]
        written = 0
        for batch in _batched(rows, batch_size):
            self._run_write(statement, {"rows": batch})
            written += len(batch)
        return written

    def delete_expired_facts(
        self,
        *,
        graph_version: str,
        keep_graph_version: str | None = None,
    ) -> int:
        """Remove facts that belong to a superseded graph version.

        Facts are versioned rather than overwritten, so an incremental update
        that no longer asserts a fact must retire it explicitly.
        """
        self._assert_writable()
        statement = """
        MATCH ()-[r:GRAPH_RELATION]->()
        WHERE r.graph_version <> $keep_graph_version
          AND r.graph_version <> $graph_version
        DELETE r
        """
        result = self._run_write(
            statement,
            {"graph_version": graph_version, "keep_graph_version": keep_graph_version or graph_version},
        )
        return int(result or 0)

    def delete_entities_not_in(self, entity_ids: Sequence[str], *, batch_size: int = 500) -> int:
        """Remove nodes that the current build no longer contains."""
        self._assert_writable()
        statement = """
        MATCH (n:GraphNode)
        WHERE NOT n.entity_id IN $keep
        DETACH DELETE n
        """
        result = self._run_write(statement, {"keep": list(entity_ids)})
        return int(result or 0)

    def set_graph_version_marker(self, marker: str, *, payload: Mapping[str, Any]) -> None:
        """Record the sealed graph version and its consistency metadata."""
        self._assert_writable()
        statement = """
        MERGE (m:GraphMeta {key: 'sealed'})
        SET m.marker = $marker,
            m.payload_json = $payload_json,
            m.sealed_at = timestamp()
        """
        self._run_write(statement, {"marker": marker, "payload_json": _pack_properties(dict(payload))})

    def read_graph_version_marker(self) -> dict[str, Any] | None:
        """Read the sealed graph version marker, if any."""
        statement = "MATCH (m:GraphMeta {key: 'sealed'}) RETURN m.marker AS marker, m.payload_json AS payload_json"
        rows = self._run_read(statement, {})
        if not rows:
            return None
        row = dict(rows[0])
        row["payload"] = _unpack_properties(row.pop("payload_json", None))
        return row

    # ── reads ─────────────────────────────────────────────────────────

    def find_entities(
        self,
        *,
        node_type: str | None = None,
        label_contains: str | None = None,
        user_role_mask: int,
        user_dept_mask: int,
        epoch: str,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Look up entities by type or name, with the authorisation filter applied."""
        statement = """
        MATCH (n:GraphNode)
        WHERE n.doc_version_epoch = $epoch
          AND n.review_status = 'REVIEWED'
          AND ($node_type IS NULL OR n.node_type = $node_type)
          AND ($label_contains IS NULL OR toLower(n.label) CONTAINS toLower($label_contains))
          AND (
                $is_admin
             OR (coalesce(size(n.role_bits), 0) = 0 AND coalesce(size(n.dept_bits), 0) = 0)
             OR (coalesce(size(n.role_bits), 0) = 0 AND any(b IN n.dept_bits WHERE b IN $user_dept_bits))
             OR (any(b IN n.role_bits WHERE b IN $user_role_bits)
                 AND (coalesce(size(n.dept_bits), 0) = 0 OR any(b IN n.dept_bits WHERE b IN $user_dept_bits)))
          )
        RETURN n.entity_id AS entity_id, n.node_type AS node_type, n.label AS label,
               n.properties_json AS properties_json
        LIMIT $limit
        """
        rows = self._run_read(
            statement,
            {
                "node_type": node_type,
                "label_contains": label_contains,
                "user_role_mask": _to_int(user_role_mask),
                "user_dept_mask": _to_int(user_dept_mask),
                "user_role_bits": mask_bits(user_role_mask),
                "user_dept_bits": mask_bits(user_dept_mask),
                "is_admin": _is_admin_mask(user_role_mask),
                "epoch": epoch,
                "limit": int(limit),
            },
        )
        for row in rows:
            row["properties"] = _unpack_properties(row.pop("properties_json", None))
        return rows

    def traverse(
        self,
        *,
        entity_ids: Sequence[str],
        relation_types: Sequence[str],
        direction: str = "out",
        user_role_mask: int,
        user_dept_mask: int,
        epoch: str,
        budget: GraphBudget,
        as_of: str | None = None,
        hub_node_types: Sequence[str] = HUB_NODE_TYPES,
    ) -> list[dict[str, Any]]:
        """Bounded, authorisation-filtered traversal.

        The traversal is expressed as a variable-length path so that Neo4j
        performs the expansion, but every hop is constrained by the same
        permission, review and validity predicate. The depth is a parameter,
        and the whole query runs inside the adapter's timeout.
        """
        if direction not in ("out", "in", "both"):
            raise ValueError("direction must be 'out', 'in' or 'both'")
        # Neo4j does not accept a parameter as the upper bound of a
        # variable-length pattern, so the depth is interpolated — after being
        # validated as a small integer. It is never derived from user text.
        depth = int(budget.max_depth)
        if not 1 <= depth <= MAX_TRAVERSAL_DEPTH:
            raise ValueError(f"traversal depth {depth} is outside the permitted range [1, {MAX_TRAVERSAL_DEPTH}]")
        pattern = {
            "out": f"(s)-[r:GRAPH_RELATION*1..{depth}]->(o)",
            "in": f"(s)<-[r:GRAPH_RELATION*1..{depth}]-(o)",
            "both": f"(s)-[r:GRAPH_RELATION*1..{depth}]-(o)",
        }[direction]

        statement = f"""
        MATCH (s:GraphNode)
        WHERE s.entity_id IN $entity_ids
          AND s.doc_version_epoch = $epoch
          AND s.review_status = 'REVIEWED'
        MATCH path = {pattern}
        WITH s, r, o, length(path) AS depth
        WHERE ALL(rel IN r WHERE
              rel.review_status = 'REVIEWED'
          AND rel.doc_version_epoch = $epoch
          AND rel.relation_type IN $relation_types
          AND (
                $is_admin
             OR (coalesce(size(rel.role_bits), 0) = 0 AND coalesce(size(rel.dept_bits), 0) = 0)
             OR (coalesce(size(rel.role_bits), 0) = 0 AND any(b IN rel.dept_bits WHERE b IN $user_dept_bits))
             OR (any(b IN rel.role_bits WHERE b IN $user_role_bits)
                 AND (coalesce(size(rel.dept_bits), 0) = 0 OR any(b IN rel.dept_bits WHERE b IN $user_dept_bits)))
          )
          AND ($as_of IS NULL OR (rel.effective_from IS NULL OR rel.effective_from <= $as_of))
          AND ($as_of IS NULL OR (rel.effective_to IS NULL OR rel.effective_to >= $as_of))
        )
        AND all(n IN nodes(path)[0..-1] WHERE NOT coalesce(n.node_type, '') IN $hub_node_types)
        AND o.doc_version_epoch = $epoch
          AND o.review_status = 'REVIEWED'
          AND (
                $is_admin
             OR (coalesce(size(o.role_bits), 0) = 0 AND coalesce(size(o.dept_bits), 0) = 0)
             OR (coalesce(size(o.role_bits), 0) = 0 AND any(b IN o.dept_bits WHERE b IN $user_dept_bits))
             OR (any(b IN o.role_bits WHERE b IN $user_role_bits)
                 AND (coalesce(size(o.dept_bits), 0) = 0 OR any(b IN o.dept_bits WHERE b IN $user_dept_bits)))
          )
        RETURN s.entity_id AS subject_id, s.label AS subject_label,
               o.entity_id AS object_id,
               o.node_type AS object_type, o.label AS object_label,
               o.properties_json AS object_properties_json,
               [rel IN r | rel.relation_type] AS relation_types,
               [rel IN r | rel.source_id] AS source_ids,
               [rel IN r | rel.content_hash] AS content_hashes,
               [rel IN r | rel.properties_json] AS relation_properties_json,
               depth
        ORDER BY depth, object_id
        LIMIT $limit
        """
        rows = self._run_read(
            statement,
            {
                "entity_ids": list(entity_ids),
                "relation_types": list(relation_types),
                "user_role_mask": _to_int(user_role_mask),
                "user_dept_mask": _to_int(user_dept_mask),
                "user_role_bits": mask_bits(user_role_mask),
                "user_dept_bits": mask_bits(user_dept_mask),
                "is_admin": _is_admin_mask(user_role_mask),
                "epoch": epoch,
                "limit": int(budget.max_results),
                "as_of": as_of,
                "hub_node_types": list(hub_node_types),
            },
            timeout_ms=budget.timeout_ms,
        )
        for row in rows:
            row["object_properties"] = _unpack_properties(row.pop("object_properties_json", None))
            row["relation_properties"] = _unpack_properties(row.pop("relation_properties_json", None))
        return rows

    def load_linkable_entities(self, *, limit: int = 100000) -> list[dict[str, Any]]:
        """Load the entity index used for query linking.

        The index is deliberately **not** epoch-filtered: it is a name
        directory, not evidence. Every fact the retriever returns is still
        epoch-filtered and authorisation-filtered by the traversal query.
        """
        statement = """
        MATCH (n:GraphNode)
        WHERE n.review_status = 'REVIEWED'
        RETURN n.entity_id AS entity_id, n.node_type AS node_type, n.label AS label,
               n.properties_json AS properties_json
        LIMIT $limit
        """
        rows = self._run_read(statement, {"limit": int(limit)})
        for row in rows:
            row["properties"] = _unpack_properties(row.pop("properties_json", None))
        return rows

    def count_relations(self) -> int:
        statement = "MATCH ()-[r:GRAPH_RELATION]->() RETURN count(r) AS total"
        rows = self._run_read(statement, {})
        return int(rows[0]["total"]) if rows else 0

    def count_nodes(self) -> int:
        statement = "MATCH (n:GraphNode) RETURN count(n) AS total"
        rows = self._run_read(statement, {})
        return int(rows[0]["total"]) if rows else 0

    def node_type_counts(self) -> dict[str, int]:
        statement = "MATCH (n:GraphNode) RETURN n.node_type AS node_type, count(n) AS total ORDER BY node_type"
        return {str(row["node_type"]): int(row["total"]) for row in self._run_read(statement, {})}

    # ── internals ─────────────────────────────────────────────────────

    def _entity_row(self, entity: GraphEntity) -> dict[str, Any]:
        properties = dict(entity.properties)
        label = str(properties.get("zh_name") or properties.get("regulation_name") or "")
        if not label:
            label = str(properties.get("clause_number") or properties.get("document_title") or "")
        if not label:
            label = str(properties.get("rule_title") or properties.get("market_name") or "")
        if not label:
            label = str(properties.get("category_name") or properties.get("supplier_name") or "")
        if not label:
            label = entity.entity_id
        return {
            "entity_id": entity.entity_id,
            "node_type": entity.entity_type,
            "label": label,
            "review_status": str(properties.get("review_status", "")),
            "doc_version_epoch": str(properties.get("doc_version_epoch", "")),
            "graph_version": str(properties.get("graph_version", "")),
            "ontology_version": str(properties.get("ontology_version", "")),
            "role_mask": _to_int(properties.get("role_mask")),
            "dept_mask": _to_int(properties.get("dept_mask")),
            "role_bits": mask_bits(properties.get("role_mask")),
            "dept_bits": mask_bits(properties.get("dept_mask")),
            "properties_json": _pack_properties(properties),
        }

    def _relation_row(self, relation: GraphRelation) -> dict[str, Any]:
        properties = dict(relation.properties)
        return {
            "relation_id": relation.relation_id,
            "relation_type": relation.relation_type,
            "subject_id": relation.subject_id,
            "object_id": relation.object_id,
            "review_status": str(properties.get("review_status", "")),
            "doc_version_epoch": str(properties.get("doc_version_epoch", "")),
            "graph_version": str(properties.get("graph_version", "")),
            "ontology_version": str(properties.get("ontology_version", "")),
            "role_mask": _to_int(properties.get("role_mask")),
            "dept_mask": _to_int(properties.get("dept_mask")),
            "role_bits": mask_bits(properties.get("role_mask")),
            "dept_bits": mask_bits(properties.get("dept_mask")),
            # An absent validity bound must be *absent*, not an empty string:
            # the traversal predicate tests `IS NULL`, and an empty string is
            # neither null nor a date. Writing "" would make every relation
            # without an end date fail an `as_of` filter, while the relational
            # arm would keep it — the two stores would then disagree about
            # which facts are in force.
            "effective_from": properties.get("effective_from") or None,
            "effective_to": properties.get("effective_to") or None,
            "source_id": str(properties.get("source_id", "")),
            "content_hash": str(properties.get("content_hash", "")),
            "properties_json": _pack_properties(properties),
        }

    def _session(self) -> Any:
        return self.driver.session(database=self._database)

    def _run_write(self, statement: str, parameters: Mapping[str, Any]) -> Any:
        try:
            with self._session() as session:
                return session.run(statement, dict(parameters)).consume()
        except Exception as exc:
            raise GraphStoreError(f"graph write failed: {type(exc).__name__}") from exc

    def _run_read(
        self,
        statement: str,
        parameters: Mapping[str, Any],
        timeout_ms: int | None = None,
    ) -> list[dict[str, Any]]:
        """Run one read statement and materialise its rows.

        ``timeout_ms`` is the *server-side* statement timeout. It is not a
        convenience: without it a variable-length traversal that the planner
        resolves badly would hold the request thread for as long as the
        database keeps answering, and the documented budget would be a fiction.
        A timeout surfaces as a ``GraphStoreError``, which the retriever turns
        into an explicit degradation rather than an empty-but-successful
        answer.
        """
        try:
            with self._session() as session:
                if timeout_ms is not None and timeout_ms > 0:
                    result = session.run(statement, dict(parameters), timeout=timeout_ms / 1000.0)
                else:
                    result = session.run(statement, dict(parameters))
                return [dict(record) for record in result]
        except Exception as exc:
            raise GraphStoreError(f"graph read failed: {type(exc).__name__}") from exc


def _json_safe(value: Any) -> Any:
    """Convert a property bag into something JSON can serialise."""
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_json_safe(item) for item in value]
    if isinstance(value, str | int | float | bool) or value is None:
        return value
    return str(value)


def _pack_properties(properties: Mapping[str, Any]) -> str:
    """Serialise a property bag into a JSON string.

    Neo4j property values must be primitives or arrays of primitives, so a
    nested property bag is stored as JSON text. The reader parses it back;
    nothing else in the system ever sees the encoded form.
    """
    return json.dumps(_json_safe(dict(properties)), ensure_ascii=False, sort_keys=True)


def _unpack_properties(value: Any) -> dict[str, Any]:
    """Parse a stored property bag back into a mapping."""
    if isinstance(value, Mapping):
        return dict(value)
    if isinstance(value, str) and value:
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return {}
        if isinstance(parsed, dict):
            return parsed
    return {}


def _batched(rows: Sequence[Any], size: int) -> Iterator[list[Any]]:
    size = max(1, int(size))
    for index in range(0, len(rows), size):
        yield list(rows[index : index + size])


def build_store_from_config(config: Mapping[str, Any], *, mode: str = "read") -> Neo4jGraphStore:
    """Build a store from the ``graph`` block of ``config.json``.

    Credentials never come from the committed configuration file: the
    environment variable wins, and the configuration value is only a
    fallback for a local development instance. The read and write accounts
    are separate configuration entries so that the online service and the
    offline ingestion job can be provisioned with different privileges.
    """
    graph_cfg = config.get("graph", {}) or {}
    neo4j_cfg = graph_cfg.get("neo4j", {}) or {}
    account_key = "write_account" if mode == "write" else "read_account"
    account = graph_cfg.get(account_key, {}) or {}

    uri = os.environ.get("NEO4J_URI") or str(neo4j_cfg.get("uri", "bolt://localhost:7687"))
    user = (
        os.environ.get("NEO4J_WRITE_USER" if mode == "write" else "NEO4J_USER")
        or str(account.get("user") or "")
        or str(neo4j_cfg.get("user", "neo4j"))
    )
    password = (
        os.environ.get("NEO4J_WRITE_PASSWORD" if mode == "write" else "NEO4J_PASSWORD")
        or str(account.get("password") or "")
        or str(neo4j_cfg.get("password", ""))
    )
    database = str(neo4j_cfg.get("database", "neo4j"))
    return Neo4jGraphStore(uri, user=user, password=password, database=database, mode=mode)


def measure(callable_: Any) -> tuple[Any, float]:
    """Run ``callable_`` and return ``(result, elapsed_ms)``."""
    started = time.perf_counter()
    result = callable_()
    return result, (time.perf_counter() - started) * 1000


__all__ = [
    "CONSTRAINTS",
    "INDEXES",
    "GraphBudget",
    "GraphStoreError",
    "GraphStoreUnavailable",
    "GraphNode",
    "Neo4jGraphStore",
    "ReadOnlyViolation",
    "WriteReport",
    "build_store_from_config",
    "measure",
]
