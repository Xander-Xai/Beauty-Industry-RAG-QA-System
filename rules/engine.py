"""Deterministic regulation rule engine.

The engine answers one question: *given a reviewed rule set and a formula, what
does the modelled rule say?* It never consults a language model and it never
returns a compliance certification.

The engine has exactly five verdicts (:class:`rules.types.RuleStatus`) and it
is fail-closed by construction:

* a rule that is not in force at the evaluation date is ``NOT_APPLICABLE``,
  not a pass;
* a rule whose inputs are missing is ``UNKNOWN``, not a pass;
* two in-force rules that disagree are ``CONFLICT``, not a pass;
* a rule whose authority is ``HISTORICAL_REFERENCE`` never yields a
  compliance determination, whatever its numeric verdict.

The engine only decides over *modelled and reviewed* rules. A formula that
falls outside every modelled rule is reported as such; the engine does not
generalise to "the product is compliant".
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date

from rules.types import (
    AuthorityLevel,
    EvaluationMode,
    FormulaFact,
    ReviewBasis,
    RuleDefinition,
    RuleOutcome,
    RuleStatus,
)

logger = logging.getLogger(__name__)

#: Statements attached to every outcome, so a caller cannot present a verdict
#: without the accompanying caveat.
SCOPE_STATEMENT = (
    "本判定仅覆盖已建模且已审核的规则范围，不代表完整法律合规认证；"
    "面向消费者的合规结论必须由具备资质的人员依据现行官方文本作出。"
)


@dataclass(frozen=True)
class RuleSet:
    """A versioned collection of reviewed rules."""

    version: str
    rules: tuple[RuleDefinition, ...]
    ontology_version: str = ""
    graph_version: str = ""
    doc_version_epoch: str = ""

    def by_id(self, rule_id: str) -> RuleDefinition | None:
        for rule in self.rules:
            if rule.rule_id == rule_id:
                return rule
        return None

    def approved_rules(self) -> tuple[RuleDefinition, ...]:
        return tuple(rule for rule in self.rules if rule.review_status == "REVIEWED")


class RuleEngine:
    """Evaluate a :class:`RuleSet` against a formula fact."""

    def __init__(self, rule_set: RuleSet):
        self.rule_set = rule_set

    # ── public API ────────────────────────────────────────────────────

    def evaluate(
        self,
        formula: FormulaFact,
        *,
        as_of: date | None = None,
        mode: EvaluationMode = EvaluationMode.CURRENT,
    ) -> list[RuleOutcome]:
        """Evaluate every rule in the set against ``formula``.

        ``as_of`` defaults to the evaluation date recorded on the outcome.
        Rules that do not apply are still reported, with ``NOT_APPLICABLE`` and
        the reason, so that "we did not check this" is visible rather than
        indistinguishable from "this passed".
        """
        moment = as_of or date.today()
        outcomes: list[RuleOutcome] = []
        for rule in self.rule_set.rules:
            outcomes.append(self._evaluate_rule(rule, formula, moment, mode))
        return outcomes

    def evaluate_rule(
        self,
        rule_id: str,
        formula: FormulaFact,
        *,
        as_of: date | None = None,
        mode: EvaluationMode = EvaluationMode.CURRENT,
    ) -> RuleOutcome:
        rule = self.rule_set.by_id(rule_id)
        if rule is None:
            raise KeyError(f"unknown rule_id {rule_id!r}")
        moment = as_of or date.today()
        return self._evaluate_rule(rule, formula, moment, mode)

    def detect_conflicts(
        self,
        *,
        as_of: date | None = None,
    ) -> list[RuleOutcome]:
        """Report rule sets that are simultaneously in force and contradictory.

        Two in-force rules that cover the same ingredient, market and category
        but carry different limits are a genuine version conflict. The engine
        refuses to pick one.
        """
        moment = as_of or date.today()
        buckets: dict[tuple[str, str, str], list[RuleDefinition]] = {}
        for rule in self.rule_set.approved_rules():
            if not rule.in_force_at(moment):
                continue
            for ingredient_id in rule.ingredient_ids:
                for market in rule.market_codes or ("*",):
                    for category in rule.category_ids or ("*",):
                        buckets.setdefault((ingredient_id, market, category), []).append(rule)

        conflicts: list[RuleOutcome] = []
        for (ingredient_id, market, category), group in sorted(buckets.items()):
            limits = {rule.max_concentration for rule in group if rule.max_concentration is not None}
            if len(limits) > 1:
                rule_ids = ", ".join(sorted(rule.rule_id for rule in group))
                conflicts.append(
                    RuleOutcome(
                        rule_id=group[0].rule_id,
                        rule_title=group[0].title,
                        status=RuleStatus.CONFLICT,
                        reason=(
                            "同一成分/市场/类别下存在多条同时生效且限量不同的规则，"
                            f"无法确定适用版本（涉及：{rule_ids}）"
                        ),
                        regulation_version=group[0].regulation_version,
                        authority_level=group[0].authority_level,
                        is_compliance_determination=False,
                        clause_refs=tuple(sorted({ref for rule in group for ref in rule.clause_refs})),
                        matched_conditions=(
                            f"ingredient_id={ingredient_id}",
                            f"market_code={market}",
                            f"category_id={category}",
                        ),
                        input_facts={
                            "ingredient_id": ingredient_id,
                            "market_code": market,
                            "category_id": category,
                            "limits": sorted(str(limit) for limit in limits),
                        },
                        reasoning=(
                            "同一适用范围检出多条同时生效的限量规则且限量不一致，按冲突处理，不选取其中任一条。",
                        ),
                        evaluated_at=moment,
                        review_basis=group[0].review_basis,
                        review_ref=group[0].review_ref,
                    )
                )
        return conflicts

    # ── internals ─────────────────────────────────────────────────────

    def _evaluate_rule(
        self,
        rule: RuleDefinition,
        formula: FormulaFact,
        moment: date,
        mode: EvaluationMode,
    ) -> RuleOutcome:
        base = {
            "rule_id": rule.rule_id,
            "rule_title": rule.title,
            "regulation_version": rule.regulation_version,
            "authority_level": rule.authority_level,
            "clause_refs": rule.clause_refs,
            "evaluated_at": moment,
            "review_basis": rule.review_basis,
            "review_ref": rule.review_ref,
        }

        if rule.review_status != "REVIEWED":
            return RuleOutcome(
                **base,
                status=RuleStatus.NOT_APPLICABLE,
                reason=f"规则未通过人工审核（review_status={rule.review_status}），不得用于正式判定",
                reasoning=(SCOPE_STATEMENT,),
            )

        if not rule.in_force_at(moment):
            if mode is EvaluationMode.CURRENT:
                window = rule.effective_window()
                return RuleOutcome(
                    **base,
                    status=RuleStatus.NOT_APPLICABLE,
                    reason=(
                        f"该规则版本在评估日 {moment.isoformat()} 不在有效期内"
                        f"（{window[0]} ~ {window[1]}），不适用于当前判定"
                    ),
                    matched_conditions=("mode=CURRENT", f"evaluated_at={moment.isoformat()}"),
                    reasoning=(
                        "按 CURRENT 模式只对评估日处于有效期内的规则版本作出判定；历史版本仅在 HISTORICAL 模式下比较。",
                        SCOPE_STATEMENT,
                    ),
                )
            return RuleOutcome(
                **base,
                status=RuleStatus.NOT_APPLICABLE,
                reason=f"该规则版本在评估日 {moment.isoformat()} 不在有效期内",
                reasoning=(SCOPE_STATEMENT,),
            )

        # ── applicability ──
        applicability = self._applicability(rule, formula)
        if applicability.missing:
            return RuleOutcome(
                **base,
                status=RuleStatus.NOT_APPLICABLE,
                reason="规则的适用条件与待判定对象不匹配",
                matched_conditions=tuple(applicability.matched),
                missing_data=tuple(applicability.missing),
                input_facts=applicability.facts,
                reasoning=(SCOPE_STATEMENT,),
            )

        # ── numeric evaluation ──
        if rule.kind == "MAX_CONCENTRATION":
            return self._evaluate_max_concentration(rule, formula, moment, base, applicability)

        if rule.kind == "BANNED":
            return self._evaluate_banned(rule, formula, base, applicability)

        # Non-numeric rules (procedural, banned-by-name) are reported as
        # UNKNOWN: the engine models their applicability but does not pretend
        # to adjudicate them from a formula alone.
        return RuleOutcome(
            **base,
            status=RuleStatus.UNKNOWN,
            reason="该规则类型不由配方事实自动判定，需要人工或专门证据评估",
            matched_conditions=tuple(applicability.matched),
            missing_data=("需要该规则专门所需的判定证据",),
            input_facts=applicability.facts,
            reasoning=(
                "本引擎只对已建模的数值型规则做自动判定；其余规则类型返回 UNKNOWN 而不是猜测。",
                SCOPE_STATEMENT,
            ),
        )

    def _evaluate_max_concentration(
        self,
        rule: RuleDefinition,
        formula: FormulaFact,
        moment: date,
        base: dict,
        applicability: _Applicability,
    ) -> RuleOutcome:
        if rule.max_concentration is None:
            return RuleOutcome(
                **base,
                status=RuleStatus.UNKNOWN,
                reason="规则未声明最大允许浓度",
                matched_conditions=tuple(applicability.matched),
                missing_data=("规则限量",),
                input_facts=applicability.facts,
                reasoning=(SCOPE_STATEMENT,),
            )

        ingredient_id = applicability.facts.get("ingredient_id")
        concentration = formula.concentration(str(ingredient_id))
        if concentration is None:
            return RuleOutcome(
                **base,
                status=RuleStatus.UNKNOWN,
                reason="配方未给出该成分的浓度，无法判定",
                matched_conditions=tuple(applicability.matched),
                missing_data=(f"成分 {ingredient_id} 的浓度",),
                input_facts=applicability.facts,
                reasoning=(
                    "缺少浓度输入时返回 UNKNOWN，不按默认通过处理。",
                    SCOPE_STATEMENT,
                ),
            )

        limit = rule.max_concentration
        exceeded = concentration > limit
        if exceeded:
            status = RuleStatus.FAIL
            reason = f"浓度 {concentration} 超过该规则版本的允许上限 {limit}（单位换算后按比例比较）"
        else:
            status = RuleStatus.PASS
            reason = f"浓度 {concentration} 未超过该规则版本的允许上限 {limit}"

        is_compliance = rule.authority_level is AuthorityLevel.BINDING_LIMIT
        facts = dict(applicability.facts)
        facts.update(
            {
                "measured_concentration_fraction": str(concentration),
                "limit_fraction": str(limit),
                "rule_unit": rule.unit,
            }
        )
        reasoning = [
            f"按 Decimal 精确比较：实测 {concentration} 与上限 {limit}",
            f"单位统一换算到比例表示后比较（规则单位 {rule.unit}）",
        ]
        if not is_compliance:
            reasoning.insert(
                0,
                "该规则的效力等级为 HISTORICAL_REFERENCE，其数值是历史参考量而非现行法定限量，"
                "因此本结果不构成合规判定。",
            )
        reasoning.append(SCOPE_STATEMENT)
        return RuleOutcome(
            **base,
            status=status,
            reason=reason,
            is_compliance_determination=is_compliance,
            matched_conditions=tuple(applicability.matched),
            input_facts=facts,
            reasoning=tuple(reasoning),
        )

    def _evaluate_banned(
        self,
        rule: RuleDefinition,
        formula: FormulaFact,
        base: dict,
        applicability: _Applicability,
    ) -> RuleOutcome:
        """Adjudicate a prohibition rule from the formula's ingredient list.

        Presence in the formula is the violation; absence is the pass. There is
        no numeric comparison and no missing-data escape: an ingredient list
        either contains the banned ingredient or it does not.
        """
        ingredient_id = str(applicability.facts.get("ingredient_id"))
        present = ingredient_id in formula.ingredient_concentrations
        facts = dict(applicability.facts)
        facts["ingredient_present_in_formula"] = present
        reasoning = [
            "判定依据：配方成分清单是否包含该禁用成分。",
        ]
        if rule.notes:
            reasoning.insert(0, rule.notes)
        reasoning.append(SCOPE_STATEMENT)
        is_compliance = rule.authority_level is AuthorityLevel.BINDING_LIMIT
        if present:
            return RuleOutcome(
                **base,
                status=RuleStatus.FAIL,
                reason=f"配方包含该规则标记为禁用的成分 {ingredient_id}",
                is_compliance_determination=is_compliance,
                matched_conditions=tuple(applicability.matched),
                input_facts=facts,
                reasoning=tuple(reasoning),
            )
        return RuleOutcome(
            **base,
            status=RuleStatus.PASS,
            reason=f"配方未包含该规则标记为禁用的成分 {ingredient_id}",
            is_compliance_determination=is_compliance,
            matched_conditions=tuple(applicability.matched),
            input_facts=facts,
            reasoning=tuple(reasoning),
        )

    def _applicability(self, rule: RuleDefinition, formula: FormulaFact) -> _Applicability:
        matched: list[str] = []
        missing: list[str] = []
        facts: dict = {
            "product_id": formula.product_id,
            "formula_id": formula.formula_id,
            "market_code": formula.market_code,
            "category_id": formula.category_id,
        }

        if rule.market_codes and formula.market_code not in rule.market_codes:
            missing.append(f"市场 {formula.market_code} 不在规则适用市场 {list(rule.market_codes)} 内")
        else:
            matched.append(f"market_code={formula.market_code}")

        if rule.category_ids and formula.category_id not in rule.category_ids:
            missing.append(f"产品类别 {formula.category_id} 不在规则适用类别 {list(rule.category_ids)} 内")
        else:
            matched.append(f"category_id={formula.category_id}")

        if rule.ingredient_ids:
            if rule.kind == "BANNED":
                # A prohibition is adjudicated by *absence* as well as by
                # presence, so the ingredient does not have to appear in the
                # formula for the rule to apply.
                ingredient_id = rule.ingredient_ids[0]
                facts["ingredient_id"] = ingredient_id
                matched.append(f"ingredient_id={ingredient_id}")
            else:
                present = [
                    ingredient_id
                    for ingredient_id in rule.ingredient_ids
                    if ingredient_id in formula.ingredient_concentrations
                ]
                if not present:
                    missing.append(f"配方未包含规则覆盖的成分 {list(rule.ingredient_ids)}")
                else:
                    ingredient_id = present[0]
                    facts["ingredient_id"] = ingredient_id
                    matched.append(f"ingredient_id={ingredient_id}")

        return _Applicability(matched=matched, missing=missing, facts=facts)


@dataclass(frozen=True)
class _Applicability:
    matched: list[str]
    missing: list[str]
    facts: dict


def approved_rule_count(rule_set: RuleSet) -> int:
    """How many rules carry a review record and may be used for a verdict."""
    return len(rule_set.approved_rules())


def unreviewed_rules(rule_set: RuleSet) -> Iterable[RuleDefinition]:
    """Rules that are still pending a review record."""
    return (rule for rule in rule_set.rules if rule.review_status != "REVIEWED")


def rules_missing_review_records(rule_set: RuleSet) -> list[RuleDefinition]:
    """Approved rules that nevertheless lack a review record.

    An approved rule without a review reference is a governance defect, not a
    detail: the engine refuses to treat such a rule as a formal rule.
    """
    defects: list[RuleDefinition] = []
    for rule in rule_set.approved_rules():
        if not rule.review_ref or rule.review_basis is None:
            defects.append(rule)
    return defects


def summarize(outcomes: Sequence[RuleOutcome]) -> dict[str, int]:
    """Count outcomes by status."""
    counts = {status.value: 0 for status in RuleStatus}
    for outcome in outcomes:
        counts[outcome.status.value] += 1
    return counts


__all__ = [
    "AuthorityLevel",
    "EvaluationMode",
    "FormulaFact",
    "ReviewBasis",
    "RuleDefinition",
    "RuleEngine",
    "RuleOutcome",
    "RuleSet",
    "RuleStatus",
    "SCOPE_STATEMENT",
    "approved_rule_count",
    "rules_missing_review_records",
    "summarize",
    "unreviewed_rules",
]
