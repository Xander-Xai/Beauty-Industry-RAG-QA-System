"""Ontology schema contract tests.

These tests assert what the ontology *actually* guarantees. They do not claim
formal semantic reasoning: the schema is a domain constraint set, and the
tests assert that the declared constraints reject the shapes they declare.
"""

from __future__ import annotations

import pytest

from ontology import (
    OntologyError,
    PropertyType,
    detect_duplicate_entities,
    detect_duplicate_relations,
    load_current_ontology,
    parse_ontology,
    validate_entity,
    validate_relation,
)
from ontology.loader import CURRENT_ONTOLOGY_VERSION, available_ontology_versions
from ontology.schema import ONTOLOGY_SCHEMA_VERSION


@pytest.fixture(scope="module")
def ontology():
    return load_current_ontology()


def _entity(entity_type: str, entity_id: str, **overrides):
    """Build an entity property bag that satisfies the declared constraints."""
    spec = load_current_ontology().entity_type(entity_type)
    assert spec is not None
    properties = {
        "source_id": "src/1",
        "doc_id": "doc-1",
        "chunk_id": "chunk-1",
        "content_hash": "a" * 64,
        "ontology_version": spec.key and CURRENT_ONTOLOGY_VERSION,
        "graph_version": "g1",
        "doc_version_epoch": "epoch-1",
        "role_mask": 0,
        "dept_mask": 0,
        "review_status": "REVIEWED",
        "provenance": "https://example.invalid/doc",
        "extraction_method": "DETERMINISTIC_PARSE",
        "confidence": "1",
    }
    properties.update(overrides)
    properties.pop(spec.key, None)
    properties[spec.key] = entity_id
    return properties


def test_ontology_loads_with_declared_version(ontology):
    assert ontology.version == CURRENT_ONTOLOGY_VERSION
    assert CURRENT_ONTOLOGY_VERSION in available_ontology_versions()


def test_ontology_declares_the_required_entity_types(ontology):
    required = {
        "Product",
        "Formula",
        "Ingredient",
        "Supplier",
        "Regulation",
        "RegulationClause",
        "RestrictionRule",
        "Market",
        "ProductCategory",
        "TestReport",
        "Document",
        "DocumentChunk",
    }
    assert required.issubset(set(ontology.entity_types))


def test_ontology_declares_the_required_relation_types(ontology):
    required = {
        "USES_FORMULA",
        "CONTAINS",
        "SUPPLIES",
        "REGULATED_BY",
        "APPLIES_TO",
        "BELONGS_TO",
        "SUPPORTED_BY",
        "HAS_REPORT",
        "HAS_CHUNK",
        "SUPERSEDES",
    }
    assert required.issubset(set(ontology.relation_types))


def test_every_relation_declares_a_domain_and_a_range(ontology):
    for relation in ontology.relation_types.values():
        assert relation.domain, f"{relation.name} has no domain"
        assert relation.range, f"{relation.name} has no range"
        for endpoint in (*relation.domain, *relation.range):
            assert endpoint in ontology.entity_types


def test_every_entity_carries_the_provenance_envelope(ontology):
    envelope = {
        "source_id",
        "doc_id",
        "content_hash",
        "ontology_version",
        "graph_version",
        "doc_version_epoch",
        "role_mask",
        "dept_mask",
        "review_status",
        "provenance",
        "extraction_method",
        "confidence",
    }
    for name, entity_type in ontology.entity_types.items():
        assert envelope.issubset(set(entity_type.properties)), name


def test_fingerprint_is_stable_and_content_sensitive(ontology, tmp_path):
    again = load_current_ontology()
    assert again.fingerprint() == ontology.fingerprint()

    document = dict(ontology.raw)
    document["entity_types"] = dict(document["entity_types"])
    document["entity_types"]["Ingredient"] = dict(document["entity_types"]["Ingredient"])
    document["entity_types"]["Ingredient"]["properties"] = dict(document["entity_types"]["Ingredient"]["properties"])
    document["entity_types"]["Ingredient"]["properties"]["zh_name"] = {
        "type": "string",
        "required": True,
        "max_length": 999,
    }
    changed = parse_ontology(document)
    assert changed.fingerprint() != ontology.fingerprint()


def test_missing_required_property_is_reported(ontology):
    properties = _entity("Ingredient", "ingredient:x")
    del properties["source_id"]
    issues = validate_entity(ontology, "Ingredient", "ingredient:x", properties)
    assert any(issue.code == "missing_required_property" for issue in issues)


