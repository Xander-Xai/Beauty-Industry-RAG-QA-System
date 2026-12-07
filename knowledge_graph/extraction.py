"""Deterministic extraction of graph facts from the approved corpus.

Every extractor here is a pure function of the corpus bytes. Nothing in this
module calls a language model, and nothing is inferred beyond what the source
record literally states.

The pipeline mirrors the order the ingestion contract requires:

    parse -> extract -> disambiguate -> validate -> provenance -> review

Extraction is separated from disambiguation (:mod:`knowledge_graph.disambiguation`)
and from ontology validation (:mod:`ontology.validator`) so that each step can
be tested on its own and so that a rejected fact never reaches the store.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from knowledge_graph.models import (
    GraphEntity,
    GraphRelation,
    category_id,
    clause_id,
    ingredient_id,
    market_id,
    regulation_id,
)
from rules.catalog import (
    CATALOGUE_MARKET,
    LEAVE_ON,
    NOT_APPLICABLE_CELL,
    NOT_PROVIDED_CELL,
    RINSE_OFF,
    parse_ingredient_row,
)
from rules.units import to_fraction

_NUMERIC_RE = re.compile(r"^\d+(?:\.\d+)?$")
_FIELD_RE = re.compile(r"^(.+?)：(.+)$", flags=re.M)

#: Permission masks assigned to corpus-derived entities and relations.
#:
#: The corpus is a public official document, so its mask is 0/0 — the same
#: "public" mask the offline ingestion assigns to ``**/公开/**``. The mask is
#: carried explicitly rather than left implicit so that the graph and the
#: vector/full-text indexes agree on who may see a record.
PUBLIC_ROLE_MASK = 0
PUBLIC_DEPT_MASK = 0

#: Canonical slug for the State Council regulation.
REGULATION_727_SLUG = "guoling-727"
#: Canonical slug for the 2021 used-ingredient catalogue.
CATALOGUE_SLUG = "nmpa-2021-62"

EXTRACTION_METHOD_DETERMINISTIC = "DETERMINISTIC_PARSE"

#: Facts derived mechanically from a byte-approved source inherit that
#: source's approval; they are not independently rule-reviewed.
REVIEW_STATUS_REVIEWED = "REVIEWED"


@dataclass(frozen=True)
class CorpusBundle:
    """The approved corpus, loaded once."""

    root: Path
    manifest: dict[str, Any]
    documents: list[dict[str, Any]]
    chunks: list[dict[str, Any]]
    sources: dict[str, list[dict[str, Any]]]

    @property
    def corpus_version(self) -> str:
        return str(self.manifest.get("corpus_version", ""))

    @property
    def data_class(self) -> str:
        return str(self.manifest.get("data_class", "PUBLIC_OFFICIAL_DOCUMENT"))

    @property
    def known_clause_ids(self) -> set[str]:
        """Every clause id the corpus actually contains."""
        ids: set[str] = set()
        for spec in REGULATION_SPECS:
            for record in self.sources.get(spec.source_file, []):
                if record.get("record_type") in ("article", "notice", "front_matter"):
                    ordinal = _clause_ordinal(record.get("locator", ""), record["logical_id"])
                    ids.add(clause_id(spec.slug, ordinal))
        return ids


def load_corpus(corpus_dir: str | Path) -> CorpusBundle:
    """Load the approved corpus manifest, chunks and source records."""
    root = Path(corpus_dir)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    documents = list(manifest.get("documents", []))
    chunks: list[dict[str, Any]] = []
    chunks_path = root / "chunks.jsonl"
    if chunks_path.is_file():
        for line in chunks_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                chunks.append(json.loads(line))

    sources: dict[str, list[dict[str, Any]]] = {}
    source_dir = root / "sources"
    if source_dir.is_dir():
        for path in sorted(source_dir.glob("*.jsonl")):
            records = []
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    records.append(json.loads(line))
            sources[path.name] = records
    return CorpusBundle(
        root=root,
        manifest=manifest,
        documents=documents,
        chunks=chunks,
        sources=sources,
    )


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _envelope(
    *,
    source_id: str,
    doc_id: str,
    chunk_id: str | None,
    content_hash: str,
    provenance: str,
    ontology_version: str,
    graph_version: str,
    doc_version_epoch: str,
    confidence: str = "1",
    review_status: str = REVIEW_STATUS_REVIEWED,
    extraction_method: str = EXTRACTION_METHOD_DETERMINISTIC,
) -> dict[str, Any]:
    return {
        "source_id": source_id,
        "doc_id": doc_id,
        "chunk_id": chunk_id,
        "content_hash": content_hash,
        "provenance": provenance,
        "extraction_method": extraction_method,
        "confidence": confidence,
        "review_status": review_status,
        "ontology_version": ontology_version,
        "graph_version": graph_version,
        "doc_version_epoch": doc_version_epoch,
        "role_mask": PUBLIC_ROLE_MASK,
        "dept_mask": PUBLIC_DEPT_MASK,
    }


# ── documents and chunks ────────────────────────────────────────────────


def extract_documents(
    bundle: CorpusBundle,
    *,
    ontology_version: str,
    graph_version: str,
) -> list[GraphEntity]:
    """One ``Document`` node per logical document in the corpus manifest."""
    entities: list[GraphEntity] = []
    for doc in bundle.documents:
        entities.append(
            GraphEntity(
                entity_id=doc["doc_id"],
                entity_type="Document",
                properties={
                    **_envelope(
                        source_id=doc["logical_id"],
                        doc_id=doc["doc_id"],
                        chunk_id=None,
                        content_hash=doc.get("content_hash") or doc.get("text_sha256"),
                        provenance=doc.get("source_url", ""),
                        ontology_version=ontology_version,
                        graph_version=graph_version,
                        doc_version_epoch=bundle.corpus_version,
                    ),
                    "document_title": doc.get("source_document", "") or doc["logical_id"],
                    "source_url": doc.get("source_url", ""),
                    "data_class": bundle.data_class,
                    "corpus_version": bundle.corpus_version,
                },
            )
        )
    return entities


def extract_document_chunks(
    bundle: CorpusBundle,
    *,
    ontology_version: str,
    graph_version: str,
) -> list[GraphEntity]:
    """One ``DocumentChunk`` node per chunk."""
    entities: list[GraphEntity] = []
    for chunk in bundle.chunks:
        entities.append(
            GraphEntity(
                entity_id=chunk["chunk_id"],
                entity_type="DocumentChunk",
                properties={
                    **_envelope(
                        source_id=chunk.get("source_id", chunk.get("logical_id", "")),
                        doc_id=chunk["doc_id"],
                        chunk_id=chunk["chunk_id"],
                        content_hash=chunk["content_hash"],
                        provenance=chunk.get("source_url", ""),
                        ontology_version=ontology_version,
                        graph_version=graph_version,
                        doc_version_epoch=bundle.corpus_version,
                    ),
                    "chunk_index": chunk.get("chunk_index", 0),
                    "corpus_version": bundle.corpus_version,
                    "text": chunk.get("text", ""),
                },
            )
        )
    return entities


def document_chunk_edges(
    bundle: CorpusBundle,
    *,
    ontology_version: str,
    graph_version: str,
) -> list[GraphRelation]:
    """``HAS_CHUNK`` edges from each document to its chunks."""
    by_doc: dict[str, list[str]] = {}
    for chunk in bundle.chunks:
        by_doc.setdefault(chunk["doc_id"], []).append(chunk["chunk_id"])
    by_chunk = {chunk["chunk_id"]: chunk for chunk in bundle.chunks}

    edges: list[GraphRelation] = []
    for doc in bundle.documents:
        for chunk_id in by_doc.get(doc["doc_id"], []):
            chunk = by_chunk[chunk_id]
            edges.append(
                GraphRelation(
                    relation_id=f"rel:HAS_CHUNK:{doc['doc_id']}:{chunk_id}",
                    relation_type="HAS_CHUNK",
                    subject_id=doc["doc_id"],
                    object_id=chunk_id,
                    subject_type="Document",
                    object_type="DocumentChunk",
                    properties={
                        **_envelope(
                            source_id=doc["logical_id"],
                            doc_id=doc["doc_id"],
                            chunk_id=chunk_id,
                            content_hash=chunk["content_hash"],
                            provenance=doc.get("source_url", ""),
                            ontology_version=ontology_version,
                            graph_version=graph_version,
                            doc_version_epoch=bundle.corpus_version,
                        ),
                        "relation_id": f"rel:HAS_CHUNK:{doc['doc_id']}:{chunk_id}",
                    },
                )
            )
    return edges


# ── regulations and clauses ─────────────────────────────────────────────


@dataclass(frozen=True)
class RegulationSpec:
    """Static description of one regulation file in the corpus."""

    slug: str
    name: str
    document_number: str
    issuer: str
    published_date: str | None
    effective_date: str | None
    source_url: str
    source_file: str


REGULATION_SPECS: tuple[RegulationSpec, ...] = (
    RegulationSpec(
        slug=REGULATION_727_SLUG,
        name="化妆品监督管理条例",
        document_number="国务院令第727号",
        issuer="中华人民共和国国务院",
        published_date="2020-06-16",
        effective_date="2021-01-01",
        source_url="https://www.gov.cn/zhengce/zhengceku/2020-06/29/content_5522593.htm",
        source_file="regulation_727.jsonl",
    ),
    RegulationSpec(
        slug=CATALOGUE_SLUG,
        name="已使用化妆品原料目录（2021年版）",
        document_number="国家药监局公告2021年第62号",
        issuer="国家药品监督管理局",
        published_date="2021-04-27",
        effective_date="2021-05-01",
        source_url=("https://www.nmpa.gov.cn/xxgk/ggtg/qtggtg/20210430171722172.html"),
        source_file="used_ingredients_2021.jsonl",
    ),
)


def extract_regulations(
    bundle: CorpusBundle,
    *,
    ontology_version: str,
    graph_version: str,
) -> list[GraphEntity]:
    """One ``Regulation`` node per regulation file."""
    entities: list[GraphEntity] = []
    for spec in REGULATION_SPECS:
        front = _front_matter_record(bundle, spec.source_file)
        content_hash = _sha256_text(front["text"]) if front else _sha256_text(spec.name)
        doc_id = _front_matter_doc_id(bundle, spec.source_file)
        properties: dict[str, Any] = {
            **_envelope(
                source_id=f"{spec.slug}/front-matter",
                doc_id=doc_id,
                chunk_id=None,
                content_hash=content_hash,
                provenance=spec.source_url,
                ontology_version=ontology_version,
                graph_version=graph_version,
                doc_version_epoch=bundle.corpus_version,
            ),
            "regulation_id": regulation_id(spec.slug),
            "regulation_name": spec.name,
            "document_number": spec.document_number,
            "issuer": spec.issuer,
            "source_url": spec.source_url,
        }
        if spec.published_date:
            properties["published_date"] = spec.published_date
        if spec.effective_date:
            properties["effective_date"] = spec.effective_date
        entities.append(
            GraphEntity(entity_id=regulation_id(spec.slug), entity_type="Regulation", properties=properties)
        )
    return entities


def _front_matter_record(bundle: CorpusBundle, source_file: str) -> dict[str, Any] | None:
    records = bundle.sources.get(source_file, [])
    for record in records:
        if record.get("record_type") in ("front_matter", "notice"):
            return record
    return None


def _front_matter_doc_id(bundle: CorpusBundle, source_file: str) -> str:
    """The document id of a regulation file's front matter.

    Entities that are not themselves a chunk — the regulation file, its market
    and its product categories — still need a ``doc_id`` so that the
    provenance envelope is complete. The front matter is the document that
    carries them.
    """
    by_logical_id = {doc["logical_id"]: doc for doc in bundle.documents}
    record = _front_matter_record(bundle, source_file)
    if record is None:
        return ""
    doc = by_logical_id.get(record["logical_id"])
    return doc["doc_id"] if doc else ""


def _clause_ordinal(locator: str, logical_id: str) -> str:
    """A stable, ASCII-safe ordinal for a clause."""
    match = re.search(r"article-(\d+)", logical_id)
    if match:
        return match.group(1)
    match = re.search(r"row-(\d+)", logical_id)
    if match:
        return match.group(1)
    return re.sub(r"[^a-zA-Z0-9]+", "-", locator).strip("-").lower() or "clause"


def extract_regulation_clauses(
    bundle: CorpusBundle,
    *,
    ontology_version: str,
    graph_version: str,
) -> list[GraphEntity]:
    """One ``RegulationClause`` node per article / section of a regulation."""
    by_logical_id = {doc["logical_id"]: doc for doc in bundle.documents}
    entities: list[GraphEntity] = []
    for spec in REGULATION_SPECS:
        for record in bundle.sources.get(spec.source_file, []):
            record_type = record.get("record_type")
            if record_type not in ("article", "notice", "front_matter"):
                continue
            logical_id = record["logical_id"]
            doc = by_logical_id.get(logical_id)
            if doc is None:
                continue
            ordinal = _clause_ordinal(record.get("locator", ""), logical_id)
            properties: dict[str, Any] = {
                **_envelope(
                    source_id=logical_id,
                    doc_id=doc["doc_id"],
                    chunk_id=None,
                    content_hash=doc.get("content_hash") or doc.get("text_sha256"),
                    provenance=record.get("source_url", spec.source_url),
                    ontology_version=ontology_version,
                    graph_version=graph_version,
                    doc_version_epoch=bundle.corpus_version,
                ),
                "clause_id": clause_id(spec.slug, ordinal),
                "clause_number": record.get("locator", ""),
                "locator": record.get("locator", ""),
                "text": record.get("text", ""),
            }
            entities.append(
                GraphEntity(
                    entity_id=clause_id(spec.slug, ordinal),
                    entity_type="RegulationClause",
                    properties=properties,
                )
            )
    return entities


def clause_belongs_to_edges(
    bundle: CorpusBundle,
    *,
    ontology_version: str,
    graph_version: str,
) -> list[GraphRelation]:
    """``BELONGS_TO`` edges from each clause to its regulation."""
    by_logical_id = {doc["logical_id"]: doc for doc in bundle.documents}
    edges: list[GraphRelation] = []
    for spec in REGULATION_SPECS:
        for record in bundle.sources.get(spec.source_file, []):
            if record.get("record_type") not in ("article", "notice", "front_matter"):
                continue
            logical_id = record["logical_id"]
            doc = by_logical_id.get(logical_id)
            if doc is None:
                continue
            ordinal = _clause_ordinal(record.get("locator", ""), logical_id)
            subject = clause_id(spec.slug, ordinal)
            edges.append(
                GraphRelation(
                    relation_id=f"rel:BELONGS_TO:{subject}",
                    relation_type="BELONGS_TO",
                    subject_id=subject,
                    object_id=regulation_id(spec.slug),
                    subject_type="RegulationClause",
                    object_type="Regulation",
                    properties={
                        **_envelope(
                            source_id=logical_id,
                            doc_id=doc["doc_id"],
                            chunk_id=None,
                            content_hash=doc.get("content_hash") or doc.get("text_sha256"),
                            provenance=record.get("source_url", spec.source_url),
                            ontology_version=ontology_version,
                            graph_version=graph_version,
                            doc_version_epoch=bundle.corpus_version,
                        ),
                        "relation_id": f"rel:BELONGS_TO:{subject}",
                    },
                )
            )
    return edges


def clause_supported_by_edges(
    bundle: CorpusBundle,
    *,
    ontology_version: str,
    graph_version: str,
) -> list[GraphRelation]:
    """``SUPPORTED_BY`` edges from each clause to the chunk that carries it."""
    by_logical_id = {doc["logical_id"]: doc for doc in bundle.documents}
    chunk_by_doc: dict[str, str] = {}
    for chunk in bundle.chunks:
        chunk_by_doc.setdefault(chunk["doc_id"], chunk["chunk_id"])

    edges: list[GraphRelation] = []
    for spec in REGULATION_SPECS:
        for record in bundle.sources.get(spec.source_file, []):
            if record.get("record_type") not in ("article", "notice", "front_matter"):
                continue
            logical_id = record["logical_id"]
            doc = by_logical_id.get(logical_id)
            if doc is None:
                continue
            chunk_id = chunk_by_doc.get(doc["doc_id"])
            if not chunk_id:
                continue
            ordinal = _clause_ordinal(record.get("locator", ""), logical_id)
            subject = clause_id(spec.slug, ordinal)
            edges.append(
                GraphRelation(
                    relation_id=f"rel:SUPPORTED_BY:{subject}",
                    relation_type="SUPPORTED_BY",
                    subject_id=subject,
                    object_id=chunk_id,
                    subject_type="RegulationClause",
                    object_type="DocumentChunk",
                    properties={
                        **_envelope(
                            source_id=logical_id,
                            doc_id=doc["doc_id"],
                            chunk_id=chunk_id,
                            content_hash=doc.get("content_hash") or doc.get("text_sha256"),
                            provenance=record.get("source_url", spec.source_url),
                            ontology_version=ontology_version,
                            graph_version=graph_version,
                            doc_version_epoch=bundle.corpus_version,
                        ),
                        "relation_id": f"rel:SUPPORTED_BY:{subject}",
                    },
                )
            )
    return edges


# ── ingredients, markets, categories ────────────────────────────────────


def extract_ingredients(
    bundle: CorpusBundle,
    *,
    ontology_version: str,
    graph_version: str,
) -> list[GraphEntity]:
    """One ``Ingredient`` node per catalogue row."""
    by_logical_id = {doc["logical_id"]: doc for doc in bundle.documents}
    entities: list[GraphEntity] = []
    for record in bundle.sources.get("used_ingredients_2021.jsonl", []):
        if record.get("record_type") != "ingredient_row":
            continue
        logical_id = record["logical_id"]
        doc = by_logical_id.get(logical_id)
        if doc is None:
            continue
        row = parse_ingredient_row(
            record, content_hash=doc.get("content_hash") or doc.get("text_sha256"), doc_id=doc["doc_id"]
        )
        properties: dict[str, Any] = {
            **_envelope(
                source_id=logical_id,
                doc_id=doc["doc_id"],
                chunk_id=None,
                content_hash=doc.get("content_hash") or doc.get("text_sha256"),
                provenance=record.get("source_url", ""),
                ontology_version=ontology_version,
                graph_version=graph_version,
                doc_version_epoch=bundle.corpus_version,
            ),
            "ingredient_id": ingredient_id(row.catalogue_no),
            "zh_name": row.zh_name,
            "catalogue_no": row.catalogue_no,
        }
        if row.inci_name:
            properties["inci_name"] = row.inci_name
        # A missing cell is stored as absent, never as 0 and never as "no limit".
        rinse = _cell_fraction(row.rinse_off_cell)
        if rinse is not None:
            properties["max_rinse_off_percent"] = rinse
        leave = _cell_fraction(row.leave_on_cell)
        if leave is not None:
            properties["max_leave_on_percent"] = leave
        entities.append(
            GraphEntity(
                entity_id=ingredient_id(row.catalogue_no),
                entity_type="Ingredient",
                properties=properties,
            )
        )
    return entities


def _cell_fraction(cell: str) -> str | None:
    """Convert a catalogue concentration cell into a percentage string.

    ``"/"`` (not applicable) and ``"未提供"`` (published without a value) both
    yield ``None``: neither is a limit, and neither may be stored as zero.
    """
    if cell in (NOT_APPLICABLE_CELL, NOT_PROVIDED_CELL):
        return None
    if not _NUMERIC_RE.match(cell):
        return None
    percent = to_fraction(Decimal(cell), "%") * Decimal(100)
    return str(percent.normalize())


def extract_markets(
    bundle: CorpusBundle,
    *,
    ontology_version: str,
    graph_version: str,
) -> list[GraphEntity]:
    """The market covered by the catalogue."""
    spec = next(item for item in REGULATION_SPECS if item.slug == CATALOGUE_SLUG)
    return [
        GraphEntity(
            entity_id=market_id(CATALOGUE_MARKET),
            entity_type="Market",
            properties={
                **_envelope(
                    source_id=f"{CATALOGUE_SLUG}/market",
                    doc_id=_front_matter_doc_id(bundle, "used_ingredients_2021.jsonl"),
                    chunk_id=None,
                    content_hash=_sha256_text(CATALOGUE_MARKET),
                    provenance=spec.source_url,
                    ontology_version=ontology_version,
                    graph_version=graph_version,
                    doc_version_epoch=bundle.corpus_version,
                ),
                "market_id": market_id(CATALOGUE_MARKET),
                "market_code": CATALOGUE_MARKET,
                "market_name": "中国境内",
                "region": "CN",
            },
        )
    ]


def extract_product_categories(
    bundle: CorpusBundle,
    *,
    ontology_version: str,
    graph_version: str,
) -> list[GraphEntity]:
    """The two product categories the catalogue's concentration columns refer to."""
    spec = next(item for item in REGULATION_SPECS if item.slug == CATALOGUE_SLUG)
    categories = (
        (RINSE_OFF, "淋洗类产品"),
        (LEAVE_ON, "驻留类产品"),
    )
    return [
        GraphEntity(
            entity_id=category_id(kind),
            entity_type="ProductCategory",
            properties={
                **_envelope(
                    source_id=f"{CATALOGUE_SLUG}/category/{kind}",
                    doc_id=_front_matter_doc_id(bundle, "used_ingredients_2021.jsonl"),
                    chunk_id=None,
                    content_hash=_sha256_text(kind),
                    provenance=spec.source_url,
                    ontology_version=ontology_version,
                    graph_version=graph_version,
                    doc_version_epoch=bundle.corpus_version,
                ),
                "category_id": category_id(kind),
                "category_name": label,
                "category_kind": kind,
            },
        )
        for kind, label in categories
    ]


