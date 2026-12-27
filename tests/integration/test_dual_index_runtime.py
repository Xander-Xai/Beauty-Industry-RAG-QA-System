"""Real Qdrant + authenticated Elasticsearch epoch consistency smoke.

The text is a disposable generated fixture, not enterprise corpus or retrieval-
quality evidence. A real Elasticsearch 404 is injected after Qdrant succeeds to
prove the partial candidate stays unsealed and a repaired retry can seal it.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest
from elasticsearch import Elasticsearch, NotFoundError
from qdrant_client import QdrantClient

from common.release_contract import require_sealed_epoch
from offline.document_processor import DocumentProcessor
from offline.elasticsearch_writer import ElasticsearchWriter
from offline.embeddings import DeterministicTestEmbedder, DeterministicTestImageEmbedder
from offline.image_processor import DeterministicTestOCRProvider, ImageProcessor
from offline.qdrant_writer import QdrantImageWriter
from offline.snapshot_builder import IngestionSource, SnapshotBuilder
from offline.state_store import StateStore
from offline.text_ingestion import QdrantTextWriter

pytestmark = [pytest.mark.integration, pytest.mark.runtime]


def _enabled() -> bool:
    return os.environ.get("RUN_RUNTIME_VALIDATION") == "1" and bool(os.environ.get("ELASTICSEARCH_PASSWORD"))


@pytest.mark.skipif(not _enabled(), reason="set RUN_RUNTIME_VALIDATION=1 and real Qdrant/ES endpoints")
def test_real_dual_index_failure_stays_unsealed_then_retry_restores_parity(tmp_path):
    suffix = uuid.uuid4().hex[:12]
    text_collection, image_collection = f"rag_text_{suffix}", f"rag_image_{suffix}"
    es_index = f"rag_validation_{suffix}"
    qdrant = QdrantClient(
        host=os.environ.get("VALIDATION_QDRANT_HOST", "127.0.0.1"),
        port=int(os.environ.get("VALIDATION_QDRANT_PORT", "6333")),
    )
    es = Elasticsearch(
        os.environ.get("VALIDATION_ES_HOST", "http://127.0.0.1:9200"),
        basic_auth=(os.environ.get("ELASTICSEARCH_USERNAME", "elastic"), os.environ["ELASTICSEARCH_PASSWORD"]),
        verify_certs=False,
        request_timeout=15,
    )
    dimension = 8
    es_writer = ElasticsearchWriter(es, es_index, page_size=2)
    es_writer.ensure_index()
    image_processor = ImageProcessor(
        DeterministicTestOCRProvider(text="disposable index consistency fixture"),
        DeterministicTestImageEmbedder(dimension=dimension),
    )
    builder = SnapshotBuilder(
        processor=DocumentProcessor(chunk_size=48, chunk_overlap=0, source_root=tmp_path),
        text_embedder=DeterministicTestEmbedder(dimension=dimension),
        image_processor=image_processor,
        text_writer=QdrantTextWriter(qdrant, text_collection, dimension=dimension),
        image_writer=QdrantImageWriter(qdrant, image_collection, dimension=dimension),
        state_store=StateStore(tmp_path / "offline_state.sqlite3"),
        es_writer=es_writer,
    )
    release_config = {
        "qdrant": {
            "host": os.environ.get("VALIDATION_QDRANT_HOST", "127.0.0.1"),
            "port": int(os.environ.get("VALIDATION_QDRANT_PORT", "6333")),
        },
        "embedding": {
            "text": {"collection": text_collection},
            "image_clip": {"collection": image_collection},
        },
    }

    try:
        previous_path = tmp_path / "previous.txt"
        previous_path.write_text("disposable previous sealed epoch", encoding="utf-8")
        previous = IngestionSource("previous.txt", str(previous_path), "text", 0, 0)
        builder.build_full([previous], "previous_epoch", seal=True)
        require_sealed_epoch(release_config, "previous_epoch")
        builder.text_writer.seal_epoch("text_only_seal_epoch")
        with pytest.raises(RuntimeError, match="not fully sealed"):
            require_sealed_epoch(release_config, "text_only_seal_epoch")

        candidate_path = tmp_path / "candidate.txt"
        candidate_path.write_text("disposable candidate snapshot for index parity", encoding="utf-8")
        from auth.user_store import DEPARTMENTS, ROLES

        candidate = IngestionSource(
            "candidate.txt",
            str(candidate_path),
            "text",
            ROLES["rd"],
            DEPARTMENTS["rd_dept"],
        )
        es_writer.index_name = f"missing_{suffix}"
        with pytest.raises(NotFoundError):
            builder.build_full([candidate], "candidate_epoch", seal=True)

        assert builder.text_writer._is_epoch_sealed("previous_epoch")
        assert not builder.text_writer._is_epoch_sealed("candidate_epoch")
        assert not builder.image_writer._is_epoch_sealed("candidate_epoch")
        with pytest.raises(RuntimeError, match="not fully sealed"):
            require_sealed_epoch(release_config, "candidate_epoch")
        es_writer.index_name = es_index
        assert builder.validator().validate("candidate_epoch").errors
        result = builder.build_full([candidate], "candidate_epoch", seal=True)
        assert result.validation.ok
        assert builder.text_writer._is_epoch_sealed("candidate_epoch")
        assert builder.image_writer._is_epoch_sealed("candidate_epoch")
        require_sealed_epoch(release_config, "candidate_epoch")
        assert builder.validator().validate("previous_epoch").ok

        import json

        import retrieval.bm25_retriever as bm25_module

        repository_root = Path(__file__).resolve().parents[2]
        retrieval_config = json.loads((repository_root / "config.json").read_text(encoding="utf-8"))
        retrieval_config["elasticsearch"].update(
            {
                "host": os.environ.get("VALIDATION_ES_HOST", "http://127.0.0.1:9200"),
                "index": es_index,
                "enabled": True,
            }
        )
        retrieval_config["knowledge_version_epoch"] = "candidate_epoch"
        retrieval_config["elasticsearch"]["username"] = os.environ.get("ELASTICSEARCH_USERNAME", "elastic")
        retrieval_config["elasticsearch"]["password"] = os.environ["ELASTICSEARCH_PASSWORD"]
        retrieval_config["knowledge_version_epoch"] = "previous_epoch"
        bm25_module.config = retrieval_config
        rollback_retriever = bm25_module.BM25Retriever(strict=True)
        rollback_hits = rollback_retriever.search("previous sealed epoch", 0, 0)
        assert rollback_hits
        assert {hit["metadata"]["doc_version_epoch"] for hit in rollback_hits} == {"previous_epoch"}

        retrieval_config["knowledge_version_epoch"] = "candidate_epoch"
        bm25_module.config = retrieval_config
        retriever = bm25_module.BM25Retriever(strict=True)
        permitted = retriever.search("candidate snapshot", ROLES["rd"], DEPARTMENTS["rd_dept"])
        denied = retriever.search("candidate snapshot", ROLES["sales"], DEPARTMENTS["sales_dept"])
        assert permitted
        assert denied == []
    finally:
        qdrant.delete_collection(text_collection)
        qdrant.delete_collection(image_collection)
        if es.indices.exists(index=es_index):
            es.indices.delete(index=es_index)
        es.close()
        qdrant.close()
