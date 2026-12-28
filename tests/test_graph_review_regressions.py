"""Regression tests for PR #189 review findings S-03, S-06 and S-07."""

from __future__ import annotations

from knowledge_graph.models import GraphEntity, GraphFact, GraphRelation, GraphRetrievalResult
from knowledge_graph.sql_store import SqlGraphStore
from knowledge_graph.store import Neo4jGraphStore
from retrieval.graph_retriever import GraphRequest, GraphRetriever
from retrieval.parallel_recall import ParallelRecallManager


class _FixedGraphRetriever:
    def __init__(self, result: GraphRetrievalResult):
        self._result = result
        self.requests: list[GraphRequest] = []

    def retrieve(self, request: GraphRequest) -> GraphRetrievalResult:
        self.requests.append(request)
        return self._result


def _restricted_fact() -> GraphFact:
    return GraphFact(
        fact_id="fact-restricted",
        subject_id="ingredient:restricted",
        subject_type="Ingredient",
        subject_label="受限成分",
        predicate="REGULATED_BY",
        object_id="regulation:nmpa-2021-62",
        object_type="Regulation",
        object_label="化妆品注册备案资料管理规定",
        path=("REGULATED_BY",),
        hop_count=1,
        evidence_chunk_ids=("chunk-restricted",),
        evidence_doc_ids=("doc-restricted",),
        provenance={"source_ids": ["source-restricted"], "content_hashes": []},
        confidence=1,
        role_mask=0b0100,
        dept_mask=0b1000,
    )


def test_recall_graph_preserves_real_rbac_masks_and_post_fusion_filter_enforces_them():
    fact = _restricted_fact()
    manager = ParallelRecallManager()
    try:
        manager._graph_retriever = _FixedGraphRetriever(
            GraphRetrievalResult(
                facts=[fact],
                completeness="COMPLETE",
                doc_version_epoch="epoch-1",
            )
        )

        outcome = manager._recall_graph(
            "问题",
            user_role_mask=0b0100,
            user_dept_mask=0b1000,
            epoch="epoch-1",
            top_k=10,
        )

        assert len(outcome.results) == 1
        metadata = outcome.results[0].metadata
        assert metadata["role_mask"] == 0b0100
        assert metadata["dept_mask"] == 0b1000
        assert (metadata["role_mask"], metadata["dept_mask"]) != (0, 0)

        assert manager._apply_rbac_filter(outcome.results, 0, 0) == []
        assert manager._apply_rbac_filter(outcome.results, 0b0001, 0b0001) == []
        assert manager._apply_rbac_filter(outcome.results, 0b0100, 0b1000) == outcome.results
    finally:
        manager._clip_pool.shutdown(wait=False)


def test_row_to_fact_propagates_masks_and_fails_closed_when_masks_are_missing():
    retriever = GraphRetriever(store=object())
    request = GraphRequest(
        query="问题",
        user_role_mask=0b0100,
        user_dept_mask=0b1000,
        epoch="epoch-1",
    )
    row = {
        "subject_id": "ingredient:restricted",
        "subject_label": "受限成分",
        "object_id": "regulation:nmpa-2021-62",
        "object_type": "Regulation",
        "object_label": "化妆品注册备案资料管理规定",
        "object_properties": {
            "role_mask": 0b0100,
            "dept_mask": 0b1000,
            "chunk_id": "chunk-restricted",
            "doc_id": "doc-restricted",
            "confidence": "1",
        },
        "relation_types": ["REGULATED_BY"],
        "source_ids": ["source-restricted"],
        "content_hashes": ["hash-restricted"],
        "depth": 1,
    }

    fact = retriever._row_to_fact(row, request)

    assert fact is not None
    assert fact.role_mask == 0b0100
    assert fact.dept_mask == 0b1000

    unauthorized = GraphRequest(
        query="问题",
        user_role_mask=0b0001,
        user_dept_mask=0b0001,
        epoch="epoch-1",
    )
    assert retriever._row_to_fact(row, unauthorized) is None

    missing_masks_row = {
        **row,
        "object_properties": {
            key: value for key, value in row["object_properties"].items() if key not in ("role_mask", "dept_mask")
        },
    }
    public_request = GraphRequest(
        query="问题",
        user_role_mask=0,
        user_dept_mask=0,
        epoch="epoch-1",
    )
    assert retriever._row_to_fact(missing_masks_row, public_request) is None


