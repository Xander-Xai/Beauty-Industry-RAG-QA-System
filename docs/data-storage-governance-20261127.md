# Data storage architecture governance — 2026-11-27

This is a dated snapshot for the public repository, not a production deployment
or enterprise-corpus acceptance report. The active architecture remains the
FastAPI modular monolith described by [architecture-baseline.md](architecture-baseline.md).

## Storage architecture

```mermaid
flowchart LR
  subgraph AUTHORITATIVE["Authorities / durable inputs"]
    SRC["Operator-managed source files<br/>data_dir + source IDs + hashes"]
    ID["SQLite users.db<br/>single local identity authority"]
    AUDIT["Persistent host audit directory<br/>daily JSONL · fsync · flock"]
    TRUST["SQLite approval ledger<br/>source trust decisions"]
    STATE["SQLite ingestion state<br/>content hash/change tracking"]
  end

  subgraph DERIVED["Derived retrieval and runtime state"]
    Q["Qdrant<br/>text/image vectors · epoch points"]
    ES["Elasticsearch<br/>BM25 text chunks · same epoch"]
    REDIS["Redis<br/>session/cache/limits + bounded audit buffer"]
    MINIO["MinIO<br/>presigned media reads only; no offline source upload"]
  end

  SRC --> BUILD["offline parse / chunk / embed"]
  TRUST --> BUILD
  STATE --> BUILD
  BUILD --> Q
  BUILD --> ES
  Q --> CHECK["refresh ES → compare IDs / payload / RBAC / epoch → seal"]
  ES --> CHECK
  CHECK -->|"manual config activation; keep prior sealed epoch"| ONLINE["online retrieval filters one configured epoch"]
  ID --> AUTH["current identity + RBAC revalidation"]
  AUTH --> ONLINE
  ONLINE --> REDIS
  ONLINE --> AUDIT
  AUDIT -.->|"best-effort bounded events"| REDIS
  MINIO -.->|"60-second signed URL after metadata/RBAC check"| ONLINE
```

## Authority and lifecycle matrix

| Data | Authority | Derived/replica | Lifecycle and recovery | Evidence level / boundary |
|---|---|---|---|---|
| Users, password hashes, active flag | `users.db` SQLite; `user_roles`/`user_depts` and their stored masks update in one transaction | JWT permission claims are a short-lived snapshot revalidated against SQLite in industrial mode | Local filesystem only; WAL/foreign keys/FULL sync; hot online backup via `scripts/identity_db.py`; integrity + FK checks before restore | Code verified. No HA/multi-worker; production restore drill pending |
| Role/dept permission mapping | `config.json` RBAC masks plus SQLite relationship names | Masks stored on user rows and embedded in JWT/cache partitions | Unknown names reject; update transaction replaces names and masks atomically; old industrial token fails current DB comparison | Code/tests; real multi-person permission policy not supplied |
| Raw documents/images | Operator-managed `knowledge_base.data_dir` source files and their provenance/content hashes | Parsed chunks, OCR text, Qdrant image points | Keep source files backed up independently; removing a source excludes it from the next complete epoch but does not delete source files | MinIO is not the ingestion source of truth |
| Ingestion change state | `data/offline_state.sqlite3` | None; input to incremental build | Back up with filesystem/SQLite procedure; rebuild is possible from source tree, not from the index alone | Code verified; local ingestion DB recovery not drilled |
| External-source approval | `offline_source_trust.sqlite3` approval ledger | Provenance on each Qdrant point and ES document, plus Qdrant trust manifest | Approval binds to exact content hash; source edits require re-review/rebuild; back up separately from ingestion state | Code verified; independent source review required |
| Text and image vector index | Qdrant collections and epoch markers | Derived from source parse/model contract | Build staging epoch; `seal-epoch` validates after Qdrant writes and ES refresh; retain previous sealed epoch; activate/rollback by changing config and restart | Local real Qdrant run described below; model quality/HA pending |
| BM25 text index | Elasticsearch documents for the same epoch | Derived from the exact same chunk IDs/text/permissions/provenance as Qdrant text | Refresh then compare logical chunk IDs, doc ID, exact content, masks, status, epoch, embedding version and provenance; one-sided failure remains unsealed; retry from staging | Real local ES and dual-index validation described below |
| Session state | Redis with owner/session scope and TTL | None | 2-hour TTL; Redis outage in industrial mode fails closed; development may have explicitly scoped in-memory fallback | Redis single-host real run, not Cluster/Sentinel |
| Response cache | Redis L2 and eligible public L1 | Derived answer under permission/epoch/config/history key | TTL; permission and epoch in key; unsafe/degraded/image/A-B/regulatory paths bypass; outage bypasses cache, not permission/evidence checks | Code verified; production revocation topology pending |
| Security/action audit | Persistent mounted daily JSONL | Redis `audit:events` Stream (10k max / 30-day idle expiry refreshed on writes) and stdout | JSONL append uses process lock + fsync; critical mutation pre-event must persist first; Redis failure is tolerated; persistent sink failure blocks critical action; archive before operator-approved retention deletion | Real Redis + local filesystem isolated run; production archive/retention/restore pending |
| Ordinary query telemetry | Structured app logging / query audit | Optional daily JSONL and Redis buffer | Best-effort only; request proceeds if ordinary audit persistence fails | Not compliance audit authority |
| Media objects | No canonical object catalog or ingestion upload is implemented | MinIO object at `media/{doc_id}` is read by the media adapter after Qdrant metadata/RBAC check | URL expires after configured 60 seconds; industrial media endpoint remains disabled until version-bound key, authorization, deletion, and orphan reconciliation are accepted | Real isolated MinIO presigned-read smoke only; no real source/object lifecycle proof |

