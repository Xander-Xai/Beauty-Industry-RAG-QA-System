"""Exact concentration arithmetic.

All numeric comparisons in the rule engine go through this module. Two rules
hold here and are enforced by tests:

* every value is a :class:`decimal.Decimal` — binary floating point is never
  used for a concentration comparison, because ``0.1 + 0.2 != 0.3`` is not an
  acceptable behaviour for a legal limit;
* the canonical internal unit is *fraction* (1.0 == 100%), and every accepted
  unit has an explicit, exact conversion factor.

A concentration that cannot be expressed in an accepted unit raises
:class:`UnsupportedUnit`. It is never silently treated as zero and never
silently treated as "no limit".
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

#: Canonical internal representation: fraction of the product (1.0 == 100%).
FRACTION = "fraction"

#: unit name -> (multiplier to fraction, aliases)
_UNIT_TABLE: dict[str, tuple[Decimal, tuple[str, ...]]] = {
    "%": (Decimal(1) / Decimal(100), ("percent", "pct", "%")),
    "g/100g": (Decimal(1) / Decimal(100), ("g_per_100g",)),
    "fraction": (Decimal(1), ("f",)),
    "mg/kg": (Decimal(1) / Decimal(1_000_000), ("ppm", "mg_per_kg")),
    "µg/kg": (Decimal(1) / Decimal(1_000_000_000), ("ppb", "ug_per_kg")),
    "g/kg": (Decimal(1) / Decimal(1000), ("g_per_kg",)),
}

_ALIAS_INDEX: dict[str, str] = {}
for _canonical, (_factor, _aliases) in _UNIT_TABLE.items():
    _ALIAS_INDEX[_canonical.lower()] = _canonical
    for _alias in _aliases:
        _ALIAS_INDEX[_alias.lower()] = _canonical


class UnsupportedUnit(ValueError):
    """Raised when a unit has no declared exact conversion to fraction."""


class InvalidQuantity(ValueError):
    """Raised when a quantity cannot be parsed as an exact decimal."""


def canonical_unit(unit: str) -> str:
    """Resolve an alias to its canonical unit name."""
    if not isinstance(unit, str) or not unit.strip():
        raise UnsupportedUnit(f"unit must be a non-empty string, got {unit!r}")
    key = unit.strip().lower()
    canonical = _ALIAS_INDEX.get(key)
    if canonical is None:
        raise UnsupportedUnit(f"unsupported unit {unit!r}")
    return canonical


def to_fraction(value: Decimal | str | int, unit: str) -> Decimal:
    """Convert ``value`` expressed in ``unit`` into the fraction representation."""
    canonical = canonical_unit(unit)
    factor = _UNIT_TABLE[canonical][0]
    try:
        number = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ValueError, AttributeError) as exc:
        raise InvalidQuantity(f"{value!r} is not an exact decimal") from exc
    return number * factor


def from_fraction(fraction: Decimal, unit: str) -> Decimal:
    """Convert a fraction back into ``unit``."""
    canonical = canonical_unit(unit)
    factor = _UNIT_TABLE[canonical][0]
    if factor == 0:
        raise UnsupportedUnit(f"unit {unit!r} has no usable conversion factor")
    return fraction / factor


def format_percent(fraction: Decimal, places: int = 6) -> str:
    """Render a fraction as a trimmed percentage string.

    Used for result payloads, never for the comparison itself.
    """
    percent = fraction * Decimal(100)
    quantised = percent.quantize(Decimal(1).scaleb(-places)).normalize()
    return f"{quantised:f}%"


def parse_quantity(value: Decimal | str | int, unit: str) -> Decimal:
    """Parse ``value`` in ``unit`` into a fraction, raising on bad input."""
    return to_fraction(value, unit)
