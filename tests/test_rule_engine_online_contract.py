"""The online contract of the deterministic rule engine.

The rule engine answers one question: *given a reviewed rule set and a formula,
what does the modelled rule say?* It is deterministic, it is fail-closed, and
it never returns a compliance certification.

What it does **not** have is an online closure. The chain the capability
needs is

    Query → 意图识别 → 授权事实获取 → 规则匹配 → 确定性计算
          → 类型化判定 → 证据校验 → 最终响应

and the step that is missing is *授权事实获取*: the rule engine consumes a
:class:`rules.types.FormulaFact` — a product formula with ingredient
concentrations — and the approved corpus (`corpus/real_v1`) contains no
product or formula records at all. Every rule case in the evaluation set is
therefore a ``SYNTHETIC_FIXTURE``.

There is a second, independent reason the online chain cannot be closed with
the current rules: every rule derived from the approved corpus has authority
level ``HISTORICAL_REFERENCE``. The numbers come from the 2021 catalogue's
"最高历史使用量" field, which was removed from the catalogue on 2025-06-23 and
is explicitly *not* a current legal limit. Under ``EvaluationMode.CURRENT``
those rules are ``NOT_APPLICABLE`` by construction, and under
``EvaluationMode.HISTORICAL`` they produce a historical comparison that must
never be presented as a current compliance answer.

So the capability is positioned as an **offline experimental capability that
stays closed**, and this file makes that positioning enforceable rather than
aspirational:

* the online switch exists, is read, and defaults to off;
* the industrial profile refuses the capability at startup;
* the online-facing rule service refuses to produce a verdict while the
  capability is off;
* nothing in the online pipeline reaches the rule engine, so no language
  model can paraphrase, weaken or reverse a deterministic verdict that was
  never produced.

The 5/5 rule-case result is a **mechanism validation** — historical mode,
synthetic formula, five cases. It is not a regulatory accuracy measurement,
and no document in this repository may say that it is.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from common.release_contract import (
    graph_capability_enabled,
    rule_engine_capability_enabled,
)
from retrieval.graph_retriever import RuleCheckService, RuleEngineDisabled
from rules.engine import RuleEngine, RuleSet
from rules.types import AuthorityLevel, EvaluationMode, FormulaFact, RuleDefinition, RuleStatus

ROOT = Path(__file__).resolve().parents[1]


# ── the switches are real ──────────────────────────────────────────────────


def test_rule_engine_switch_is_off_in_the_shipped_configuration():
    """A capability that is described as closed must be closed in config.json."""
    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    assert config["graph"]["rule_engine"]["enabled"] is False


def test_graph_switch_is_off_in_the_shipped_configuration():
    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    assert config["graph"]["enabled"] is False


def test_capability_switches_are_read_by_the_release_contract(monkeypatch):
    """The switches are consulted, not decoration."""
    import common.release_contract as release_contract

    monkeypatch.setattr(release_contract, "industrial_enabled", lambda: False)

    on = {"graph": {"enabled": True, "rule_engine": {"enabled": True}}}
    off = {"graph": {"enabled": False, "rule_engine": {"enabled": False}}}
    missing = {}

    assert graph_capability_enabled(on) is True
    assert rule_engine_capability_enabled(on) is True
    assert graph_capability_enabled(off) is False
    assert rule_engine_capability_enabled(off) is False
    assert graph_capability_enabled(missing) is False
    assert rule_engine_capability_enabled(missing) is False


def test_industrial_profile_refuses_both_capabilities(monkeypatch):
    """The industrial profile is fail-closed for unreviewed capabilities."""
    import common.release_contract as release_contract

    monkeypatch.setattr(release_contract, "industrial_enabled", lambda: True)

    assert graph_capability_enabled({"graph": {"enabled": True}}) is False
    assert rule_engine_capability_enabled({"graph": {"rule_engine": {"enabled": True}}}) is False


def test_industrial_startup_refuses_a_graph_enabled_deployment(monkeypatch):
    """A deployment that switches the graph on cannot start in industrial mode."""
    import common.release_contract as release_contract

    monkeypatch.setenv("RAG_RELEASE_PROFILE", "industrial")
    for key in (
        "JWT_PRIVATE_KEY_PATH",
        "JWT_PUBLIC_KEY_PATH",
        "DATABASE_URL",
        "REDIS_PASSWORD",
        "QDRANT_API_KEY",
        "ELASTICSEARCH_USERNAME",
        "ELASTICSEARCH_PASSWORD",
        "VLLM_4B_URL",
        "VLLM_GEN_14B_URL",
    ):
        monkeypatch.setenv(key, "provisioned")
    monkeypatch.setenv("JWT_ALGORITHM", "RS256")
    monkeypatch.setenv("CORS_ORIGINS", "https://example.invalid")

    config = {
        "deployment_mode": "production",
        "auth": {"dev_mode": False},
        "graph": {"enabled": True, "rule_engine": {"enabled": False}},
    }
    with pytest.raises(RuntimeError, match="graph retrieval path"):
        release_contract.validate_industrial_startup(config)

    config = {
        "deployment_mode": "production",
        "auth": {"dev_mode": False},
        "graph": {"enabled": False, "rule_engine": {"enabled": True}},
    }
    with pytest.raises(RuntimeError, match="deterministic rule engine"):
        release_contract.validate_industrial_startup(config)


# ── the online rule service is gated ───────────────────────────────────────


def _engine() -> RuleEngine:
    rule = RuleDefinition(
        rule_id="rule:test:LEAVE_ON",
        title="测试限量规则",
        kind="MAX_CONCENTRATION",
        authority_level=AuthorityLevel.BINDING_LIMIT,
        regulation_version="v1",
        effective_from=date(2020, 1, 1),
        effective_to=date(2030, 1, 1),
        ingredient_ids=("ingredient:test",),
        category_ids=("LEAVE_ON",),
        market_codes=("CN",),
        max_concentration="0.05",
        unit="fraction",
        review_status="REVIEWED",
    )
    return RuleEngine(RuleSet(version="test", rules=(rule,)))


def test_online_rule_service_refuses_to_run_while_the_capability_is_off(monkeypatch):
    """A closed capability must not hand out a verdict by accident."""
    import retrieval.graph_retriever as graph_retriever

    monkeypatch.setattr(graph_retriever, "rule_engine_capability_enabled", lambda *a, **kw: False)

    service = RuleCheckService(engine=_engine())
    formula = FormulaFact(
        product_id="p",
        formula_id="f",
        market_code="CN",
        category_id="LEAVE_ON",
        ingredient_concentrations={"ingredient:test": "0.01"},
    )
    with pytest.raises(RuleEngineDisabled):
        service.check(formula)


def test_online_rule_service_works_when_the_capability_is_explicitly_admitted(monkeypatch):
    """The gate is the switch, not a permanent refusal."""
    import retrieval.graph_retriever as graph_retriever

    monkeypatch.setattr(graph_retriever, "rule_engine_capability_enabled", lambda *a, **kw: True)

    service = RuleCheckService(engine=_engine())
    formula = FormulaFact(
        product_id="p",
        formula_id="f",
        market_code="CN",
        category_id="LEAVE_ON",
        ingredient_concentrations={"ingredient:test": "0.01"},
    )
    findings = service.check(formula)
    assert [f.status for f in findings] == [RuleStatus.PASS.value]
    assert findings[0].is_compliance_determination is True


# ── the online pipeline does not reach the rule engine ─────────────────────


def test_the_online_pipeline_has_no_rule_engine_call_path():
    """No module on the request path may import or construct the rule engine.

    The online chain is not closed, so nothing on the request path may run a
    deterministic verdict. If a future change wires one in, this test is the
    place that says what has to be true first: the rule verdict must be
    injected into the answer, must survive the Evidence Gate and the Answer
    Gate, and must not be left to the language model to restate.
    """
    forbidden = ("rules.engine", "rules.catalog", "RuleEngine", "RuleCheckService", "RuleCheck")
    for relative in (
        "core/pipeline.py",
        "core/pipeline_context.py",
        "retrieval/parallel_recall.py",
        "retrieval/evidence_gate.py",
        "retrieval/answer_gate.py",
        "api/routes.py",
    ):
        source = (ROOT / relative).read_text(encoding="utf-8")
        for needle in forbidden:
            assert needle not in source, f"{relative} references {needle!r}: the online rule chain is not closed"


def test_the_pipeline_never_publishes_a_rule_verdict():
    """``ctx`` has no field that could carry a compliance verdict."""
    from core.pipeline_context import RequestContext

    fields = set(RequestContext.__dataclass_fields__)
    assert "rule_findings" not in fields
    assert "rule_verdicts" not in fields
    assert "compliance_determination" not in fields


# ── the rules that exist cannot make a current compliance claim ────────────


def test_the_corpus_derived_rules_are_historical_references_only():
    """The catalogue numbers are historical, and the engine says so.

    Every rule derived from the approved corpus carries
    ``HISTORICAL_REFERENCE`` and is out of force after 2025-06-23. Under
    ``CURRENT`` the engine must therefore refuse to apply it — a rule that is
    not in force is ``NOT_APPLICABLE``, never a pass.
    """
    from rules.catalog import derive_max_concentration_rules

    rules = derive_max_concentration_rules(
        ROOT / "corpus" / "real_v1",
        ingredient_id_factory=lambda catalogue_no: f"ingredient:nmpa-used-2021:{catalogue_no}",
    )
    assert rules, "the approved corpus must yield at least one rule"
    assert all(rule.authority_level is AuthorityLevel.HISTORICAL_REFERENCE for rule in rules)

    engine = RuleEngine(RuleSet(version="corpus", rules=tuple(rules)))
    formula = FormulaFact(
        product_id="p",
        formula_id="f",
        market_code="CN",
        category_id="LEAVE_ON",
        ingredient_concentrations={rules[0].ingredient_ids[0]: "0.000001"},
    )
    outcomes = engine.evaluate(formula, as_of=date(2026, 1, 1), mode=EvaluationMode.CURRENT)
    assert outcomes, "the engine must report on the rules it was given"
    assert all(outcome.status is RuleStatus.NOT_APPLICABLE for outcome in outcomes)
    assert all(outcome.is_compliance_determination is False for outcome in outcomes)


def test_a_historical_verdict_is_never_a_compliance_determination():
    """The HISTORICAL mode that the five rule cases use cannot be a compliance claim."""
    from rules.catalog import derive_max_concentration_rules

    rules = derive_max_concentration_rules(
        ROOT / "corpus" / "real_v1",
        ingredient_id_factory=lambda catalogue_no: f"ingredient:nmpa-used-2021:{catalogue_no}",
    )
    engine = RuleEngine(RuleSet(version="corpus", rules=tuple(rules)))
    ingredient = next(rule.ingredient_ids[0] for rule in rules if rule.max_concentration is not None)
    formula = FormulaFact(
        product_id="p",
        formula_id="f",
        market_code="CN",
        category_id="LEAVE_ON",
        ingredient_concentrations={ingredient: "0.000001"},
    )
    outcomes = engine.evaluate(formula, as_of=date(2022, 6, 1), mode=EvaluationMode.HISTORICAL)
    assert outcomes
    assert all(outcome.is_compliance_determination is False for outcome in outcomes)
    assert any("HISTORICAL_REFERENCE" in text for outcome in outcomes for text in outcome.reasoning)


# ── the evaluation set says what it is ─────────────────────────────────────


def test_every_rule_case_in_the_evaluation_set_is_a_synthetic_fixture():
    """The five rule cases cannot be read as a compliance determination.

    They use a synthetic formula because the approved corpus has no product or
    formula records. Named sign-off (#190, 2026-12-28) records review of the
    engineering mechanism only; derivation remains ``SYNTHETIC_FIXTURE`` and
    every expected verdict remains non-compliance ``HISTORICAL`` mode.
    """
    path = ROOT / "tests" / "evaluation" / "graph_eval" / "graph_eval_v1.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    rule_rows = [row for row in rows if row["category"] == "rule_check"]
    assert len(rule_rows) == 5
    assert all(row["derivation"] == "SYNTHETIC_FIXTURE" for row in rule_rows)
    assert all(row["review_status"] == "REVIEWED" for row in rule_rows)
    assert all(row["reviewer"] and row["reviewed_at"] for row in rule_rows)
    assert all(row["expected"]["evaluation_mode"] == "HISTORICAL" for row in rule_rows)
    assert all(row["expected"]["expected_is_compliance_determination"] is False for row in rule_rows)


def test_the_corpus_holds_no_product_or_formula_records():
    """The missing link in the online chain is data, not code."""
    manifest = json.loads((ROOT / "corpus" / "real_v1" / "manifest.json").read_text(encoding="utf-8"))
    serialized = json.dumps(manifest, ensure_ascii=False).lower()
    for marker in ("formula", "product_id", "配方"):
        assert marker not in serialized, f"the approved corpus now mentions {marker!r}: re-evaluate the rule chain"


def test_the_evaluation_report_does_not_claim_a_regulatory_accuracy():
    """No report may present the five rule cases as a compliance accuracy."""
    report = ROOT / "docs" / "validation" / "graph-and-rule-evaluation-20261129.md"
    if not report.exists():
        pytest.skip("the report has not been written yet")
    text = report.read_text(encoding="utf-8")
    for phrase in ("准确率 100%", "合规准确率 100%", "100% 合规", "准确率达 100%"):
        assert phrase not in text, f"the report must not claim {phrase!r}"
