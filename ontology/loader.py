"""Loader for the YAML ontology definition.

The ontology lives in ``ontology/versions/<version>.yaml``. Loading is
fail-closed: a malformed file raises :class:`OntologyError` instead of
returning a partially usable schema, because a half-loaded schema would
silently accept facts it was never asked to accept.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from ontology.schema import (
    ONTOLOGY_SCHEMA_VERSION,
    EntityType,
    Ontology,
    OntologyError,
    PropertySpec,
    PropertyType,
    RelationType,
)

VERSIONS_DIR = Path(__file__).resolve().parent / "versions"

#: Ontology version currently treated as the canonical domain schema.
CURRENT_ONTOLOGY_VERSION = "cosmetics-ontology-v1"


def _property_spec(name: str, raw: Any) -> PropertySpec:
    if not isinstance(raw, dict):
        raise OntologyError(f"property {name!r} must be a mapping")
    allowed = {
        "type",
        "required",
        "description",
        "enum_values",
        "unit",
        "minimum",
        "maximum",
        "pattern",
        "max_length",
    }
    unknown = set(raw) - allowed
    if unknown:
        raise OntologyError(f"property {name!r} has unknown keys: {sorted(unknown)}")
    if "type" not in raw:
        raise OntologyError(f"property {name!r} is missing 'type'")
    try:
        prop_type = PropertyType(raw["type"])
    except ValueError as exc:
        raise OntologyError(f"property {name!r} has unsupported type {raw['type']!r}") from exc
    payload = dict(raw)
    payload["type"] = prop_type
    if prop_type is PropertyType.ENUM and not payload.get("enum_values"):
        raise OntologyError(f"enum property {name!r} must declare 'enum_values'")
    if prop_type is not PropertyType.ENUM and payload.get("enum_values"):
        raise OntologyError(f"property {name!r} declares enum_values but is not an enum")
    for bound in ("minimum", "maximum"):
        if payload.get(bound) is not None:
            payload[bound] = str(payload[bound])
    try:
        return PropertySpec(**payload)
    except ValidationError as exc:
        raise OntologyError(f"property {name!r} is invalid: {exc}") from exc


def _entity_type(name: str, raw: Any, common: dict[str, Any]) -> EntityType:
    if not isinstance(raw, dict):
        raise OntologyError(f"entity type {name!r} must be a mapping")
    if "key" not in raw:
        raise OntologyError(f"entity type {name!r} is missing 'key'")
    props_raw = dict(raw.get("properties", {}) or {})
    if not isinstance(props_raw, dict):
        raise OntologyError(f"entity type {name!r} properties must be a mapping")
    for prop_name, spec in common.items():
        if prop_name in props_raw:
            raise OntologyError(f"entity type {name!r} redeclares common property {prop_name!r}")
        props_raw[prop_name] = spec
    properties = {prop: _property_spec(prop, spec) for prop, spec in props_raw.items()}
    try:
        return EntityType(
            name=name,
            description=raw.get("description", ""),
            key=raw["key"],
            auxiliary=bool(raw.get("auxiliary", False)),
            properties=properties,
        )
    except ValidationError as exc:
        raise OntologyError(f"entity type {name!r} is invalid: {exc}") from exc


def _relation_type(name: str, raw: Any, common: dict[str, Any]) -> RelationType:
    if not isinstance(raw, dict):
        raise OntologyError(f"relation type {name!r} must be a mapping")
    domain = tuple(raw.get("domain", ()) or ())
    range_ = tuple(raw.get("range", ()) or ())
    if not domain or not range_:
        raise OntologyError(f"relation type {name!r} must declare 'domain' and 'range'")
    props_raw = dict(raw.get("properties", {}) or {})
    if not isinstance(props_raw, dict):
        raise OntologyError(f"relation type {name!r} properties must be a mapping")
    for prop_name, spec in common.items():
        if prop_name in props_raw:
            raise OntologyError(f"relation type {name!r} redeclares common property {prop_name!r}")
        props_raw[prop_name] = spec
    properties = {prop: _property_spec(prop, spec) for prop, spec in props_raw.items()}
    try:
        return RelationType(
            name=name,
            description=raw.get("description", ""),
            domain=domain,
            range=range_,
            symmetric=bool(raw.get("symmetric", False)),
            properties=properties,
        )
    except ValidationError as exc:
        raise OntologyError(f"relation type {name!r} is invalid: {exc}") from exc


def parse_ontology(document: dict[str, Any]) -> Ontology:
    """Build an :class:`Ontology` from an already-parsed YAML document."""
    if not isinstance(document, dict):
        raise OntologyError("ontology document must be a mapping")
    schema = document.get("schema")
    if schema != ONTOLOGY_SCHEMA_VERSION:
        raise OntologyError(f"ontology schema must be {ONTOLOGY_SCHEMA_VERSION!r}, got {schema!r}")
    version = document.get("version")
    if not isinstance(version, str) or not version.strip():
        raise OntologyError("ontology document is missing a non-empty 'version'")

    entities_raw = document.get("entity_types", {}) or {}
    relations_raw = document.get("relation_types", {}) or {}
    if not isinstance(entities_raw, dict) or not entities_raw:
        raise OntologyError("ontology must declare at least one entity type")
    if not isinstance(relations_raw, dict) or not relations_raw:
        raise OntologyError("ontology must declare at least one relation type")

    common_entity_properties = document.get("common_entity_properties", {}) or {}
    common_relation_properties = document.get("common_relation_properties", {}) or {}
    if not isinstance(common_entity_properties, dict) or not isinstance(common_relation_properties, dict):
        raise OntologyError("common_*_properties must be mappings")

    entity_types = {name: _entity_type(name, raw, common_entity_properties) for name, raw in entities_raw.items()}
    relation_types = {
        name: _relation_type(name, raw, common_relation_properties) for name, raw in relations_raw.items()
    }

    for relation in relation_types.values():
        for endpoint in (*relation.domain, *relation.range):
            if endpoint not in entity_types:
                raise OntologyError(f"relation type {relation.name!r} references unknown entity type {endpoint!r}")

    # A property that appears on more than one entity type with a different
    # constraint set is a schema smell: it makes "required" ambiguous.
    return Ontology(
        version=version,
        description=document.get("description", ""),
        entity_types=entity_types,
        relation_types=relation_types,
        raw=document,
    )


def load_ontology(path: str | Path) -> Ontology:
    """Load and validate one ontology YAML file."""
    path = Path(path)
    if not path.is_file():
        raise OntologyError(f"ontology file not found: {path}")
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise OntologyError(f"ontology file {path} is not valid YAML: {exc}") from exc
    return parse_ontology(document)


def load_current_ontology() -> Ontology:
    """Load the ontology version this repository currently ships."""
    return load_ontology(VERSIONS_DIR / f"{CURRENT_ONTOLOGY_VERSION}.yaml")


def available_ontology_versions() -> tuple[str, ...]:
    """Every ontology version present in ``ontology/versions``."""
    if not VERSIONS_DIR.is_dir():
        return ()
    return tuple(sorted(p.stem for p in VERSIONS_DIR.glob("*.yaml")))
