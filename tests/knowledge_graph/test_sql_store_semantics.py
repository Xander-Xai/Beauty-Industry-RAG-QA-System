"""The relational arm must answer the *same* question as the property-graph arm.

The ablation exists to answer one question: *does the graph database retrieve
better than relational joins?* It can only answer it if both arms run the same
query and apply the same authorisation. These tests pin the properties that
made the previous comparison invalid.

The previous comparison was invalid in four ways, all of them in this file:

1. the relational arm traversed with the MULTI_HOP whitelist at depth 3 while
   the property-graph arm used the *routed* whitelist and depth, so the two
   arms ran different queries;
2. the recursive CTE walked an edge in both directions inside one path, so it
   reported the seed reached back through a two-edge cycle — a path artefact,
   not a fact;
3. the authorisation predicate covered the relation but not the object node,
   so the relational arm could return a restricted object that the
   property-graph arm rejects;
4. the seed was not epoch-filtered and not hub-checked, so the relational arm
   could start from an entity the property-graph arm refuses.

None of these is exotic: they are the ordinary differences between a
recursive CTE and a variable-length path. They are exactly the differences
that decide whether a comparison means anything.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from knowledge_graph.extraction import build_graph, dedupe_relations, load_corpus
from knowledge_graph.models import GraphEntity, GraphRelation, ingredient_id
from knowledge_graph.sql_store import build_sql_store
from rules import derive_max_concentration_rules

CORPUS = "corpus/real_v1"
EPOCH = "real-v1-20261019"
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def facts():
    corpus = load_corpus(CORPUS)
    rules = derive_max_concentration_rules(CORPUS, ingredient_id_factory=ingredient_id)
    entities, relations = build_graph(
        corpus, rules, ontology_version="cosmetics-ontology-v1", graph_version="graph-real-v1"
    )
    return entities, dedupe_relations(relations)


@pytest.fixture()
def store(facts):
    entities, relations = facts
    instance = build_sql_store(entities, relations)
    yield instance
    instance.close()


def _entity(entity_id: str, entity_type: str, *, masks=(0, 0), epoch=EPOCH, status="REVIEWED", label=""):
    role_mask, dept_mask = masks
    return GraphEntity(
        entity_id=entity_id,
        entity_type=entity_type,
        properties={
            "source_id": "test",
            "doc_id": "test",
            "content_hash": "a" * 64,
            "ontology_version": "cosmetics-ontology-v1",
            "graph_version": "graph-real-v1",
            "doc_version_epoch": epoch,
            "role_mask": role_mask,
            "dept_mask": dept_mask,
            "review_status": status,
            "provenance": "test",
            "extraction_method": "DETERMINISTIC_PARSE",
            "confidence": "1",
            "zh_name": label or entity_id,
        },
    )


def _relation(relation_id: str, relation_type: str, subject_id: str, object_id: str, *, masks=(0, 0)):
    role_mask, dept_mask = masks
    return GraphRelation(
        relation_id=relation_id,
        relation_type=relation_type,
        subject_id=subject_id,
        object_id=object_id,
        subject_type="Ingredient",
        object_type="Regulation",
        properties={
            "source_id": "test",
            "doc_id": "test",
            "content_hash": "a" * 64,
            "ontology_version": "cosmetics-ontology-v1",
            "graph_version": "graph-real-v1",
            "doc_version_epoch": EPOCH,
            "role_mask": role_mask,
            "dept_mask": dept_mask,
            "review_status": "REVIEWED",
            "provenance": "test",
            "extraction_method": "DETERMINISTIC_PARSE",
            "confidence": "1",
        },
    )


# ── the seed must satisfy the same predicate as in the property graph ───────


def test_a_seed_from_another_epoch_is_not_traversed(store):
    """The property-graph seed predicate filters on epoch and review status."""
    store.write(
        [_entity("ingredient:other-epoch:1", "Ingredient", epoch="real-v0-20190101")],
        [_relation("rel:other-epoch:1", "REGULATED_BY", "ingredient:other-epoch:1", "regulation:x")],
    )
    hits = store.traverse(
        entity_ids=["ingredient:other-epoch:1"],
        relation_types=["REGULATED_BY"],
        user_role_mask=0,
        user_dept_mask=0,
        epoch=EPOCH,
        max_depth=1,
        max_results=10,
    )
    assert not hits


def test_an_unreviewed_seed_is_not_traversed(store):
    store.write(
        [_entity("ingredient:unreviewed-seed:1", "Ingredient", status="DRAFT_UNVERIFIED")],
        [_relation("rel:unreviewed-seed:1", "REGULATED_BY", "ingredient:unreviewed-seed:1", "regulation:x")],
    )
    hits = store.traverse(
        entity_ids=["ingredient:unreviewed-seed:1"],
        relation_types=["REGULATED_BY"],
        user_role_mask=0,
        user_dept_mask=0,
        epoch=EPOCH,
        max_depth=1,
        max_results=10,
    )
    assert not hits


def test_a_hub_seed_is_refused(store):
    """The hub guard covers the seed, exactly like ``nodes(path)[0..-1]``."""
    store.write(
        [_entity("category:LEAVE_ON", "ProductCategory")],
        [_relation("rel:hub-seed:1", "BELONGS_TO", "category:LEAVE_ON", "ingredient:x")],
    )
    hits = store.traverse(
        entity_ids=["category:LEAVE_ON"],
        relation_types=["BELONGS_TO"],
        user_role_mask=0,
        user_dept_mask=0,
        epoch=EPOCH,
        max_depth=1,
        max_results=10,
    )
    assert not hits


# ── authorisation covers the object node, not only the edge ────────────────


def test_a_restricted_object_is_refused_even_when_the_edge_is_public(store):
    """A public edge into a restricted object must not return the object."""
    store.write(
        [
            _entity("ingredient:public:1", "Ingredient"),
            _entity("regulation:restricted:1", "Regulation", masks=(4, 4)),
        ],
        [_relation("rel:public-edge:1", "REGULATED_BY", "ingredient:public:1", "regulation:restricted:1")],
    )
    hits = store.traverse(
        entity_ids=["ingredient:public:1"],
        relation_types=["REGULATED_BY"],
        user_role_mask=0,
        user_dept_mask=0,
        epoch=EPOCH,
        max_depth=1,
        max_results=10,
    )
    assert not hits

    authorised = store.traverse(
        entity_ids=["ingredient:public:1"],
        relation_types=["REGULATED_BY"],
        user_role_mask=4,
        user_dept_mask=4,
        epoch=EPOCH,
        max_depth=1,
        max_results=10,
    )
    assert [hit.object_id for hit in authorised] == ["regulation:restricted:1"]


# ── a path may not walk the same edge twice ────────────────────────────────


def test_a_path_may_not_walk_the_same_edge_twice(store):
    """The property-graph variable-length pattern forbids a repeated edge.

    Without the rule the CTE walks an edge in both directions and reports the
    seed reached back through a two-edge cycle. That is a traversal artefact,
    not a fact, and it inflated the relational arm's fact count by an order of
    magnitude in the previous comparison.
    """
    store.write(
        [
            _entity("ingredient:cycle:1", "Ingredient"),
            _entity("rule:cycle:1", "RestrictionRule"),
        ],
        [_relation("rel:cycle:1", "APPLIES_TO", "ingredient:cycle:1", "rule:cycle:1")],
    )
    hits = store.traverse(
        entity_ids=["ingredient:cycle:1"],
        relation_types=["APPLIES_TO"],
        user_role_mask=0,
        user_dept_mask=0,
        epoch=EPOCH,
        max_depth=2,
        max_results=50,
    )
    assert {hit.object_id for hit in hits} == {"rule:cycle:1"}
    assert "ingredient:cycle:1" not in {hit.object_id for hit in hits}


def test_the_relation_ids_of_a_path_are_reported(store):
    """The relation ids make the two arms' paths comparable."""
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
    assert all(hit.relation_ids for hit in hits)
    assert all(len(hit.relation_ids) == hit.depth for hit in hits)


