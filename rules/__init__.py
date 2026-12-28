"""Deterministic regulation rule engine.

Public surface:

    from rules import RuleEngine, RuleSet, FormulaFact, RuleStatus

The engine decides only over modelled and reviewed rules. It never consults a
language model, never produces a legal compliance certification, and returns
``UNKNOWN`` rather than a pass whenever an input is missing.
"""

from __future__ import annotations

from rules.catalog import (
    RuleCatalogError,
    SourceApproval,
    derive_max_concentration_rules,
    load_rule_set,
    pending_rules,
    ruleset_fingerprint,
    verify_source_approval,
)
from rules.engine import (
    SCOPE_STATEMENT,
    RuleEngine,
    RuleSet,
    approved_rule_count,
    rules_missing_review_records,
    summarize,
    unreviewed_rules,
)
from rules.types import (
    AuthorityLevel,
    EvaluationMode,
    FormulaFact,
    ReviewBasis,
    RuleDefinition,
    RuleOutcome,
    RuleStatus,
)

__all__ = [
    "AuthorityLevel",
    "EvaluationMode",
    "FormulaFact",
    "ReviewBasis",
    "RuleCatalogError",
    "RuleDefinition",
    "RuleEngine",
    "RuleOutcome",
    "RuleSet",
    "RuleStatus",
    "SCOPE_STATEMENT",
    "SourceApproval",
    "approved_rule_count",
    "derive_max_concentration_rules",
    "load_rule_set",
    "pending_rules",
    "ruleset_fingerprint",
    "rules_missing_review_records",
    "summarize",
    "unreviewed_rules",
    "verify_source_approval",
]
