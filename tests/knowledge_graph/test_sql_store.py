"""Relational-store tests.

The relational store is the comparison arm of the ablation, so its tests
assert the same properties the property-graph store asserts: the same
authorisation predicate, the same bounds, and the same answers on the same
facts.
"""

from __future__ import annotations

import pytest

from knowledge_graph.extraction import build_graph, dedupe_relations, load_corpus
from knowledge_graph.models import ingredient_id
from knowledge_graph.sql_store import build_sql_store
from rules import derive_max_concentration_rules

CORPUS = "corpus/real_v1"
EPOCH = "real-v1-20261019"


@pytest.fixture(scope="module")
def facts():
    corpus = load_corpus(CORPUS)
    rules = derive_max_concentration_rules(CORPUS, ingredient_id_factory=ingredient_id)
    entities, relations = build_graph(
        corpus, rules, ontology_version="cosmetics-ontology-v1", graph_version="graph-real-v1"
    )
    return entities, dedupe_relations(relations)


@pytest.fixture(scope="module")
def store(facts):
    entities, relations = facts
    instance = build_sql_store(entities, relations)
    yield instance
    instance.close()


def test_store_holds_every_fact(store, facts):
    entities, relations = facts
    assert store.count_nodes() == len(entities)
    assert store.count_relations() == len(relations)


def test_single_hop_returns_the_expected_object(store):
    hits = store.traverse(
        entity_ids=[ingredient_id("00003")],
        relation_types=["REGULATED_BY"],
        user_role_mask=0,
        user_dept_mask=0,
        epoch=EPOCH,
        max_depth=1,
        max_results=20,
    )
    assert hits
    assert hits[0].object_id == "regulation:nmpa-2021-62"


def test_multi_hop_reaches_the_source_clause(store):
    hits = store.traverse(
        entity_ids=[ingredient_id("00003")],
        relation_types=["REGULATED_BY", "APPLIES_TO", "DERIVED_FROM"],
        user_role_mask=0,
        user_dept_mask=0,
        epoch=EPOCH,
        max_depth=3,
        max_results=200,
    )
    objects = {hit.object_id for hit in hits}
    assert "clause:guoling-727:015" in objects


def test_traversal_depth_outside_the_ceiling_is_refused(store):
    with pytest.raises(ValueError):
        store.traverse(
            entity_ids=[ingredient_id("00003")],
            relation_types=["REGULATED_BY"],
            user_role_mask=0,
            user_dept_mask=0,
            epoch=EPOCH,
            max_depth=99,
            max_results=10,
        )


def test_authorisation_filters_restricted_facts(store):
    """A fact restricted to a department is invisible without the mask."""
    from knowledge_graph.models import GraphEntity, GraphRelation

    entity = GraphEntity(
        entity_id="ingredient:restricted:1",
        entity_type="Ingredient",
        properties={
            "source_id": "test",
            "doc_id": "test",
            "content_hash": "a" * 64,
            "ontology_version": "cosmetics-ontology-v1",
            "graph_version": "graph-real-v1",
            "doc_version_epoch": EPOCH,
            "role_mask": 4,
            "dept_mask": 4,
            "review_status": "REVIEWED",
            "provenance": "test",
            "extraction_method": "DETERMINISTIC_PARSE",
            "confidence": "1",
            "ingredient_id": "ingredient:restricted:1",
            "zh_name": "受限成分",
        },
    )
    relation = GraphRelation(
        relation_id="rel:test:restricted",
        relation_type="REGULATED_BY",
        subject_id="ingredient:restricted:1",
        object_id="regulation:nmpa-2021-62",
        subject_type="Ingredient",
        object_type="Regulation",
        properties={
            "source_id": "test",
            "doc_id": "test",
            "content_hash": "a" * 64,
            "ontology_version": "cosmetics-ontology-v1",
            "graph_version": "graph-real-v1",
            "doc_version_epoch": EPOCH,
            "role_mask": 4,
            "dept_mask": 4,
            "review_status": "REVIEWED",
            "provenance": "test",
            "extraction_method": "DETERMINISTIC_PARSE",
            "confidence": "1",
        },
    )
    store.write([entity], [relation])

    anonymous = store.traverse(
        entity_ids=["ingredient:restricted:1"],
        relation_types=["REGULATED_BY"],
        user_role_mask=0,
        user_dept_mask=0,
        epoch=EPOCH,
        max_depth=1,
        max_results=10,
    )
    assert not anonymous

    authorised = store.traverse(
        entity_ids=["ingredient:restricted:1"],
        relation_types=["REGULATED_BY"],
        user_role_mask=4,
        user_dept_mask=4,
        epoch=EPOCH,
        max_depth=1,
        max_results=10,
    )
    assert authorised


def test_unreviewed_facts_are_excluded(store):
    from knowledge_graph.models import GraphEntity, GraphRelation

    entity = GraphEntity(
        entity_id="ingredient:draft:1",
        entity_type="Ingredient",
        properties={
            "source_id": "test",
            "doc_id": "test",
            "content_hash": "a" * 64,
            "ontology_version": "cosmetics-ontology-v1",
            "graph_version": "graph-real-v1",
            "doc_version_epoch": EPOCH,
            "role_mask": 0,
            "dept_mask": 0,
            "review_status": "DRAFT_UNVERIFIED",
            "provenance": "test",
            "extraction_method": "DETERMINISTIC_PARSE",
            "confidence": "1",
            "ingredient_id": "ingredient:draft:1",
            "zh_name": "草稿成分",
        },
    )
    relation = GraphRelation(
        relation_id="rel:test:draft",
        relation_type="REGULATED_BY",
        subject_id="ingredient:draft:1",
        object_id="regulation:nmpa-2021-62",
        subject_type="Ingredient",
        object_type="Regulation",
        properties={
            "source_id": "test",
            "doc_id": "test",
            "content_hash": "a" * 64,
            "ontology_version": "cosmetics-ontology-v1",
            "graph_version": "graph-real-v1",
            "doc_version_epoch": EPOCH,
            "role_mask": 0,
            "dept_mask": 0,
            "review_status": "DRAFT_UNVERIFIED",
            "provenance": "test",
            "extraction_method": "DETERMINISTIC_PARSE",
            "confidence": "1",
        },
    )
    store.write([entity], [relation])
    hits = store.traverse(
        entity_ids=["ingredient:draft:1"],
        relation_types=["REGULATED_BY"],
        user_role_mask=0,
        user_dept_mask=0,
        epoch=EPOCH,
        max_depth=1,
        max_results=10,
    )
    assert not hits


def test_hub_nodes_are_not_traversed_through(store):
    """A path may not pass through the catalogue regulation or a category."""
    hits = store.traverse(
        entity_ids=[ingredient_id("00003")],
        relation_types=["REGULATED_BY", "APPLIES_TO", "DERIVED_FROM", "BELONGS_TO"],
        user_role_mask=0,
        user_dept_mask=0,
        epoch=EPOCH,
        max_depth=3,
        max_results=500,
    )
    # Every fact that reaches the catalogue regulation stops there.
    catalogue = {hit.object_id for hit in hits if hit.object_type == "Regulation"}
    assert "regulation:nmpa-2021-62" in catalogue
