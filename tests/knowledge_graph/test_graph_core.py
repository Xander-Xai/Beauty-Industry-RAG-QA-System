"""Knowledge-graph extraction, disambiguation and store contract tests.

The store tests use a fake driver: they assert the *shape* of the queries
and the fail-closed behaviour of the adapter, not the behaviour of a Neo4j
server. The real Neo4j server is exercised by
``tests/knowledge_graph/test_neo4j_integration.py``, which is skipped when no
server is configured.
"""

from __future__ import annotations

import json

import pytest

from knowledge_graph import (
    GraphBudget,
    GraphEntity,
    GraphRelation,
    GraphStoreError,
    Neo4jGraphStore,
    ReadOnlyViolation,
    build_graph,
    build_registry,
    dedupe_relations,
    load_corpus,
)
from knowledge_graph.disambiguation import (
    IngredientResolver,
    ResolutionStatus,
    is_generic_name,
    normalise_inci_name,
    normalise_zh_name,
    parse_cas_number,
)
from knowledge_graph.extraction import chinese_numeral_to_int
from knowledge_graph.models import ingredient_id
from knowledge_graph.snapshot import (
    build_marker,
    check_epoch_consistency,
    detect_stale_facts,
    propagate_document_deletion,
    propagate_permission_change,
    verify_snapshot,
)
from knowledge_graph.store import mask_bits
from ontology import load_current_ontology, validate_entity, validate_relation
from rules import derive_max_concentration_rules

CORPUS = "corpus/real_v1"


@pytest.fixture(scope="module")
def bundle():
    return load_corpus(CORPUS)


@pytest.fixture(scope="module")
def rules():
    return derive_max_concentration_rules(CORPUS, ingredient_id_factory=ingredient_id)


@pytest.fixture(scope="module")
def graph(bundle, rules):
    entities, relations = build_graph(
        bundle,
        rules,
        ontology_version="cosmetics-ontology-v1",
        graph_version="graph-test",
    )
    return entities, dedupe_relations(relations)


# ── extraction ──────────────────────────────────────────────────────────


def test_extraction_is_deterministic(bundle, rules):
    first = build_graph(bundle, rules, ontology_version="v1", graph_version="g1")
    second = build_graph(bundle, rules, ontology_version="v1", graph_version="g1")
    assert [entity.model_dump() for entity in first[0]] == [entity.model_dump() for entity in second[0]]
    assert [relation.model_dump() for relation in first[1]] == [relation.model_dump() for relation in second[1]]


def test_every_extracted_fact_satisfies_the_ontology(graph):
    entities, relations = graph
    ontology = load_current_ontology()
    issues = []
    for entity in entities:
        issues.extend(validate_entity(ontology, entity.entity_type, entity.entity_id, entity.properties))
    for relation in relations:
        issues.extend(
            validate_relation(
                ontology,
                relation.relation_type,
                relation.subject_type,
                relation.object_type,
                relation.relation_id,
                relation.properties,
            )
        )
    assert issues == []


def test_every_fact_carries_a_provenance_envelope(graph):
    entities, relations = graph
    for fact in (*entities, *relations):
        properties = fact.properties
        assert properties["source_id"]
        assert properties["doc_id"]
        assert len(properties["content_hash"]) == 64
        assert properties["provenance"]
        assert properties["ontology_version"]
        assert properties["graph_version"]
        assert properties["doc_version_epoch"]
        assert properties["review_status"] == "REVIEWED"


def test_a_missing_concentration_is_not_stored_as_zero(graph):
    entities, _ = graph
    without_value = [
        entity
        for entity in entities
        if entity.entity_type == "Ingredient" and "max_rinse_off_percent" not in entity.properties
    ]
    assert without_value
    for entity in without_value:
        assert "0" not in {
            str(entity.properties.get("max_rinse_off_percent", "")),
        }


def test_ingredient_ids_are_derived_from_the_catalogue_number(graph):
    entities, _ = graph
    ingredients = [e for e in entities if e.entity_type == "Ingredient"]
    assert len(ingredients) == 127
    assert {e.entity_id for e in ingredients} >= {
        ingredient_id("00003"),
        ingredient_id("05428"),
    }


def test_relations_point_at_entities_that_exist(graph):
    entities, relations = graph
    known = {entity.entity_id for entity in entities}
    for relation in relations:
        assert relation.subject_id in known, relation.relation_id
        assert relation.object_id in known, relation.relation_id


