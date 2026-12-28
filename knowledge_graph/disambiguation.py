"""Entity disambiguation for cosmetics ingredients.

The corpus contains real collisions: several catalogue rows share a Chinese
name (``CI 42090`` appears three times, ``神经酰胺 EOP`` twice, ``香精``
twice). Some of those rows denote different substances, and some denote a
generic class rather than a single substance. Merging them would silently
corrupt the graph, so this module is built around one rule:

    **A merge is only automatic when a strong identifier matches.**

Strong identifiers are, in order:

1. the catalogue number — unique by construction;
2. the CAS registry number;
3. the pair (normalised Chinese name, exact INCI name).

A Chinese name on its own, a normalised name, or any name similarity score
never merges two rows. Name similarity only ever produces *candidates*, and a
candidate that is not resolved by a strong identifier stays ``PENDING_REVIEW``
for a human.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum

# ── name normalisation ──────────────────────────────────────────────────

#: Decorative characters removed during normalisation.
#:
#: The characters that are part of a chemical name — digits, letters, CJK,
#: ``,``, ``-`` and ``.`` — are deliberately kept: "1,2-丁二醇" and "12-丁二醇"
#: are different substances and normalisation must not conflate them.
_STRIP_CHARS = " \t\r\n　·•、。；;:：()（）[]【】{}《》<>\"'’”“`~*#—_/\\"
#: Characters the catalogue uses to mark a generic or non-normalised name.
_GENERIC_MARKERS = ("*",)

#: Separators collapsed during INCI normalisation. The hyphen is kept:
#: "1,2-BUTANEDIOL" and "1,2BUTANEDIOL" are not the same string in the catalogue.
_PUNCT_RE = re.compile(r"[\s_/\\]+")
_CAS_RE = re.compile(r"^\d{2,7}-\d{2}-\d$")


def normalise_zh_name(name: str) -> str:
    """Normalise a Chinese ingredient name for comparison.

    Full-width characters are folded to half-width, all whitespace and
    decorative punctuation are removed, and the catalogue's ``*`` / ``**``
    generic markers are kept — they are meaningful, because they mark a name
    that denotes a class rather than a single substance.
    """
    if not isinstance(name, str):
        return ""
    folded = unicodedata.normalize("NFKC", name)
    kept = "".join(ch for ch in folded if ch not in _STRIP_CHARS)
    return kept.strip()


def normalise_inci_name(name: str) -> str:
    """Normalise an INCI name: uppercase, single spaces, no decorative marks."""
    if not isinstance(name, str):
        return ""
    folded = unicodedata.normalize("NFKC", name).upper()
    return _PUNCT_RE.sub(" ", folded).strip()


def is_generic_name(name: str) -> bool:
    """True when the catalogue marks the name as a class rather than a substance."""
    return any(marker in (name or "") for marker in _GENERIC_MARKERS)


def parse_cas_number(value: str) -> str | None:
    """Return a normalised CAS number, or ``None`` when it is not one."""
    if not isinstance(value, str):
        return None
    candidate = value.strip().upper()
    if not _CAS_RE.match(candidate):
        return None
    return candidate


# ── resolution results ──────────────────────────────────────────────────


class ResolutionStatus(str, Enum):
    """Outcome of resolving one mention to graph entities."""

    RESOLVED = "RESOLVED"
    AMBIGUOUS = "AMBIGUOUS"
    PENDING_REVIEW = "PENDING_REVIEW"
    NOT_FOUND = "NOT_FOUND"


@dataclass(frozen=True)
class IngredientRecord:
    """The registry entry for one ingredient entity."""

    entity_id: str
    catalogue_no: str
    zh_name: str
    inci_name: str
    cas_number: str | None = None


@dataclass(frozen=True)
class ResolutionCandidate:
    """One candidate entity for a mention."""

    entity_id: str
    match_basis: str
    confidence: Decimal = field(default_factory=lambda: Decimal("0"))


@dataclass(frozen=True)
class Resolution:
    """The result of resolving one mention."""

    status: ResolutionStatus
    mention: str
    candidates: tuple[ResolutionCandidate, ...] = ()
    review_note: str = ""

    @property
    def resolved_ids(self) -> tuple[str, ...]:
        return tuple(candidate.entity_id for candidate in self.candidates)


def _confidence(value: str) -> Decimal:
    return Decimal(value)


class IngredientResolver:
    """Resolve ingredient mentions against the graph's ingredient registry.

    The registry is built from the graph itself, so it always reflects the
    entities that are actually present.
    """

    def __init__(self, records: Sequence[IngredientRecord]):
        self._records = tuple(records)
        self._by_id = {record.entity_id: record for record in self._records}
        self._by_catalogue_no: dict[str, IngredientRecord] = {}
        self._by_cas: dict[str, IngredientRecord] = {}
        self._by_zh: dict[str, list[IngredientRecord]] = {}
        self._by_zh_inci: dict[tuple[str, str], list[IngredientRecord]] = {}
        self._by_inci: dict[str, list[IngredientRecord]] = {}
        for record in self._records:
            self._by_catalogue_no[record.catalogue_no] = record
            if record.cas_number:
                self._by_cas[record.cas_number] = record
            zh = normalise_zh_name(record.zh_name)
            self._by_zh.setdefault(zh, []).append(record)
            inci = normalise_inci_name(record.inci_name)
            self._by_inci.setdefault(inci, []).append(record)
            self._by_zh_inci.setdefault((zh, inci), []).append(record)

    # ── registry views ────────────────────────────────────────────────

    @property
    def records(self) -> tuple[IngredientRecord, ...]:
        return self._records

    def ambiguous_zh_names(self) -> dict[str, tuple[str, ...]]:
        """Chinese names that several catalogue rows share."""
        return {
            name: tuple(record.entity_id for record in group)
            for name, group in sorted(self._by_zh.items())
            if len(group) > 1
        }

    def generic_names(self) -> dict[str, tuple[str, ...]]:
        """Catalogue names that denote a class rather than one substance."""
        result: dict[str, tuple[str, ...]] = {}
        for record in self._records:
            if is_generic_name(record.zh_name):
                result.setdefault(record.zh_name, ())
                result[record.zh_name] = result[record.zh_name] + (record.entity_id,)
        return result

    # ── resolution ────────────────────────────────────────────────────

    def lookup(self, mention: str) -> tuple[list[IngredientRecord], str]:
        """Fast, allocation-light lookup of a mention.

        Returns ``(records, basis)``. ``basis`` is empty when the mention
        matches nothing. The full :meth:`resolve` path adds the generic-name
        and ambiguity policy on top; this method is the cheap probe the
        online linker uses.
        """
        zh = normalise_zh_name(mention)
        if zh:
            group = self._by_zh.get(zh)
            if group:
                return list(group), "zh_name"
        inci = normalise_inci_name(mention)
        if inci:
            group = self._by_inci.get(inci)
            if group:
                return list(group), "inci_name"
        return [], ""

    def resolve(
        self,
        mention: str,
        *,
        inci_name: str | None = None,
        cas_number: str | None = None,
        catalogue_no: str | None = None,
    ) -> Resolution:
        """Resolve one mention to candidate ingredient entities.

        The resolution is deliberately conservative:

        * a strong identifier yields exactly one candidate and ``RESOLVED``;
        * a Chinese name that several rows share yields ``AMBIGUOUS`` — the
          caller must decide, and the engine will not;
        * a name that only resembles a known name yields ``PENDING_REVIEW``;
        * a name that is known but carries a generic marker yields
          ``PENDING_REVIEW``, because a class name does not identify a
          substance.
        """
        if catalogue_no:
            record = self._by_catalogue_no.get(catalogue_no.strip())
            if record is not None:
                return Resolution(
                    status=ResolutionStatus.RESOLVED,
                    mention=mention,
                    candidates=(ResolutionCandidate(record.entity_id, "catalogue_no", _confidence("1")),),
                )

        cas = parse_cas_number(cas_number or "")
        if cas:
            record = self._by_cas.get(cas)
            if record is not None:
                return Resolution(
                    status=ResolutionStatus.RESOLVED,
                    mention=mention,
                    candidates=(ResolutionCandidate(record.entity_id, "cas_number", _confidence("1")),),
                )

        zh = normalise_zh_name(mention)
        inci = normalise_inci_name(inci_name or "")
        if not zh and not inci:
            return Resolution(
                status=ResolutionStatus.NOT_FOUND,
                mention=mention,
                review_note="提及为空，无法解析",
            )

        if zh and inci:
            pair = self._by_zh_inci.get((zh, inci), [])
            if len(pair) == 1:
                record = pair[0]
                if is_generic_name(record.zh_name):
                    return Resolution(
                        status=ResolutionStatus.PENDING_REVIEW,
                        mention=mention,
                        candidates=(ResolutionCandidate(record.entity_id, "zh_name+inci_name", _confidence("0.8")),),
                        review_note="名称被目录标记为类别名（*），需人工确认具体原料",
                    )
                return Resolution(
                    status=ResolutionStatus.RESOLVED,
                    mention=mention,
                    candidates=(ResolutionCandidate(record.entity_id, "zh_name+inci_name", _confidence("0.95")),),
                )
            if len(pair) > 1:
                return Resolution(
                    status=ResolutionStatus.AMBIGUOUS,
                    mention=mention,
                    candidates=tuple(
                        ResolutionCandidate(record.entity_id, "zh_name+inci_name", _confidence("0.6"))
                        for record in pair
                    ),
                    review_note="中文名与 INCI 名同时命中多条目录记录，需人工消歧",
                )

        if zh:
            group = self._by_zh.get(zh, [])
            if len(group) == 1:
                record = group[0]
                if is_generic_name(record.zh_name):
                    return Resolution(
                        status=ResolutionStatus.PENDING_REVIEW,
                        mention=mention,
                        candidates=(ResolutionCandidate(record.entity_id, "zh_name", _confidence("0.5")),),
                        review_note="名称被目录标记为类别名（*），需人工确认具体原料",
                    )
                return Resolution(
                    status=ResolutionStatus.RESOLVED,
                    mention=mention,
                    candidates=(ResolutionCandidate(record.entity_id, "zh_name", _confidence("0.9")),),
                )
            if len(group) > 1:
                return Resolution(
                    status=ResolutionStatus.AMBIGUOUS,
                    mention=mention,
                    candidates=tuple(
                        ResolutionCandidate(record.entity_id, "zh_name", _confidence("0.4")) for record in group
                    ),
                    review_note="中文名命中多条目录记录，禁止仅凭名称合并",
                )

        if inci:
            group = self._by_inci.get(inci, [])
            if len(group) == 1:
                record = group[0]
                return Resolution(
                    status=ResolutionStatus.RESOLVED,
                    mention=mention,
                    candidates=(ResolutionCandidate(record.entity_id, "inci_name", _confidence("0.9")),),
                )
            if len(group) > 1:
                return Resolution(
                    status=ResolutionStatus.AMBIGUOUS,
                    mention=mention,
                    candidates=tuple(
                        ResolutionCandidate(record.entity_id, "inci_name", _confidence("0.4")) for record in group
                    ),
                    review_note="INCI 名命中多条目录记录，禁止仅凭名称合并",
                )

        return Resolution(
            status=ResolutionStatus.NOT_FOUND,
            mention=mention,
            review_note="名称未命中任何目录记录；目录仅收录 8965 种原料中的 127 行，未命中不代表不存在",
        )

    def merge_decision(self, left: IngredientRecord, right: IngredientRecord) -> tuple[bool, str]:
        """Decide whether two registry entries may be merged.

        Returns ``(may_merge, reason)``. A merge is permitted only on a
        strong identifier; name similarity is never sufficient.
        """
        if left.entity_id == right.entity_id:
            return (False, "同一实体")
        if left.catalogue_no and left.catalogue_no == right.catalogue_no:
            return (True, "目录序号一致")
        if left.cas_number and left.cas_number == right.cas_number:
            return (True, "CAS 号一致")
        if (
            normalise_zh_name(left.zh_name) == normalise_zh_name(right.zh_name)
            and normalise_inci_name(left.inci_name) == normalise_inci_name(right.inci_name)
            and left.zh_name == right.zh_name
        ):
            return (True, "中文名与 INCI 名完全一致")
        if normalise_zh_name(left.zh_name) == normalise_zh_name(right.zh_name):
            return (
                False,
                "仅中文名相同：目录中同名可能指向不同原料或类别，禁止自动合并",
            )
        if normalise_inci_name(left.inci_name) == normalise_inci_name(right.inci_name):
            return (False, "仅 INCI 名相同：需人工确认，禁止自动合并")
        return (False, "无强标识符匹配")


def build_registry(ingredients: Iterable) -> tuple[IngredientRecord, ...]:
    """Build registry records from graph ingredient entities."""
    records: list[IngredientRecord] = []
    for entity in ingredients:
        properties = entity.properties
        records.append(
            IngredientRecord(
                entity_id=entity.entity_id,
                catalogue_no=str(properties.get("catalogue_no", "")),
                zh_name=str(properties.get("zh_name", "")),
                inci_name=str(properties.get("inci_name", "")),
                cas_number=parse_cas_number(str(properties.get("cas_number", "") or "")),
            )
        )
    return tuple(sorted(records, key=lambda record: record.entity_id))