def ingredient_regulated_by_edges(
    bundle: CorpusBundle,
    *,
    ontology_version: str,
    graph_version: str,
) -> list[GraphRelation]:
    """``REGULATED_BY`` edges from catalogue ingredients to the catalogue."""
    by_logical_id = {doc["logical_id"]: doc for doc in bundle.documents}
    edges: list[GraphRelation] = []
    for record in bundle.sources.get("used_ingredients_2021.jsonl", []):
        if record.get("record_type") != "ingredient_row":
            continue
        logical_id = record["logical_id"]
        doc = by_logical_id.get(logical_id)
        if doc is None:
            continue
        row = parse_ingredient_row(
            record, content_hash=doc.get("content_hash") or doc.get("text_sha256"), doc_id=doc["doc_id"]
        )
        subject = ingredient_id(row.catalogue_no)
        edges.append(
            GraphRelation(
                relation_id=f"rel:REGULATED_BY:{subject}",
                relation_type="REGULATED_BY",
                subject_id=subject,
                object_id=regulation_id(CATALOGUE_SLUG),
                subject_type="Ingredient",
                object_type="Regulation",
                properties={
                    **_envelope(
                        source_id=logical_id,
                        doc_id=doc["doc_id"],
                        chunk_id=None,
                        content_hash=doc.get("content_hash") or doc.get("text_sha256"),
                        provenance=record.get("source_url", ""),
                        ontology_version=ontology_version,
                        graph_version=graph_version,
                        doc_version_epoch=bundle.corpus_version,
                    ),
                    "relation_id": f"rel:REGULATED_BY:{subject}",
                },
            )
        )
    return edges