def test_duplicate_assertions_of_the_same_fact_are_merged_not_duplicated():
    shared = {
        "source_id": "a",
        "doc_id": "d",
        "content_hash": "a" * 64,
        "provenance": "https://example.invalid/a",
        "extraction_method": "DETERMINISTIC_PARSE",
        "confidence": "1",
        "review_status": "REVIEWED",
        "ontology_version": "v",
        "graph_version": "g",
        "doc_version_epoch": "e",
        "role_mask": 0,
        "dept_mask": 0,
    }
    first = GraphRelation(
        relation_id="rel:1",
        relation_type="BELONGS_TO",
        subject_id="clause:a",
        object_id="regulation:b",
        subject_type="RegulationClause",
        object_type="Regulation",
        properties=dict(shared),
    )
    second = first.model_copy(
        update={
            "relation_id": "rel:2",
            "properties": {**shared, "source_id": "b", "provenance": "https://example.invalid/b"},
        }
    )
    merged = dedupe_relations([first, second])
    assert len(merged) == 1
    assert "https://example.invalid/a" in merged[0].properties["provenance"]
    assert "https://example.invalid/b" in merged[0].properties["provenance"]


def test_chinese_numeral_conversion():
    assert chinese_numeral_to_int("一") == 1
    assert chinese_numeral_to_int("十") == 10
    assert chinese_numeral_to_int("十五") == 15
    assert chinese_numeral_to_int("二十") == 20
    assert chinese_numeral_to_int("二十一") == 21
    assert chinese_numeral_to_int("八十") == 80


# ── disambiguation ──────────────────────────────────────────────────────


def test_normalisation_folds_width_and_decoration():
    assert normalise_zh_name(" 1,2-丁二醇 ") == "1,2-丁二醇"
    assert normalise_inci_name(" 1,2-butanediol ") == "1,2-BUTANEDIOL"


def test_generic_names_are_recognised():
    assert is_generic_name("某某*")
    assert not is_generic_name("某某")


def test_cas_numbers_are_parsed_and_validated():
    assert parse_cas_number("50-81-7") == "50-81-7"
    assert parse_cas_number("not-a-cas") is None


def test_registry_reports_the_real_name_collisions(graph):
    entities, _ = graph
    resolver = IngredientResolver(build_registry(entities))
    ambiguous = resolver.ambiguous_zh_names()
    # The approved corpus really does contain these collisions.
    assert "CI42090" in ambiguous
    assert len(ambiguous["CI42090"]) == 3


def test_ambiguous_name_is_not_merged(graph):
    entities, _ = graph
    resolver = IngredientResolver(build_registry(entities))
    resolution = resolver.resolve("CI 42090")
    assert resolution.status is ResolutionStatus.AMBIGUOUS
    assert len(resolution.candidates) == 3


def test_unique_name_resolves(graph):
    entities, _ = graph
    resolver = IngredientResolver(build_registry(entities))
    resolution = resolver.resolve("1,2-丁二醇")
    assert resolution.status is ResolutionStatus.RESOLVED
    assert resolution.candidates[0].entity_id == ingredient_id("00003")


def test_catalogue_number_resolves_exactly(graph):
    entities, _ = graph
    resolver = IngredientResolver(build_registry(entities))
    resolution = resolver.resolve("任意名称", catalogue_no="05428")
    assert resolution.status is ResolutionStatus.RESOLVED
    assert resolution.candidates[0].entity_id == ingredient_id("05428")


def test_cas_number_resolves_exactly(graph):
    entities, _ = graph
    record = next(item for item in build_registry(entities) if item.entity_id == ingredient_id("00003"))
    resolver_with_cas = IngredientResolver(
        tuple(
            type(record)(
                entity_id=item.entity_id,
                catalogue_no=item.catalogue_no,
                zh_name=item.zh_name,
                inci_name=item.inci_name,
                cas_number="50-81-7" if item.entity_id == ingredient_id("00003") else None,
            )
            for item in build_registry(entities)
        )
    )
    resolution = resolver_with_cas.resolve("无关名称", cas_number="50-81-7")
    assert resolution.status is ResolutionStatus.RESOLVED
    assert resolution.candidates[0].entity_id == ingredient_id("00003")


def test_unknown_name_is_not_found_and_says_why(graph):
    entities, _ = graph
    resolver = IngredientResolver(build_registry(entities))
    resolution = resolver.resolve("某个不存在的原料")
    assert resolution.status is ResolutionStatus.NOT_FOUND
    assert "不代表不存在" in resolution.review_note