class _FakeSession:
    def __init__(self, statements: list[tuple[str, dict]]):
        self._statements = statements

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def run(self, statement, parameters=None, **_kwargs):
        self._statements.append((statement, dict(parameters or {})))
        return self

    def consume(self):
        return None


class _FakeDriver:
    def __init__(self):
        self.statements: list[tuple[str, dict]] = []

    def session(self, database=None):
        return _FakeSession(self.statements)


def _relation(index: int) -> GraphRelation:
    return GraphRelation(
        relation_id=f"rel:test:{index}",
        relation_type="REGULATED_BY",
        subject_id="ingredient:seed",
        object_id=f"regulation:target-{index}",
        subject_type="Ingredient",
        object_type="Regulation",
        properties={
            "source_id": "src",
            "doc_id": "doc",
            "content_hash": "a" * 64,
            "ontology_version": "v",
            "graph_version": "g",
            "doc_version_epoch": "e",
            "role_mask": 0,
            "dept_mask": 0,
            "review_status": "REVIEWED",
            "provenance": "p",
            "extraction_method": "DETERMINISTIC_PARSE",
            "confidence": "1",
        },
    )


def test_write_relations_empty_returns_zero_and_multibatch_accumulates():
    driver = _FakeDriver()
    store = Neo4jGraphStore("bolt://fake", user="u", password="p", mode="write", driver=driver)

    assert store.write_relations([]) == 0

    relations = [_relation(index) for index in range(5)]
    written = store.write_relations(relations, batch_size=2)

    assert written == 5
    assert len(driver.statements) == 3


def _sql_entity(entity_id: str, entity_type: str) -> GraphEntity:
    return GraphEntity(
        entity_id=entity_id,
        entity_type=entity_type,
        properties={
            "source_id": "test",
            "doc_id": "test",
            "content_hash": "a" * 64,
            "ontology_version": "cosmetics-ontology-v1",
            "graph_version": "graph-test",
            "doc_version_epoch": "epoch-1",
            "role_mask": 0,
            "dept_mask": 0,
            "review_status": "REVIEWED",
            "provenance": "test",
            "extraction_method": "DETERMINISTIC_PARSE",
            "confidence": "1",
            "zh_name": entity_id,
        },
    )


def _sql_relation(index: int) -> GraphRelation:
    return GraphRelation(
        relation_id=f"rel:test:{index}",
        relation_type="REGULATED_BY",
        subject_id="ingredient:seed",
        object_id=f"regulation:target-{index}",
        subject_type="Ingredient",
        object_type="Regulation",
        properties={
            "source_id": "test",
            "doc_id": "test",
            "content_hash": "a" * 64,
            "ontology_version": "cosmetics-ontology-v1",
            "graph_version": "graph-test",
            "doc_version_epoch": "epoch-1",
            "role_mask": 0,
            "dept_mask": 0,
            "review_status": "REVIEWED",
            "provenance": "test",
            "extraction_method": "DETERMINISTIC_PARSE",
            "confidence": "1",
        },
    )


def test_sql_traversal_truncation_boundary_is_exact():
    store = SqlGraphStore()
    try:
        entities = [_sql_entity("ingredient:seed", "Ingredient")] + [
            _sql_entity(f"regulation:target-{index}", "Regulation") for index in range(4)
        ]
        relations = [_sql_relation(index) for index in range(4)]
        store.write(entities, relations)

        exact = store.traverse_with_state(
            entity_ids=["ingredient:seed"],
            relation_types=["REGULATED_BY"],
            user_role_mask=0,
            user_dept_mask=0,
            epoch="epoch-1",
            max_depth=1,
            max_results=4,
        )
        assert len(exact.hits) == 4
        assert exact.truncated is False

        capped = store.traverse_with_state(
            entity_ids=["ingredient:seed"],
            relation_types=["REGULATED_BY"],
            user_role_mask=0,
            user_dept_mask=0,
            epoch="epoch-1",
            max_depth=1,
            max_results=3,
        )
        assert len(capped.hits) == 3
        assert capped.truncated is True
    finally:
        store.close()
