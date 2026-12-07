"""Rule catalogue: derivation from approved sources and loading of reviewed rule files.

Two sources feed the engine:

``derive_max_concentration_rules``
    A **deterministic** derivation from the byte-approved corpus
    ``corpus/real_v1/sources/used_ingredients_2021.jsonl``. Every derived rule
    carries the source file's SHA-256, the named approver and the approval
    timestamp as its review record. The derivation is 1:1 with a table cell;
    the field mapping is declared in this module and covered by tests.

``load_rule_set``
    Hand-authored rule files. A rule that has not been reviewed stays
    ``DRAFT_UNVERIFIED`` and the engine refuses to use it for a verdict.

The derived rules are **not** legal limits. The 2021 catalogue's
"最高历史使用量" column was a historical reference value and it was removed
from the catalogue by NMPA announcement 2025 No. 61 on 2025-06-23. The rules
therefore carry ``authority_level=HISTORICAL_REFERENCE`` and the engine marks
every verdict they produce as *not* a compliance determination.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import yaml

from rules.types import (
    AuthorityLevel,
    ReviewBasis,
    RuleDefinition,
)
from rules.units import to_fraction

CATALOGUE_SOURCE_ID = "nmpa/used-ingredients-2021"
CATALOGUE_REGULATION_VERSION = "nmpa-2021-62"
CATALOGUE_EFFECTIVE_FROM = date(2021, 5, 1)
#: The catalogue stopped publishing the "最高历史使用量" column on this date.
#: The fact is recorded in ``corpus/real_v1/SOURCES.md`` §"监管版本时效性核查"
#: with the official NMPA announcement URL; the announcement itself is not part
#: of this corpus.
CATALOGUE_FIELD_REMOVED_ON = date(2025, 6, 23)
CATALOGUE_FIELD_REMOVED_BASIS = (
    "NMPA 公告 2025年第61号（2025-06-23）删除《目录》Ⅰ'产品最高历史使用量'项目；"
    "见 corpus/real_v1/SOURCES.md 监管版本时效性核查第 2 节 "
    "(https://www.nmpa.gov.cn/xxgk/ggtg/hzhpggtg/jmhzhptg/20250624153604180.html)"
)

#: Market covered by the NMPA catalogue.
CATALOGUE_MARKET = "CN"

#: Product categories the catalogue's concentration columns refer to.
RINSE_OFF = "RINSE_OFF"
LEAVE_ON = "LEAVE_ON"

_FIELD_RE = re.compile(r"^(.+?)：(.+)$", flags=re.M)

#: Values the catalogue uses for a concentration cell.
_NUMERIC_RE = re.compile(r"^\d+(?:\.\d+)?$")
#: "/" means the column does not apply to this ingredient (e.g. a colorant).
NOT_APPLICABLE_CELL = "/"
#: "未提供" means the cell exists but the catalogue published no value.
NOT_PROVIDED_CELL = "未提供"


class RuleCatalogError(Exception):
    """Raised when a rule file or derivation input is malformed."""


@dataclass(frozen=True)
class SourceApproval:
    """A named approval of one source file, bound to its exact bytes."""

    source_file: str
    sha256: str
    approver: str
    approved_at: str
    revision: int

    def review_ref(self) -> str:
        return (
            f"source-approval:{self.source_file}@sha256:{self.sha256}"
            f"#{self.approver}@{self.approved_at}#rev{self.revision}"
        )


#: Approval ledger recorded in ``corpus/real_v1/SOURCES.md``.
SOURCE_APPROVALS: dict[str, SourceApproval] = {
    "regulation_727.jsonl": SourceApproval(
        source_file="regulation_727.jsonl",
        sha256="c9499ca5eefa368328a0ecbe57ea0410687fafcd32bbb5c9d0aa9014f6075c91",
        approver="Xander-Xai",
        approved_at="2026-10-19T15:45:47Z",
        revision=1,
    ),
    "used_ingredients_2021.jsonl": SourceApproval(
        source_file="used_ingredients_2021.jsonl",
        sha256="3dd67722972d7a10dd3da56028bd85d649e68b17a87c0499f169252527c0c06b",
        approver="Xander-Xai",
        approved_at="2026-10-20T02:20:59Z",
        revision=1,
    ),
}


def sha256_of_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_source_approval(corpus_dir: str | Path) -> dict[str, dict[str, Any]]:
    """Recompute the on-disk hash of every approved source file.

    The review record of a derived rule cites the source file's SHA-256, so a
    changed source file must invalidate that review record rather than leave
    it pointing at bytes that no longer exist.
    """
    corpus_dir = Path(corpus_dir)
    report: dict[str, dict[str, Any]] = {}
    for source_file, approval in SOURCE_APPROVALS.items():
        path = corpus_dir / "sources" / source_file
        if not path.is_file():
            path = corpus_dir / source_file
        actual = sha256_of_file(path) if path.is_file() else ""
        report[source_file] = {
            "expected_sha256": approval.sha256,
            "actual_sha256": actual,
            "matches": actual == approval.sha256,
            "approver": approval.approver,
            "approved_at": approval.approved_at,
        }
    return report


@dataclass(frozen=True)
class IngredientRow:
    """One parsed row of the 2021 used-ingredient catalogue."""

    catalogue_no: str
    zh_name: str
    inci_name: str
    rinse_off_cell: str
    leave_on_cell: str
    remark: str
    logical_id: str
    source_url: str
    content_hash: str
    doc_id: str


def parse_ingredient_row(record: dict[str, Any], *, content_hash: str, doc_id: str) -> IngredientRow:
    """Parse one ``ingredient_row`` source record."""
    text = record.get("text", "")
    fields = dict(_FIELD_RE.findall(text))
    missing = [
        key
        for key in (
            "序号",
            "中文名称",
            "INCI名称/英文名称",
            "淋洗类产品最高历史使用量（%）",
            "驻留类产品最高历史使用量（%）",
        )
        if key not in fields
    ]
    if missing:
        raise RuleCatalogError(f"ingredient row {record.get('logical_id')!r} is missing fields: {missing}")
    return IngredientRow(
        catalogue_no=fields["序号"].strip(),
        zh_name=fields["中文名称"].strip(),
        inci_name=fields["INCI名称/英文名称"].strip(),
        rinse_off_cell=fields["淋洗类产品最高历史使用量（%）"].strip(),
        leave_on_cell=fields["驻留类产品最高历史使用量（%）"].strip(),
        remark=fields.get("备注", "").strip(),
        logical_id=record["logical_id"],
        source_url=record.get("source_url", ""),
        content_hash=content_hash,
        doc_id=doc_id,
    )


def load_catalogue_rows(corpus_dir: str | Path) -> list[IngredientRow]:
    """Load and parse every ingredient row of the approved catalogue."""
    corpus_dir = Path(corpus_dir)
    manifest = json.loads((corpus_dir / "manifest.json").read_text(encoding="utf-8"))
    by_logical_id = {doc["logical_id"]: doc for doc in manifest.get("documents", [])}
    rows: list[IngredientRow] = []
    source_path = corpus_dir / "sources" / "used_ingredients_2021.jsonl"
    for line in source_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        if record.get("record_type") != "ingredient_row":
            continue
        doc = by_logical_id.get(record["logical_id"])
        if doc is None:
            raise RuleCatalogError(f"ingredient row {record['logical_id']!r} is not in the corpus manifest")
        rows.append(
            parse_ingredient_row(
                record,
                content_hash=doc["text_sha256"],
                doc_id=doc["doc_id"],
            )
        )
    return rows


def _numeric_fraction(cell: str) -> Decimal | None:
    """Convert a catalogue cell into a fraction, or ``None`` when it has no value."""
    if cell == NOT_APPLICABLE_CELL or cell == NOT_PROVIDED_CELL:
        return None
    if not _NUMERIC_RE.match(cell):
        raise RuleCatalogError(f"catalogue cell {cell!r} is not a recognised value")
    try:
        return to_fraction(Decimal(cell), "%")
    except InvalidOperation as exc:  # pragma: no cover - guarded by the regex
        raise RuleCatalogError(f"catalogue cell {cell!r} is not an exact decimal") from exc


def derive_max_concentration_rules(
    corpus_dir: str | Path,
    *,
    ingredient_id_factory,
) -> list[RuleDefinition]:
    """Derive the catalogue's concentration rules, one per ingredient and category.

    ``ingredient_id_factory`` receives the catalogue number and returns the
    graph's ingredient id. It is injected so this module does not depend on
    the knowledge-graph package.
    """
    rows = load_catalogue_rows(corpus_dir)
    approval = SOURCE_APPROVALS["used_ingredients_2021.jsonl"]
    review_ref = approval.review_ref()

    rules: list[RuleDefinition] = []
    for row in rows:
        graph_ingredient_id = ingredient_id_factory(row.catalogue_no)
        for category, cell, label in (
            (RINSE_OFF, row.rinse_off_cell, "淋洗类产品"),
            (LEAVE_ON, row.leave_on_cell, "驻留类产品"),
        ):
            fraction = _numeric_fraction(cell)
            if fraction is None:
                # "/" and "未提供" are different states and neither becomes a limit.
                continue
            notes = (
                f"数值来源为 2021 年版《已使用化妆品原料目录》的'{label}最高历史使用量（%）'字段。"
                "该字段是安全评估报告（简化版）的证据类型之一，不是现行法定限量，"
                "且已于 2025-06-23 由 NMPA 公告 2025年第61号从目录中删除。"
            )
            if row.remark.startswith("按照《化妆品安全技术规范》要求使用"):
                notes += (
                    "该行的备注为'按照《化妆品安全技术规范》要求使用'，"
                    "即该原料的使用需另行遵循《化妆品安全技术规范》，"
                    "本条历史数值不得替代该规范的要求。"
                )
            rules.append(
                RuleDefinition(
                    rule_id=f"rule:nmpa-used-2021:{row.catalogue_no}:{category}",
                    title=(f"{row.zh_name}（{row.inci_name}）{label}最高历史使用量"),
                    kind="MAX_CONCENTRATION",
                    authority_level=AuthorityLevel.HISTORICAL_REFERENCE,
                    regulation_version=CATALOGUE_REGULATION_VERSION,
                    effective_from=CATALOGUE_EFFECTIVE_FROM,
                    effective_to=CATALOGUE_FIELD_REMOVED_ON,
                    effective_to_basis=CATALOGUE_FIELD_REMOVED_BASIS,
                    ingredient_ids=(graph_ingredient_id,),
                    market_codes=(CATALOGUE_MARKET,),
                    category_ids=(category,),
                    max_concentration=fraction,
                    unit="%",
                    clause_refs=(
                        f"{row.logical_id}#{label}最高历史使用量（%）",
                        "regulation:guoling-727#第十五条",
                    ),
                    review_status="REVIEWED",
                    review_basis=ReviewBasis.SOURCE_APPROVAL,
                    review_ref=review_ref,
                    source_id=row.logical_id,
                    provenance=row.source_url,
                    notes=notes,
                )
            )

    # Prohibition rows: the catalogue records the ingredient as a banned
    # component of 《化妆品安全技术规范》. The operative text of that
    # technical specification is not part of this corpus, so the rule records
    # the catalogue's factual designation rather than reproducing a
    # prohibition the repository does not hold.
    for row in rows:
        if "禁用组分" not in row.remark:
            continue
        graph_ingredient_id = ingredient_id_factory(row.catalogue_no)
        rules.append(
            RuleDefinition(
                rule_id=f"rule:nmpa-used-2021:{row.catalogue_no}:BANNED",
                title=f"{row.zh_name}（{row.inci_name}）被目录标注为《化妆品安全技术规范》禁用组分",
                kind="BANNED",
                authority_level=AuthorityLevel.HISTORICAL_REFERENCE,
                regulation_version=CATALOGUE_REGULATION_VERSION,
                effective_from=CATALOGUE_EFFECTIVE_FROM,
                effective_to=CATALOGUE_FIELD_REMOVED_ON,
                effective_to_basis=CATALOGUE_FIELD_REMOVED_BASIS,
                ingredient_ids=(graph_ingredient_id,),
                market_codes=(CATALOGUE_MARKET,),
                category_ids=(RINSE_OFF, LEAVE_ON),
                clause_refs=(
                    f"{row.logical_id}#备注",
                    "regulation:guoling-727#第十五条",
                ),
                review_status="REVIEWED",
                review_basis=ReviewBasis.SOURCE_APPROVAL,
                review_ref=review_ref,
                source_id=row.logical_id,
                provenance=row.source_url,
                notes=(
                    "本条记录的是 2021 年版目录备注字段对《化妆品安全技术规范》禁用组分的"
                    "事实性标注。《化妆品安全技术规范》本身不在本仓库语料内，"
                    "因此本条不得被表述为现行法律禁令的完整复述。"
                ),
            )
        )
    return rules


def load_rule_set(path: str | Path) -> list[RuleDefinition]:
    """Load a hand-authored rule file.

    The file format is documented in ``rules/versions/``. A rule without an
    explicit ``review_status`` is loaded as ``DRAFT_UNVERIFIED`` — the loader
    never promotes a rule to reviewed on its own.
    """
    path = Path(path)
    if not path.is_file():
        raise RuleCatalogError(f"rule file not found: {path}")
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise RuleCatalogError(f"rule file {path} is not valid YAML: {exc}") from exc
    if not isinstance(document, dict) or document.get("schema") != "cosmetics-rule-set/1":
        raise RuleCatalogError("rule file must declare schema 'cosmetics-rule-set/1'")
    raw_rules = document.get("rules", []) or []
    if not isinstance(raw_rules, list):
        raise RuleCatalogError("'rules' must be a list")

    rules: list[RuleDefinition] = []
    for raw in raw_rules:
        rules.append(_rule_from_mapping(raw))
    return rules


def _rule_from_mapping(raw: Any) -> RuleDefinition:
    if not isinstance(raw, dict):
        raise RuleCatalogError("each rule must be a mapping")
    for key in ("rule_id", "title", "kind", "regulation_version"):
        if not raw.get(key):
            raise RuleCatalogError(f"rule is missing required key {key!r}")

    def _date(value: Any) -> date | None:
        if value in (None, ""):
            return None
        if isinstance(value, date):
            return value
        return date.fromisoformat(str(value))

    max_concentration: Decimal | None = None
    limit_raw = raw.get("max_concentration")
    if limit_raw is not None:
        unit = raw.get("unit", "%")
        max_concentration = to_fraction(str(limit_raw), unit)

    return RuleDefinition(
        rule_id=str(raw["rule_id"]),
        title=str(raw["title"]),
        kind=str(raw["kind"]),
        authority_level=AuthorityLevel(raw.get("authority_level", "HISTORICAL_REFERENCE")),
        regulation_version=str(raw["regulation_version"]),
        effective_from=_date(raw.get("effective_from")),
        effective_to=_date(raw.get("effective_to")),
        ingredient_ids=tuple(raw.get("ingredient_ids", ()) or ()),
        market_codes=tuple(raw.get("market_codes", ()) or ()),
        category_ids=tuple(raw.get("category_ids", ()) or ()),
        max_concentration=max_concentration,
        unit=str(raw.get("unit", "%")),
        clause_refs=tuple(raw.get("clause_refs", ()) or ()),
        review_status=str(raw.get("review_status", "DRAFT_UNVERIFIED")),
        review_basis=ReviewBasis(raw["review_basis"]) if raw.get("review_basis") else None,
        review_ref=raw.get("review_ref"),
        source_id=raw.get("source_id"),
        provenance=raw.get("provenance"),
        effective_to_basis=raw.get("effective_to_basis"),
        notes=str(raw.get("notes", "")),
    )


def ruleset_fingerprint(rules: Sequence[RuleDefinition]) -> str:
    """Stable SHA-256 over the rule set content."""
    payload = [
        {
            "rule_id": rule.rule_id,
            "kind": rule.kind,
            "authority_level": rule.authority_level.value,
            "regulation_version": rule.regulation_version,
            "effective_from": rule.effective_from.isoformat() if rule.effective_from else None,
            "effective_to": rule.effective_to.isoformat() if rule.effective_to else None,
            "ingredients": list(rule.ingredient_ids),
            "markets": list(rule.market_codes),
            "categories": list(rule.category_ids),
            "max_concentration": str(rule.max_concentration) if rule.max_concentration else None,
            "review_status": rule.review_status,
            "review_ref": rule.review_ref,
        }
        for rule in sorted(rules, key=lambda item: item.rule_id)
    ]
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def pending_rules(rules: Iterable[RuleDefinition]) -> list[RuleDefinition]:
    return [rule for rule in rules if rule.review_status != "REVIEWED"]
