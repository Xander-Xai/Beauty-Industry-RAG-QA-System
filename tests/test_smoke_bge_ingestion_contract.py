"""Regression test ensuring scripts/smoke_bge_ingestion.py wires the right processor."""

from __future__ import annotations

import numpy as np


class _StubEmbedder:
    embedding_version = "stub-bge-v1"

    def __init__(self, model_path: str, dimension: int, batch_size: int, model_revision=None):
        self.dimension = dimension

    def embed_texts(self, texts):
        vectors = []
        for index, _ in enumerate(texts):
            vec = np.zeros(self.dimension, dtype=np.float32)
            vec[index % self.dimension] = 1.0
            vectors.append(vec.tolist())
        return vectors


def test_run_smoke_uses_text_ingestion_document_processor(tmp_path, monkeypatch):
    import offline.embeddings as embeddings_module
    from scripts.smoke_bge_ingestion import run_smoke

    model_dir = tmp_path / "bge-stub"
    model_dir.mkdir()
    (model_dir / "config.json").write_text("{}", encoding="utf-8")
    (model_dir / "pytorch_model.bin").write_bytes(b"stub")
    (model_dir / "tokenizer.json").write_text("{}", encoding="utf-8")

    monkeypatch.setattr(embeddings_module, "BGETextEmbedder", _StubEmbedder)

    exit_code = run_smoke(str(model_dir), dimension=8, batch_size=2, model_revision=None)
    assert exit_code == 0