# ── restriction rules ───────────────────────────────────────────────────


def extract_restriction_rules(
    bundle: CorpusBundle,
    rules: Sequence[Any],
    *,
    ontology_version: str,
    graph_version: str,
) -> list[GraphEntity]:
    """One ``RestrictionRule`` node per derived rule."""
    from rules.catalog import SOURCE_APPROVALS  # local import keeps the module import-light

    approval = SOURCE_APPROVALS["used_ingredients_2021.jsonl"]
    by_logical_id = {doc["logical_id"]: doc for doc in bundle.documents}
    entities: list[GraphEntity] = []
    for rule in rules:
        source_doc = by_logical_id.get(rule.source_id or "")
        content_hash = (
            (source_doc.get("content_hash") or source_doc.get("text_sha256"))
            if source_doc
            else _sha256_text(rule.rule_id)
        )
        doc_id = source_doc["doc_id"] if source_doc else ""
        properties: dict[str, Any] = {
            **_envelope(
                source_id=rule.source_id or "",
                doc_id=doc_id,
                chunk_id=None,
                content_hash=content_hash,
                provenance=rule.provenance or "",
                ontology_version=ontology_version,
                graph_version=graph_version,
                doc_version_epoch=bundle.corpus_version,
                review_status=rule.review_status,
            ),
            "rule_id": rule.rule_id,
            "rule_title": rule.title,
            "rule_kind": rule.kind,
            "authority_level": rule.authority_level.value,
            "effective_from": rule.effective_from.isoformat() if rule.effective_from else None,
            "effective_to": rule.effective_to.isoformat() if rule.effective_to else None,
            "market_code": rule.market_codes[0] if rule.market_codes else None,
            "review_ref": rule.review_ref or approval.review_ref(),
        }
        properties = {key: value for key, value in properties.items() if value is not None}
        if rule.max_concentration is not None:
            properties["max_concentration_percent"] = str((rule.max_concentration * Decimal(100)).normalize())
        if rule.category_ids:
            properties["applies_to_category"] = rule.category_ids[0]
        entities.append(
            GraphEntity(
                entity_id=rule.rule_id,
                entity_type="RestrictionRule",
                properties=properties,
            )
        )
    return entities