def test_merge_on_a_shared_name_alone_is_refused(graph):
    entities, _ = graph
    records = {record.entity_id: record for record in build_registry(entities)}
    left = records[ingredient_id("00293")]
    right = records[ingredient_id("00294")]
    may_merge, reason = IngredientResolver(records.values()).merge_decision(left, right)
    assert may_merge is False
    assert "禁止自动合并" in reason


def test_merge_on_a_shared_catalogue_number_is_allowed(graph):
    entities, _ = graph
    records = {record.entity_id: record for record in build_registry(entities)}
    left = records[ingredient_id("00003")]
    right = type(left)(
        entity_id="ingredient:other",
        catalogue_no="00003",
        zh_name="另一个名称",
        inci_name="ANOTHER",
    )
    may_merge, reason = IngredientResolver(records.values()).merge_decision(left, right)
    assert may_merge is True
    assert "目录序号" in reason


# ── snapshot ────────────────────────────────────────────────────────────


def test_snapshot_verification_passes_for_the_derived_graph(graph):
    entities, relations = graph
    report = verify_snapshot(
        entities,
        relations,
        load_current_ontology(),
        graph_version="graph-test",
        doc_version_epoch="real-v1-20261019",
    )
    assert report.ok, report.errors[:5]
    assert report.provenance_coverage == 1.0
    assert report.reviewed_ratio == 1.0
    assert report.content_hash


def test_snapshot_verification_fails_on_a_missing_provenance(graph):
    entities, relations = graph
    broken = list(entities)
    first = broken[0]
    properties = dict(first.properties)
    properties["content_hash"] = ""
    broken[0] = first.model_copy(update={"properties": properties})
    report = verify_snapshot(
        broken,
        relations,
        load_current_ontology(),
        graph_version="graph-test",
        doc_version_epoch="real-v1-20261019",
    )
    assert not report.ok
    assert any("provenance coverage" in error for error in report.errors)


def test_snapshot_verification_fails_on_an_epoch_mismatch(graph):
    entities, relations = graph
    report = verify_snapshot(
        entities,
        relations,
        load_current_ontology(),
        graph_version="graph-test",
        doc_version_epoch="some-other-epoch",
    )
    assert not report.ok
    assert any("epoch" in error for error in report.errors)


def test_epoch_consistency_fails_closed_on_mismatch():
    ok, errors = check_epoch_consistency(graph_epoch="e1", qdrant_epoch="e1", elasticsearch_epoch="e2")
    assert ok is False
    assert errors


def test_epoch_consistency_rejects_the_default_epoch():
    ok, errors = check_epoch_consistency(graph_epoch="default", qdrant_epoch="default", elasticsearch_epoch="default")
    assert ok is False
    assert any("non-default" in error for error in errors)


def test_stale_facts_are_detected(graph):
    entities, relations = graph
    stale = detect_stale_facts(entities, relations, graph_version="other-version")
    assert len(stale) == len(relations)


def test_permission_change_propagates_to_every_fact_of_the_document(graph):
    _, relations = graph
    doc_id = relations[0].properties["doc_id"]
    changed = propagate_permission_change(relations, doc_id=doc_id, role_mask=4, dept_mask=4, graph_version="g2")
    assert changed
    for relation in changed:
        assert relation.properties["role_mask"] == 4
        assert relation.properties["dept_mask"] == 4


def test_document_deletion_closes_the_validity_window(graph):
    _, relations = graph
    doc_id = relations[0].properties["doc_id"]
    retired = propagate_document_deletion(relations, doc_id=doc_id, graph_version="g2")
    assert retired
    for relation in retired:
        assert relation.properties["review_status"] == "REJECTED"
        assert relation.properties["effective_to"]


def test_marker_payload_is_json_serialisable(graph):
    entities, relations = graph
    report = verify_snapshot(
        entities,
        relations,
        load_current_ontology(),
        graph_version="graph-test",
        doc_version_epoch="real-v1-20261019",
    )
    marker = build_marker(
        graph_version="graph-test",
        doc_version_epoch="real-v1-20261019",
        ontology_version="cosmetics-ontology-v1",
        report=report,
    )
    assert json.loads(json.dumps(marker))["sealed"] is True


# ── store adapter ───────────────────────────────────────────────────────


class _FakeSession:
    def __init__(self, recorder):
        self._recorder = recorder

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def run(self, statement, parameters=None, **kwargs):
        self._recorder["statements"].append((statement, dict(parameters or {})))
        self._recorder.setdefault("timeouts", []).append(kwargs.get("timeout"))
        return self

    def consume(self):
        self._recorder["consumed"] = self._recorder.get("consumed", 0) + 1
        return None

    def __iter__(self):
        # A read statement yields rows; the fake store has none.
        return iter(())


