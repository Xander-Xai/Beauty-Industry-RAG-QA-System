"""Offline knowledge-graph ingestion.

The pipeline follows the ingestion contract the rest of the repository uses:

    parse -> extract -> disambiguate -> validate -> provenance
          -> review gate -> write -> snapshot verify -> seal -> (human activate)

Two properties matter more than throughput here:

* **Nothing unreviewed reaches the online graph.** The retrieval filter also
  refuses unreviewed facts, so a defect in one place does not open a leak in
  the other.
* **Activation is a human step.** Sealing records a marker; switching the
  serving graph version is done by an operator, exactly like switching
  ``knowledge_version_epoch``.

Run it with::

    python -m offline.graph_ingestion --corpus ./corpus/real_v1 \
        --graph-version graph-real-v1 --write --seal
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from common.config import get_config_dict
from knowledge_graph.extraction import build_graph, dedupe_relations, load_corpus
from knowledge_graph.models import ingredient_id
from knowledge_graph.snapshot import (
    build_marker,
    check_epoch_consistency,
    detect_stale_facts,
    read_marker,
    verify_snapshot,
)
from knowledge_graph.store import Neo4jGraphStore, build_store_from_config
from ontology import load_current_ontology
from rules.catalog import derive_max_concentration_rules, ruleset_fingerprint

logger = logging.getLogger(__name__)

DEFAULT_CORPUS_DIR = "./corpus/real_v1"
DEFAULT_GRAPH_VERSION_PREFIX = "graph"


@dataclass
class IngestionResult:
    """What one ingestion run produced."""

    graph_version: str
    doc_version_epoch: str
    ontology_version: str
    node_count: int = 0
    relation_count: int = 0
    rule_count: int = 0
    ruleset_fingerprint: str = ""
    snapshot_ok: bool = False
    snapshot_errors: list[str] = field(default_factory=list)
    snapshot_warnings: list[str] = field(default_factory=list)
    content_hash: str = ""
    written: bool = False
    sealed: bool = False
    stale_relation_ids: list[str] = field(default_factory=list)
    epoch_consistent: bool = False
    epoch_errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "graph_version": self.graph_version,
            "doc_version_epoch": self.doc_version_epoch,
            "ontology_version": self.ontology_version,
            "node_count": self.node_count,
            "relation_count": self.relation_count,
            "rule_count": self.rule_count,
            "ruleset_fingerprint": self.ruleset_fingerprint,
            "snapshot_ok": self.snapshot_ok,
            "snapshot_errors": list(self.snapshot_errors),
            "snapshot_warnings": list(self.snapshot_warnings),
            "content_hash": self.content_hash,
            "written": self.written,
            "sealed": self.sealed,
            "stale_relation_count": len(self.stale_relation_ids),
            "epoch_consistent": self.epoch_consistent,
            "epoch_errors": list(self.epoch_errors),
        }


def build_graph_version(corpus_version: str, *, prefix: str = DEFAULT_GRAPH_VERSION_PREFIX) -> str:
    """A deterministic graph version derived from the corpus version."""
    return f"{prefix}-{corpus_version}"


def ingest(
    *,
    corpus_dir: str | Path = DEFAULT_CORPUS_DIR,
    graph_version: str | None = None,
    store: Neo4jGraphStore | None = None,
    write: bool = False,
    seal: bool = False,
    ontology_version: str | None = None,
    qdrant_epoch: str | None = None,
    elasticsearch_epoch: str | None = None,
) -> IngestionResult:
    """Build, verify and optionally write one graph snapshot."""
    config = get_config_dict()
    ontology = load_current_ontology()
    corpus = load_corpus(corpus_dir)
    version = graph_version or build_graph_version(corpus.corpus_version)

    rules = derive_max_concentration_rules(corpus_dir, ingredient_id_factory=ingredient_id)
    entities, relations = build_graph(
        corpus,
        rules,
        ontology_version=ontology.version,
        graph_version=version,
    )
    relations = dedupe_relations(relations)

    report = verify_snapshot(
        entities,
        relations,
        ontology,
        graph_version=version,
        doc_version_epoch=corpus.corpus_version,
    )

    result = IngestionResult(
        graph_version=version,
        doc_version_epoch=corpus.corpus_version,
        ontology_version=ontology.version,
        node_count=len(entities),
        relation_count=len(relations),
        rule_count=len(rules),
        ruleset_fingerprint=ruleset_fingerprint(rules),
        snapshot_ok=report.ok,
        snapshot_errors=list(report.errors),
        snapshot_warnings=list(report.warnings),
        content_hash=report.content_hash,
        stale_relation_ids=detect_stale_facts(entities, relations, graph_version=version),
    )

    consistent, epoch_errors = check_epoch_consistency(
        graph_epoch=corpus.corpus_version,
        qdrant_epoch=qdrant_epoch if qdrant_epoch is not None else corpus.corpus_version,
        elasticsearch_epoch=(elasticsearch_epoch if elasticsearch_epoch is not None else corpus.corpus_version),
    )
    result.epoch_consistent = consistent
    result.epoch_errors = epoch_errors

    if not report.ok:
        logger.error("graph snapshot failed verification: %s", report.errors[:5])
        return result

    if write:
        if store is None:
            store = build_store_from_config(config, mode="write")
        with store:
            store.ensure_schema()
            store.write_entities(entities)
            store.write_relations(relations)
            result.written = True
            if seal:
                marker = build_marker(
                    graph_version=version,
                    doc_version_epoch=corpus.corpus_version,
                    ontology_version=ontology.version,
                    report=report,
                )
                store.set_graph_version_marker(version, payload=marker)
                result.sealed = True
    return result


def current_marker(store: Neo4jGraphStore) -> dict[str, Any] | None:
    """The sealed marker of the graph that is currently deployed."""
    payload = store.read_graph_version_marker()
    return read_marker(payload)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m offline.graph_ingestion",
        description="Build, verify and (optionally) write the cosmetics knowledge graph.",
    )
    parser.add_argument("--corpus", default=DEFAULT_CORPUS_DIR, help="approved corpus directory")
    parser.add_argument("--graph-version", default=None, help="explicit graph version")
    parser.add_argument("--write", action="store_true", help="write the graph to Neo4j")
    parser.add_argument("--seal", action="store_true", help="seal the snapshot after writing")
    parser.add_argument("--qdrant-epoch", default=None, help="epoch of the vector index")
    parser.add_argument("--elasticsearch-epoch", default=None, help="epoch of the full-text index")
    parser.add_argument("--output", default=None, help="write the run report to this JSON file")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    result = ingest(
        corpus_dir=args.corpus,
        graph_version=args.graph_version,
        write=args.write,
        seal=args.seal,
        qdrant_epoch=args.qdrant_epoch,
        elasticsearch_epoch=args.elasticsearch_epoch,
    )
    payload = result.as_dict()
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if args.output:
        Path(args.output).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if result.snapshot_ok else 1


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    sys.exit(main())