def restriction_rule_edges(
    bundle: CorpusBundle,
    rules: Sequence[Any],
    *,
    ontology_version: str,
    graph_version: str,
) -> list[GraphRelation]:
    """``APPLIES_TO`` and ``DERIVED_FROM`` edges for the derived rules."""
    by_logical_id = {doc["logical_id"]: doc for doc in bundle.documents}
    edges: list[GraphRelation] = []
    for rule in rules:
        source_doc = by_logical_id.get(rule.source_id or "")
        content_hash = (
            (source_doc.get("content_hash") or source_doc.get("text_sha256"))
            if source_doc
            else _sha256_text(rule.rule_id)
        )
        doc_id = source_doc["doc_id"] if source_doc else ""
        base_props = {
            **_envelope(
                source_id=rule.source_id or "",
                doc_id=doc_id,
                chunk_id=None,
                content_hash=content_hash,
                provenance=rule.provenance or "",
                ontology_version=ontology_version,
                graph_version=graph_version,
                doc_version_epoch=bundle.corpus_version,
                review_status=rule.review_status,
            )
        }
        for ingredient in rule.ingredient_ids:
            edges.append(
                GraphRelation(
                    relation_id=f"rel:APPLIES_TO:ingredient:{rule.rule_id}:{ingredient}",
                    relation_type="APPLIES_TO",
                    subject_id=rule.rule_id,
                    object_id=ingredient,
                    subject_type="RestrictionRule",
                    object_type="Ingredient",
                    properties={**base_props, "relation_id": f"rel:APPLIES_TO:ingredient:{rule.rule_id}:{ingredient}"},
                )
            )
        for category in rule.category_ids:
            edges.append(
                GraphRelation(
                    relation_id=f"rel:APPLIES_TO:category:{rule.rule_id}:{category}",
                    relation_type="APPLIES_TO",
                    subject_id=rule.rule_id,
                    object_id=category_id(category),
                    subject_type="RestrictionRule",
                    object_type="ProductCategory",
                    properties={**base_props, "relation_id": f"rel:APPLIES_TO:category:{rule.rule_id}:{category}"},
                )
            )
        for market in rule.market_codes:
            edges.append(
                GraphRelation(
                    relation_id=f"rel:APPLIES_TO:market:{rule.rule_id}:{market}",
                    relation_type="APPLIES_TO",
                    subject_id=rule.rule_id,
                    object_id=market_id(market),
                    subject_type="RestrictionRule",
                    object_type="Market",
                    properties={**base_props, "relation_id": f"rel:APPLIES_TO:market:{rule.rule_id}:{market}"},
                )
            )
        known_clause_ids = getattr(bundle, "known_clause_ids", None)
        for clause_ref in rule.clause_refs:
            target = _clause_ref_target(clause_ref, known_clause_ids)
            if target is None:
                continue
            edges.append(
                GraphRelation(
                    relation_id=f"rel:DERIVED_FROM:{rule.rule_id}:{target}",
                    relation_type="DERIVED_FROM",
                    subject_id=rule.rule_id,
                    object_id=target,
                    subject_type="RestrictionRule",
                    object_type="RegulationClause",
                    properties={**base_props, "relation_id": f"rel:DERIVED_FROM:{rule.rule_id}:{target}"},
                )
            )
    return edges


