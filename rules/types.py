"""Result and status types for the deterministic regulation rule engine."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class RuleStatus(str, Enum):
    """The closed set of rule verdicts.

    ``PASS`` and ``FAIL`` are only ever returned for a rule that is *in force*
    at the evaluation date, whose inputs are complete, and whose authority
    level is ``BINDING_LIMIT``. Everything else is one of the three
    "cannot conclude" verdicts, and the reason is always reported.
    """

    PASS = "PASS"
    FAIL = "FAIL"
    UNKNOWN = "UNKNOWN"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    CONFLICT = "CONFLICT"


class AuthorityLevel(str, Enum):
    """How much weight a rule may carry in an answer.

    ``HISTORICAL_REFERENCE`` values are *not* legal limits. A verdict produced
    under that authority is reported as a historical comparison and never as a
    compliance determination.
    """

    BINDING_LIMIT = "BINDING_LIMIT"
    HISTORICAL_REFERENCE = "HISTORICAL_REFERENCE"
    PROCEDURAL = "PROCEDURAL"


class ReviewBasis(str, Enum):
    """How a rule obtained its review record."""

    #: Derived mechanically from a byte-approved source file; the named source
    #: approval is the review record.
    SOURCE_APPROVAL = "SOURCE_APPROVAL"
    #: A named person reviewed the rule itself.
    RULE_REVIEW = "RULE_REVIEW"


class EvaluationMode(str, Enum):
    """Which temporal question the caller is asking.

    ``CURRENT`` asks whether a rule is in force *now*; a rule whose validity
    window has closed is then ``NOT_APPLICABLE`` rather than silently applied.
    ``HISTORICAL`` asks whether a rule was in force at ``as_of``.
    """

    CURRENT = "CURRENT"
    HISTORICAL = "HISTORICAL"


class RuleOutcome(BaseModel):
    """One rule evaluation."""

    model_config = ConfigDict(frozen=True)

    rule_id: str
    rule_title: str
    status: RuleStatus
    reason: str
    regulation_version: str
    authority_level: AuthorityLevel
    #: False whenever the verdict may not be presented as a compliance result.
    is_compliance_determination: bool = False
    clause_refs: tuple[str, ...] = ()
    matched_conditions: tuple[str, ...] = ()
    missing_data: tuple[str, ...] = ()
    input_facts: Mapping[str, Any] = Field(default_factory=dict)
    reasoning: tuple[str, ...] = ()
    evaluated_at: date | None = None
    review_basis: ReviewBasis | None = None
    review_ref: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


@dataclass(frozen=True)
class FormulaFact:
    """A product formula as the rule engine sees it.

    Concentrations are fractions (``1.0`` == 100%). A ``None`` concentration
    means *the formula does not state it*, which is missing data and produces
    ``UNKNOWN`` — never a silent pass.

    The concentrations are coerced to :class:`~decimal.Decimal` on
    construction. A caller that passes a binary float would otherwise
    silently reintroduce the floating-point error the engine exists to
    avoid: ``0.08`` as a double is not exactly ``0.08``, and a limit that is
    exactly ``0.08`` would then be reported as exceeded.
    """

    product_id: str
    formula_id: str
    market_code: str
    category_id: str
    ingredient_concentrations: dict[str, Decimal | None] = field(default_factory=dict)

    def __post_init__(self) -> None:
        coerced: dict[str, Decimal | None] = {}
        for key, value in self.ingredient_concentrations.items():
            if value is None:
                coerced[key] = None
                continue
            if isinstance(value, Decimal):
                coerced[key] = value
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float, str)):
                raise ValueError(f"concentration for {key!r} must be a decimal, got {type(value).__name__}")
            coerced[key] = Decimal(str(value))
        object.__setattr__(self, "ingredient_concentrations", coerced)

    def concentration(self, ingredient_id: str) -> Decimal | None:
        return self.ingredient_concentrations.get(ingredient_id)


@dataclass(frozen=True)
class RuleDefinition:
    """A reviewed regulation rule in executable form."""

    rule_id: str
    title: str
    kind: str
    authority_level: AuthorityLevel
    regulation_version: str
    effective_from: date | None
    effective_to: date | None
    ingredient_ids: tuple[str, ...] = ()
    market_codes: tuple[str, ...] = ()
    category_ids: tuple[str, ...] = ()
    #: Maximum concentration as a fraction, when the rule is a numeric limit.
    max_concentration: Decimal | None = None
    unit: str = "%"
    clause_refs: tuple[str, ...] = ()
    review_status: str = "DRAFT_UNVERIFIED"
    review_basis: ReviewBasis | None = None
    review_ref: str | None = None
    source_id: str | None = None
    provenance: str | None = None
    #: Optional citation for the source of ``effective_to`` when that fact does
    #: not come from the reviewed corpus itself.
    effective_to_basis: str | None = None
    #: Free-text caveat attached to every verdict produced by this rule.
    notes: str = ""

    def __post_init__(self) -> None:
        # The limit is compared against a measured concentration with an
        # exact ``Decimal`` comparison, so it must be a ``Decimal`` too. A
        # string or a float that reaches the comparison raises ``TypeError``
        # deep inside the engine; coercing here turns that into a rejected
        # input, the same way :class:`FormulaFact` does for concentrations.
        value = self.max_concentration
        if value is None:
            return
        if isinstance(value, Decimal):
            return
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise ValueError(f"max_concentration must be a decimal, got {type(value).__name__}")
        object.__setattr__(self, "max_concentration", Decimal(str(value)))

    def in_force_at(self, moment: date) -> bool:
        if self.effective_from is not None and moment < self.effective_from:
            return False
        if self.effective_to is not None and moment > self.effective_to:
            return False
        return True

    def effective_window(self) -> tuple[date | None, date | None]:
        return (self.effective_from, self.effective_to)
