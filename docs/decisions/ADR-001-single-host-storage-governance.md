# ADR-001: Storage governance within the single-host release boundary

## Status

Accepted — 2026-11-27

> Naming/location note (2026-12-28): this ADR is filed under `docs/decisions/` for
> link stability. The later [ADR 0001](../adr/0001-dual-track-closeout-boundary.md)
> and [ADR 0002](../adr/0002-synthetic-fixture-inline-provenance.md) use the
> `docs/adr/` numeric convention; they are separate decisions, not a renumbering or
> replacement of this document.

## Context

The canonical industrial Compose contract runs one FastAPI process/worker on one
host. SQLite is the identity authority. Qdrant and Elasticsearch are derived
search indexes; Redis carries sessions/cache/limits and an optional bounded audit
buffer. MinIO is present for short-lived media delivery, but offline ingestion
does not upload raw documents or parsed artifacts to it. No repository contract
requires multiple app replicas or HA identity writes.

The audit path was not a durable contract: Redis initialization did not retain
its client, JSONL was written under the container root without a persistent mount,
and write failures were swallowed. SQLite connections did not consistently set
foreign keys, WAL, synchronous durability, or an explicit lock wait. Unknown RBAC
names silently mapped to a zero mask.

## Decision

1. Keep SQLite for the current single-instance identity boundary. Enable WAL,
   foreign keys, `synchronous=FULL`, and a 30-second busy timeout on every
   repository connection. Reject non-SQLite `DATABASE_URL` values and unknown or
   duplicate roles/departments. Use the SQLite online backup API and verify both
   integrity and foreign-key constraints before publishing a backup/restore.
2. Keep daily JSONL on a persistent, permission-restricted local filesystem as the
   durable audit authority. Serialize cross-process appends with `flock`, fsync
    each event, and write critical-operation `started` records before user/role
    changes, source-trust decisions, and epoch sealing.
   Failure to persist a critical pre-event prevents the mutation. Terminal event
   failure leaves a durable `started` event for reconciliation. Ordinary query
   audit remains best-effort.
3. Redis remains a bounded, expiring event buffer (10,000 stream entries / 30
   days after the last write), never the only audit copy. Redis outage does not
   prevent JSONL writes.
4. Require the industrial deployment operator to configure audit archive,
   retention, access control, and restore drills. No statutory retention period
   is invented by this repository.
5. Do not introduce PostgreSQL, an audit database, or a separate document catalog
   without an approved multi-replica/HA, transactional catalog, or external IAM
   requirement. Reuse enterprise IAM when such integration is specified.

## Alternatives considered

### PostgreSQL for identity now

Rejected: no current contract requires multiple writers/replicas; an existing
PostgreSQL container is owned by another local project and is not this service's
provisioned identity dependency. Adding a server, migration framework, and
operational lifecycle would not fix the current single-instance requirements.

### Redis as the durable audit source

Rejected: current Redis uses bounded memory and eviction, and Streams can be
trimmed. AOF is not an archive or access-controlled retention system.

### New audit database / full log platform

Rejected: a single host already has a writable filesystem boundary. A persistent,
fsynced append-only daily log plus externally managed archival is smaller and
testable. SIEM forwarding remains an operator integration.

### MinIO as the authoritative raw-document store

Deferred: there is no ingestion object upload/key manifest or deletion workflow
in the current implementation. Enabling MinIO as authority without those
contracts would create orphaned and untracked objects.

## Consequences

- SQLite supports only a single local host/app instance. WAL is explicitly not a
  network-filesystem or multi-host coordination mechanism.
- Host operations must protect identity/audit directories and must back them up.
- Local JSONL is not tamper-proof; production compliance evidence needs an
  independently controlled archive.
- A failed terminal audit event can leave an operation in `started`; reconciliation
  is required before claiming a completed audit record.
- Real current corpus release, cluster HA, external archival and production
  restore remain separate acceptance gates.

## Verification

Repository tests cover SQLite transaction constraints, concurrency, backup/restore,
critical audit failure semantics and ES/Qdrant snapshot consistency. Dated real
service validation is reported in
[`data-storage-governance-20261127.md`](../data-storage-governance-20261127.md).