def _clause_ref_target(clause_ref: str, known_clause_ids: set[str] | None = None) -> str | None:
    """Resolve a clause reference to a clause id.

    Two shapes appear in the rule set: a corpus ``logical_id`` and the
    regulation-scoped form ``regulation:<slug>#<locator>``. A reference that
    cannot be resolved to a clause that actually exists yields ``None`` —
    the graph never points at a clause that is not there.
    """
    if "#" not in clause_ref:
        return None
    head, locator = clause_ref.split("#", 1)
    if not head.startswith("regulation:"):
        return None
    slug = head.split(":", 1)[1]
    match = re.search(r"第([一二三四五六七八九十百零〇\d]+)条", locator)
    if not match:
        return None
    number = chinese_numeral_to_int(match.group(1))
    if number is None:
        return None
    target = clause_id(slug, f"{number:03d}")
    if known_clause_ids is not None and target not in known_clause_ids:
        return None
    return target


_CHINESE_DIGITS = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}


def chinese_numeral_to_int(text: str) -> int | None:
    """Convert a Chinese numeral such as ``十五`` into an integer.

    Handles the forms the regulation actually uses: single digits, ``十``,
    ``十X``, ``X十`` and ``X十Y``.
    """
    if not text:
        return None
    if text.isdigit():
        return int(text)
    total = 0
    section = 0
    pending = 0
    for char in text:
        if char in _CHINESE_DIGITS:
            pending = _CHINESE_DIGITS[char]
        elif char == "百":
            section += (pending or 1) * 100
            pending = 0
        elif char == "十":
            section += (pending or 1) * 10
            pending = 0
        else:
            return None
    total += section + pending
    return total or None


