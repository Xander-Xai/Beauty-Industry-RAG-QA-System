"""A relational alternative to the property graph.

This module exists so that the "do we actually need a graph database?"
question can be answered with measurements instead of opinions. It stores the
same facts in two SQLite tables and answers the same structured questions
with joins.

The two stores are deliberately equivalent in what they can express:

* a fact is a row in ``relation`` with a subject, a predicate, an object and
  a provenance envelope;
* an entity is a row in ``entity`` with a type, a label and a provenance
  envelope;
* authorisation, review status and validity windows are filtered in the
  query, in both stores.

The difference is in *how* a multi-hop question is answered: here it is a
recursive CTE over a join, in the property graph it is a variable-length
path. Both are bounded; neither is unbounded by default.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from knowledge_graph.models import GraphEntity, GraphRelation

SCHEMA = """
CREATE TABLE IF NOT EXISTS entity (
    entity_id     TEXT PRIMARY KEY,
    entity_type   TEXT NOT NULL,
    label         TEXT NOT NULL,
    review_status TEXT NOT NULL,
    doc_version_epoch TEXT NOT NULL,
    role_mask     INTEGER NOT NULL DEFAULT 0,
    dept_mask     INTEGER NOT NULL DEFAULT 0,
    properties_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS entity_label ON entity (label);
CREATE INDEX IF NOT EXISTS entity_type ON entity (entity_type);

CREATE TABLE IF NOT EXISTS relation (
    relation_id   TEXT PRIMARY KEY,
    relation_type TEXT NOT NULL,
    subject_id    TEXT NOT NULL,
    object_id     TEXT NOT NULL,
    subject_type  TEXT NOT NULL,
    object_type   TEXT NOT NULL,
    review_status TEXT NOT NULL,
    doc_version_epoch TEXT NOT NULL,
    role_mask     INTEGER NOT NULL DEFAULT 0,
    dept_mask     INTEGER NOT NULL DEFAULT 0,
    effective_from TEXT,
    effective_to   TEXT,
    source_id     TEXT,
    content_hash  TEXT,
    properties_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS relation_subject ON relation (subject_id);
CREATE INDEX IF NOT EXISTS relation_object ON relation (object_id);
CREATE INDEX IF NOT EXISTS relation_type ON relation (relation_type);
"""

#: The node types that may not appear as an *intermediate* node of a path.
#: They are hubs: the catalogue regulation alone reaches 127 ingredients and
#: a product category reaches every rule written for it. The property-graph
#: store blocks them the same way.
HUB_NODE_TYPES: tuple[str, ...] = ("Regulation", "ProductCategory", "Market")

#: The maximum traversal depth the store accepts.
MAX_TRAVERSAL_DEPTH = 8


def authorisation_sql(alias: str) -> str:
    """The authorisation predicate, expressed once.

    It mirrors the Cypher predicate used by the property-graph store bit for
    bit, with the mask columns qualified by the table alias so that the same
    expression can be used inside a join.
    """
    return f"""
(
      :is_admin = 1
   OR ({alias}.role_mask = 0 AND {alias}.dept_mask = 0)
   OR ({alias}.role_mask = 0 AND ({alias}.dept_mask & :user_dept_mask) <> 0)
   OR (({alias}.role_mask & :user_role_mask) <> 0
       AND ({alias}.dept_mask = 0 OR ({alias}.dept_mask & :user_dept_mask) <> 0))
)
"""


@dataclass
class SqlHit:
    """One row returned by the relational traversal."""

    subject_id: str
    object_id: str
    object_type: str
    object_label: str
    relation_types: tuple[str, ...]
    depth: int
    object_properties: dict[str, Any]


class SqlGraphStore:
    """A relational store over the same facts the property graph holds."""

    def __init__(self, path: str = ":memory:"):
        self.path = path
        self._connection = sqlite3.connect(path)
        self._connection.row_factory = sqlite3.Row
        self._connection.executescript(SCHEMA)
        self._connection.commit()

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> SqlGraphStore:
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()

    # ── writes ────────────────────────────────────────────────────────

    def write(
        self,
        entities: Sequence[GraphEntity],
        relations: Sequence[GraphRelation],
    ) -> None:
        self._connection.executemany(
            """
            INSERT OR REPLACE INTO entity
                (entity_id, entity_type, label, review_status, doc_version_epoch,
                 role_mask, dept_mask, properties_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    entity.entity_id,
                    entity.entity_type,
                    _label_of(entity),
                    str(entity.properties.get("review_status", "")),
                    str(entity.properties.get("doc_version_epoch", "")),
                    int(entity.properties.get("role_mask", 0) or 0),
                    int(entity.properties.get("dept_mask", 0) or 0),
                    json.dumps(dict(entity.properties), ensure_ascii=False, sort_keys=True, default=str),
                )
                for entity in entities
            ],
        )
        self._connection.executemany(
            """
            INSERT OR REPLACE INTO relation
                (relation_id, relation_type, subject_id, object_id, subject_type, object_type,
                 review_status, doc_version_epoch, role_mask, dept_mask,
                 effective_from, effective_to, source_id, content_hash, properties_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    relation.relation_id,
                    relation.relation_type,
                    relation.subject_id,
                    relation.object_id,
                    relation.subject_type,
                    relation.object_type,
                    str(relation.properties.get("review_status", "")),
                    str(relation.properties.get("doc_version_epoch", "")),
                    int(relation.properties.get("role_mask", 0) or 0),
                    int(relation.properties.get("dept_mask", 0) or 0),
                    _as_text(relation.properties.get("effective_from")),
                    _as_text(relation.properties.get("effective_to")),
                    str(relation.properties.get("source_id", "")),
                    str(relation.properties.get("content_hash", "")),
                    json.dumps(dict(relation.properties), ensure_ascii=False, sort_keys=True, default=str),
                )
                for relation in relations
            ],
        )
        self._connection.commit()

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
        rows = self._connection.execute(
            f"""
            SELECT entity_id, entity_type, label, properties_json
            FROM entity e
            WHERE e.doc_version_epoch = :epoch
              AND e.review_status = 'REVIEWED'
              AND (:node_type IS NULL OR e.entity_type = :node_type)
              AND (:label_contains IS NULL OR e.label LIKE '%' || :label_contains || '%')
              AND {authorisation_sql("e")}
            LIMIT :limit
            """,
            {
                "epoch": epoch,
                "node_type": node_type,
                "label_contains": label_contains,
                "limit": int(limit),
                "is_admin": 1 if _is_admin(user_role_mask) else 0,
                "user_role_mask": int(user_role_mask),
                "user_dept_mask": int(user_dept_mask),
            },
        ).fetchall()
        return [
            {
                "entity_id": row["entity_id"],
                "node_type": row["entity_type"],
                "label": row["label"],
                "properties": json.loads(row["properties_json"] or "{}"),
            }
            for row in rows
        ]

    def traverse(
        self,
        *,
        entity_ids: Sequence[str],
        relation_types: Sequence[str],
        user_role_mask: int,
        user_dept_mask: int,
        epoch: str,
        max_depth: int = 2,
        max_results: int = 200,
        as_of: str | None = None,
        hub_node_types: Sequence[str] = HUB_NODE_TYPES,
    ) -> list[SqlHit]:
        """Recursive-CTE traversal with the same bounds as the graph store."""
        if not 1 <= max_depth <= MAX_TRAVERSAL_DEPTH:
            raise ValueError(f"max_depth {max_depth} is outside the permitted range [1, {MAX_TRAVERSAL_DEPTH}]")
        if not entity_ids or not relation_types:
            return []

        auth = authorisation_sql("r")

        # The statement is assembled from fixed SQL fragments only. Every
        # caller-supplied value is bound as a named parameter, so the
        # interpolation below cannot carry user input.
        statement = f"""
        WITH RECURSIVE walk(subject_id, object_id, depth, path) AS (
            SELECT s.entity_id, r.object_id, 1, r.relation_type
            FROM entity s
            JOIN relation r ON r.subject_id = s.entity_id
            WHERE s.entity_id IN (SELECT value FROM json_each(:entity_ids))
              AND r.relation_type IN (SELECT value FROM json_each(:relation_types))
              AND r.review_status = 'REVIEWED'
              AND r.doc_version_epoch = :epoch
              AND {auth}
              AND (:as_of IS NULL OR (r.effective_from IS NULL OR r.effective_from <= :as_of))
              AND (:as_of IS NULL OR (r.effective_to IS NULL OR r.effective_to >= :as_of))
            UNION ALL
            SELECT s.entity_id, r.subject_id, 1, r.relation_type
            FROM entity s
            JOIN relation r ON r.object_id = s.entity_id
            WHERE s.entity_id IN (SELECT value FROM json_each(:entity_ids))
              AND r.relation_type IN (SELECT value FROM json_each(:relation_types))
              AND r.review_status = 'REVIEWED'
              AND r.doc_version_epoch = :epoch
              AND {auth}
              AND (:as_of IS NULL OR (r.effective_from IS NULL OR r.effective_from <= :as_of))
              AND (:as_of IS NULL OR (r.effective_to IS NULL OR r.effective_to >= :as_of))
            UNION ALL
            SELECT w.subject_id, r.object_id, w.depth + 1, w.path || ',' || r.relation_type
            FROM walk w
            JOIN relation r ON r.subject_id = w.object_id
            WHERE w.depth < :max_depth
              AND r.relation_type IN (SELECT value FROM json_each(:relation_types))
              AND r.review_status = 'REVIEWED'
              AND r.doc_version_epoch = :epoch
              AND {auth}
              AND (:as_of IS NULL OR (r.effective_from IS NULL OR r.effective_from <= :as_of))
              AND (:as_of IS NULL OR (r.effective_to IS NULL OR r.effective_to >= :as_of))
              AND NOT EXISTS (
                  SELECT 1 FROM entity hub
                  WHERE hub.entity_id = w.object_id
                    AND hub.entity_type IN (SELECT value FROM json_each(:hub_node_types))
              )
            UNION ALL
            SELECT w.subject_id, r.subject_id, w.depth + 1, w.path || ',' || r.relation_type
            FROM walk w
            JOIN relation r ON r.object_id = w.object_id
            WHERE w.depth < :max_depth
              AND r.relation_type IN (SELECT value FROM json_each(:relation_types))
              AND r.review_status = 'REVIEWED'
              AND r.doc_version_epoch = :epoch
              AND {auth}
              AND (:as_of IS NULL OR (r.effective_from IS NULL OR r.effective_from <= :as_of))
              AND (:as_of IS NULL OR (r.effective_to IS NULL OR r.effective_to >= :as_of))
              AND NOT EXISTS (
                  SELECT 1 FROM entity hub
                  WHERE hub.entity_id = w.object_id
                    AND hub.entity_type IN (SELECT value FROM json_each(:hub_node_types))
              )
        )
        SELECT w.subject_id AS subject_id, w.object_id AS object_id,
               e.entity_type AS object_type, e.label AS object_label,
               w.path AS relation_types, w.depth AS depth,
               e.properties_json AS properties_json
        FROM walk w
        JOIN entity e ON e.entity_id = w.object_id
        WHERE e.review_status = 'REVIEWED'
          AND e.doc_version_epoch = :epoch
        ORDER BY w.depth, w.object_id
        LIMIT :max_results
        """
        rows = self._connection.execute(
            statement,
            {
                "epoch": epoch,
                "as_of": as_of,
                "max_depth": int(max_depth),
                "max_results": int(max_results),
                "entity_ids": json.dumps(list(entity_ids), ensure_ascii=False),
                "relation_types": json.dumps(list(relation_types), ensure_ascii=False),
                "hub_node_types": json.dumps(list(hub_node_types), ensure_ascii=False),
                "is_admin": 1 if _is_admin(user_role_mask) else 0,
                "user_role_mask": int(user_role_mask),
                "user_dept_mask": int(user_dept_mask),
            },
        ).fetchall()
        return [
            SqlHit(
                subject_id=row["subject_id"],
                object_id=row["object_id"],
                object_type=row["object_type"],
                object_label=row["object_label"],
                relation_types=tuple(str(row["relation_types"]).split(",")),
                depth=int(row["depth"]),
                object_properties=json.loads(row["properties_json"] or "{}"),
            )
            for row in rows
        ]

    def count_nodes(self) -> int:
        return int(self._connection.execute("SELECT count(*) FROM entity").fetchone()[0])

    def count_relations(self) -> int:
        return int(self._connection.execute("SELECT count(*) FROM relation").fetchone()[0])


def _label_of(entity: GraphEntity) -> str:
    for key in (
        "zh_name",
        "regulation_name",
        "clause_number",
        "document_title",
        "rule_title",
        "market_name",
        "category_name",
        "supplier_name",
    ):
        value = entity.properties.get(key)
        if value:
            return str(value)
    return entity.entity_id


def _as_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text or None


def _is_admin(user_role_mask: int) -> bool:
    try:
        from common.auth import is_admin_role_mask

        return is_admin_role_mask(int(user_role_mask))
    except Exception:  # pragma: no cover - defensive
        return False


def build_sql_store(
    entities: Iterable[GraphEntity],
    relations: Iterable[GraphRelation],
    *,
    path: str = ":memory:",
) -> SqlGraphStore:
    """Build a relational store over the same facts the graph holds."""
    store = SqlGraphStore(path)
    store.write(list(entities), list(relations))
    return store


__all__ = [
    "HUB_NODE_TYPES",
    "MAX_TRAVERSAL_DEPTH",
    "SqlGraphStore",
    "SqlHit",
    "authorisation_sql",
    "build_sql_store",
]
