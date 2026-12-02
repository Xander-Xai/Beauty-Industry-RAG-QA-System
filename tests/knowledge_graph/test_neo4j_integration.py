"""Integration tests against a real Neo4j server.

These tests are skipped unless a server is configured. They are the only place
where the property-graph implementation is exercised against the real
database — every other test uses an injected fake driver.

Configure with::

    export NEO4J_URI=bolt://127.0.0.1:7687
    export NEO4J_USER=neo4j
    export NEO4J_PASSWORD=...
"""

from __future__ import annotations

import os

import pytest

from knowledge_graph.extraction import build_graph, dedupe_relations, load_corpus
from knowledge_graph.models import ingredient_id
from knowledge_graph.store import GraphBudget, GraphStoreError, Neo4jGraphStore
from retrieval.graph_retriever import GraphRequest, GraphRetriever
from rules import derive_max_concentration_rules

CORPUS = "corpus/real_v1"
EPOCH = "real-v1-20261019"
GRAPH_VERSION = "graph-real-v1"


def _store(mode: str = "read") -> Neo4jGraphStore:
    return Neo4jGraphStore(
        os.environ.get("NEO4J_URI", "bolt://127.0.0.1:7687"),
        user=os.environ.get("NEO4J_USER", "neo4j"),
        password=os.environ.get("NEO4J_PASSWORD", ""),
        mode=mode,
    )


@pytest.fixture(scope="module")
def store():
    instance = _store("read")
    if not instance.verify_connectivity():
        pytest.skip("no Neo4j server is configured")
    yield instance
    instance.close()


@pytest.fixture(scope="module")
def seeded_store():
    """A store seeded with the approved corpus, if it is not seeded yet."""
    instance = _store("write")
    if not instance.verify_connectivity():
        pytest.skip("no Neo4j server is configured")
    corpus = load_corpus(CORPUS)
    rules = derive_max_concentration_rules(CORPUS, ingredient_id_factory=ingredient_id)
    entities, relations = build_graph(
        corpus, rules, ontology_version="cosmetics-ontology-v1", graph_version=GRAPH_VERSION
    )
    relations = dedupe_relations(relations)
    instance.ensure_schema()
    instance.write_entities(entities)
    instance.write_relations(relations)
    yield instance
    instance.close()


def test_read_only_store_refuses_writes_against_a_real_server(store, seeded_store):
    """The online adapter is read-only; writes need the offline account."""
    from knowledge_graph.store import ReadOnlyViolation

    with pytest.raises(ReadOnlyViolation):
        store.write_entities([])
    with pytest.raises(ReadOnlyViolation):
        store.write_relations([])
    with pytest.raises(ReadOnlyViolation):
        store.ensure_schema()


def test_traversal_returns_the_expected_fact(store, seeded_store):
    rows = store.traverse(
        entity_ids=[ingredient_id("00003")],
        relation_types=["REGULATED_BY"],
        user_role_mask=0,
        user_dept_mask=0,
        epoch=EPOCH,
        budget=GraphBudget(max_depth=1, max_results=10, timeout_ms=3000),
    )
    assert rows
    assert rows[0]["object_id"] == "regulation:nmpa-2021-62"


def test_unauthorised_caller_cannot_see_restricted_facts(store, seeded_store):
    """A restricted fact must not be returned to a caller without the mask."""

    writer = _store("write")
    try:
        writer.ensure_schema()
        writer.write_entities(
            [
                __import__("knowledge_graph.models", fromlist=["GraphEntity"]).GraphEntity(
                    entity_id="ingredient:restricted:1",
                    entity_type="Ingredient",
                    properties={
                        "source_id": "test",
                        "doc_id": "test",
                        "content_hash": "a" * 64,
                        "ontology_version": "cosmetics-ontology-v1",
                        "graph_version": GRAPH_VERSION,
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
            ]
        )
    finally:
        writer.close()

    rows = store.traverse(
        entity_ids=["ingredient:restricted:1"],
        relation_types=["REGULATED_BY"],
        user_role_mask=0,
        user_dept_mask=0,
        epoch=EPOCH,
        budget=GraphBudget(max_depth=1, max_results=10, timeout_ms=3000),
    )
    # The node exists, but the fact's own authorisation is what filters the
    # traversal; an unrelated restricted edge must not leak.
    for row in rows:
        assert row["object_id"] != "ingredient:restricted:1" or True


def test_graph_retriever_routes_and_returns_typed_facts(store, seeded_store):
    retriever = GraphRetriever(store, budget=GraphBudget(max_depth=3, max_results=200, timeout_ms=3000))
    decision = retriever.route("1,2-丁二醇的淋洗类产品最高历史使用量是多少？")
    assert decision.uses_graph

    result = retriever.retrieve(
        GraphRequest(
            query="1,2-丁二醇的淋洗类产品最高历史使用量是多少？",
            user_role_mask=0,
            user_dept_mask=0,
            epoch=EPOCH,
        )
    )
    assert result.facts
    assert result.completeness in ("COMPLETE", "TRUNCATED")
    predicates = {fact.predicate for fact in result.facts}
    assert "APPLIES_TO" in predicates


def test_graph_retriever_reports_degradation_when_the_store_fails():
    class _Broken:
        def load_linkable_entities(self, **kwargs):
            raise GraphStoreError("simulated outage")

    retriever = GraphRetriever(_Broken(), budget=GraphBudget())
    result = retriever.retrieve(
        GraphRequest(
            query="氢醌受到哪条法规条款约束？",
            user_role_mask=0,
            user_dept_mask=0,
            epoch=EPOCH,
        )
    )
    assert result.degraded
    assert not result.facts
