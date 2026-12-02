"""Deterministic regulation rule engine tests.

The assertions here are deterministic: a rule verdict is a function of the
rule, the formula and the evaluation date. No model is involved and no test
tolerates a "close enough" verdict.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from rules import (
    AuthorityLevel,
    EvaluationMode,
    FormulaFact,
    ReviewBasis,
    RuleDefinition,
    RuleEngine,
    RuleSet,
    RuleStatus,
    derive_max_concentration_rules,
    load_rule_set,
    rules_missing_review_records,
    summarize,
    verify_source_approval,
)
from rules.units import InvalidQuantity, UnsupportedUnit, from_fraction, to_fraction

INGREDIENT_A = "ingredient:a"
INGREDIENT_B = "ingredient:b"


def _limit_rule(**overrides) -> RuleDefinition:
    base = {
        "rule_id": "rule:test:1",
        "title": "测试限量规则",
        "kind": "MAX_CONCENTRATION",
        "authority_level": AuthorityLevel.BINDING_LIMIT,
        "regulation_version": "test-v1",
        "effective_from": date(2020, 1, 1),
        "effective_to": None,
        "ingredient_ids": (INGREDIENT_A,),
        "market_codes": ("CN",),
        "category_ids": ("RINSE_OFF",),
        "max_concentration": to_fraction(Decimal("8"), "%"),
        "unit": "%",
        "clause_refs": ("clause:test:1",),
        "review_status": "REVIEWED",
        "review_basis": ReviewBasis.RULE_REVIEW,
        "review_ref": "review:1",
    }
    base.update(overrides)
    return RuleDefinition(**base)


def _engine(*rules: RuleDefinition) -> RuleEngine:
    return RuleEngine(RuleSet(version="test", rules=tuple(rules)))


def _formula(concentrations: dict | None = None, **overrides) -> FormulaFact:
    """Build a formula fact.

    A key that is absent means the ingredient is not in the formula. A key
    whose value is ``None`` means the ingredient *is* in the formula but its
    concentration was not supplied — the two states must not be conflated.
    """
    concentrations = dict(concentrations or {})
    base = {
        "product_id": "product:1",
        "formula_id": "formula:1",
        "market_code": "CN",
        "category_id": "RINSE_OFF",
        "ingredient_concentrations": concentrations,
    }
    base.update(overrides)
    return FormulaFact(**base)


# ── unit handling ───────────────────────────────────────────────────────


def test_percent_converts_to_a_fraction():
    assert to_fraction(Decimal("8"), "%") == Decimal("0.08")
    assert to_fraction(Decimal("100"), "percent") == Decimal("1")


def test_ppm_and_percent_agree_on_the_same_concentration():
    assert to_fraction(Decimal("80000"), "ppm") == to_fraction(Decimal("8"), "%")


def test_fraction_round_trips():
    assert from_fraction(to_fraction(Decimal("66.05"), "%"), "%") == Decimal("66.05")


def test_unsupported_unit_is_rejected():
    with pytest.raises(UnsupportedUnit):
        to_fraction(Decimal("1"), "furlongs")


def test_invalid_quantity_is_rejected():
    with pytest.raises(InvalidQuantity):
        to_fraction("not-a-number", "%")


def test_decimal_comparison_is_exact():
    """0.1 + 0.2 must not silently differ from 0.3."""
    limit = to_fraction(Decimal("0.3"), "fraction")
    measured = to_fraction(Decimal("0.1"), "fraction") + to_fraction(Decimal("0.2"), "fraction")
    assert measured == limit
    assert measured <= limit


# ── verdicts ────────────────────────────────────────────────────────────


def test_concentration_below_the_limit_passes():
    outcome = _engine(_limit_rule()).evaluate_rule(
        "rule:test:1", _formula({INGREDIENT_A: to_fraction(Decimal("5"), "%")})
    )
    assert outcome.status is RuleStatus.PASS
    assert outcome.is_compliance_determination is True


def test_concentration_exactly_at_the_limit_passes():
    outcome = _engine(_limit_rule()).evaluate_rule(
        "rule:test:1", _formula({INGREDIENT_A: to_fraction(Decimal("8"), "%")})
    )
    assert outcome.status is RuleStatus.PASS


def test_concentration_above_the_limit_fails():
    outcome = _engine(_limit_rule()).evaluate_rule(
        "rule:test:1", _formula({INGREDIENT_A: to_fraction(Decimal("8.01"), "%")})
    )
    assert outcome.status is RuleStatus.FAIL
    assert "超过" in outcome.reason


def test_missing_concentration_is_unknown_not_pass():
    outcome = _engine(_limit_rule()).evaluate_rule("rule:test:1", _formula({INGREDIENT_A: None}))
    assert outcome.status is RuleStatus.UNKNOWN
    assert outcome.missing_data


def test_rule_without_a_limit_is_unknown():
    rule = _limit_rule(max_concentration=None)
    outcome = _engine(rule).evaluate_rule("rule:test:1", _formula({INGREDIENT_A: to_fraction(Decimal("1"), "%")}))
    assert outcome.status is RuleStatus.UNKNOWN


def test_rule_outside_its_window_is_not_applicable_in_current_mode():
    rule = _limit_rule(effective_from=date(2020, 1, 1), effective_to=date(2021, 1, 1))
    outcome = _engine(rule).evaluate_rule(
        "rule:test:1",
        _formula({INGREDIENT_A: to_fraction(Decimal("1"), "%")}),
        as_of=date(2024, 1, 1),
        mode=EvaluationMode.CURRENT,
    )
    assert outcome.status is RuleStatus.NOT_APPLICABLE
    assert "不在有效期内" in outcome.reason


def test_historical_mode_evaluates_a_closed_rule_version():
    rule = _limit_rule(effective_from=date(2020, 1, 1), effective_to=date(2021, 1, 1))
    outcome = _engine(rule).evaluate_rule(
        "rule:test:1",
        _formula({INGREDIENT_A: to_fraction(Decimal("9"), "%")}),
        as_of=date(2020, 6, 1),
        mode=EvaluationMode.HISTORICAL,
    )
    assert outcome.status is RuleStatus.FAIL


def test_mismatched_market_is_not_applicable():
    outcome = _engine(_limit_rule()).evaluate_rule(
        "rule:test:1", _formula({INGREDIENT_A: to_fraction(Decimal("1"), "%")}, market_code="EU")
    )
    assert outcome.status is RuleStatus.NOT_APPLICABLE
    assert outcome.missing_data


def test_mismatched_category_is_not_applicable():
    outcome = _engine(_limit_rule()).evaluate_rule(
        "rule:test:1", _formula({INGREDIENT_A: to_fraction(Decimal("1"), "%")}, category_id="LEAVE_ON")
    )
    assert outcome.status is RuleStatus.NOT_APPLICABLE


def test_ingredient_not_in_the_formula_is_not_applicable():
    outcome = _engine(_limit_rule()).evaluate_rule(
        "rule:test:1", _formula({INGREDIENT_B: to_fraction(Decimal("1"), "%")})
    )
    assert outcome.status is RuleStatus.NOT_APPLICABLE


def test_unreviewed_rule_is_never_used_for_a_verdict():
    rule = _limit_rule(review_status="DRAFT_UNVERIFIED")
    outcome = _engine(rule).evaluate_rule("rule:test:1", _formula({INGREDIENT_A: to_fraction(Decimal("99"), "%")}))
    assert outcome.status is RuleStatus.NOT_APPLICABLE
    assert "未通过人工审核" in outcome.reason


def test_historical_reference_authority_is_never_a_compliance_determination():
    rule = _limit_rule(authority_level=AuthorityLevel.HISTORICAL_REFERENCE)
    outcome = _engine(rule).evaluate_rule("rule:test:1", _formula({INGREDIENT_A: to_fraction(Decimal("1"), "%")}))
    assert outcome.status is RuleStatus.PASS
    assert outcome.is_compliance_determination is False
    assert any("HISTORICAL_REFERENCE" in line for line in outcome.reasoning)


def test_outcome_carries_the_required_reporting_fields():
    outcome = _engine(_limit_rule()).evaluate_rule(
        "rule:test:1", _formula({INGREDIENT_A: to_fraction(Decimal("5"), "%")})
    )
    assert outcome.rule_id
    assert outcome.regulation_version == "test-v1"
    assert outcome.clause_refs == ("clause:test:1",)
    assert outcome.input_facts
    assert outcome.reasoning
    assert outcome.reason


def test_banned_rule_fails_when_the_ingredient_is_present():
    rule = _limit_rule(
        rule_id="rule:test:banned",
        kind="BANNED",
        max_concentration=None,
        ingredient_ids=(INGREDIENT_A,),
        category_ids=("RINSE_OFF", "LEAVE_ON"),
    )
    engine = _engine(rule)
    present = engine.evaluate_rule("rule:test:banned", _formula({INGREDIENT_A: to_fraction(Decimal("1"), "%")}))
    absent = engine.evaluate_rule("rule:test:banned", _formula({INGREDIENT_B: to_fraction(Decimal("1"), "%")}))
    assert present.status is RuleStatus.FAIL
    assert absent.status is RuleStatus.PASS


def test_conflicting_in_force_rules_are_reported_as_conflict():
    first = _limit_rule(rule_id="rule:a", max_concentration=to_fraction(Decimal("8"), "%"))
    second = _limit_rule(rule_id="rule:b", max_concentration=to_fraction(Decimal("5"), "%"))
    conflicts = _engine(first, second).detect_conflicts(as_of=date(2024, 1, 1))
    assert conflicts
    assert conflicts[0].status is RuleStatus.CONFLICT


def test_non_conflicting_rules_report_no_conflict():
    first = _limit_rule(rule_id="rule:a")
    second = _limit_rule(
        rule_id="rule:b",
        ingredient_ids=(INGREDIENT_B,),
    )
    assert _engine(first, second).detect_conflicts(as_of=date(2024, 1, 1)) == []


def test_approved_rule_without_a_review_record_is_a_governance_defect():
    rule = _limit_rule(review_ref=None, review_basis=None)
    defects = rules_missing_review_records(RuleSet(version="t", rules=(rule,)))
    assert [item.rule_id for item in defects] == ["rule:test:1"]


def test_summarize_counts_every_status():
    outcomes = _engine(_limit_rule()).evaluate(_formula({INGREDIENT_A: to_fraction(Decimal("1"), "%")}))
    counts = summarize(outcomes)
    assert set(counts) == {status.value for status in RuleStatus}
    assert counts["PASS"] == 1


# ── catalogue-derived rules ─────────────────────────────────────────────


def test_source_approvals_match_the_files_on_disk():
    report = verify_source_approval("corpus/real_v1")
    assert report
    for source_file, entry in report.items():
        assert entry["matches"], f"{source_file} no longer matches its approval"
        assert entry["actual_sha256"]


def test_derived_rules_are_reviewed_and_carry_their_review_record():
    from knowledge_graph.models import ingredient_id

    rules = derive_max_concentration_rules("corpus/real_v1", ingredient_id_factory=ingredient_id)
    assert rules
    for rule in rules:
        assert rule.review_status == "REVIEWED"
        assert rule.review_ref
        assert rule.review_basis is ReviewBasis.SOURCE_APPROVAL
        assert rule.source_id


def test_derived_rules_are_historical_references_not_legal_limits():
    from knowledge_graph.models import ingredient_id

    rules = derive_max_concentration_rules("corpus/real_v1", ingredient_id_factory=ingredient_id)
    assert all(rule.authority_level is AuthorityLevel.HISTORICAL_REFERENCE for rule in rules)
    assert all(rule.effective_to == date(2025, 6, 23) for rule in rules)


def test_derived_rule_for_the_known_banned_ingredient_exists():
    from knowledge_graph.models import ingredient_id

    rules = derive_max_concentration_rules("corpus/real_v1", ingredient_id_factory=ingredient_id)
    banned = [rule for rule in rules if rule.kind == "BANNED"]
    assert len(banned) == 1
    assert banned[0].ingredient_ids == (ingredient_id("05428"),)


def test_derived_rule_limit_matches_the_catalogue_cell():
    from knowledge_graph.models import ingredient_id

    rules = derive_max_concentration_rules("corpus/real_v1", ingredient_id_factory=ingredient_id)
    rule = next(item for item in rules if item.rule_id == "rule:nmpa-used-2021:00003:RINSE_OFF")
    assert rule.max_concentration == to_fraction(Decimal("8"), "%")


def test_catalogue_cells_that_are_not_numbers_produce_no_limit():
    from knowledge_graph.models import ingredient_id

    rules = derive_max_concentration_rules("corpus/real_v1", ingredient_id_factory=ingredient_id)
    by_id = {rule.rule_id: rule for rule in rules}
    # 序号 00004 驻留类 66.05 有数值，淋洗类为"未提供" → 不得生成规则
    assert "rule:nmpa-used-2021:00004:RINSE_OFF" not in by_id
    assert "rule:nmpa-used-2021:00004:LEAVE_ON" in by_id


def test_loading_a_rule_file_never_promotes_a_rule_to_reviewed(tmp_path):
    path = tmp_path / "rules.yaml"
    path.write_text(
        """
schema: cosmetics-rule-set/1
version: test
rules:
  - rule_id: rule:pending:1
    title: 未审核规则
    kind: MAX_CONCENTRATION
    regulation_version: v1
    max_concentration: "1"
    unit: "%"
""",
        encoding="utf-8",
    )
    rules = load_rule_set(path)
    assert rules[0].review_status == "DRAFT_UNVERIFIED"
