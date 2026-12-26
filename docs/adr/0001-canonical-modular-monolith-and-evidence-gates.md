# ADR 0001: Keep the modular monolith and fail-closed evidence gates canonical

- **Status:** Accepted
- **Date:** 2026-12-26
- **Decision freeze:** [Architecture baseline](../architecture-baseline.md#architecture-decision-freeze--2026-11-25)

## Context

The repository already documents a modular-monolith request flow: permission checks, Query Rewrite, authorized retrieval, Evidence Gate and Answer Gate, plus a fail-closed industrial profile. Closeout work must make the repository easier to evaluate without widening the runtime surface or quietly weakening safety checks.

## Decision

1. Keep the modular monolith as the single canonical runtime path.
2. Do not add Agent frameworks, duplicate service paths or speculative orchestration layers for closeout documentation.
3. Preserve the existing trust boundaries: request-scoped working memory, owner-scoped short-session memory, untrusted user/tool text, fresh RBAC and epoch checks, and no reuse of historical `locked_doc_ids` as authorization.
4. Keep image-bearing, experiment-override and degraded responses out of shared answer-cache reuse and writes. Cache lookup follows Rewrite.
5. Keep the industrial profile fail-closed; do not re-enable legacy fallback or live experiments merely to improve availability. See [the industrial release contract](../industrial-release-contract.md).
6. Treat evidence claim levels as owned by [the evidence map](../evidence-map.md); closeout docs must not promote `PENDING` or historical runs.

## Consequences

- Closeout changes are limited to workflow documentation, provenance markers, doc guards and tests.
- New retrieval or reranker changes still require the architecture-change gate in [AGENTS.md](../../AGENTS.md), matched-corpus evaluation and safety-gate regression.
- Reviewers can reject a change that introduces a second service path or treats uncalibrated CE scores as validated probabilities.
