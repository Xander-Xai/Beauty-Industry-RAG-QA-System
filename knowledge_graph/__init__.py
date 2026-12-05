"""Cosmetics knowledge graph: schema-conformant extraction, storage and retrieval.

The package is organised along the ingestion contract:

    extraction      parse the approved corpus into entities and relations
    disambiguation  resolve ingredient mentions without unsafe merges
    store           persist and query the property graph
    snapshot        build, verify and seal a graph version

Nothing here performs formal semantic reasoning: the ontology is a domain
schema and the rules engine is deterministic Python.
"""

from __future__ import annotations

from knowledge_graph.disambiguation import (
    IngredientRecord,
    IngredientResolver,
    Resolution,
    ResolutionCandidate,
    ResolutionStatus,
    build_registry,
    is_generic_name,
    normalise_inci_name,
    normalise_zh_name,
    parse_cas_number,
)
from knowledge_graph.extraction import (
    build_graph,
    dedupe_relations,
    load_corpus,
    relation_key,
)
from knowledge_graph.models import (
    GraphEntity,
    GraphFact,
    GraphRelation,
    GraphRetrievalResult,
    Provenance,
    RuleFinding,
    category_id,
    clause_id,
    ingredient_id,
    market_id,
    regulation_id,
    rule_id,
)
from knowledge_graph.store import (
    GraphBudget,
    GraphStoreError,
    GraphStoreUnavailable,
    Neo4jGraphStore,
    ReadOnlyViolation,
    WriteReport,
    build_store_from_config,
)

__all__ = [
    "GraphBudget",
    "GraphEntity",
    "GraphFact",
    "GraphRelation",
    "GraphRetrievalResult",
    "GraphStoreError",
    "GraphStoreUnavailable",
    "IngredientRecord",
    "IngredientResolver",
    "Neo4jGraphStore",
    "Provenance",
    "ReadOnlyViolation",
    "Resolution",
    "ResolutionCandidate",
    "ResolutionStatus",
    "RuleFinding",
    "WriteReport",
    "build_graph",
    "build_registry",
    "build_store_from_config",
    "category_id",
    "clause_id",
    "dedupe_relations",
    "ingredient_id",
    "is_generic_name",
    "load_corpus",
    "market_id",
    "normalise_inci_name",
    "normalise_zh_name",
    "parse_cas_number",
    "regulation_id",
    "relation_key",
    "rule_id",
]