def build_graph(
    bundle: CorpusBundle,
    rules: Sequence[Any],
    *,
    ontology_version: str,
    graph_version: str,
) -> tuple[list[GraphEntity], list[GraphRelation]]:
    """Assemble the full entity and relation set for the corpus."""
    entities: list[GraphEntity] = []
    relations: list[GraphRelation] = []

    entities.extend(extract_documents(bundle, ontology_version=ontology_version, graph_version=graph_version))
    entities.extend(extract_document_chunks(bundle, ontology_version=ontology_version, graph_version=graph_version))
    entities.extend(extract_regulations(bundle, ontology_version=ontology_version, graph_version=graph_version))
    entities.extend(extract_regulation_clauses(bundle, ontology_version=ontology_version, graph_version=graph_version))
    entities.extend(extract_ingredients(bundle, ontology_version=ontology_version, graph_version=graph_version))
    entities.extend(extract_markets(bundle, ontology_version=ontology_version, graph_version=graph_version))
    entities.extend(extract_product_categories(bundle, ontology_version=ontology_version, graph_version=graph_version))
    entities.extend(
        extract_restriction_rules(bundle, rules, ontology_version=ontology_version, graph_version=graph_version)
    )

    relations.extend(document_chunk_edges(bundle, ontology_version=ontology_version, graph_version=graph_version))
    relations.extend(clause_belongs_to_edges(bundle, ontology_version=ontology_version, graph_version=graph_version))
    relations.extend(clause_supported_by_edges(bundle, ontology_version=ontology_version, graph_version=graph_version))
    relations.extend(
        ingredient_regulated_by_edges(bundle, ontology_version=ontology_version, graph_version=graph_version)
    )
    relations.extend(
        restriction_rule_edges(bundle, rules, ontology_version=ontology_version, graph_version=graph_version)
    )
    return entities, relations