def test_enum_violation_is_reported(ontology):
    properties = _entity("Ingredient", "ingredient:x", review_status="APPROVED")
    issues = validate_entity(ontology, "Ingredient", "ingredient:x", properties)
    assert any(issue.code == "enum_violation" for issue in issues)


def test_pattern_violation_is_reported(ontology):
    properties = _entity("Ingredient", "ingredient:x", content_hash="not-a-hash")
    issues = validate_entity(ontology, "Ingredient", "ingredient:x", properties)
    assert any(issue.code == "pattern_mismatch" for issue in issues)


def test_undeclared_property_is_reported(ontology):
    properties = _entity("Ingredient", "ingredient:x")
    properties["surprise"] = "value"
    issues = validate_entity(ontology, "Ingredient", "ingredient:x", properties)
    assert any(issue.code == "undeclared_property" for issue in issues)


def test_identity_mismatch_is_reported(ontology):
    properties = _entity("Ingredient", "ingredient:x")
    properties["ingredient_id"] = "ingredient:y"
    issues = validate_entity(ontology, "Ingredient", "ingredient:x", properties)
    assert any(issue.code == "identity_mismatch" for issue in issues)


def test_numeric_bounds_are_enforced(ontology):
    properties = _entity("Ingredient", "ingredient:x", confidence="1.5")
    issues = validate_entity(ontology, "Ingredient", "ingredient:x", properties)
    assert any(issue.code == "value_out_of_range" for issue in issues)


def test_percent_accepts_a_decimal_string(ontology):
    properties = _entity("Ingredient", "ingredient:x", max_rinse_off_percent="8")
    issues = validate_entity(ontology, "Ingredient", "ingredient:x", properties)
    assert not [issue for issue in issues if issue.code != "missing_required_property"]


def test_invalid_date_is_reported(ontology):
    properties = _entity("Regulation", "regulation:x", published_date="2020-13-45")
    issues = validate_entity(ontology, "Regulation", "regulation:x", properties)
    assert any(issue.code == "invalid_date" for issue in issues)


def test_illegal_relation_domain_is_reported(ontology):
    issues = validate_relation(
        ontology,
        "CONTAINS",
        subject_type="Ingredient",
        object_type="Ingredient",
        relation_id="rel:1",
        properties={},
    )
    assert any(issue.code == "illegal_relation_domain" for issue in issues)


def test_illegal_relation_range_is_reported(ontology):
    issues = validate_relation(
        ontology,
        "CONTAINS",
        subject_type="Formula",
        object_type="Product",
        relation_id="rel:2",
        properties={},
    )
    assert any(issue.code == "illegal_relation_range" for issue in issues)


def test_validity_window_order_is_checked(ontology):
    issues = validate_relation(
        ontology,
        "BELONGS_TO",
        subject_type="RegulationClause",
        object_type="Regulation",
        relation_id="rel:3",
        properties={
            "effective_from": "2025-01-01",
            "effective_to": "2024-01-01",
        },
    )
    assert any(issue.code == "invalid_validity_window" for issue in issues)


def test_duplicate_entity_ids_are_detected():
    issues = detect_duplicate_entities([("Ingredient", "ingredient:a"), ("Ingredient", "ingredient:a")])
    assert [issue.code for issue in issues] == ["duplicate_entity"]


def test_duplicate_relation_ids_are_detected():
    issues = detect_duplicate_relations(
        [
            ("rel:1", "CONTAINS", "f1", "i1"),
            ("rel:1", "CONTAINS", "f1", "i1"),
        ]
    )
    assert [issue.code for issue in issues] == ["duplicate_relation"]


def test_malformed_ontology_is_rejected():
    with pytest.raises(OntologyError):
        parse_ontology({"schema": "wrong", "version": "v"})
    with pytest.raises(OntologyError):
        parse_ontology(
            {
                "schema": ONTOLOGY_SCHEMA_VERSION,
                "version": "v",
                "entity_types": {"A": {"key": "a"}},
                "relation_types": {},
            }
        )


def test_relation_to_unknown_entity_type_is_rejected():
    with pytest.raises(OntologyError):
        parse_ontology(
            {
                "schema": ONTOLOGY_SCHEMA_VERSION,
                "version": "v",
                "entity_types": {"A": {"key": "a"}},
                "relation_types": {"R": {"domain": ["A"], "range": ["Ghost"]}},
            }
        )


def test_percent_type_is_declared_for_concentration_properties(ontology):
    spec = ontology.entity_type("Ingredient").property_spec("max_rinse_off_percent")
    assert spec.type is PropertyType.PERCENT
    assert spec.unit == "%"
    assert spec.required is False