# ── validity ────────────────────────────────────────────────────────────────


def test_an_absent_validity_bound_does_not_hide_a_fact(store):
    """``as_of`` must not silently drop every relation without an end date.

    The property-graph store used to write an empty string for an absent
    validity bound, which is neither null nor a date: with ``as_of`` set, the
    comparison ``"" >= "2022-06-01"`` is false and every such relation was
    rejected. The relational store kept the relation, so the two stores
    disagreed about which facts were in force.
    """
    hits = store.traverse(
        entity_ids=[ingredient_id("00003")],
        relation_types=["REGULATED_BY"],
        user_role_mask=0,
        user_dept_mask=0,
        epoch=EPOCH,
        max_depth=1,
        max_results=20,
        as_of="2022-06-01",
    )
    assert hits, "a relation without validity bounds is in force on every date"


# ── truncation is reported ──────────────────────────────────────────────────


def test_truncation_is_reported_rather_than_swallowed(store):
    """The relational arm must say when its answer is only a prefix."""
    complete = store.traverse_with_state(
        entity_ids=[ingredient_id("00003")],
        relation_types=["REGULATED_BY", "APPLIES_TO", "DERIVED_FROM"],
        user_role_mask=0,
        user_dept_mask=0,
        epoch=EPOCH,
        max_depth=3,
        max_results=200,
    )
    assert complete.truncated is False

    truncated = store.traverse_with_state(
        entity_ids=[ingredient_id("00003")],
        relation_types=["REGULATED_BY", "APPLIES_TO", "DERIVED_FROM"],
        user_role_mask=0,
        user_dept_mask=0,
        epoch=EPOCH,
        max_depth=3,
        max_results=2,
    )
    assert truncated.truncated is True
    assert truncated.row_count == 2