## Database selection ADR

The identity selection and rejected alternatives are recorded in
[ADR-001](decisions/ADR-001-single-host-storage-governance.md): keep SQLite for
the contracted single local worker, do not share it over NFS, do not add
PostgreSQL without a stated multi-replica/HA requirement, and prefer integration
with enterprise IAM when one is available. `DATABASE_URL` values other than
SQLite now fail explicitly rather than being interpreted as a filename.

## Audit behavior and retention

- Critical actions (`admin.user.create`, `admin.role.update`, source-trust
  approval/rejection, `knowledge.epoch.seal`, login/security denials, and media
  denials) synchronously append an event to JSONL. User create/update,
  source-trust decisions and epoch seal write `started` before mutation. If that
  durable append fails, the mutation is not attempted. If a terminal event cannot
  be written after a successful change, the durable `started` event remains and
  must be reconciled against current state.
- Redis is an optional bounded buffer. It is neither required for critical event
  persistence nor the authoritative query source when the JSONL directory exists.
- Query logs are best-effort telemetry, not security/compliance proof.
- No statutory retention period is asserted. Operators must define the applicable
  policy before production, restrict the mounted directory (UID/GID 1000 writer,
  security/admin reader), archive the closed daily files to a protected backup or
  centralized audit platform, verify archive checksums, and delete only after the
  approved retention schedule permits it. The application does not auto-delete
  authoritative JSONL files. Local JSONL is durable on its host but is not a
  tamper-proof/WORM archive; host administrators can alter it, so production
  compliance evidence must be exported to an independently controlled archive.

## Lifecycle and recovery runbook

### Identity SQLite

1. Confirm the app has one worker and the database is on a local filesystem.
2. Backup online (includes committed WAL state):

   ```bash
   python3 scripts/identity_db.py backup /app/data/users.db /secure-backup/users-YYYYMMDD.sqlite3
   python3 scripts/identity_db.py verify /secure-backup/users-YYYYMMDD.sqlite3
   ```

3. For restore, stop the app, preserve the current database separately, then:

   ```bash
   python3 scripts/identity_db.py restore /secure-backup/users-YYYYMMDD.sqlite3 /app/data/users.db --replace
   python3 scripts/identity_db.py verify /app/data/users.db
   ```

4. Start one app worker; verify user count, login, active user, and a role-change
   invalidates old access tokens before returning traffic.

### Retrieval epochs

1. Keep operator source files and independent approval ledger backed up.
2. Build only a new staging epoch. If Qdrant or ES fails, do not change
   `knowledge_version_epoch`; inspect with `SnapshotValidator`, repair/retry, and
   seal only after cross-store parity passes.
3. Preserve the prior sealed epoch. Switch config only after review. Industrial
   startup verifies Qdrant text/image seal markers plus the trust manifest and
   refuses a partial or unsealed target. Roll back by restoring the previous epoch
   value and restarting the service.
4. Qdrant snapshots and ES repository snapshots must target separate operator-
   managed backup storage; do not count their data volumes or Docker volumes as
   backups. Validate restore into isolated collections/indexes before production.

### Redis

Redis AOF and Docker volumes improve restart recovery but do not make Redis the
authority for users, knowledge or audit. Session/cache loss is handled by their
TTL/retrieval paths; industrial session failure rejects requests. Rebuild the cache
from current stores after Redis restore. Never restore an old answer cache as
evidence or authorization.

### MinIO

There is no ingestion object-write or object-delete workflow to back up as a
canonical document repository. Until one is implemented and version-bound, keep
raw inputs under the managed source-file backup policy. If media service is used
outside industrial mode, enumerate object keys and reconcile them against the
active Qdrant metadata before enabling access; do not assume deleting an index
also deletes an object.

## Verification record — 2026-11-27

Repository default branch at review start: `main` SHA
`fdb68a4eee10c1ac4f76b6f6ae3a46ef52181f71`. The exact SHA had CI, Lint and
Security Actions completed successfully; this work is on a new feature branch.