def relation_key(relation: GraphRelation) -> tuple[str, str, str]:
    """Identity of a business fact, ignoring the source that asserted it."""
    return (relation.subject_id, relation.relation_type, relation.object_id)


def dedupe_relations(relations: Iterable[GraphRelation]) -> list[GraphRelation]:
    """Keep one edge per business fact.

    Two edges that assert the same ``(subject, predicate, object)`` triple
    from different sources are merged into one edge that carries the
    strongest provenance: the fact is stored once and the provenance list
    records every source that asserted it. A later, weaker source never
    overwrites a stronger one.
    """
    merged: dict[tuple[str, str, str], GraphRelation] = {}
    order: list[tuple[str, str, str]] = []
    for relation in relations:
        key = relation_key(relation)
        existing = merged.get(key)
        if existing is None:
            merged[key] = relation
            order.append(key)
            continue
        merged[key] = _merge_relation(existing, relation)
    return [merged[key] for key in order]


def _merge_relation(left: GraphRelation, right: GraphRelation) -> GraphRelation:
    """Merge two assertions of the same fact.

    The stronger review status wins, the stronger confidence wins, and the
    provenance of both is retained so that neither source is lost.
    """
    status_rank = {"REVIEWED": 2, "DRAFT_UNVERIFIED": 1, "REJECTED": 0}
    winner = left
    loser = right
    if status_rank.get(right.properties.get("review_status", ""), -1) > status_rank.get(
        left.properties.get("review_status", ""), -1
    ):
        winner, loser = right, left
    try:
        left_conf = Decimal(str(left.properties.get("confidence", "0")))
        right_conf = Decimal(str(right.properties.get("confidence", "0")))
    except Exception:  # pragma: no cover - defensive
        left_conf = right_conf = Decimal("0")
    if right_conf > left_conf:
        winner, loser = loser, winner

    properties = dict(winner.properties)
    provenance_values = [
        value
        for value in (
            winner.properties.get("provenance"),
            loser.properties.get("provenance"),
        )
        if value
    ]
    if len(provenance_values) > 1:
        properties["provenance"] = " | ".join(dict.fromkeys(provenance_values))
    source_values = [
        value
        for value in (
            winner.properties.get("source_id"),
            loser.properties.get("source_id"),
        )
        if value
    ]
    if len(source_values) > 1:
        properties["source_id"] = " | ".join(dict.fromkeys(source_values))
    return winner.model_copy(update={"properties": properties})


__all__ = [
    "CATALOGUE_SLUG",
    "EXTRACTION_METHOD_DETERMINISTIC",
    "PUBLIC_DEPT_MASK",
    "PUBLIC_ROLE_MASK",
    "REGULATION_727_SLUG",
    "REGULATION_SPECS",
    "RegulationSpec",
    "build_graph",
    "clause_belongs_to_edges",
    "clause_supported_by_edges",
    "dedupe_relations",
    "document_chunk_edges",
    "extract_document_chunks",
    "extract_documents",
    "extract_ingredients",
    "extract_markets",
    "extract_product_categories",
    "extract_regulation_clauses",
    "extract_regulations",
    "extract_restriction_rules",
    "ingredient_regulated_by_edges",
    "load_corpus",
    "relation_key",
    "restriction_rule_edges",
]
