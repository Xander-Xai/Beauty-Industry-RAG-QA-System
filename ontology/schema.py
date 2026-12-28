"""Domain semantic schema for the cosmetics knowledge graph.

This module defines a **lightweight domain schema** — a typed vocabulary of
entity types, relation types, property constraints and validity rules.

It is deliberately **not** an RDF/OWL ontology and it provides **no formal
semantic reasoning**:

* there is no RDF triple store, no OWL axioms, no description-logic reasoner;
* "reasoning" here means deterministic, hand-written constraint checks
  (required fields, enum membership, unit-bearing numeric comparison,
  relation domain/range) executed by :mod:`ontology.validator`;
* a conforming graph is therefore "schema-conformant", never
  "OWL-entailed".

Anything in this repository that describes these constraints as an OWL/RDF
ontology, as SHACL-validated, or as reasoner-backed is wrong. The vocabulary
below is a *domain* schema and the only claim made for it is the one tested in
``tests/ontology/``: it rejects the invalid shapes it declares.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

ONTOLOGY_SCHEMA_VERSION = "cosmetics-ontology-schema/1"


class PropertyType(str, Enum):
    """Supported property value types."""

    STRING = "string"
    INTEGER = "integer"
    DECIMAL = "decimal"
    DATE = "date"
    ENUM = "enum"
    PERCENT = "percent"


class OntologyError(Exception):
    """Raised when the ontology itself is malformed."""


class ValidationIssue(BaseModel):
    """One concrete schema violation."""

    model_config = ConfigDict(frozen=True)

    code: str
    path: str
    message: str
    entity_type: str | None = None
    relation_type: str | None = None


class PropertySpec(BaseModel):
    """Constraint set for one entity or relation property."""

    model_config = ConfigDict(frozen=True)

    type: PropertyType
    required: bool = False
    description: str = ""
    enum_values: tuple[str, ...] = ()
    unit: str | None = None
    minimum: Decimal | None = None
    maximum: Decimal | None = None
    pattern: str | None = None
    max_length: int | None = None

    @field_validator("enum_values")
    @classmethod
    def _enum_only_for_enum_type(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(value)


class EntityType(BaseModel):
    """One entity type in the ontology."""

    model_config = ConfigDict(frozen=True)

    name: str
    description: str = ""
    key: str
    properties: dict[str, PropertySpec] = Field(default_factory=dict)
    #: Entity types that are only reachable through a relationship; they never
    #: appear as the subject of a business query on their own.
    auxiliary: bool = False

    def property_spec(self, name: str) -> PropertySpec | None:
        return self.properties.get(name)


class RelationType(BaseModel):
    """One relation type in the ontology."""

    model_config = ConfigDict(frozen=True)

    name: str
    description: str = ""
    domain: tuple[str, ...]
    range: tuple[str, ...]
    properties: dict[str, PropertySpec] = Field(default_factory=dict)
    symmetric: bool = False

    def property_spec(self, name: str) -> PropertySpec | None:
        return self.properties.get(name)


@dataclass(frozen=True)
class Ontology:
    """A loaded, fingerprinted ontology version."""

    version: str
    description: str
    entity_types: dict[str, EntityType]
    relation_types: dict[str, RelationType]
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    # ── lookup helpers ────────────────────────────────────────────────

    def entity_type(self, name: str) -> EntityType | None:
        return self.entity_types.get(name)

    def relation_type(self, name: str) -> RelationType | None:
        return self.relation_types.get(name)

    @property
    def entity_type_names(self) -> tuple[str, ...]:
        return tuple(sorted(self.entity_types))

    @property
    def relation_type_names(self) -> tuple[str, ...]:
        return tuple(sorted(self.relation_types))

    def fingerprint(self) -> str:
        """Stable SHA-256 over the normalised ontology content.

        Two ontology files with identical semantic content produce the same
        fingerprint regardless of key order or comments. The fingerprint is
        written onto every graph fact, so a schema edit invalidates the facts
        that were produced under the previous schema.
        """
        payload = {
            "version": self.version,
            "entity_types": {
                name: {
                    "key": et.key,
                    "auxiliary": et.auxiliary,
                    "properties": {prop: spec.model_dump(mode="json") for prop, spec in sorted(et.properties.items())},
                }
                for name, et in sorted(self.entity_types.items())
            },
            "relation_types": {
                name: {
                    "domain": list(rt.domain),
                    "range": list(rt.range),
                    "symmetric": rt.symmetric,
                    "properties": {prop: spec.model_dump(mode="json") for prop, spec in sorted(rt.properties.items())},
                }
                for name, rt in sorted(self.relation_types.items())
            },
        }
        blob = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def parse_decimal(value: Any, *, field_name: str) -> Decimal:
    """Parse a decimal without ever falling back to binary float semantics."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a number, got bool")
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        # A float literal is accepted, but it is converted through its decimal
        # string form so that 0.1 means exactly "0.1" rather than the binary
        # double nearest to it.
        return Decimal(str(value))
    if isinstance(value, str):
        try:
            return Decimal(value.strip())
        except InvalidOperation as exc:
            raise ValueError(f"{field_name} is not a decimal: {value!r}") from exc
    raise ValueError(f"{field_name} is not a decimal: {value!r}")