Isolated disposable Docker containers (not another project's Redis/PostgreSQL):

| Service | Runtime | Result |
|---|---|---|
| Qdrant | 1.12.0; host ports 16333/16334; Python client 1.18.0 (compatibility warning because versions differ) | Real store and multi-role/multi-dept checks passed; dual-index epoch failure/retry/parity passed |
| Elasticsearch | 8.11.0 with X-Pack security and test-only credentials | Auth validation passed; real ES `NotFoundError` after successful Qdrant write left candidate unsealed; restore/retry sealed and parity validated |
| Redis / cache / session / rate limit | Redis 7 Alpine image, authenticated, isolated disposable DBs | Audit initializer + JSONL/Stream write passed; Redis-unreachable case retained JSONL critical event; real role/dept L2 cache partition denied cross-scope read; cross-process SessionState and login-limit validations passed |
| MinIO | `beauty-rag-minio:7aac2a2c`; inspected OCI label binds upstream commit `7aac2a2c5b7c882e68c1ce017d8256be2feea27f` | Real isolated object upload + signed GET + delete passed; fixture content was explicitly synthetic and not corpus evidence |

The repository-pinned Qdrant 1.18.0 and Elasticsearch 8.12.0 could not be pulled
because the configured Docker registry mirror timed out during TLS handshake.
The cached real-service images above were used instead, and their versions are
reported rather than treated as pinned-image validation. No enterprise corpus,
production identity, real model weights, or production services were used.

Executed runtime commands:

```bash
RUN_RUNTIME_VALIDATION=1 VALIDATION_QDRANT_HOST=127.0.0.1 VALIDATION_QDRANT_PORT=16333 VALIDATION_REDIS_HOST=127.0.0.1 VALIDATION_REDIS_PORT=16377 pytest -q tests/integration/test_qdrant_store_runtime.py
RUN_RUNTIME_VALIDATION=1 VALIDATION_ES_HOST=http://127.0.0.1:19200 ELASTICSEARCH_USERNAME=elastic ELASTICSEARCH_PASSWORD=<disposable> pytest -q tests/integration/test_es_auth_runtime.py
RUN_RUNTIME_VALIDATION=1 VALIDATION_QDRANT_HOST=127.0.0.1 VALIDATION_QDRANT_PORT=16333 VALIDATION_ES_HOST=http://127.0.0.1:19200 ELASTICSEARCH_USERNAME=elastic ELASTICSEARCH_PASSWORD=<disposable> pytest -q tests/integration/test_dual_index_runtime.py
RUN_RUNTIME_VALIDATION=1 VALIDATION_REDIS_HOST=127.0.0.1 VALIDATION_REDIS_PORT=16379 VALIDATION_REDIS_PASSWORD=<disposable> VALIDATION_REDIS_DB=14 pytest -q tests/integration/test_audit_storage_runtime.py
RUN_RUNTIME_VALIDATION=1 VALIDATION_REDIS_HOST=127.0.0.1 VALIDATION_REDIS_PORT=16379 VALIDATION_REDIS_PASSWORD=<disposable> VALIDATION_REDIS_DB=14 pytest -q tests/integration/test_redis_cache_scope_runtime.py
RUN_RUNTIME_VALIDATION=1 VALIDATION_REDIS_HOST=127.0.0.1 VALIDATION_REDIS_PORT=16379 VALIDATION_REDIS_PASSWORD=<disposable> pytest -q tests/integration/test_redis_session_runtime.py tests/integration/test_login_rate_limit_runtime.py
RUN_RUNTIME_VALIDATION=1 VALIDATION_MINIO_ENDPOINT=http://127.0.0.1:19000 VALIDATION_MINIO_ACCESS_KEY=ragtest VALIDATION_MINIO_SECRET_KEY=<disposable> pytest -q tests/integration/test_minio_media_runtime.py
```

In the command block, `<disposable>` denotes the local-only smoke credential
used for this run; it is a placeholder, not a shell literal or a production
secret.

The dual-index run uncovered and fixed an ES near-real-time visibility race: the
validator now forces an ES refresh before comparing and sealing an epoch. The
real Qdrant validation script exercised multi-role/multi-department filtering;
the dual-index run confirmed ES BM25 returned the authorized role/dept result
and returned no result for an unauthorized cross-role/dept identity. The Redis
L2 run verified a different role/dept could not read the same logical cache key.
Existing real-Redis SessionState and cross-process login-rate-limit runtime suites
also passed against the isolated Redis. These runs establish local real-service
integration only. They do not establish HA,
production recovery, current enterprise data approval, model quality, or legal
retention acceptance.

The optional Redis cache check in the Qdrant validation utility now uses unique
test keys and deletes only those keys; it no longer runs a database-wide flush.
