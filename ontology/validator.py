"""Deterministic constraint checks for graph facts.

Everything here is a hand-written check driven by the declarations in
``ontology/versions/*.yaml``. There is no reasoner: a fact either satisfies the
declared constraints or it is reported as a violation.

The validator is deliberately strict and deliberately *explicit* about missing
data. A missing date, a missing concentration or an unrecognised unit is a
violation, never a silently accepted default.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal
from typing import Any

from ontology.schema import (
    Ontology,
    PropertySpec,
    PropertyType,
    ValidationIssue,
    parse_decimal,
)

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_UINT32_MAX = 0xFFFFFFFF


def _is_missing(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _parse_date(value: Any, *, path: str, issues: list[ValidationIssue]) -> date | None:
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not _DATE_RE.match(value.strip()):
        issues.append(
            ValidationIssue(
                code="invalid_date",
                path=path,
                message=f"{path} must be an ISO date (YYYY-MM-DD), got {value!r}",
            )
        )
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        issues.append(
            ValidationIssue(
                code="invalid_date",
                path=path,
                message=f"{path} is not a valid calendar date: {value!r}",
            )
        )
        return None


def _check_property(
    spec: PropertySpec,
    value: Any,
    *,
    path: str,
    issues: list[ValidationIssue],
    entity_type: str | None = None,
    relation_type: str | None = None,
) -> None:
    if _is_missing(value):
        if spec.required:
            issues.append(
                ValidationIssue(
                    code="missing_required_property",
                    path=path,
                    message=f"{path} is required but missing",
                    entity_type=entity_type,
                    relation_type=relation_type,
                )
            )
        return

    if spec.type is PropertyType.STRING:
        if not isinstance(value, str):
            issues.append(
                ValidationIssue(
                    code="type_mismatch",
                    path=path,
                    message=f"{path} must be a string, got {type(value).__name__}",
                    entity_type=entity_type,
                    relation_type=relation_type,
                )
            )
            return
        if spec.max_length is not None and len(value) > spec.max_length:
            issues.append(
                ValidationIssue(
                    code="value_too_long",
                    path=path,
                    message=f"{path} exceeds max_length {spec.max_length}",
                    entity_type=entity_type,
                    relation_type=relation_type,
                )
            )
        if spec.pattern and not re.match(spec.pattern, value):
            issues.append(
                ValidationIssue(
                    code="pattern_mismatch",
                    path=path,
                    message=f"{path} does not match {spec.pattern!r}",
                    entity_type=entity_type,
                    relation_type=relation_type,
                )
            )

    elif spec.type is PropertyType.ENUM:
        if not isinstance(value, str) or value not in spec.enum_values:
            issues.append(
                ValidationIssue(
                    code="enum_violation",
                    path=path,
                    message=f"{path} must be one of {list(spec.enum_values)}, got {value!r}",
                    entity_type=entity_type,
                    relation_type=relation_type,
                )
            )

    elif spec.type is PropertyType.INTEGER:
        if type(value) is not int:
            issues.append(
                ValidationIssue(
                    code="type_mismatch",
                    path=path,
                    message=f"{path} must be an integer, got {type(value).__name__}",
                    entity_type=entity_type,
                    relation_type=relation_type,
                )
            )
            return
        _check_bounds(
            spec, Decimal(value), path=path, issues=issues, entity_type=entity_type, relation_type=relation_type
        )

    elif spec.type in (PropertyType.DECIMAL, PropertyType.PERCENT):
        try:
            number = parse_decimal(value, field_name=path)
        except ValueError as exc:
            issues.append(
                ValidationIssue(
                    code="type_mismatch",
                    path=path,
                    message=str(exc),
                    entity_type=entity_type,
                    relation_type=relation_type,
                )
            )
            return
        _check_bounds(spec, number, path=path, issues=issues, entity_type=entity_type, relation_type=relation_type)

    elif spec.type is PropertyType.DATE:
        _parse_date(value, path=path, issues=issues)


def _check_bounds(
    spec: PropertySpec,
    number: Decimal,
    *,
    path: str,
    issues: list[ValidationIssue],
    entity_type: str | None,
    relation_type: str | None,
) -> None:
    if spec.minimum is not None and number < spec.minimum:
        issues.append(
            ValidationIssue(
                code="value_out_of_range",
                path=path,
                message=f"{path} = {number} is below minimum {spec.minimum}",
                entity_type=entity_type,
                relation_type=relation_type,
            )
        )
    if spec.maximum is not None and number > spec.maximum:
        issues.append(
            ValidationIssue(
                code="value_out_of_range",
                path=path,
                message=f"{path} = {number} is above maximum {spec.maximum}",
                entity_type=entity_type,
                relation_type=relation_type,
            )
        )


def validate_entity(
    ontology: Ontology,
    entity_type_name: str,
    entity_id: str,
    properties: Mapping[str, Any],
) -> list[ValidationIssue]:
    """Validate one entity instance against the ontology."""
    issues: list[ValidationIssue] = []
    entity_type = ontology.entity_type(entity_type_name)
    if entity_type is None:
        issues.append(
            ValidationIssue(
                code="unknown_entity_type",
                path=f"entity:{entity_id}",
                message=f"unknown entity type {entity_type_name!r}",
                entity_type=entity_type_name,
            )
        )
        return issues

    if not isinstance(entity_id, str) or not entity_id.strip():
        issues.append(
            ValidationIssue(
                code="missing_entity_id",
                path=f"entity:{entity_id}",
                message="entity id must be a non-empty string",
                entity_type=entity_type_name,
            )
        )

    declared = set(entity_type.properties)
    for extra in set(properties) - declared:
        issues.append(
            ValidationIssue(
                code="undeclared_property",
                path=f"entity:{entity_id}.{extra}",
                message=f"property {extra!r} is not declared on {entity_type_name}",
                entity_type=entity_type_name,
            )
        )

    for name, spec in entity_type.properties.items():
        _check_property(
            spec,
            properties.get(name),
            path=f"entity:{entity_id}.{name}",
            issues=issues,
            entity_type=entity_type_name,
        )

    # The identity property is mandatory and must be consistent with the key.
    key_value = properties.get(entity_type.key)
    if _is_missing(key_value):
        issues.append(
            ValidationIssue(
                code="missing_required_property",
                path=f"entity:{entity_id}.{entity_type.key}",
                message=f"identity property {entity_type.key!r} is required",
                entity_type=entity_type_name,
            )
        )
    elif key_value != entity_id:
        issues.append(
            ValidationIssue(
                code="identity_mismatch",
                path=f"entity:{entity_id}.{entity_type.key}",
                message=f"identity property {entity_type.key!r}={key_value!r} does not match entity id {entity_id!r}",
                entity_type=entity_type_name,
            )
        )

    issues.extend(_validate_validity_window(entity_type_name, properties, issues))
    return issues


def _validate_validity_window(
    scope: str,
    properties: Mapping[str, Any],
    issues: list[ValidationIssue],
) -> list[ValidationIssue]:
    """``effective_from`` must not be later than ``effective_to``."""
    extra: list[ValidationIssue] = []
    start = properties.get("effective_from")
    end = properties.get("effective_to")
    if _is_missing(start) or _is_missing(end):
        return extra
    start_date = _parse_date(start, path=f"{scope}.effective_from", issues=issues)
    end_date = _parse_date(end, path=f"{scope}.effective_to", issues=issues)
    if start_date and end_date and start_date > end_date:
        extra.append(
            ValidationIssue(
                code="invalid_validity_window",
                path=f"{scope}.effective_to",
                message=f"effective_from {start_date} is later than effective_to {end_date}",
            )
        )
    return extra


def validate_relation(
    ontology: Ontology,
    relation_type_name: str,
    subject_type: str,
    object_type: str,
    relation_id: str,
    properties: Mapping[str, Any],
) -> list[ValidationIssue]:
    """Validate one relation instance against the ontology."""
    issues: list[ValidationIssue] = []
    relation_type = ontology.relation_type(relation_type_name)
    if relation_type is None:
        issues.append(
            ValidationIssue(
                code="unknown_relation_type",
                path=f"relation:{relation_id}",
                message=f"unknown relation type {relation_type_name!r}",
                relation_type=relation_type_name,
            )
        )
        return issues

    if subject_type not in relation_type.domain:
        issues.append(
            ValidationIssue(
                code="illegal_relation_domain",
                path=f"relation:{relation_id}.subject",
                message=(
                    f"{relation_type_name} may not start from {subject_type!r}; allowed: {list(relation_type.domain)}"
                ),
                relation_type=relation_type_name,
            )
        )
    if object_type not in relation_type.range:
        issues.append(
            ValidationIssue(
                code="illegal_relation_range",
                path=f"relation:{relation_id}.object",
                message=(f"{relation_type_name} may not end at {object_type!r}; allowed: {list(relation_type.range)}"),
                relation_type=relation_type_name,
            )
        )

    declared = set(relation_type.properties)
    for extra in set(properties) - declared:
        issues.append(
            ValidationIssue(
                code="undeclared_property",
                path=f"relation:{relation_id}.{extra}",
                message=f"property {extra!r} is not declared on {relation_type_name}",
                relation_type=relation_type_name,
            )
        )

    for name, spec in relation_type.properties.items():
        _check_property(
            spec,
            properties.get(name),
            path=f"relation:{relation_id}.{name}",
            issues=issues,
            relation_type=relation_type_name,
        )

    issues.extend(_validate_validity_window(f"relation:{relation_id}", properties, issues))
    return issues


def detect_duplicate_entities(
    entities: Iterable[tuple[str, str]],
) -> list[ValidationIssue]:
    """Report entity ids that appear more than once for the same entity type.

    ``entities`` yields ``(entity_type, entity_id)`` pairs.
    """
    seen: dict[tuple[str, str], int] = {}
    for entity_type, entity_id in entities:
        key = (entity_type, entity_id)
        seen[key] = seen.get(key, 0) + 1
    issues = []
    for (entity_type, entity_id), count in sorted(seen.items()):
        if count > 1:
            issues.append(
                ValidationIssue(
                    code="duplicate_entity",
                    path=f"entity:{entity_id}",
                    message=f"entity {entity_id!r} of type {entity_type} appears {count} times",
                    entity_type=entity_type,
                )
            )
    return issues


def detect_duplicate_relations(
    relations: Iterable[tuple[str, str, str, str]],
) -> list[ValidationIssue]:
    """Report relation assertions that repeat the same triple and source.

    ``relations`` yields ``(relation_id, relation_type, subject_id, object_id)``.
    The same triple from two different sources is legitimate — that is how a
    fact gains multiple provenances — so only an exact repeat of the
    *relation id* is a duplicate.
    """
    seen: dict[str, int] = {}
    for relation_id, _relation_type, _subject_id, _object_id in relations:
        seen[relation_id] = seen.get(relation_id, 0) + 1
    issues = []
    for relation_id, count in sorted(seen.items()):
        if count > 1:
            issues.append(
                ValidationIssue(
                    code="duplicate_relation",
                    path=f"relation:{relation_id}",
                    message=f"relation id {relation_id!r} appears {count} times",
                    relation_type=relation_id,
                )
            )
    return issues


def validate_uint32_mask(value: Any, *, path: str) -> bool:
    """True when ``value`` is a valid uint32 permission mask."""
    return type(value) is int and 0 <= value <= _UINT32_MAX