# ── the linkable-entity directory mirrors the property-graph one ───────────


def test_the_link_directory_is_not_authorisation_filtered(store):
    """A name directory is not evidence.

    The property-graph store loads its linker index without an epoch or an
    authorisation filter, and the traversal filters the facts. The relational
    index must match, or the two arms resolve different mentions.
    """
    store.write(
        [_entity("ingredient:restricted-label:1", "Ingredient", masks=(4, 4))],
        [],
    )
    directory = store.load_linkable_entities(limit=100000)
    identifiers = {row["entity_id"] for row in directory}
    assert "ingredient:restricted-label:1" in identifiers


# ── the ablation itself ────────────────────────────────────────────────────


def test_the_two_structured_arms_share_one_plan():
    """Both arms must be handed the same seeds, whitelist and depth.

    The previous benchmark gave the relational arm a hardcoded MULTI_HOP
    whitelist at depth 3 and let the property-graph arm use the routed
    whitelist and depth, so the comparison measured the two configurations
    rather than the two stores.
    """
    from benchmarks.graph_ablation import build_plan
    from knowledge_graph.disambiguation import IngredientResolver, build_registry
    from retrieval.graph_retriever import EntityIndex

    rows = [
        json.loads(line)
        for line in (ROOT / "tests" / "evaluation" / "graph_eval" / "graph_eval_v1.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip()
    ]
    corpus = load_corpus(CORPUS)
    rules = derive_max_concentration_rules(CORPUS, ingredient_id_factory=ingredient_id)
    entities, relations = build_graph(
        corpus, rules, ontology_version="cosmetics-ontology-v1", graph_version="graph-real-v1"
    )
    store = build_sql_store(entities, dedupe_relations(relations))
    index = EntityIndex.from_rows(store.load_linkable_entities(limit=100000))
    resolver = IngredientResolver(build_registry([entity for entity in entities if entity.entity_type == "Ingredient"]))

    plans = {}
    for row in rows:
        if row["category"] not in ("single_hop", "multi_hop"):
            continue
        plan = build_plan(row, index=index, resolver=resolver)
        assert plan is not None, row["sample_id"]
        plans[row["sample_id"]] = plan

    assert plans
    for plan in plans.values():
        assert plan.relation_types, "a plan without a whitelist would query every relation"
        assert plan.max_depth >= 1
        assert plan.seed_entity_ids
        # The whitelist and the depth must come from the routing decision,
        # not from a constant.
        assert plan.query_type in {"ENTITY_PROPERTY", "ENTITY_RELATION", "MULTI_HOP", "REGULATION_IMPACT"}
    store.close()


def test_the_ablation_reports_the_required_metrics():
    """Precision, recall, F1, exact match, false positives, path accuracy."""
    from benchmarks.graph_ablation import _set_metrics

    metrics = _set_metrics(["a", "b"], ["a", "c", "d"])
    assert metrics["true_positive_count"] == 1
    assert metrics["false_positive_count"] == 2
    assert metrics["false_negative_count"] == 1
    assert metrics["precision"] == pytest.approx(1 / 3)
    assert metrics["recall"] == pytest.approx(0.5)
    assert metrics["f1"] == pytest.approx(2 * (1 / 3) * 0.5 / (1 / 3 + 0.5))
    assert metrics["exact_match"] == 0.0

    exact = _set_metrics(["a", "b"], ["b", "a"])
    assert exact["exact_match"] == 1.0
    assert exact["false_positive_count"] == 0


def test_sql_only_facts_are_classified():
    """A fact that only the relational arm returned must be classified."""
    from benchmarks.graph_ablation import _classify_sql_only_fact

    sample = {
        "expected": ["regulation:expected"],
        "plan": {"seed_entity_ids": ["ingredient:seed"]},
    }
    assert _classify_sql_only_fact(sample, "regulation:expected") == "correct_supplement"
    assert _classify_sql_only_fact(sample, "ingredient:seed") == "path_difference"
    assert _classify_sql_only_fact(sample, "regulation:other") == "irrelevant"
