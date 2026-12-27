"""Real Redis + persistent filesystem validation for the audit sink.

Run with RUN_RUNTIME_VALIDATION=1 and VALIDATION_REDIS_{HOST,PORT,PASSWORD}
pointing at a disposable Redis instance. JSONL is always the durable authority;
Redis is exercised only as its bounded event buffer.
"""

from __future__ import annotations

import json
import os

import pytest
import redis

from common import audit
from common.audit import ACTION_ROLE_UPDATE, OUTCOME_STARTED, audit_event

pytestmark = [pytest.mark.integration, pytest.mark.runtime]


def _enabled() -> bool:
    return os.environ.get("RUN_RUNTIME_VALIDATION") == "1"


@pytest.mark.skipif(not _enabled(), reason="set RUN_RUNTIME_VALIDATION=1 to run real runtime validation")
def test_critical_audit_persists_to_jsonl_and_real_redis(monkeypatch, tmp_path):
    host = os.environ.get("VALIDATION_REDIS_HOST", "127.0.0.1")
    port = int(os.environ.get("VALIDATION_REDIS_PORT", "6379"))
    password = os.environ.get("VALIDATION_REDIS_PASSWORD")
    db = int(os.environ.get("VALIDATION_REDIS_DB", "14"))
    monkeypatch.setenv("REDIS_PASSWORD", password or "")
    monkeypatch.setenv("RAG_AUDIT_DIR", str(tmp_path))
    monkeypatch.setattr(
        "common.config.get_config_dict",
        lambda: {"redis": {"state": {"host": host, "port": port, "db": db}}},
    )
    client = redis.Redis(host=host, port=port, db=db, password=password, decode_responses=True)
    client.ping()
    client.delete("audit:events")
    monkeypatch.setattr(audit, "_redis_client", None)
    monkeypatch.setattr(audit, "_sinks", [])
    monkeypatch.setattr(audit, "_redis_init_done", False)
    audit._init_sinks()

    event = audit_event(
        action=ACTION_ROLE_UPDATE,
        outcome=OUTCOME_STARTED,
        actor_id="runtime-test-admin",
        resource_type="user",
        resource_id="runtime-test-user",
    )

    entries = client.xrevrange("audit:events", count=5)
    assert any(json.loads(fields["data"])["request_id"] == event.request_id for _, fields in entries)
    log_file = next(tmp_path.glob("*.jsonl"))
    stored = [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines()]
    assert any(row["request_id"] == event.request_id for row in stored)


@pytest.mark.skipif(not _enabled(), reason="set RUN_RUNTIME_VALIDATION=1 to run real runtime validation")
def test_critical_audit_remains_durable_when_real_redis_is_unreachable(monkeypatch, tmp_path):
    password = os.environ.get("VALIDATION_REDIS_PASSWORD")
    client = redis.Redis(host="127.0.0.1", port=1, db=14, password=password, decode_responses=True, socket_timeout=1)
    monkeypatch.setenv("RAG_AUDIT_DIR", str(tmp_path))
    monkeypatch.setattr(audit, "_redis_client", client)
    monkeypatch.setattr(audit, "_sinks", ["redis_stream", "file_jsonl"])
    monkeypatch.setattr(audit, "_redis_init_done", True)

    event = audit_event(
        action=ACTION_ROLE_UPDATE,
        outcome=OUTCOME_STARTED,
        actor_id="runtime-test-admin",
        resource_type="user",
        resource_id="redis-down-user",
    )

    rows = [json.loads(line) for path in tmp_path.glob("*.jsonl") for line in path.read_text().splitlines()]
    assert any(row["request_id"] == event.request_id for row in rows)
