"""Regression tests for L2+ hygiene fixes (deps, compose, env template, P3 review items)."""

from __future__ import annotations

import logging
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_requirements_does_not_duplicate_locust():
    lines = [
        line.strip()
        for line in (REPO_ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert not any(line.lower().startswith("locust") for line in lines)
    loadtest = (REPO_ROOT / "requirements-loadtest.txt").read_text(encoding="utf-8")
    assert "locust" in loadtest.lower()


def test_base_compose_app_depends_on_healthy_minio_and_redis_healthcheck_avoids_argv_secret():
    compose = yaml.safe_load((REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    app_depends = compose["services"]["app"]["depends_on"]
    assert app_depends["minio"]["condition"] == "service_healthy"

    redis_hc = compose["services"]["redis"]["healthcheck"]["test"]
    joined = " ".join(redis_hc)
    assert "-a" not in redis_hc
    assert "REDISCLI_AUTH" in joined


def test_env_example_documents_canonical_runtime_vars():
    env_example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    required_vars = (
        "DATABASE_URL",
        "RAG_RELEASE_PROFILE",
        "RAG_RELEASE_MANIFEST",
        "RAG_RELEASE_MANIFEST_SHA256",
        "RAG_AUDIT_DIR",
        "RAG_AUDIT_REPORT",
        "MODEL_ASSET_ROOT",
        "KNOWLEDGE_VERSION_EPOCH",
        "QDRANT_API_KEY",
        "SOURCE_TRUST_APPROVAL_STORE",
    )
    for name in required_vars:
        assert f"{name}=" in env_example, f"missing {name} in .env.example"


def test_frontend_503_retry_after_uses_optional_chaining_and_skips_empty_string():
    app_jsx = (REPO_ROOT / "frontend" / "src" / "App.jsx").read_text(encoding="utf-8")
    assert "err?.retry_after ?? err?.detail?.retry_after" in app_jsx
    assert "retryAfter !== ''" in app_jsx


def test_qdrant_client_kwargs_warns_on_host_port_api_key_with_https_false(monkeypatch, caplog):
    from api.routes import _qdrant_client_kwargs

    monkeypatch.delenv("QDRANT_URL", raising=False)
    monkeypatch.setenv("QDRANT_API_KEY", "test-key")
    monkeypatch.setenv("QDRANT_HTTPS", "false")
    with caplog.at_level(logging.WARNING, logger="api.routes"):
        kwargs = _qdrant_client_kwargs({"host": "qdrant", "port": 6333})

    assert kwargs["host"] == "qdrant"
    assert kwargs["api_key"] == "test-key"
    assert any("plaintext" in rec.message.lower() for rec in caplog.records)


def test_common_tracing_metrics_collector_exposes_reentrant_lock():
    import threading

    from common.tracing import MetricsCollector

    collector = MetricsCollector()
    assert hasattr(collector, "_lock")
    assert isinstance(collector._lock, type(threading.RLock()))
    with collector._lock:
        # Must not deadlock when mutating inside the lock.
        collector.increment("hygiene.reentrant_test")
    assert collector.get_counter("hygiene.reentrant_test") == 1
