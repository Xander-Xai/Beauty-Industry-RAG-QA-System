# Glossary

One-line canonical definitions for domain, architecture, and evidence terms used in this repository. For full rules, see [`docs/architecture-baseline.md`](docs/architecture-baseline.md) and [`docs/evidence-map.md`](docs/evidence-map.md).

- **Canonical Runtime**: The FastAPI modular monolith (`app.py` -> `api/routes.py` -> `core/pipeline.py`), which is the single supported online request path.
- **Knowledge Epoch (`knowledge_version_epoch`)**: An immutable, sealed snapshot identifier binding Qdrant and Elasticsearch documents to a specific ingestion version; activation is an explicit manual step.
- **Dynamic 2–4 Way Recall**: Per-request retrieval selection combining `dense_bge` and `bm25_es` (2 ways), optional `rewrite_variants` (3rd), and optional `clip_visual` (4th).
- **Weighted RRF Fusion**: The single rank-fusion entry in `ParallelRecallManager.execute()` using query-aware path weights (`bm25_es` boosted for regulation queries, `clip_visual` boosted for visual queries).
- **BiEncoder Wide-Keep**: The first rerank stage retaining up to top-150 candidates before CrossEncoder scoring.
- **Dual CrossEncoder Rerank**: The second rerank stage scoring top-150 candidates down to top-10 with two ensembled CrossEncoder models.
- **Evidence Gate**: Pre-generation fail-closed gate combining top-1 score, top-3 mean, path agreement, and doc agreement to allow, enrich, or refuse generation.
- **Answer Gate**: Post-generation consistency check comparing the generated answer against core evidence; low-similarity regulatory responses fail closed.
- **uint32 Bitmask RBAC**: Role and department authorization encoded as 32-bit masks, pushed down to Elasticsearch and re-filtered in Python for Qdrant before fusion.
- **RequestContext**: Request-scoped working memory carrying authenticated identity, masks, and degradation flags for a single call.
- **SessionState**: Owner-scoped short-session memory retaining the latest six dialogue rounds; historical citations are never reusable evidence.
- **Contextual Cache Key**: Post-Rewrite cache key bound to authenticated owner ID, session ID, dialogue fingerprint, role/dept masks, knowledge epoch, ranking policy version, and retrieval config.
- **Industrial Profile**: Fail-closed deployment profile requiring an independently reviewed release manifest bound to exact epoch, content digest, masks, and applicability date.
- **Source Trust Registry**: Provenance ledger tracking whether each ingested source is `PENDING_REVIEW`, `UNTRUSTED`, or `APPROVED_EXTERNAL` with reviewer attribution and byte hash.
- **REPO_VERIFIED**: Code or configuration exists in this repository and is covered by collected deterministic tests or CI (not production validation).
- **LOCAL_REAL_VALIDATION**: Exercised against a real external dependency on a single local host (not cluster, HA, or SLO validation).
- **DESIGN_TARGET**: Target threshold recorded in design documents without a reproducible benchmark measurement.
- **PENDING**: Implementation or interface may exist, but real weights, runtime, credentials, or human review needed for validation are unavailable.
- **HISTORICAL**: Superseded in-repository artifact retained for lineage only; never a source of current capability claims.
- **NOT_RUN**: Run outcome indicating a check, benchmark, or validation step was not executed in the reported session and therefore carries zero evidence.
- **Public-Repository Boundary**: Automated policy (`scripts/check_public_repository_boundary.py`) forbidding credentials, third-party identities, unlicensed data, and private personal/external material inside tracked repository files.
