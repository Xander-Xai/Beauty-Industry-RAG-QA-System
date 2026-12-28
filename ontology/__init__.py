"""Lightweight domain semantic schema for the cosmetics knowledge graph.

Public surface:

    from ontology import load_current_ontology, validate_entity, validate_relation

The schema is a **domain** schema, not an RDF/OWL ontology: it declares typed
entities, typed relations and property constraints, and it is enforced by
deterministic checks in :mod:`ontology.validator`. It provides no formal
semantic reasoning.
"""

from __future__ import annotations

from ontology.loader import (
    CURRENT_ONTOLOGY_VERSION,
    available_ontology_versions,
    load_current_ontology,
    load_ontology,
    parse_ontology,
)
from ontology.schema import (
    ONTOLOGY_SCHEMA_VERSION,
    EntityType,
    Ontology,
    OntologyError,
    PropertySpec,
    PropertyType,
    RelationType,
    ValidationIssue,
)
from ontology.validator import (
    detect_duplicate_entities,
    detect_duplicate_relations,
    validate_entity,
    validate_relation,
)

__all__ = [
    "CURRENT_ONTOLOGY_VERSION",
    "EntityType",
    "ONTOLOGY_SCHEMA_VERSION",
    "Ontology",
    "OntologyError",
    "PropertySpec",
    "PropertyType",
    "RelationType",
    "ValidationIssue",
    "available_ontology_versions",
    "detect_duplicate_entities",
    "detect_duplicate_relations",
    "load_current_ontology",
    "load_ontology",
    "parse_ontology",
    "validate_entity",
    "validate_relation",
]