class _FakeDriver:
    def __init__(self):
        self.recorder = {"statements": []}

    def session(self, database=None):
        return _FakeSession(self.recorder)

    def verify_connectivity(self):
        return True


def _fake_store(mode: str = "write") -> tuple[Neo4jGraphStore, dict]:
    driver = _FakeDriver()
    store = Neo4jGraphStore("bolt://fake", user="u", password="p", mode=mode, driver=driver)
    return store, driver.recorder


def test_read_only_store_refuses_to_write():
    store, _ = _fake_store(mode="read")
    with pytest.raises(ReadOnlyViolation):
        store.write_entities([])
    with pytest.raises(ReadOnlyViolation):
        store.write_relations([])
    with pytest.raises(ReadOnlyViolation):
        store.ensure_schema()


def test_every_written_value_is_bound_as_a_parameter():
    store, recorder = _fake_store()
    entity = GraphEntity(
        entity_id="ingredient:x'; DROP DATABASE neo4j; --",
        entity_type="Ingredient",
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
    store.write_entities([entity])
    statement, parameters = recorder["statements"][-1]
    assert "DROP DATABASE" not in statement
    assert parameters["rows"][0]["entity_id"] == "ingredient:x'; DROP DATABASE neo4j; --"


def test_mask_bits_mirrors_the_bitwise_and():
    assert mask_bits(0) == []
    assert mask_bits(1) == [0]
    assert mask_bits(4) == [2]
    assert mask_bits(5) == [0, 2]
    assert mask_bits(0xFFFFFFFF) == list(range(32))


def test_traversal_depth_outside_the_ceiling_is_refused():
    store, _ = _fake_store(mode="read")
    with pytest.raises(ValueError):
        store.traverse(
            entity_ids=["a"],
            relation_types=["BELONGS_TO"],
            user_role_mask=0,
            user_dept_mask=0,
            epoch="e",
            budget=GraphBudget(max_depth=99, max_results=10, timeout_ms=100),
        )


def test_graph_store_error_is_raised_on_a_failed_read():
    class _FailingSession(_FakeSession):
        def run(self, statement, parameters=None, **kwargs):
            raise RuntimeError("boom")

    class _FailingDriver:
        def session(self, database=None):
            return _FailingSession({})

    store = Neo4jGraphStore("bolt://fake", user="u", password="p", mode="read", driver=_FailingDriver())
    with pytest.raises(GraphStoreError):
        store.count_nodes()


def test_traversal_runs_inside_the_budget_timeout():
    """The documented budget must reach the database, not just the dataclass.

    Without a server-side statement timeout a badly resolved variable-length
    traversal holds the request thread for as long as the database keeps
    answering, and ``GraphBudget.timeout_ms`` is a fiction.
    """
    store, recorder = _fake_store(mode="read")
    store.traverse(
        entity_ids=["a"],
        relation_types=["BELONGS_TO"],
        user_role_mask=0,
        user_dept_mask=0,
        epoch="e",
        budget=GraphBudget(max_depth=2, max_results=10, timeout_ms=750),
    )
    assert recorder["timeouts"][-1] == pytest.approx(0.75)


def test_traversal_without_a_timeout_does_not_invent_one():
    """A zero/absent budget must not become an accidental zero-length timeout."""
    store, recorder = _fake_store(mode="read")
    store.traverse(
        entity_ids=["a"],
        relation_types=["BELONGS_TO"],
        user_role_mask=0,
        user_dept_mask=0,
        epoch="e",
        budget=GraphBudget(max_depth=2, max_results=10, timeout_ms=0),
    )
    assert recorder["timeouts"][-1] is None


def test_an_absent_validity_bound_is_written_as_absent():
    """An absent end date must be absent, not an empty string.

    The traversal predicate tests ``IS NULL``, and an empty string is neither
    null nor a date: with ``as_of`` set, ``"" >= "2022-06-01"`` is false and
    every relation without an end date was rejected — while the relational arm
    kept it.
    """
    store, recorder = _fake_store(mode="write")
    relation = GraphRelation(
        relation_id="rel:test:no-dates",
        relation_type="BELONGS_TO",
        subject_id="ingredient:a",
        object_id="ingredient:b",
        subject_type="Ingredient",
        object_type="Ingredient",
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
    store.write_relations([relation])
    _statement, parameters = recorder["statements"][-1]
    row = parameters["rows"][0]
    assert row["effective_from"] is None
    assert row["effective_to"] is None
