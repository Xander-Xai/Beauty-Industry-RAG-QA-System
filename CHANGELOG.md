# Changelog

## [Unreleased]

### Added

- **Documentation redesign and repository governance refresh (2026-12-29, PR #202).** Reorganized `README.md` with clear architecture/evidence/quickstart/governance tables and strict non-claim boundaries (runtime version unchanged at `2.4.0`), aligned `docs/main-branch-governance.md` required-check table count (`9` -> `8`), refreshed `docs/repository-metadata.md` from live GitHub API (including `11/11` branch-protection verification and the 5 open Dependabot alerts scoped strictly to optional `requirements-ragas.txt`), and appended the 2026-12-29 local branch-cleanup record to `BRANCH_RETENTION_MANIFEST.md`.

- **Retrieval-side prompt-injection signature scan (PR #198, hardened by #05).** A deterministic literal-signature scan runs after reranking and before the Evidence Gate with graded per-request actions (flag / downweight / quarantine / optional refuse); quarantined documents are removed before evidence scoring, locking and prompt formatting. Signatures are literal and heuristic, no false-positive rate is measured, and the scan is not prompt-injection immunity. Injection-affected responses skip shared answer-cache writes, and the run report records an `injection_scan` stage plus the `rejected_by_injection_scan` outcome.
- **Time-bounded dependency waiver for `CVE-2026-137940` (PR #199).** CI `pip-audit` runs through the fail-closed `scripts/security/run_pip_audit.py`; the Pillow 13.0.0 waiver in `.github/pip-audit-waivers.json` expires 2027-01-10 and fails if `ImageMath` appears in any scanned path. This is a bounded mitigation, not an upstream fix or a weakened merge gate.
- **Runtime, observability and frontend delivery fixes (#06–#08).** `/api/health` now probes Qdrant with a real `get_collections()` call using the runtime credential/URL contract; `/api/media/{doc_id}` returns 503 when Qdrant is unavailable; `get_total_latency_ms()` no longer double-counts the `total` stage; outline extraction uses `LLMClient._build_messages`; MinIO honors `MINIO_ENDPOINT`. Observability fixes cover the Grafana p50 `0.5` quantile, exporter-state gauge publication, the `rag_injection_scan_action_refused` metric, the `RagInjectionScanRefusals` alert plus `InjectionRefusal` runbook, and collector thread-safety. The frontend Dockerfile installs with `npm ci` from the lockfile, parses login errors correctly, handles 401 logout and 503 retry-after responses, and adds alert/aria-label accessibility attributes.
- **A cosmetics domain schema, a knowledge graph and a deterministic regulation rule engine were added, and the graph path ships disabled.**
  `ontology/` declares 12 entity types and 12 relation types as a **domain semantic schema** in YAML with Pydantic-validated property constraints, relation domain/range, validity windows, duplicate detection and a version fingerprint. It is **not** an RDF/OWL ontology and performs no formal semantic reasoning.
  `knowledge_graph/` extracts the approved corpus deterministically into 717 nodes and 832 typed edges with a full provenance envelope, resolves ingredient mentions without unsafe merges (the corpus really contains `CI 42090` three times and `神经酰胺 EOP` twice), and stores them in a Neo4j property graph through parameterized Cypher with an authorisation predicate inside the query and a second check on return.
  `rules/` evaluates modelled and reviewed rules with exact `Decimal` arithmetic and five verdicts (`PASS` / `FAIL` / `UNKNOWN` / `NOT_APPLICABLE` / `CONFLICT`); missing inputs yield `UNKNOWN` and never a default pass, and the engine does not depend on the graph database.
  `retrieval/graph_retriever.py` registers a `graph_retrieval` recall path that runs only for questions that link to a graph entity, is bounded by a relation whitelist, a depth cap, a result cap and a timeout, and joins the **existing single RRF fusion entry**. Typed facts and rule verdicts travel beside the flat list as `ctx.graph_result`, so the CrossEncoder can neither reorder nor drop them.
  `config.json` → `graph.enabled` and `retrieval.parallel_paths.graph_retrieval.enabled` both default to `false`, and the industrial profile refuses the graph path entirely. With the graph off, the main path is unchanged.
  Selection rationale, the measured comparison and the stop conditions are in `docs/decisions/ADR-002-knowledge-graph.md`; capability and operations are in `docs/graph-capability.md`.
- **Real Dense and Hybrid RRF retrieval metrics now exist.** With real BGE weights, a real Qdrant and the same approved corpus, the 27 human-signed gold samples now yield BM25 Recall@10 0.7037 / MRR@10 0.4088 / NDCG@10 0.4698, Dense 0.9630 / 0.6725 / 0.7376 and Hybrid RRF 0.8889 / 0.7253 / 0.7586. The BM25 figures reproduce the previously published approved run exactly. n=27 is a small sample, so the differences are not claimed as statistically significant. See `docs/validation/graph-and-rule-evaluation-20261129.md`.
- **Graph and rule evaluation harness and data.** `benchmarks/graph_retrieval.py` evaluates the graph, the retrieval and the rule engine against real dependencies; `benchmarks/graph_ablation.py` runs the A/B/C/D/E/F ablation with a relational comparison arm (`knowledge_graph/sql_store.py`). `tests/evaluation/graph_eval/` holds a 31-case evaluation set (16 `DERIVED_FROM_CORPUS` + 15 `SYNTHETIC_FIXTURE`) signed as `REVIEWED` by `Xander-Xai` in `26d3d29` (Issue #190 closed); the committed evidence JSON (`docs/validation/evidence/graph-and-rule-evidence.json`) remains bound to the pre-sign-off SHA-256 (`03fc2d13…`), and a live rerun on the signed file (`da19db46…`) is `NOT_RUN`. Conclusions remain engineering-mechanism verification only, not real product/formula/cross-market evidence.
- **Optional graph driver isolated.** `neo4j>=5.28.8,<6` is isolated in `requirements-graph.txt` (removed from production `requirements.txt`; `knowledge_graph/store.py` lazy-imports it), and `docker-compose.graph.yml` binds ports to `127.0.0.1` only.
- **Workflow actions are pinned to immutable commit SHAs.** Upstream version comments preserve the reviewed releases, and Dependabot is configured to propose weekly GitHub Actions updates.
- **Production CORS configuration is now shared and fail-closed.** The canonical API and retained gateway require explicit non-wildcard `CORS_ORIGINS` in production/industrial mode; a missing value, empty list, or wildcard fails at startup. Development retains its no-credentials wildcard default. This does not make the noncanonical microservice gateway safe to expose; its inbound-auth gaps remain documented.
- **Partial retrieval failures now remain visible to the request and cache policy.** The canonical pipeline records failed recall/fusion/fallback path names as request-scoped degradation, preventing a response built from an incomplete backend set from being written to the shared answer cache. A successful empty result or an authorization-filtered result is not classified as an execution failure.
- Added a concise project README, a current documentation index, contributor guidance, support routing, and focused issue/PR templates. These are repository-governance changes; no runtime capability, API contract, benchmark result, or production-validation state changed.
- Updated the GitHub metadata record to the values read from the live repository on 2026-11-25. Runtime version remains `2.4.0`; no new release is created by this documentation-only change.
- Refreshed transitive frontend build dependencies via reviewed Dependabot PRs #164, #166 and #167; exact-head required CI passed and the resulting exact-main `npm audit` reports zero findings. This does not change runtime/API version or establish a production security audit.
- Pinned the development test runner to pytest 9.2.0: the previous `<9` range excluded the first release fixing CVE-2025-71176, and its floating constraint prevented Dependabot from determining the installed version. Runtime dependencies are unchanged.

### Fixed

- **Development dependencies now have one documented entry point.** `requirements.txt`
  is the runtime set only; `requirements-dev.txt` adds the pytest / pytest-asyncio /
  pytest-timeout / Ruff toolchain that CI installed ad hoc. README and
  CONTRIBUTING now install `-r requirements.txt -r requirements-dev.txt` in an
  explicit Python 3.11 virtual environment, CI installs the same file, and the
  production Dockerfile still installs `requirements.txt` alone.
- **The RAGAS evaluator now requires an explicit dependency security admission.**
  `--require-ragas` exits `8` before importing or calling any evaluator unless
  `RAGAS_SECURITY_APPROVED=1` is set, the programmatic `evaluate()` path returns
  its non-quality unavailable marker without importing the evaluator, the CI
  opt-in job runs strict `pip-audit` before any credential is injected, and the
  real-evaluator integration test requires the same flag. Candidate `ragas 0.4.4`
  imports cleanly and fixes the earlier v0.4.3 import and CVE-2026-6587 issues,
  but its resolved set still contains unpatched `diskcache 5.6.3`
  (`CVE-2025-69872`), so no evaluator was admitted and no evaluation was run.
- **Documentation now matches the implemented contracts.** The `/api/continuation`
  501 behaviour, the RAGAS failure exit codes and the `#production-readiness`
  anchor are corrected, the archived demo capture is described as a synthetic
  rendering with a README navigation entry instead of an implied production
  screenshot, and broken relative links and heading anchors in the data-provenance,
  truth-audit and evaluation-guide documents are repaired.

- Industrial release candidate: reviewed evidence manifest, applicability and identity checks, strict session/readiness behavior, unified infrastructure errors and model asset mounts. Production acceptance remains outstanding.

### Fixed

- **The real-corpus indexer no longer destroys the production Elasticsearch
  index by default.** `scripts/corpus/index_real_corpus_v1_es.py` called
  `ensure_index(recreate=True, confirm=True)` unconditionally, so any invocation
  deleted and rebuilt `cosmetics_docs`; the confirmation was hard-coded rather
  than operator-supplied. The script now refuses to write into an existing
  non-empty index unless the operator passes `--append-epoch` (new epoch) or
  `--recreate --confirm-index <exact name>`. `--profile production` only accepts
  the production index and `--profile experiment` only accepts
  `cosmetics_docs_exp_*`, so an experiment cannot overwrite production evidence.
  `--check-only` reports the index name, document count, epoch buckets,
  provenance classes and content fingerprint without writing anything, and an
  experiment run may not overwrite the committed
  `corpus/real_v1/es_fingerprint.json`. A refused run leaves the existing index
  byte-identical. Tests: `tests/test_real_corpus_v1_safety.py`.

- **External official documents are no longer declared managed-internal.** Both
  `scripts/corpus/build_real_corpus_v1.py` and the indexer declared the two
  government documents `MANAGED_INTERNAL / NOT_REQUIRED`, which let external
  text reach an activatable snapshot with no review decision. They are now
  `UNTRUSTED / PENDING_REVIEW`, resolved through the existing
  `offline.source_trust.TrustRegistry` and bound to the committed source-file
  hash. A production write with unapproved sources is refused; an experiment
  index may stage them only with `--staging-unapproved` and records that it is
  not activatable. No reviewer, approval or trust conclusion is fabricated.
  `corpus/real_v1/SOURCES.md` now separates the official-document basis from the
  third-party INCI-name provenance it cannot settle.

- **The review work package for the 27 candidates now exists and promotes
  nothing.** `scripts/validation/build_real_golden_set_v1_workpackage.py` renders
  `RETRIEVAL_REVIEW_WORKPACKAGE.md`, `ANSWER_GATE_REVIEW.md` and
  `INDEPENDENT_QUERY_PROPOSALS.md`. Each retrieval row carries the question,
  official source and locator, verbatim passage, `doc_id`/`chunk_id`, current
  relevance, difficulty/complexity, possibly-missing passages, a question-
  derivation risk signal, and blank decision/reviewer/date/notes fields. The 3
  no-answer candidates are in a separate Answer Gate table explicitly excluded
  from the Retrieval Recall denominator, and the worksheet states that keyword
  absence is not proof of semantic unanswerability. Six independently written
  user queries are proposals only (`in_dataset=false`). All records stay
  `DRAFT_UNVERIFIED`.

- **The authenticated-ES runtime validation no longer writes to or deletes the
  production index.** `scripts/validation/validate_es_auth.py` used
  `cosmetics_docs` as its scratch index and ended with
  `indices.delete(index=TEST_INDEX)`, so running the validation on a host with a
  real corpus destroyed it. It now uses `cosmetics_docs_validation` and refuses
  to run if that name ever equals the production index. The test index is still
  created, exercised and deleted, which is the point of the validation.

### Changed

- **The retrieval benchmark CLI can now execute the production retrievers (issue
  #18, Blocker A).** `benchmarks/executors.py` supplies the BM25 / dense /
  hybrid-RRF adapters that `benchmarks/runner.py` had always required but only
  tests ever provided, so a CLI run previously stopped with `no real retrieval
  executor is wired for this configuration yet` even when every backend probe
  passed. `--executor real` wires them for each configuration whose live probes
  pass; the default stays `--executor none`, so the old blocked-run behaviour is
  unchanged. The adapters call the production code paths
  (`retrieval.bm25_retriever`, `retrieval.dense_retriever`,
  `retrieval_service.rerank.rrf_fusion`) and derive item identity with
  `benchmarks.relevance.relevance_key`, never raw text. They are fail-closed: an
  unavailable backend raises per query instead of returning `[]`, so an all-empty
  ranking cannot be recorded as a false-success `EXECUTED` run. BiEncoder /
  CrossEncoder rerank configurations stay out of scope until real weights exist,
  and `build_executor` raises for them rather than falling back. **No metric is
  produced**: with no independent corpus every configuration still blocks on
  `corpus_does_not_contain_ground_truth`, so `benchmark result` stays `PENDING`
  and issue #18 stays open. Tests: `tests/benchmark/test_executors.py`.

- **The CLIP query encoder is warmed up at start-up and its normalisation contract is
  uniform.** The shared query-side encoder (`ParallelRecallManager.clip_embedding_service`)
  loads lazily, so the first multimodal request after every process start paid the
  weight load inside the synchronous `clip_sync.timeout_ms` budget, abandoned the attempt
  and returned a thinner result set. `EmbeddingService.warm_up_clip` /
  `ParallelRecallManager.warm_up_clip` now perform the load at start-up; `app.py` and
  `retrieval-service/main.py` call it, and the service exposes the outcome on `/health` as
  `clip.state` (`READY`/`DEGRADED`). A process without CLIP weights still starts and
  reports the degradation instead of raising `model_unavailable` per request. Separately,
  `encode_text_clip` returned an unnormalised vector while `encode_texts_clip_batch`
  L2-normalised; both now return unit vectors, so the query scale no longer depends on
  which entry point was called, and the query side accepts the same optional `device`
  knob as `offline/embeddings.py::CLIPImageEmbedder`. Contract tests:
  `tests/test_clip_warmup_and_normalization.py`. Real CLIP recall quality and any real
  timing figure remain `PENDING` (`VAL-MODEL-002`, issue #8) — no real weights are loaded
  by these tests.

- **The duplicated Rerank implementations are consolidated into one per stage.** The
  repository carried two parallel Rerank stacks: the canonical `retrieval/{bi_encoder,
  cross_encoder_ensemble,rerank_batch_aggregator}.py` and a served copy under
  `retrieval-service/rerank/`. They were not equivalent. The served `cross_encoder` and
  `batch_aggregator` had drifted **behind** the canonical ones — no Platt scaling, no
  tokenizer truncation, no async cross-request aggregation, CPU fallback or SLA-adaptive
  window — so the deployed `retrieval-service` ran a weaker, less observable reranker than
  the online path. The one feature the served copy was **ahead** on, the
  `dedicated_model_available()` / `_rerank_with_dedicated_model()` path in its bi-encoder,
  has been ported into `retrieval/bi_encoder.py`, so no real business path is lost. The
  three served modules now re-export the canonical classes (`retrieval-service/main.py`
  import paths are preserved), and `tests/test_rerank_single_implementation.py` pins both
  the single-implementation identity and a determinism check that `core/pipeline.py` and
  `retrieval-service/main.py` rank a fixed candidate set identically. Rerank quality with
  real CrossEncoder weights remains `PENDING` (`VAL-MODEL-002`, issue #8); this is the
  engineering change, not the quality measurement.

### Fixed

- **`POST /api/query` let the request body choose the session owner, and a blank
  JWT principal slipped past authentication.** The handler used
  `req.user_id or identity.user_id`, so a blank identity fell back to the
  body. A JWT whose `sub` / `user_id` was `""` produced `identity.user_id == ""`,
  and `require_identity` allowed it in non-dev mode because it only compared
  against the literal `"anonymous"`. `ctx.user_id` is the `SessionState` owner in
  `core/pipeline.py`, so this chain let a caller send another principal's
  `user_id` + `session_id` and load that principal's dialog history / locked doc
  ids into answer generation — the cross-principal leak control I in
  `docs/security-regression-coverage.md` claims is closed.
  - `require_identity` now rejects missing, blank, whitespace-only and
    `"anonymous"` principals in non-dev mode via one
    `is_authenticated_principal()` predicate.
  - `/api/query` takes the session owner from `identity.user_id` only; the
    deprecated `QueryRequest.user_id` field is kept for request compatibility but
    is never used for identity resolution.
  - Tests: `tests/test_query_identity_ownership.py` (valid JWT, blank-subject JWT,
    missing token, whitespace subject, dev headers, cross-user `session_id`
    isolation — all through the real `require_identity` dependency) and
    `tests/test_engineering_closeout_regressions.py::test_F4_query_handler_scopes_the_session_to_the_verified_identity`.

- **The async CLIP path reloaded the CLIP weights on every call.** `recall_async_clip`
  constructed a fresh `EmbeddingService()` per call while the sync path reuses the
  manager-scoped encoder fixed in #99/#102. Each async preheat therefore cold-loaded
  the model inside the 0.5s background budget (so it contributed nothing) and held a
  second copy of the weights in memory. It now reuses the shared, warmable encoder.
  No new capability or metric is claimed. Test:
  `tests/test_clip_warmup_and_normalization.py::test_async_clip_reuses_the_shared_warmable_encoder`.

- **A real `--executor real` benchmark run was mislabelled synthetic.** `run_configuration`
  set `synthetic=True` whenever a `retriever_factory` was supplied, and only tests
  ever supplied one — until #108 wired the production executors to the CLI. A
  genuine run would therefore carry `synthetic_retriever: true` and
  `results_are_benchmark: false` even with a real corpus, making the first real
  artifact unpublishable by label.
  - Provenance is now the **retriever's own declaration**: the production
    adapters in `benchmarks/executors.py` set `is_production = True`, and the
    runner labels a run real only when that marker is present. A test fixture
    omits it and is always synthetic. There is no caller-supplied flag to forge.
  - Publication remains the conjunction of independent facts: a configuration
    actually executed (backend probes passed), the golden set is contract
    attributable, and the retriever declared production provenance. No metric is
    produced here; the result still requires an independent corpus and a
    contract-valid golden set.
  - Tests: `tests/benchmark/test_executors.py`
    (`test_the_real_executors_declare_production_provenance`,
    `test_a_production_retriever_run_is_not_labelled_synthetic`,
    `test_a_fixture_retriever_is_synthetic_even_if_it_looks_production_shaped`).

- **Unattributable golden-set samples are excluded instead of silently scored by
  normalized-text matching (issue #86).** `--drop-unattributable` on
  `python -m benchmarks.retrieval_benchmark` removes every sample that fails
  `golden-set-contract/v2` and records the count, the excluded sample ids and
  their machine-readable reasons under `metadata.json → unattributable_filter`;
  if the filter leaves no sample the run refuses with exit code 2 and writes no
  artifact. `--require-integrity` fails on cross-row errors a per-row validator
  cannot see (a `sample_id` used twice, a passage annotated twice). Both flags
  are off by default, so the CLI behaves exactly as before; the committed golden
  set is still 0/301 attributable, so `--drop-unattributable` refuses it (exit 2)
  rather than scoring it. No relevance label and no metric is created; #86 stays
  open. Tests: `tests/benchmark/test_unattributable_filter.py`.

- **A RAGAS comparison against a baseline that never ran reported an improvement.**
  `RAGASReporter.compare_reports` differenced with
  `baseline.overall_scores.get(metric, 0.0)`. A report whose evaluator was
  unavailable carries `overall_scores == {}` by construction
  (`ragas_report.py::build_report`), so every metric resolved to `0.0` and the
  verdict logic printed `✅ 总体提升` for a run whose baseline never executed —
  the fabricated-improvement path the evidence taxonomy exists to prevent. The
  same default applied per category, and to any metric only one side measured.
  - A side with no measured scores, or an explicitly `unavailable` evaluator,
    now yields `verdict="not_comparable"` with the reason in `notes` and **no**
    deltas. A metric present on only one side is skipped and named in `notes`
    rather than differenced against `0.0`. Two runs sharing no metric are
    `not_comparable`, not `mixed` — a mixed verdict claimed a result from zero
    measurements.
  - A report loaded from a file written before `evaluator_status` existed
    defaults to `unknown`. It still carries scores, so it is comparable, but the
    unverified provenance is stated in `notes` instead of being silently
    trusted.
  - `format_comparison_markdown` renders an absent delta as `—`. It previously
    printed `+0.0000 →` for a metric nobody compared, which reads as "measured,
    no change".
  - Adds 9 regression tests (`tests/evaluation/test_ragas_report.py`,
    `TestUnavailableRunIsNotAZero`, `TestCategoryBreakdownNeverReportsZero`).
  - This changes **no** existing score. RAGAS stays `PENDING` (`VAL-RAGAS-001`,
    issue #12); the harness has still never produced a real evaluator result
    here.

- **A metric RAGAS did not return was published as a score of 0.0.**
  `RAGASEvaluator._run_ragas` ended with
  `return {metric: getattr(raw, metric, 0.0) for metric in selected_metric_names}`
  while setting `evaluator_status: available` unconditionally. A renamed metric,
  a per-metric failure or a `NaN` therefore appeared in the report as a measured
  zero, indistinguishable from a genuinely poor score. Missing and non-numeric
  metrics are now omitted from the mapping and named in `_last_warning`; the
  report renders an absent metric as `—`, which is the convention the overall
  block already used and the one `benchmarks/performance.py` and
  `tests/evaluation/answer_eval.py` follow. A run that measured **no** metric is
  reported unavailable instead of as a zero-scored one; a partial run stays
  available, because "did the evaluator run" and "did every metric come back"
  are different questions.

- **A category table cell with no observation printed `0.0000`.**
  `_compute_category_breakdown` ended each metric with
  `sum(vals) / len(vals) if vals else 0.0`, so a category in which a metric was
  never measured was published as "measured, and it scored zero". Such cells are
  now `None` and render as `—`.

- **The load-test runner could republish a stale report as a fresh result.**
  `tests/load/run_benchmark.py::run_benchmark` picked the most recent
  `reports/benchmark/benchmark_*.json` after locust exited. If locust exited 0
  without writing anything, a file left by an **earlier** session was adopted,
  the caller wrote it out under a new timestamp and printed
  `✅ 基准测试完成` — a green load-test result for a run that measured nothing.
  The runner now records its start time and accepts only reports this
  invocation could have produced; it fails explicitly instead of substituting
  history. `reports/benchmark/README.md` documented only the empty-directory
  case, not this one.

- **The load-test HTML report rendered unmeasured values as zero.** Absent
  latency percentiles, request counts, cache counters and the error rate were
  all defaulted to `0` and formatted into a publishable report, including a
  Conclusions section — contradicting `artifacts/performance/README.md`
  ("Not executed is not zero") and `benchmarks/performance.py`. Unmeasured values
  now render as `未测量`, an unmeasured error rate is grey rather than green, and
  `compare_runs` prints `不可比` instead of a percentage computed against a
  zero baseline. This matches the existing convention of `null`, never `0`.

- **A skipped Qdrant check was recorded as a passing check inside the published
  evidence artifact.** `scripts/validation/validate_qdrant_store.py` called
  `_log(True, "redis_check_skipped", …)` when Redis was unreachable, so
  `checks.json` carried a check that never executed with `ok: true` — sitting
  beside four real cache-isolation checks with nothing to distinguish it. Skipped
  checks are now recorded via `_log_skipped` with `skipped: true` and counted in
  `checks_run` but in neither `checks_passed` nor `checks_failed`;
  `check_counts` gained a `checks_skipped` field.
  - The committed `artifacts/qdrant/2026-10-09-qdrant-v1.12.0/` record gains
    `"checks_skipped": 0` in both `checks.json` and `metadata.json`. This is the
    derivation the file's own note already documents — none of its 20 recorded
    checks carries a `skipped` marker — and it is **not** a new measurement: the
    20 checks, the 20 passes and the run itself are untouched.
  - No new evidence is claimed. `VAL-STORE-001` remains `LOCAL_REAL_VALIDATION`
    on deterministic vectors, and Qdrant cluster / HA / throughput / TLS remain
    `PENDING`.

- **The real-BGE smoke gate reported an interrupted download as an available
  asset.** `scripts/smoke_bge_ingestion.py::_model_asset_present` accepted a bare
  `config.json`, so an empty or half-downloaded model directory skipped the
  harness's `EXTERNAL_MODEL_ASSET_REQUIRED` branch (exit 3) and died inside
  `from_pretrained` with exit 1 and a traceback — reporting a missing-asset
  state as a smoke *failure*, and contradicting
  `benchmarks/backends.py::_looks_like_model_dir`, which already requires config
  **and** weights **and** tokenizer assets. The check now matches that contract,
  with 9 tests in `tests/validation/test_model_asset_detection.py`.
  - No weights are added and no model run is claimed. `VAL-MODEL-001` (real BGE
    smoke) remains `PENDING` / `NOT EXECUTED` (issue #8).

### Documentation

- **The microservice Compose gateway is now marked as not safe to expose.** The
  canonical deployment guide states the boundary that was verified in code:
  `docker-compose.microservices.yml` publishes `api-gateway` on host port 8000,
  but only `generation.py` routes authenticate the user; `retrieval.py` /
  `rewrite.py` have no inbound auth, `/v1/recall` trusts caller-supplied
  `user_role_mask` / `user_dept_mask`, and those routes do not attach
  `X-Service-Token` to downstream calls (which the services require). The
  configuration therefore fails closed when `SERVICE_AUTH_TOKEN` is set and is
  unauthenticated when it is unset (dev). It must not be presented as a deployable
  public entrypoint; the canonical runtime remains the monolith. `docs/evidence-map.md`
  carries the same limitation. No microservice was refactored and no new
  deployment mode was added.

- **The retrieval-benchmark documents described the executor as unwritten after
  it had been wired.** `artifacts/benchmarks/README.md` ("Not wired yet"),
  `docs/deferred-runtime-validation.md` (`VAL-RETRIEVAL-001` prerequisite),
  `docs/README.md`, `README.md` and `docs/repository-truth-audit.md` still said
  no real retrieval executor existed for CLI runs. They now record that
  `--executor real` wires the production BM25 / dense / hybrid-RRF adapters and
  that the only remaining execution blocker is the missing independent corpus.
  The six-file artifact contract, the `BLOCKED` semantics, the `REPO_VERIFIED`
  framework / `PENDING` result split and every evidence level are unchanged.

- **The golden-set format validator reported "all compliant" without disclosing that
  0/301 rows are attributable.** `tests/evaluation/validate_golden_set.py` checks field
  presence and shape only; it printed `301 条数据全部合规` and exited 0, so its pass could
  be read as "the relevance labels are validated". Those are different claims. The CLI now
  also runs the `golden-set-contract/v2` measurement and prints `可归因行数: 0 / 301` with
  the named missing fields, states explicitly that a format pass is **not** relevance-label
  validation, and gains `--require-attributable` to turn the 0/301 state into a non-zero
  exit for a real gate. `docs/benchmark-data-quality.md` records the origin trace
  (synthetic fixtures, no corpus, resolvers need a live ES/Qdrant) and the four external
  prerequisites that block issue #86. No identifier, relevance label or benchmark result is
  created; #86 stays OPEN.

- **The README denied evidence that the repository holds.** Four statements
  about `VAL-DEGRADE-001` and `VAL-STORE-001` were false against the canonical
  index in `docs/deferred-runtime-validation.md`:
  - "目前没有测试断言这个端到端后果，也没有 artifact 证明它" — the consequence
    *is* asserted, by `tests/test_evidence_gate_degradation.py`, and
    `VAL-DEGRADE-001` is `EXECUTED` / `REPO_VERIFIED`.
    `docs/production-readiness.md` already said so.
  - "11 项门禁全部 `NOT EXECUTED`" (twice) and "当前状态：全部 `NOT EXECUTED`" —
    the index has **17** entries: 15 `NOT EXECUTED`, `VAL-STORE-001`
    (`EXECUTED`) and `VAL-DEGRADE-001` (`EXECUTED`). The README's own table
    already graded Qdrant as `LOCAL_REAL_VALIDATION`, contradicting the summary.
  - The Production Validation Checklist and the Roadmap marked both executed
    entries as `⬜`, and listed issues #84 / #85 — both **closed** — as open.
- **`LOCAL_REAL_VALIDATION` was "只有这五项，不要扩大" while the repository
  already had six.** `artifacts/qdrant/2026-10-09-qdrant-v1.12.0/` (20/20 checks)
  is graded `LOCAL_REAL_VALIDATION` in `docs/evidence-map.md` and
  `docs/deferred-runtime-validation.md`, and the README's own evidence table
  says so. The count is corrected in `README.md`,
  `docs/architecture-baseline.md`, `docs/production-readiness.md` and the
  `LOCAL_REAL_VALIDATION` definition in `docs/evidence-map.md`. **No new
  validation was performed and no level was upgraded by this change** — the sixth
  item was already executed and already graded; only the count was wrong. The
  "do not expand this list" instruction is retained.
- **The runbook procedure count was 8 across six documents; the runbook has
  11.** Corrected in `README.md`, `docs/architecture-baseline.md`,
  `docs/pre-launch-checklist.md`, `docs/operations-guide.md`,
  `docs/repository-truth-audit.md` and `docs/evidence-map.md`. The 5 SLO
  objectives are correct and unchanged.
- **`README.md` contradicted itself on the microservices.** Two places said
  "六个微服务目录中 5 个按现状不可启动" while a third (line 197) said all six
  `main.py` import and are asserted in subprocesses by
  `tests/test_microservice_imports.py` — which is what issue #84 recorded and
  fixed. Both stale statements now describe the accurate boundary: importable
  but not container-verified and not integrated.
- **`DATA_PROVENANCE.md` claimed "当前 12 项" over a 14-row table** while
  `check_public_repository_boundary.py --list-datasets` enumerates 13
  data-extension files. Rather than swap one fragile integer for another, the
  sentence now names the command that computes it — the same choice the README
  makes for its deliberately unpinned counts.

### Governance

- **The public-metadata record understated what is still published.**
  `docs/finalization/DATA_REVIEW_BACKLOG.md` stated that the published archive
  tags point at trees containing "只有技术文档，**没有**职业文件". That is true
  for career *files* — no `RESUME_CLAIMS.md` or `INTERVIEW_GUIDE.md` is in those
  trees — but it is materially incomplete: three published tags
  (`archive/chore-final-interview-readiness-audit-336e325`,
  `archive/chore-governance-lineage-22-24-bf788b5`,
  `archive/chore-repository-truth-reconciliation-20261002-9b4d4da`) point at a
  `docs/interview-evidence-map.md` that carries a third party's
  production-scale table (corpus size, image count, internal user count,
  short-burst QPS, production serving hardware, model migration, company award)
  together with a first-person `Interview framing:` section. Any visitor can
  open these at `/tree/<tag>/docs`.
  - The neutralization list was also incomplete. PR #94, #96, #93, #92 and
    Issue #47 / PR #57 bodies still carry their original wording, including a
    third party's product name and a direct SHA pointer to the résumé document.
    These are now listed as **pending human decision** rather than described as
    handled.
  - **No history was rewritten, no tag was deleted, no PR or Issue body was
    edited, and no commit is amended.** Rewriting history and deleting shared
    tags are irreversible and require separate authorization under the existing
    policy; editing published PR/Issue bodies is an outward-facing change that
    needs a per-item judgement, not a bulk scan. This change only makes the
    record accurate.
  - The section now also states the limit that matters most: both boundary
    guards (`check_public_repository_boundary.py` and
    `check_repo_consistency.py`) are **working-tree** guards built on
    `git ls-files`. Everything recorded in that section is invisible to them, so
    a green CI run must never be read as "the public repository has no residual
    career or third-party content".
  - Reachable-by-SHA objects and the separate question of a different, earlier
    codebase in history under a second author identity remain **unresolved** and
    are still governed by the same "revoke → assess → authorize" ordering.

### Not verified here

- No real model was loaded, no vLLM server was started, no retrieval benchmark
  was executed and no performance run was performed. Every evidence level,
  every `PENDING` / `NOT EXECUTED` entry and every missing metric in this entry
  is unchanged by this release.
- `scripts/smoke_bge_ingestion.py` was exercised only through its asset-detection
  branch; no BGE, CLIP, PaddleOCR, CrossEncoder, NLI or Qwen weight exists in
  this environment.
- The stale-report fix for `tests/load/run_benchmark.py` was verified by reading
  the call path, not by running locust against a live API.
- No claim is made or upgraded about CLIP vector-space consistency,
  `VAL-MODEL-002`, or the retrieval quality of any recall path.

### Fixed

- **The query-side CLIP text encoder could never run.** `clip_visual` is one of
  the four dynamic recall paths, but it could not contribute a single hit on any
  request: `EmbeddingService.encode_text_clip` and `encode_texts_clip_batch` read
  `self.clip_processor` and `self.clip_model`, and neither accessor existed on the
  class. `__init__` still initialised the private attributes behind them, so the
  call raised `AttributeError` *before* any model load — meaning this was not a
  missing-weights condition that a smoke test would surface, it failed for every
  input regardless of what was on disk.
  - `retrieval/parallel_recall.py::_recall_clip` catches per-path exceptions and
    returns `[]`. That is the right behaviour for one recall channel failing and
    the wrong place for an unconditional defect to hide, because the visual path
    then contributed nothing while the request still answered from the other
    paths. `core/pipeline.py::_should_use_clip_sync` could still select the path
    and still observe `clip_sync_timeout`, and RRF still applied the `clip_visual`
    weight of `2.0` to a path that returned nothing.
  - Root cause: every other CLIP test substitutes the encoder — the suite defines
    its own `encode_text_clip`, patches `models.embedding_service.EmbeddingService`
    or uses `MagicMock` — so no test executed the real method body. 3094 passing
    tests could not see it.
  - Added `clip_processor` / `clip_model` lazy properties mirroring the existing
    `bge_tokenizer` / `bge_model` accessors, reading
    `embedding.image_clip.model_path`. The configured CLIP path was already in
    `config.json`; nothing had ever read it. `EmbeddingService.__init__` gained an
    optional `clip_model_path`, and it is deliberately independent of the existing
    `model_path` argument so a BGE override cannot repoint the visual encoder at a
    text-only model.
  - **The gap that let it ship is now closed.** `tests/test_embedding_service_clip_encoder.py`
    drives the real encoder bodies and the real `_recall_clip`, stubbing only the
    `transformers` surface (no CLIP weights needed) and the Qdrant boundary.
    Reverting the two properties turns 6 of its 9 tests red, including the one that
    closes the original gap (`test_recall_clip_reaches_the_real_encoder`, which
    reproduces the `AttributeError` through the real `_recall_clip`). The 3 that stay
    green cover the separate `clip_model_path` constructor change and do not depend on
    the accessors.
  - This makes the existing `docs/evidence-map.md` entry for CLIP visual recall
    accurate rather than aspirational — it already claimed
    `REPO_VERIFIED (adapter) / PENDING (real weights)`, which described the
    ingestion side in `offline/embeddings.py::CLIPImageEmbedder` and did not
    account for the broken query-side counterpart. Real CLIP recall quality still
    needs real weights and stays `VAL-MODEL-002` / issue #8. No retrieval
    metric, latency figure or benchmark result changes, because none was ever
    produced on this path.

### Fixed

- **The CLIP visual recall path failed three more ways after the encoder fix, each
  invisible from the outside.** The encoder fix made the query side reachable for the
  first time, which exposed what was behind it.

  - **The centroid discriminator component could never contribute.** `core/pipeline.py::_should_use_clip_sync`
    compared `EmbeddingService.encode_text(query_text)` — BGE, 768-d — against the image
    centroid, which is CLIP, 512-d. `np.dot` raised `ValueError: shapes (768,) and (512,)
    not aligned` on every call, the surrounding `except Exception` logged it at `debug`,
    and `centroid_score` was left at `0.0`. PRD §4.5's third component was dead code and
    visual routing ran on the keyword and intent components alone. The query side now
    uses the CLIP text encoder, which shares the joint projection space with the image
    vectors, and `models.embedding_service.clip_cosine_similarity` refuses to return a
    number for mismatched lengths, non-finite norms or zero norms rather than padding,
    truncating or coercing one side to match the other. `get_image_centroid` keeps its
    signature; `image_centroid_with_status` additionally distinguishes an empty collection
    from a Qdrant failure, ragged vectors, a dimension mismatch and a zero norm. Keyword
    and intent routing are unchanged, and a degraded centroid stays fail-open: it stops
    contributing to the score instead of blocking the request.

  - **A healthy zero-hit recall was indistinguishable from a failure.** `_recall_clip`
    returned `[]` for both, so the aggregate degraded-path warning — which only fired when
    the whole request returned fewer than 10 documents — stayed silent on an otherwise
    healthy request, and no per-path metric existed. `_recall_clip` still returns
    `list[RecallResult]`, so the RRF, RBAC and Evidence Gate contracts are untouched, but it
    now also publishes a `ClipPathStatus` over a closed vocabulary: `ok`, `empty`,
    `model_unavailable`, `encode_failed`, `qdrant_failed`, `dimension_mismatch`, `timeout`,
    `busy`, `unknown`. Only `ok`, `empty` and `unset` are non-failures, so a real zero-hit
    recall is never counted as an outage and an outage is never reported as a healthy zero.
    Failure reasons are classified from exception types into a bounded token set; a query,
    a document id or an exception message never reaches a log line or a metric name.
    Timeouts, missing weights and a wrong vector dimension are now separable. Metrics reuse
    the existing collector through `MetricsCollector.record_clip_path_attempt` — no parallel
    monitoring stack. Documents matched but hidden by authorization are counted separately
    from degradation, so a permission boundary cannot be misread as an outage.

  - **The 120 ms budget bounded nothing, and the weights never persisted.** The per-call
    `ThreadPoolExecutor` ran `shutdown(wait=True)` on context exit, so a timed-out attempt
    still blocked until the load finished — measured at 1502 ms against the 120 ms budget —
    while a fresh `EmbeddingService` per request turned lazy loading into a full weight
    reload on every multimodal request. The attempt now runs on a long-lived single-slot
    pool shared by the manager, and a timeout abandons the attempt instead of joining it.
    A request never waits for a weight load it did not start: while an attempt is in flight,
    the next one fails fast as `busy` instead of queueing, so the queue cannot grow without
    bound under a slow model. The service is created once per manager, so the weights load
    once per process. Inference cannot be cancelled safely, so isolation and reclamation are
    explicit: an abandoned attempt keeps running on the single worker, its result is
    discarded, and the slot is released when it actually finishes.

  `tests/test_clip_path_contract.py` covers all three. Reverting the latency work turns 11
  of its tests red and reverting the encoder choice turns 2 red, including the one asserting
  that a visually-relevant query with no visual keyword still routes on the centroid alone.

### Known limitations

Still open after the fixes above, recorded rather than silently left:

- `encode_text_clip` returns an unnormalised vector while `encode_texts_clip_batch`
  L2-normalises. Harmless — the image collection is created with `Distance.COSINE` and
  validated as such in `offline/qdrant_writer.py`, Qdrant normalises internally, and the
  centroid component now normalises both operands through `clip_cosine_similarity` — but the
  two encoders do not share one documented return contract. The query side also has no
  `device` argument, unlike `offline/embeddings.py::CLIPImageEmbedder`.
- A shared CLIP encoder means the first request after process start still pays the weight
  load. It now abandons that attempt at the budget instead of blocking on it, and the load
  completes on the background worker so later requests reuse the weights — but there is no
  explicit start-up warm-up, and the cost with real weights is unmeasured. Real CLIP timing
  remains `PENDING` under `VAL-MODEL-002`; no latency or throughput figure is claimed here,
  and the 120 ms budget is a configuration value, not a measured end-to-end SLA.

### Fixed

- **The Evidence Gate raised its own confidence when a check failed.**
  `_compute_doc_consistency` returned a fixed `0.8` whenever the NLI call raised. That is a
  *raised* default rather than a neutral one: a successful check that found contradictions
  scores below `0.8`, so an NLI outage made the gate more permissive than a working check and
  `w4 · 0.8` was added to the evidence score. It now fails closed — the component contributes
  nothing — which is the direction already documented for missing rerank weights
  (`VAL-DEGRADE-001`). The degraded state is reported through
  `gate_mode="fail_closed_doc_consistency_unavailable"` and reset per evaluation, so a previous
  request's failure cannot mark the next one. `tests/test_evidence_gate.py` had asserted the
  `0.8` default as intended behaviour; that assertion is replaced by the corrected contract.

- **The deployed retrieval service gated requests with a weaker Evidence Gate.**
  `retrieval-service/rerank/` carried its own copies of `evidence_gate`, `answer_gate` and the
  bi/cross encoders. `retrieval-service` is a deployed microservice
  (`docker-compose.microservices.yml`, port 8200, reached by the API gateway), and its Evidence
  Gate copy had no fail-closed marker, ignored `weights_override`, `thresholds_override` and
  `conservative_mode` entirely — so PRD §4.4's conservative threshold raise never applied on that
  path — and carried the same `0.8` default. `evidence_gate` and `answer_gate` now re-export the
  canonical hardened implementations from `retrieval/`, so both deployments share one gate. The
  reranker duplicates are left in place deliberately: the service bi-encoder has a
  `dedicated_model_available` path the canonical one lacks, so collapsing them is a behaviour
  change rather than a mechanical swap, and is tracked as follow-up.

- **Provenance was discarded at the rerank boundary.** `RerankResult` had no `source_path`,
  `content_hash`, `chunk_id` or `metadata` fields, and both bi-encoders built it from the recall
  result without carrying them — even though `RecallResult.metadata` already carried them from the
  Qdrant payload. Since the evidence gate and the final citations are built from reranked
  results, a citation could not state where a passage came from. `RerankResult` now carries the
  three named fields plus `metadata`, both bi-encoders populate them, and the CE ensemble already
  mutates candidates in place so it preserves them.

- **A refusal response listed the documents it had retrieved.** `evidence_locked_doc_ids` is
  populated before generation and the API returns it unconditionally. The Evidence Gate rejection
  returns before that point and was already correct, but the Answer Gate rejection returned after
  it, so a refused answer still named the retrieved documents. The Answer Gate path now clears
  the list, keeping the two refusals consistent. The ids remain gated by RBAC either way; this
  removes an enumeration of documents that supported no answer.

- **`auth/user_identity.py` was a second, unwired authentication implementation.** It was
  superseded by `common/auth.py` (documented as migrated from it), had no importer, no test, no
  CI or script reference, and no dynamic-import path to reach it. Its docstring still advertised a
  `anonymous / super_admin` fallback that the code no longer had. Two authentication
  implementations in one repository is a standing hazard — a fix to the live one need not reach
  the dead one — so it is deleted rather than left as an unwired near-copy.

- **`POST /api/continuation` answered 200 with an empty stub.** It returned
  `{"answer": "", "has_more": false}`, which a client cannot distinguish from a real, empty
  answer, and it was documented as "简化版" (simplified). The feature was never implemented, so
  it now returns **501 Not Implemented** with an explicit error body rather than inventing
  continuation behaviour; the session is still resolved so the authorization path is unchanged and
  an unauthenticated caller is still rejected first.

- **`QueryRewriter._call_llm` ignored its own configuration.** It built a `payload` from
  `query_rewrite.max_output_tokens` and `temperature`, then called the endpoint with a hardcoded
  `max_tokens=192` and read only `temperature` off the payload. The configured value happened to
  be 192, so the setting was inert rather than visibly wrong: changing it in `config.json` would
  have silently done nothing. Both settings now reach the call. The call still logs and re-raises,
  leaving the degradation decision with its callers, and remains outside the router's resilience
  contract as documented on `StatelessRouter.route_completion`.

### Added

- **Every artifact that quotes dataset text now identifies itself, by resolving
  the dataset rather than assuming it.** The fixtures name real regulation
  instruments next to invented limits, so a sidecar does not travel with a file
  that gets forwarded. The benchmark and RAGAS writers — the paths a reader is
  actually most likely to copy out of — carried the dataset `question`,
  `contexts` and reference answer with no marker at all.
  - `benchmarks/provenance.py::dataset_data_provenance(path)` is the single
    source, and it looks the path up in `DATA_MANIFEST.json`. `--dataset` accepts
    any JSONL, so a hardcoded `SYNTHETIC` claim would be a false statement the
    moment someone points the benchmark at a licensed corpus — and labelling real
    data as fabricated is worse than saying nothing.
  - A declared synthetic fixture gets the full notice; any other declared class
    gets its own; **a path that is not in the manifest gets
    `data_class: UNCLASSIFIED` and `carries_real_regulatory_claims: null`**, with
    no notice. An unverifiable path receives no claim in either direction.
  - Written into `artifacts/benchmarks/<run>/metadata.json`, into **every row** of
    `per_query_results.jsonl`, into `report.md` (first line below the title), and
    into `ragas_report_*.json` plus its Markdown rendering above the header block.
  - `to_json_dict` and `write_per_query_jsonl` take the provenance as a required
    argument rather than defaulting it, so a caller cannot emit a row without
    stating the dataset it was scored against.
  - `EvaluationReport` defaults to `UNCLASSIFIED` / `None`, not `SYNTHETIC` /
    `False`: a report written before these fields existed has no provenance, and
    defaulting it would turn an absence into an affirmative claim about a dataset
    this process never inspected.
  - Purely additive: no scoring field, metric key or report column changes, so an
    artifact written before this change still compares against one written after.
- **Per-asset disclosure declarations in `DATA_MANIFEST.json`**, enforced by
  `check_public_repository_boundary.py`: `carries_real_regulatory_claims`,
  `record_marker` (`inline:<field>` / `file` / `none`),
  `regulatory_shaped_fields`, and `record_marker_absent_reason` — required
  whenever `record_marker` is `none`. The point is that "we did not fix this"
  becomes a tracked, reviewable statement instead of an omission; an asset with
  no self-describing record now fails CI unless it says why.
  - `regulatory_shaped_fields` records, per asset, which keys quote a regulation
    instrument or a limit-shaped concentration, with the measured counts in
    `regulatory_shaped_fields_evidence`. A tool building a redacted view or an
    external excerpt can act on it without parsing content.
  - An `inline:<field>` marker is **verified against the records**: the guard
    reads the asset and fails if the named field is absent from any record, or if
    the file's shape is not a record list. A declared marker that is not in the
    records would let CI report a self-describing asset while every forwarded
    record still reads as authoritative.
- `tests/benchmark/test_synthetic_disclosure.py` — reads the real writers rather
  than re-describing them, because the failure being guarded is a writer that
  quietly stopped emitting the field.

### Changed

- **Synthetic fixture generator no longer emits real regulatory identifiers.**
  `data/mock_generator.py` produced documents titled `GB/T <n>-<year>` / `QB/T` /
  `NMPA` / `HFJB` / `EU` / `FDA` / `ASEAN`, laid out with standard clause
  numbering, carrying real INCI names and real CAS numbers next to invented
  limits (烟酰胺 ≤5%, 视黄醇 ≤0.3%, 铅 ≤10 mg/kg, 汞 ≤1 mg/kg). A single
  generated `.txt` was indistinguishable from a real technical standard. It was
  also outside the data-manifest's reach: the manifest enumerates by data-file
  extension, and a `.py` generator is neither.
  - Identifiers are now drawn from one invented series — `DEMO-STD-*` /
    `DEMO-GRP-*` / `DEMO-REQ-*` / `DEMO-ACT-*` / `DEMO-TRACE-*`, placeholder CAS
    `000-00-0` — the same series `docs/demo/synthetic_corpus.json` already used.
    Limit values stay fictional. Replacing an invented number with a real one
    would require a source and a licence; inventing more of them would widen the
    problem.
  - Every generated file opens with a synthetic notice; `metadata.jsonl`,
    `ingredients.jsonl` and `formulas.jsonl` carry `data_class: "SYNTHETIC"` and
    `carries_real_regulatory_claims: false` per record; a `DATA_PROVENANCE.md`
    sidecar is written next to the output.
  - `tests/test_mock_generator.py` keeps its four structural assertions (the
    `inci_name` field is now `act_code`) and adds five that pin the disclosure
    contract, including a scan of the generated output for real instruments and
    registry numbers.

### Guarded

- **Boundary guard check 6 — fabricated regulatory authority**
  (`fabricated_regulatory_authority_violations` in
  `scripts/check_public_repository_boundary.py`). Two findings, both about a
  synthetic source naming a real instrument, registry or standard number: the
  identifier alone, and the identifier paired with a limit-shaped value. Scoped
  to generator sources on purpose — the provenance documents name real
  instruments *because* they have to declare which families of content are
  fabricated, and a repository-wide rule would fire on the disclosure.
  - The pair is correlated across a whole record rather than one physical line,
    so putting `"code"` and `"limit"` on separate lines of the same dict does
    not pass. A generator that emits a real standard prefix with no limit on
    the same record is reported too.
  - A disclosure marker carried as a **data field** (`"data_class": "SYNTHETIC"`)
    is not disclosure: it is metadata the generator emits into the output next
    to the offending value. A **comment** is, because a comment does not travel
    with the row into the generated file.
- **`docs/finalization/DATA_REVIEW_BACKLOG.md` is exempt from the two career
  checks only.** It is a boundary-policy document whose job is to report removed
  career material. The credential, third-party-identity, fabricated-authority,
  manifest and link checks still read it, so a leaked key in it still fails.

### Declared

- `DATA_PROVENANCE.md` §4 gains the ordering rule for the "real name + invented
  limit" hybrid: change the identifier first, then strengthen labelling, and
  admit real regulation text only with a source, a licence and a regression test.
  §2 now records that a fixture *generator* is subject to the same boundary even
  though it is not a data file and does not appear in the manifest.
- **Public metadata normalization.** Issue and pull-request titles and bodies
  that framed the repository as a job artefact were rewritten in neutral
  technical language, and prior-organization production figures were replaced by
  a reference to their `HISTORICAL_PRODUCTION` classification instead of being
  restated. Technical background, the reason for each change, the outcome and
  every commit / PR / issue reference are unchanged. No Git object, ref, tag or
  branch was touched; the metadata audit is recorded in
  `docs/finalization/DATA_REVIEW_BACKLOG.md` §3.
- **Measured inventory of the mixed-form fixtures**, per file and per field, with
  the counts of rows quoting a regulation instrument and rows carrying a
  limit-shaped value. Recorded in `docs/finalization/DATA_REVIEW_BACKLOG.md` §1.2
  and mirrored as `regulatory_shaped_fields` in `DATA_MANIFEST.json`, so the
  claims are checkable rather than descriptive.
- **The dataset change that would close the remaining gap is analysed but not
  performed.** Adding a per-record `_data_class` to the JSONL fixtures is a
  dataset version change, not a metadata edit: `golden_set.jsonl` has a pinned
  sha256 recorded in a test and in `docs/validation/rag-eval-readiness.md` as a
  measured 0/301 contract result, `annotation_workpackage_v1.jsonl` is
  byte-compared to its generator output, and `sample_id` is derived from the line
  index. The audit of every parser, indexer and evaluator found none of them
  rejects an unknown top-level key, so a purely additive field is safe — and
  `question` / `contexts` must not be touched, because those are the retrieval
  query and the retrieval ground truth. Full blast radius and the recommended
  minimal change are in `docs/finalization/DATA_REVIEW_BACKLOG.md` §1.4, awaiting
  a decision. No regulatory value was replaced with an unverified number.

### Added

- **Public repository boundary guard** (`scripts/check_public_repository_boundary.py`,
  81 tests in `tests/test_check_public_repository_boundary.py`, wired into the
  `test` and `evaluation-guard` CI jobs). It answers a question
  `check_repo_consistency.py` does not: whether anything belonging to a person's
  career, a prior employer's operations, or an unlicensed data asset is still
  reachable in the working tree.
  - Checks career-material filenames and content, prior-organization identity,
    production hardware facts, business-scale figures, high-risk credential
    shapes, data-declaration presence, manifest/tree drift and broken markdown
    references in the boundary documents.
  - **Explicitly does not** flag normal engineering vocabulary. `Query Rewrite`,
    `Candidate Ranking`, `Checkpoint Resume`, `resume the ingestion run` and
    `rerank candidates` are asserted-clean in tests, because a guard that has to
    be loosened for product terms is a guard that gets deleted.
  - Placeholder credentials in `.env.example` are allow-listed by **value**, not
    by file, so the same placeholder shape appearing in application code is
    still reported.
  - Skips prose scanning in `.jsonl` fixtures and lockfiles, which cannot carry
    a claim but can carry a string.
- **Data provenance contract**: `DATA_PROVENANCE.md` (per-file provenance, the
  sensitive-data audit result, the regulatory-content caveat and the
  history-accessibility statement), machine-readable `DATA_MANIFEST.json`, and
  sidecar notes in `tests/evaluation/`, `tests/evaluation/golden_set_v2/` and
  `offline/`. Every tracked data asset is classified; a new one that is not
  registered fails CI.
- **Manual review backlog** (`docs/finalization/DATA_REVIEW_BACKLOG.md`) for
  material whose licence provenance or technical correctness cannot be confirmed
  automatically.
- **Gitleaks scan** (`gitleaks-action@v3`) in `.github/workflows/security.yml`,
  alongside the existing TruffleHog job. TruffleHog runs `--only-verified` by
  design, so it cannot see a revoked or never-issued credential; Gitleaks
  covers that half by pattern and entropy, with no verification required.
  On a `pull_request` event the action scans the commit range the PR
  introduces, not the whole history — a separate full-history scan (210
  commits, 1583 blobs) was run for this pass and its six findings are recorded
  in `.gitleaksignore`, each with its blob re-checked.
- **Boundary guard: data assets are found by extension, not by directory.**
  `tests/integration/testdata/queries.json` shipped unregistered because the
  candidate list was a directory glob list, which made the classification
  requirement opt-in. It is now extension-driven, so a fixture added to any
  new directory must declare itself; configuration and lock files are excluded
  by explicit path.
- **Boundary guard: a `SYNTHETIC` manifest entry without a `marker` is an
  error.** The class exists to force a disclosure, so an entry that omits the
  marker declared "fabricated" without telling any reader.

- **Real CrossEncoder rerank validation** (`retrieval/rerank_validation.py`).
  The second-stage reranker has only ever run its deterministic fallback here,
  and the fallback returns BiEncoder order with `ce_score_ensemble = 0` — so a
  fallback run is indistinguishable from a reranking run unless something labels
  it. Every result now carries `provenance`, and `is_reranking_evidence` is
  true only when `status=OK` **and** `provenance=cross_encoder`.
  - `python3 -m retrieval.rerank_validation --smoke | --compare`, with
    `--require-real` exiting `3` (pending) when the weights are absent.
  - The real-vs-fallback comparison **omits** `top1_rate_delta` rather than
    reporting `0.0`: a fallback-vs-fallback comparison measures nothing, and a
    zero would read as "no improvement" instead of "not measured".
  - Never downloads weights; loading is attempted only from configured local
    paths, asserted by a source-level test.
- **Per-request run audit** (`core/run_report.py`, surfaced on `/api/query`
  behind `RAG_AUDIT_REPORT=1` so the default response shape is unchanged).
  Distinguishes `executed` / `skipped` / `not_reached` / `degraded` — a stage an
  earlier gate prevented is not a stage routing omitted, and a log line cannot
  tell them apart. Records rerank provenance, gate mode, outcome, git SHA and
  hardware, and never fails a request.
- **GPU topology acceptance gate** (`router/gpu_gate.py`). `config.json` declares
  a two-GPU Qwen3-14B/4B topology; the gate measures endpoints, weights and
  visible GPUs, and surfaces that `deployment_mode=development` means the 14B
  path is never called. It is structurally incapable of emitting a throughput
  number: `gpu_metrics_measured` is always `False` and a test asserts the module
  contains no timing or percentile construct.
- Cross-identity RBAC regression (`tests/test_rbac_cross_identity.py`, 31
  tests) across role, department and cache partition, including the fusion-order
  case where one path returns a document as if the store pushdown had not
  applied. The file asserts its own scope: no store client is constructed.
- Consistency guard `check_rerank_evidence_vocabulary`, keeping the provenance
  labels and the "the GPU gate never measures throughput" statement in sync with
  the code. Verified to fail on real drift.

### Changed

- **Fabricated regulatory content is now labelled as fabricated.** The synthetic
  fixtures in `offline/finetune_data.json` and `tests/evaluation/golden_set*.jsonl`
  quote real regulation names (`《化妆品安全技术规范》`,
  `《化妆品监督管理条例》`, `《化妆品标签管理办法》` …) next to invented
  concentration limits, and assign "maximum permitted concentration" values to
  common functional ingredients that are not on any restricted-substance list.
  The fixtures are kept — they give the retrieval, rerank and gate paths an
  input of realistic shape — and are now explicitly documented as fictional
  placeholder content that must not be used for compliance, formulation or
  ingredient-limit decisions. `DATA_PROVENANCE.md` §4 states the boundary and
  the review backlog lists the specific assertions.
  No retrieval metric is published, so nothing measurable changes.
- Every remaining third-party production fact was removed from the working tree:
  `docs/final-canonical-runtime-audit.md` (which enumerated eleven figures in
  one row), `docs/slo-runbook.md`, `docs/evidence-map.md`, `docs/README.md`,
  `docs/repository-truth-audit.md`, `docs/repository-metadata.md`,
  `docs/demo/README.md`, `docs/finalization/` (four files), `CHANGELOG.md`,
  `app.py` and `tests/test_runtime_api_metadata.py`. A generic dual-GPU *design
  target* is retained; a production hardware model is not.
  `HISTORICAL_PRODUCTION` survives only as a legacy taxonomy label carrying no
  figures.

### Fixed

- `run_smoke`'s pending branch dropped `git_sha` and `hardware`, so the artifact
  for the state this repository is actually in carried `git_sha: null`.

### Recorded, not changed

Three behaviours are pinned by tests and left alone, because none is a proven
safety defect and a fix would cost correctness or change a public contract:

- `AnswerGate.verify(top_doc=None)` returns `passed=True` unconditionally. It is
  **unreachable** on the online path — reaching the call requires passing the
  Evidence Gate, which rejects empty candidates — verified by execution.
- `_compute_agreement_score({})` returns `0.35`, higher than a genuine
  single-path run (`~0.19`). Not exploitable: all paths empty means
  `rerank_results` is empty and the gate rejects first.
- A vLLM timeout returns **HTTP 200**, not the documented 503, because
  `VLLMGenerationError` does not inherit `InfrastructureError`. Changing the
  HTTP contract is a deployment decision, so it is left to an operator.

### Changed

- **Retrieval benchmark: multi-passage ground truth is no longer collapsed to one
  passage.** `benchmarks/dataset.py` kept only `contexts[0]` whenever a row carried
  a stable identifier, so a query with four supporting passages was scored against
  one and `Recall@5` read `found / 1` instead of `found / 4` — a single hit read as
  perfect recall. All ground-truth passages are now scored. A row that pairs one
  flat `doc_id`/`chunk_id` with several passages cannot say which passage it names,
  so it is refused with `AmbiguousRelevanceIdentityError` instead of being scored
  against a subset; single-passage rows keep their previous behaviour.
- **Relevance identity is now `doc_id::chunk_id`**, not `doc_id` alone
  (`benchmarks/relevance.py::relevance_key`). Every chunk of a document shared one
  key, so one retrieved chunk scored as a hit for all of them. Ground truth and
  retrieval executors must both use this function — if they disagree about what
  "the same passage" means, every metric silently reads zero.
- **A fixture ranking can no longer be published as a benchmark result.**
  `benchmarks/retrieval_benchmark.py` hardcoded `synthetic_retriever: false` and
  `results_are_benchmark` ignored it, so a scripted ranking over a contract-valid
  dataset carried `results_are_benchmark: true`. Both are now derived from what the
  run actually did. Two tests asserted the old behaviour and are corrected.
- **`attributable` honours `--min-valid-fraction`** instead of demanding 1.0 while
  ignoring the flag, which recorded a dataset an operator had explicitly waived as
  non-attributable.
- **Relevance grades were discarded by the runner**, which passed bare keys to
  `score_ranking` instead of `RelevantItem`.

### Added

- **Corpus fingerprint and golden-set correspondence measurement**
  (`benchmarks/corpus.py`). `probe_corpus` previously returned "unavailable"
  without issuing a single query. It now fingerprints the configured Elasticsearch
  index and Qdrant collection (document/point count plus an order-independent
  content SHA-256) and reports what fraction of the golden passages they contain.
  Read-only by construction: building a corpus from the golden passages would make
  recall self-referential, and that shortcut is still refused. Every artifact
  records the result under `metadata.json → corpus`, including blocked runs.
  Measured on this host against the live services: **0 of 60** sampled golden
  passages present; the run stays `BLOCKED` for a stated, reproducible reason.
- **Annotation review lifecycle** (`benchmarks/annotation.py`,
  `golden-set-annotation/v1`). `review_status` is required and has no default, so
  a record cannot be an LLM proposal and a reviewed label at the same time.
  `DRAFT_UNVERIFIED` is never scorable; promotion to `REVIEWED` requires a named
  reviewer and, for a model candidate, records `promoted_by`. Self-review is
  rejected, and records are bound to a `corpus_version` **and** its SHA-256.
- **Graded relevance** (0 not relevant / 1 partially / 2 highly) with
  `ndcg_graded`. Binary Recall/Hit/MRR are unchanged; a dataset with no grades
  produces exactly the numbers it produced before.
- **Golden-set v2 annotation workspace**
  (`tests/evaluation/golden_set_v2/`): JSON Schema, work order and a generated
  backlog of outstanding decisions. `annotations_v1.jsonl` is committed **empty** —
  the annotation pass has not been performed and no record was synthesised.
- `scripts/validation/audit_annotations.py` — audits a v2 annotation dataset,
  fails closed on malformed / duplicate / unreviewed records, and can emit the
  human work order.
- Model identity is resolved instead of hardcoded `None`
  (`benchmarks/provenance.py::model_identity`): a present weights directory yields
  a revision, an absent one yields `present: false`, which distinguishes "not
  installed" from "unknown".
- Tests: `tests/benchmark/test_corpus.py`,
  `tests/benchmark/test_multi_relevant_metrics.py`,
  `tests/evaluation/test_annotation_lifecycle.py`,
  `tests/integration/test_retrieval_benchmark_blocking.py`,
  `tests/runtime/test_live_corpus_probe.py` (live probe under
  `RUN_RUNTIME_VALIDATION=1`).

### Changed

- `benchmarks/golden_set_contract.py` additionally requires `review_status` and
  `source` in the provenance block; a row that is not `REVIEWED` is `INVALID` with
  reason `annotation_not_reviewed:<status>`, and an out-of-vocabulary relevance
  grade is rejected. The committed dataset remains **0 / 301 valid**, so this does
  not change the dataset's status.
- `tests/benchmark/conftest.py` stubs the corpus probe by default so benchmark and
  integration tests do not depend on a live index. Tests about the probe itself use
  fake stores and opt out via the new `real_corpus_probe` marker.
  - Note: 20 pre-existing tests still reach the network through
    `probe_bm25`/`probe_dense`. Unchanged by this work — verified by comparing
    against the parent tree under blocked sockets.

### Added (earlier in this cycle)

- **Golden-set v2 data contract** (`benchmarks/golden_set_contract.py`,
  `golden-set-contract/v2`; issue #86). Every sample must carry a stable
  `sample_id`, a resolvable `(doc_id, chunk_id)` per annotated passage in a named
  `corpus_version`, an explicit `visual_required` boolean, a `complexity_label`,
  and annotation provenance (`annotator` / `method` / `annotated_at` /
  `reviewed_by`). Missing fields are marked `INVALID` with a machine-readable
  reason; nothing is guessed. Existence-only Qdrant/Elasticsearch resolvers prove
  identifiers against a real index, so a retriever's own output can never become
  ground truth.
  - `scripts/validation/validate_golden_set_contract.py` fails closed (exit 1) on
    any invalid row. The committed dataset measures **0 / 301 valid**.
  - `python -m benchmarks.retrieval_benchmark --require-contract` refuses to run
    on a non-attributable dataset, and every artifact now records
    `dataset_contract` / `attributable`; `results_are_benchmark` is
    `any_results AND attributable AND NOT synthetic_retriever`, so neither
    normalized-text matching nor a fixture ranking can be published as a benchmark
    result.
  - `tests/evaluation/test_golden_set_contract.py` pins the fail-closed behaviour
    for chunk-boundary changes, knowledge-epoch changes, wrong labels,
    unresolvable identifiers and fabricated ids.
- **Answer-level human-judged evaluation** (`tests/evaluation/answer_eval.py`,
  `tests/evaluation/answer_eval_set.jsonl`): 12 hand-labeled samples across six
  categories (sufficient evidence, insufficient evidence, conflicting regulation,
  fabricated-source trap, unauthorized document, image/text conflict). Scores
  answer evidence support rate (strict/inclusive), unsupported-answer rate,
  refusal recall, false-refusal rate, RBAC-leak count and high-risk unsupported
  rate from **human** judgments only. A record without a named reviewer and an
  `evidence_support` label is rejected, so an LLM self-score cannot stand in for
  a human label. Execution is `BLOCKED` without the live pipeline.
- **`docs/validation/rag-eval-readiness.md`**: per-metric `VERIFIED` / `BLOCKED`
  status, the environment checklist, and the exact reason Hit@5 / NDCG@10
  ablation A–E, answer-quality metrics and QPS cannot be produced here.
- **Real Qdrant store validation (`VAL-STORE-001` → `LOCAL_REAL_VALIDATION`):**
  `scripts/validation/validate_qdrant_store.py` and the gated
  `tests/integration/test_qdrant_store_runtime.py` run the dense/visual path
  against a real Qdrant server (epoch point ids, payload filters, RBAC re-filter,
  text+image `rrf_fusion` merge, Qdrant-down degradation) plus a real-Redis cache
  key-isolation check. Capture in
  `docs/validation/qdrant-local-real-validation.md`. The vectors are
  deterministic; BGE/CLIP model quality is not measured.
- **Benchmark publication-gate regression coverage**
  (`tests/benchmark/test_publication_gate.py`). `results_are_benchmark` is
  `any_results AND attributable AND NOT synthetic_retriever`; only the first
  operand originally had coverage. The new
  suite exercises all six release scenarios — no execution, executed-but-not-
  attributable, text-only fallback matching, unresolvable identifiers or a wrong
  `corpus_version`, partially annotated data, and a genuinely attributable
  dataset — asserting exit code, report status, denominator, artifact flags and
  the machine-readable reason for each.
- **Document-evidence consistency checks**
  (`tests/validation/test_golden_set_evidence_docs.py`). Re-measures the
  Golden Set contract result and fails when a document drifts from it, so a
  scoped `--limit` denominator cannot be quoted again as the dataset's state.

### Fixed

- **Qdrant validation no longer claims a 21st check that never ran.** The
  `VAL-STORE-001` artifact reported `checks_run=21 / checks_passed=21` while the
  script executes exactly 20 checks on a passing run (the 21st `_log` site is
  the unreachable-server failure path). The count was a hand-written integer, so
  nothing reconciled it with the run. `validate_qdrant_store.py` now appends a
  structured record per check, derives `checks_run` / `checks_passed` /
  `checks_failed` from the executed records via `check_counts()`, and writes them
  with `--emit-checks`. `tests/validation/test_qdrant_validation_evidence.py`
  fails when `metadata.json` and `checks.json` disagree. Re-run against real
  Qdrant 1.12.0 + Redis: **20/20**, exit 0. All documents now say 20/20.
- **Golden Set contract result is quoted at its true denominator.**
  `docs/validation/rag-eval-readiness.md` quoted the benchmark CLI refusal as
  `0/2 samples ... refusing to score`; that figure came from a `--limit 2` run
  and was presented as the state of the 301-row dataset. The dataset is
  unchanged and the result is unchanged — **0 / 301 valid**, validator exit 1,
  CLI gate exit 2 — but the document now records the measured SHA-256, both exit
  codes, and why a scoped denominator is not the dataset's state. The status is
  stated as: evaluation toolchain `VERIFIED_CODE`, Golden Set data unusable for
  official retrieval-quality scoring.
- **A contract-valid dataset was still scored by text fallback.** The v2 contract
  stores identity in `annotations[{doc_id, chunk_id, text}]`, but
  `benchmarks.relevance` only read identifiers from the row's top level, so a
  fully attributable dataset reported `level2_normalized_exact_text` and was
  scored by normalized text while `results_are_benchmark` said `true` — the exact
  contradiction the contract exists to prevent. `relevant_items_from_annotations()`
  and `has_stable_identity()` now read both locations, and `load_queries()` /
  `relevance_strategies()` use them, so the reported strategy always matches what
  scoring actually does.
- **Retained microservice entry points now import** (issue #84 item 1). Five of
  the six `*/main.py` add only the project root to `sys.path` and then import
  sibling modules by bare top-level name, so `python -m uvicorn <svc>.main:app`
  failed with `ModuleNotFoundError`. Each broken service now adds its own
  directory, and the shared collector is imported as the top-level
  `metrics_collector` from `monitoring-service/` instead of a non-existent
  `monitoring_service` package.
  `tests/test_microservice_imports.py` imports every service `main` in its own
  subprocess and asserts a FastAPI app with its health route. This is
  `REPO_VERIFIED` at the "module imports" level only; container start and
  end-to-end integration remain `PENDING`.
- **Elasticsearch writer mapping validation now accepts a real ES object field.**
  `ElasticsearchWriter.validate_mapping` compared `type == "object"` strictly,
  but Elasticsearch omits `"type": "object"` for an object that declares
  sub-properties. A real ES 8.11 therefore returned the correctly-created
  `provenance` field without an explicit type, and `ensure_index` raised
  `field 'provenance' must be 'object', found None`. This was reproduced against
  a real authenticated ES 8.11 via `scripts/validation/validate_es_auth.py`
  (which now passes) and fixed by accepting a `properties`/`dynamic` body as an
  object; `tests/offline/test_elasticsearch_writer.py` pins both directions.
- **Evidence Gate fail-closed consequence is now asserted** (issue #84 item 5,
  `VAL-DEGRADE-001`). `retrieval/rerank_status.py` prechecks the configured
  CrossEncoder weights and reports the `w3+w4 = 0.40 < low_confidence = 0.55`
  ceiling without loading a model or lowering the threshold.
  `tests/test_evidence_gate_degradation.py` drives the deterministic fallback
  output through the gate and asserts refusal for every fixture, reading the
  arithmetic from `config.json`. `EvidenceGateResult.gate_mode` and
  `EvidenceEnsembleGate.runtime_status()` expose the state; the gate arithmetic
  and thresholds are unchanged.

### Changed

- **Removed confirmed dead code in the BM25 retriever** (issue #84 item 4):
  `_es_version` was assigned and never read, and `_super_admin_mask` was never
  called. The ES connectivity probe is kept; the version is no longer stored
  because there is no version-dependent query branch.
- **Documentation synced with the code** (issue #84): the microservice status in
  `README.md`, `docs/production-readiness.md` and the Qdrant evidence section of
  `docs/evidence-map.md` now match the fixed imports and the new real-Qdrant run.
- **`ruff.toml`** gained `rewrite-service/**/*.py` in the `E402` per-file ignores,
  consistent with the other five service directories.
- **Qdrant client/server version gap is recorded, not absorbed.** The validated
  pair is `qdrant-client` 1.18.0 against `qdrant/qdrant:v1.12.0`. Qdrant documents
  that major *and* minor should match and that backward compatibility is tested
  across one minor only, so this pair is 6 minors outside the guaranteed window.
  All 20 functional checks pass, which is an empirical result and not a support
  guarantee. `qdrant_version_compatibility()` now classifies the pair on every
  run and records it as a non-gating finding in the artifact; the supported
  combination (`qdrant-client` 1.12.x with `v1.12.0`) is documented. The
  dependency set is deliberately unchanged.
- **Removed `tests/evaluation/golden_set.jsonl.bak`.** Checked before removal: 27
  rows, every one byte-identical to a row in the current 301-row dataset (zero
  unique rows), and no reference to it anywhere in the repository. It was a
  gitignored artifact of an earlier edit, not a backup of anything unique.

## [2.4.0] - 2026-10-08

Everything present on `main` after the 2.3.0 release entry. This is the first
dated release of the accumulated work; see
[Known limitations](#known-limitations) for what this release does **not**
claim, and the evidence levels in
[`docs/repository-truth-audit.md`](docs/repository-truth-audit.md) for how strong
each claim in this entry actually is.

### Added

- Bounded ingestion trust and quarantine contract for offline knowledge
  ingestion (`offline/source_trust.py`). This is a provenance/quarantine
  control, not a content scanner, and it does not claim to eliminate prompt
  injection:
  - One canonical schema, persisted on every Qdrant text point, image point,
    Elasticsearch document, source-state row and epoch trust manifest. Two stored
    axes — `source_trust` (`MANAGED_INTERNAL` / `UNTRUSTED`, a path-glob claim
    resolved from managed configuration) and `approval_status`
    (`NOT_REQUIRED` / `PENDING_REVIEW` / `APPROVED` / `REJECTED`, an explicit
    human decision) — plus one derived bounded activation class
    (`MANAGED_INTERNAL` / `APPROVED_EXTERNAL` / `UNTRUSTED`). A managed source
    cannot claim an approval and a stored class that contradicts its axes is
    rejected, so one fact has one encoding.
  - Untrusted content may be parsed and staged, because a staging epoch is not
    queryable, but the snapshot validator refuses to **seal** it: an unapproved
    source cannot enter an activatable snapshot. The gate re-derives eligibility
    from provenance persisted on the stored points, so carry-forward is not a
    bypass, and the Elasticsearch/BM25 path runs the same gate as the vector
    paths.
  - Rejected sources are refused outright, before parsing or embedding, so a
    refused document costs no OCR or CLIP work.
  - Missing or partial provenance fails closed at both the writers and the seal.
    There is deliberately **no** legacy exemption: a pre-contract point already
    lacks `doc_version_epoch` and `embedding_version` and is refused by the
    pre-existing epoch checks, so an exemption would be unreachable code. Legacy
    *retrieval* inside the sentinel `default` epoch is unchanged.
  - Explicit approval path: `run_offline.py review-source` with mutually
    exclusive `--approve` / `--reject` / `--list`. An approval requires a named
    `--actor` and is bound to the content hash it was granted for, so editing an
    approved file returns it to `PENDING_REVIEW` instead of inheriting a stale
    decision. Decisions live in a SQLite ledger separate from the ingestion state
    store, so rebuilding state cannot silently re-quarantine approved sources,
    and a recorded trust change is detected as `MODIFIED` so an approval takes
    effect on the next build.
  - Audit events `knowledge.source.trust_decision` and
    `knowledge.source.quarantine`; a refused seal records each quarantined source
    individually, from structured report data rather than parsed error strings.
    Audit records carry the bounded trust class only, never document content.
  - Trust resolution mirrors `permission_rules`: first-match-wins path globs with
    a required `default_source_trust` in `config.json`, so a deployment cannot
    inherit managed-content classification by omitting the default. Sources that
    declare no trust keep the previous managed behaviour as an explicit migration
    policy, and their provenance is still persisted and still gated.
  - Thirteen mutation checks recorded in
    `docs/security-regression-coverage.md`, including removal of the seal gate
    itself. Evidence level is `REPO_VERIFIED` for the deterministic contract and
    its tests only; human review of real documents, ingestion-time content
    scanning, and adversarial-model / prompt-injection resistance remain
    `PENDING` and out of scope.

- Bounded vLLM generation resilience contract for the canonical generation path
  (`route_chat`), with the policy isolated in `router/vllm_resilience.py`:
  - Closed failure taxonomy (`timeout`, `connection`, `http_transient`,
    `http_permanent`, `malformed_response`, `configuration`, `budget_exhausted`,
    `unknown`). Retry is a property of the class, and an unrecognised failure is
    never retried.
  - Hard attempt cap: `VLLM_MAX_ATTEMPTS` is clamped to `[1, 3]` in code, so no
    configuration value can turn the path into a retry storm. Default is 2 total
    attempts (1 retry); the structural ceiling is 3 total attempts (at most 2
    retries).
  - Total request deadline (`VLLM_GENERATION_DEADLINE_SECONDS`) that spans every
    attempt *and* every backoff sleep; each attempt's timeout is additionally
    clamped to the budget still remaining, so raising the per-attempt timeout
    cannot extend the request past the deadline.
  - Only HTTP 408/429/502/503/504 are transient. Every ordinary 4xx is permanent
    and is never retried. 500 is also excluded, on an evidence basis rather than a
    causal claim: HTTP 500 semantics are heterogeneous and this repository has no
    endpoint-specific evidence that replaying a 500 is safe, so the transient set
    stays an explicit allow-list and unproven statuses fail closed.
  - Deterministic, injectable backoff (no random jitter) plus `Retry-After`
    handling that refuses to retry sooner than the server asked.
  - Retries reuse the caller-resolved endpoint, so a failing 14B request can
    never be silently answered by 4B. Model-routing semantics are unchanged.
  - Failures surface as a sanitised `VLLMGenerationError` carrying only the
    failure class, the endpoint config key, the HTTP status and the attempt
    count — no endpoint URL, credential, token or response body, and the raw
    transport exception is kept out of the exception chain.
  - Counters published onto the existing canonical collector
    (`monitoring/otel_tracer.py::MetricsCollector`, already served by
    `/api/metrics`): `rag_vllm_generation_attempts`, `..._attempt_success` /
    `..._attempt_failed`, `..._attempt_failure_class_*`, `..._requests`,
    `..._outcome_*`, `..._retries` and `..._duration_seconds`. Exactly-once
    invariants (`attempts == success + failed`, `requests == sum(outcomes)`) are
    asserted in tests. No new registry, exporter or endpoint was introduced.
  - Evidence level is `REPO_VERIFIED` for the contract and its deterministic
    tests only; no real vLLM server, GPU or benchmark was involved, and real
    runtime behaviour stays `PENDING`. `route_completion` (the rewrite path) is
    explicitly outside this contract.
- Full offline ingestion pipeline under `offline/` (reintroduced after the 2.3.0
  capability correction below):
  - Multi-format `DocumentProcessor` for TXT/PDF/DOCX/XLSX with scanned-page OCR routing.
  - Deterministic structured chunking with stable logical `doc_id`/`chunk_id`/`image_id`.
  - OCR/image pipeline with pluggable `OCRProvider`/`ImageEmbedder` and a deterministic
    visual-weight rule.
  - CLIP image embedding adapter (512d) sharing the online preprocessing contract.
  - Epoch-aware Qdrant image writer; legacy image points remain retrievable in `default`.
  - Elasticsearch `cosmetics_docs` writer with explicit mapping.
  - SQLite incremental source state (content-hash authoritative).
  - Snapshot carry-forward, full rebuild, snapshot validator, and validate-then-seal CLI.
  - Lifecycle CLI: `create-index`, `ingest`, `incremental-build`, `full-rebuild`, `seal-epoch`
    (legacy `ingest-text` preserved).
  - Framework-independent scheduler and config-driven Airflow DAG definitions.
  - Unified, review-gated feedback pipeline.
  - Regression candidate pipeline (`offline/regression_candidates.py`): reviewed negative
    feedback becomes a `PENDING_REVIEW` candidate with stable `case_id`, human-only
    `expected_behaviour`/`expected_evidence` (fail closed when absent), preserved provenance,
    and `accepted`-only export to `regression_dataset.jsonl`. Model answers and their
    retrieved documents are never promoted to ground truth. New CLI:
    `export-regression-candidates`. Produces no RAGAS score.
  - Cross-platform file lock adapter (POSIX `fcntl` / Windows `msvcrt`).
  - Real BGE smoke harness (`scripts/smoke_bge_ingestion.py`, `@pytest.mark.model_smoke`).
- QLoRA fine-tuning utility, sample data, and separate fine-tuning dependencies.
- PEFT `AdapterManager` and integration with `LLMClient`.
- Weighted Reciprocal Rank Fusion (RRF) in multi-path retrieval.
- Dedicated configurable BiEncoder reranker support.
- RAGAS evaluation harness, reporter, golden-set validator and CLI entrypoint; golden set
  expanded to 300+ entries (initial seed was 27; exact count is authoritative from
  `validate_golden_set`/`golden_set.jsonl`).
- Isolated real-evaluator environment (`requirements-ragas.txt`: pinned ragas 0.2.15 +
  langchain 0.3.x) with recorded `pip-audit` advisories; `--limit` / `--sample-ids` /
  `--require-ragas` CLI options; report provenance (git commit, dataset hash, sample ids,
  provider/model, attempt/success/failure counts).
- Deterministic architecture-contract tests (`tests/test_architecture_contract.py`).
- Redis-backed cross-worker session persistence for `SessionState` with in-memory fallback,
  including a stable serialization schema for nested Pydantic objects.
- Redis-backed login rate limiting with in-memory fallback for multi-worker deployments.
- Prefix-cache hit/miss metrics and Locust report improvements.
- Deterministic retrieval benchmark framework (`benchmarks/`, artifact contract under
  `artifacts/benchmarks/`). This is the **framework only**:
  - Pure-function retrieval metrics: `Recall@1`, `Recall@3`, `Recall@5`, `Recall@10`,
    `HitRate@1`, `HitRate@3`, `HitRate@5`, `HitRate@10`, `MRR@10` and binary `NDCG@10`.
  - Conservative relevance matching — stable id when present, otherwise NFKC- and
    whitespace-normalized exact text. No LLM judge, no fuzzy threshold.
  - Provenance metadata: git state, dataset sha256, a sanitized effective-configuration
    sha256 plus the snapshot it hashes, environment versions, and credential **presence
    flags** only (never secret values; URL userinfo is redacted and a non-reversible
    principal fingerprint separates principals).
  - Per-stage latency artifact contract: `embedding_ms` / `bm25_ms` / `dense_search_ms` /
    `rrf_ms` / `biencoder_ms` / `crossencoder_ms`. A stage that never ran is recorded as
    `null`, never `0` and never mirrored from end-to-end time.
  - `BLOCKED` / `PENDING` semantics: every configuration is probed live and reports
    `BLOCKED` with a recorded reason rather than producing numbers. Dirty-tree runs are
    refused unless `--allow-dirty`.
  - Backend and model readiness probing (Elasticsearch, Qdrant over the gRPC transport the
    production client actually uses, model config/weights/tokenizer completeness) so a
    partial or interrupted asset cache cannot look loadable.

  **Framework implementation is not a benchmark result.** No retrieval metric is claimed
  anywhere in this repository: no benchmark artifact is committed, and every configuration
  currently reports `BLOCKED` (no live Elasticsearch/Qdrant, no BGE weights, and no corpus
  containing the golden-set passages). Benchmark framework = `REPO_VERIFIED`, benchmark
  result = `PENDING`.
- Performance evidence artifact contract under `artifacts/performance/<run-id>/`
  (`metadata.json`, `environment.json`, `workload.json`, `latency_metrics.json`,
  `throughput_metrics.json`, `errors.json`, `report.md`):
  - `EXECUTED` / `PARTIAL` / `BLOCKED` status **derived** from what happened rather than
    chosen by the caller; `blocked_reason` wins outright and zero requests is `BLOCKED`.
  - Not executed is recorded as `null` and the latency block is reduced to `{"count": 0}`,
    so an unrun workload can never read as a fast, healthy one.
  - Git provenance (`git_sha`, `git_dirty`), runtime version, host, workload declaration,
    limitations and a machine-readable digest.
  - Load-harness preflight blocks on an unreachable API, a non-200 `/api/health` or a
    missing bearer token, because every `/api/*` endpoint except health requires auth and a
    tokenless run would otherwise measure a stream of 401s.
  - **No performance number is claimed.** No artifact is committed, so measured
    QPS/P95/P99 remains `PENDING` and PRD figures remain `DESIGN_TARGET`.
- Structured enterprise audit events (`common/audit.py`) for login success/failure/rate-limit,
  user and role administration, protected-media denial and epoch seal:
  - Stable schema (timestamp, request_id, actor_id, action, resource_type, resource_id,
    outcome, reason, metadata) with extra context confined to `metadata`.
  - Redaction enforced on every emit, covering key spelling variants, nested
    dict/list/tuple structures, and credential-shaped *values*; `auth` is matched as a
    suffix so a presence mapping is not collapsed.
  - request-id correlation via a contextvar shared with the access log and trace spans.
  - Reuses the existing Redis Stream + daily JSONL audit sinks.
  - No `knowledge.epoch.activate` event: this repository has no activate endpoint.
- Real HTTP and Redis-degradation metrics on the canonical `/api/metrics` path:
  `rag_http_requests`, `rag_http_responses_2xx/4xx/5xx`, `rag_http_rate_limited`,
  `rag_http_active_requests`, `rag_http_request_duration_seconds`, and
  `rag_redis_degraded_mode` driven by the actual fallback path. Previously the endpoint
  emitted only `rag_uptime_seconds` until a complete RAG query succeeded, so dependency
  failures produced no metrics at all.
- Prometheus alert rules (`monitoring/prometheus/alerts.yml`): `RagAppDown`,
  `RagHighErrorRate`, `RagHighLatencyP95`, `RagRedisDegraded`,
  `RagHighLoginRateLimit`, `RagRequestSaturation`. Every threshold is a `DESIGN_TARGET`.
  Qdrant and Elasticsearch outages are deliberately not alerted because no metric is
  emitted for them; that gap is documented rather than papered over.
- Optional OTLP span export (`monitoring/otel_exporter.py`): off by default, non-fatal on
  any failure, span attributes reduced to an allow-list, exporter package isolated in
  `requirements-otel.txt`. Observable as `rag_otel_exporter_enabled`.
- `docs/slo-runbook.md`: 5 objectives (all `DESIGN_TARGET`) and 8 incident procedures.
- Optional `docker-compose.observability.yml` (Prometheus + Jaeger + Grafana), verified to
  be purely additive; the canonical deployment still starts none of it.
- Minimal Grafana dashboard over emitted metrics only — no hallucination-rate, live-RAGAS
  or GPU-utilization panel, since those metrics do not exist.

### Fixed

- **Weighted RRF ran in two places; the second pass is removed.** The fusion in
  `retrieval/parallel_recall.py` (`rrf_fusion`, with the query-aware per-path
  weights produced by `core/pipeline.py::_build_rrf_weights`) is now the single
  fusion entry. `_merge_and_dedup` is replaced by `_union_dedup`, which only
  collapses duplicate `doc_id`s — the duplicates that ES Fallback can append
  after fusion — and preserves the fused order and scores.

  **The removed pass was not changing relevance, and this is recorded precisely
  because an earlier description of it overstated the defect.** Verified
  behaviour of the removed code: `rrf_fusion()` already returns unique documents,
  `RecallResult` has no `embedding_type` field, so every result took the same
  `w_text` multiplier; the rank term was derived from dict insertion order, which
  made the score monotonically decreasing, and sorting descending therefore
  preserved the incoming order exactly. Its only observable effect was dropping a
  duplicate `doc_id` — which `_union_dedup` still does.

  So the defect was a **misleading second weighting pass**: ~48 lines whose
  docstring and call-site comment claimed query-aware fusion they never applied,
  sitting directly downstream of the fusion that does apply it. Any future
  change that made the pass non-uniform (a real `embedding_type`, a
  query-dependent multiplier) would have silently reordered an already-fused list.
  `tests/test_architecture_contract.py` now asserts the converged contract:
  `_union_dedup` preserves order, scores and object identity; fusion runs exactly
  once per request; and the query-aware weights reach `rrf_fusion` unchanged
  through the whole online path.

- **The rewrite recall path was spelled two different ways.** `config.json` →
  `retrieval.parallel_paths` and the Qdrant-failure diagnostic used
  `rewrite_variants` (plural), while the key registered into `path_results`, the
  weight key in `_build_rrf_weights` and the `RecallResult.source` value used
  `rewrite_variant` (singular). The mismatch was silent: the weight still
  resolved (both singular sites agreed), but `qdrant_paths` never matched the
  registered key, so a Qdrant failure on the rewrite path could not raise its
  warning. One spelling — `rewrite_variants`, matching the config topology —
  is now used in the config key, the `path_results` key, the weight key, the
  result `source`, the recall method name and the docs. Three contract tests
  assert that the config topology keys, the registered path names and the weight
  keys are the same set, and that the rewrite-path Qdrant warning is reachable.

- **The Qdrant-failure warning no longer claims a fallback ran.** It read
  `Qdrant 路径异常: 触发 ES Fallback（Qdrant 可能不可用）`, but the fallback has
  exactly one trigger — fewer than `FALLBACK_MIN_DOC_IDS` (50) unique documents
  after fusion — so a Qdrant path failing while the surviving paths return enough
  documents logged a fallback that never ran, and an operator chasing it would
  find no such log line. The threshold is now the named module constant
  `FALLBACK_MIN_DOC_IDS` instead of two inline `50`s that had to be kept in
  agreement, the warning names which path degraded, and the failed-path set is
  computed explicitly rather than as a boolean. The fallback trigger itself is
  unchanged: making a path failure start supplementary recall would be a
  retrieval-behaviour change, so a test now asserts the invariant instead
  (a failing Qdrant path with 55 surviving documents must not invoke the
  fallback).

- `docs/architecture-baseline.md` stated that no downstream layer may reorder the
  fused results. That contradicted the two-stage reranking described in the next
  section, which sorts by its own scores by design. The invariant is now scoped to
  the fusion/dedup step: no layer may introduce a second set of fusion weights or
  re-score the fused list. Reranking by a rerank model is the next stage's job,
  not a second fusion.

- `README.md` claimed the four hallucination controls were "全部 fail closed，任一道
  不过就拒答". Only the Evidence Gate is: it refuses whenever the weighted score
  falls below `low_confidence`. `AnswerGate.verify()` returns
  `passed = not is_regulation` on its low-similarity fast path, so a
  non-regulation answer with low overlap is passed **with a warning**, and the
  prompt boundary is marker escaping rather than a pass/fail gate. The section now
  describes what each control actually does and where it does not refuse; the
  related `核心工程能力` bullet and the architecture baseline were aligned to match.

- The new `README.md` Retrieval Pipeline table listed the rewrite stage's
  `business_type` values as `regulation / ingredient / formula / general / image /
  product`. Those are the golden set's `business_type` labels, not the rewriter's
  schema: `rewrite/query_rewriter.py`'s `REWRITE_SCHEMA` enum is `regulation`,
  `development`, `ingredient`, `product`, `general`, `short`. A client or fixture
  built from the wrong list would expect values the rewriter never emits. The table
  now cites the enum and keeps the golden-set distribution where it belongs, in the
  Evaluation section.

- `retrieval/parallel_recall.py` described itself as "并行 4 路召回" / "并行执行 4 路
  召回" in its module and class docstrings, while the code, the canonical architecture
  baseline and `README.md` all state **dynamic 2–4 path** recall. A reader inspecting the
  module that owns the recall topology would have concluded retrieval is fixed-four-path.
  The docstrings now name the four *optional* channels with their actual trigger
  conditions and scope the 2–4 range to the online pipeline in `core/pipeline.py`,
  because `execute()` itself accepts any subset of channels (a mapping of only
  `dense_bge` runs one path, an empty mapping runs none — see
  `tests/test_parallel_recall_partial_config.py::test_present_empty_path_config_uses_path_default_top_k`).

- The same module's fallback comment — "ES Fallback — Qdrant 路径异常或召回不足时触发" —
  overstated the trigger in the same way. In the code, `_recall_es_fallback()` is guarded
  **solely** by `len(all_doc_ids) < 50`; the `qdrant_failed` flag only emits a warning and
  does not independently start the fallback. A Qdrant path failing while BM25 still
  returns ≥50 unique documents therefore produces degraded dense/visual coverage and no
  fallback. The comment and the module docstring now state the real single condition.
  This is documentation only: the trigger itself was left unchanged, because changing it
  is a retrieval-behaviour change, not a truth fix.

- `deploy/grafana/` held a second, unwired Grafana dashboard
  (`rag-cosmetics-overview`, 12 panels) whose panels plotted 14 `rag_*` series and two
  `nvidia_gpu_memory_used_bytes` series that **no exporter in this repository
  produces** — `rag_latency_p50/p95/p99`, `rag_kv_pressure`,
  `rag_cache_l1_hit_rate`, `rag_cache_l2_hit_rate`, `rag_evidence_score_avg`,
  `rag_evidence_gate_pass_rate`, `rag_rewrite_fallback_rate`,
  `rag_nli_contradiction_rate`, `rag_degradation_count`, `rag_admission_rejected_total`,
  `rag_requests_total`, `rag_active_requests`, plus DCGM GPU memory. The directory was
  cited by no document and mounted by no compose file
  (`docker-compose.observability.yml` mounts `monitoring/grafana/`), yet it sat on the
  canonical deployment path and shipped as JSON, so a reviewer browsing `deploy/` found
  dashboards promising latency percentiles, KV pressure and cache hit rates for a system
  that publishes none of them. This is precisely the claim
  `docs/evidence-map.md` lists as a known risk ("citing a `rag_*` series the exporter
  does not emit"), and it existed only because the emitted-metric guard was scoped to one
  known file path. The three files are removed; the canonical dashboard remains
  `monitoring/grafana/dashboards/rag-overview.json` (10 panels, emitted metrics only,
  unchanged). The per-dashboard checks were widened to walk the whole tree: no dashboard
  JSON may exist outside the canonical directory, every dashboard JSON anywhere must
  reference only emitted metrics, and no panel may plot a series from an exporter this
  repository never runs. No metric was added and no capability changed — the fix removes
  a claim, it does not implement one.
- The FastAPI `description` (runtime-exposed through Swagger UI and the generated
  OpenAPI `info` block) advertised the product as "基于双 GPU". No code, config, test or
  artifact in this repository evidences that topology: the 4B/14B vLLM deployment is
  `PENDING` (weights absent, `vllm` not installed) and no production serving
  topology is evidenced by this repository. The runtime-facing description is now
  "多模态检索增强生成（RAG）的企业级知识问答 API", which matches what this repository
  does verify (multimodal recall, RBAC, audit, metrics). `info.title` and `info.version`
  remain sourced from `config.json`. `tests/test_runtime_api_metadata.py` now generates the
  OpenAPI schema and rejects any re-assertion of an unverified dual-GPU production
  topology. Architecture, model routing, config and the historical production record are
  unchanged.
- `monitoring-service/metrics_collector.py` emitted every latency quantile as
  `rag_{quantile="0.5"}`: the metric name was computed and then never used. That is not
  valid Prometheus exposition format, so those quantiles were silently unscrapeable and any
  latency alert would have had no data behind it.
- `deploy/prometheus.yml` scraped only `monitoring-service:8400`, which emits none of the
  `rag_http_*` metrics the alerts target. Added a `rag-api` job for the monolith, with the
  scrape token supplied via `bearer_token_file`.
- `common/audit.py` legacy `log_audit_event` now inherits the request id from context and
  redacts its `extra` payload, so both audit streams share one redaction rule.
- `tests/test_locust_load.py` asserted `LatencyStats.p50 == 0.0` for an empty sample set,
  encoding a fabricated zero as the contract. Now asserted as `None`.
- Qdrant validation evidence was stated in one direction only. The current docs claimed
  in-memory `QdrantClient` coverage with no real-service run anywhere, while the PR #6/#7
  development record contains a real local Qdrant service/container integration run performed
  together with a real local Elasticsearch. Both facts are now recorded, in the evidence map,
  the repository truth audit, the v2.5 validation record and the README, and kept apart:
  - current reproducible coverage is the in-process `QdrantClient`;
  - the PR #6/#7 execution is historical lineage with no committed artifact, so it is **not**
    a current `LOCAL_REAL_VALIDATION` result;
  - it establishes nothing about production Qdrant HA, cluster performance, model quality,
    QPS or latency;
  - upgrading the current evidence requires a **new** real-service run whose artifact is
    committed. `scripts/check_repo_consistency.py` now rejects "only in-memory ever happened",
    rejects "a real Qdrant service is currently verified" while no artifact is committed, and
    rejects the repository holding both claims at once.

### Changed

- `README.md` restructured around the five questions a reader arrives with:
  `Problem` (why this domain needs RAG at all), `Architecture` (offline knowledge
  build and online Q&A, split explicitly), `Retrieval Pipeline` (the seven online
  stages, the recall paths, the single fusion entry, and a design-trade-off table
  covering why retrieval over fine-tuning, why hybrid, why RRF, why two rerank
  stages and how hallucination is contained), `Evaluation` and
  `Production Readiness`. `核心工程能力` and `Evidence Boundary` are unchanged in
  substance. A `Production Validation Checklist` now lists every gate between
  "architecture demo" and "may take real traffic", each linked to its `VAL-*`
  entry; all are `NOT EXECUTED`.
- The `Evaluation` section states the framework/result split explicitly
  ("Framework ready. Benchmark execution pending.") and documents why retrieval
  metrics are currently **not attributable**: all 301 golden-set rows lack
  `doc_id` / `chunk_id` / `source_id`, so relevance falls back to
  normalized-exact-text matching (Level 2), and `complexity` / `visual_required`
  are absent, so the dynamic-path and visual breakdowns cannot be produced. It
  also records why the framework deliberately does not substitute an LLM judge,
  an embedding-similarity threshold or fuzzy matching to hide that gap. No metric
  value is stated anywhere, because none has been measured.
- FastAPI `on_event` startup/shutdown hooks migrated to a `lifespan` context manager.
- vLLM topology consolidated to a single shared 4B endpoint (`gpu1.models.vllm_4b`) that
  serves both Query Rewrite and simple generation; complex requests still route to the
  14B endpoint (`gen_14b`).
- CLIP synchronous routing thresholds are now config-driven (`config.json` → `clip_sync`).
- `docs/deferred-runtime-validation.md` gains the five production questions that
  were previously only named in prose and therefore dropped out of the index
  whenever someone asked what was left to do: `VAL-STORE-001` (real Qdrant —
  the dense path, epoch-versioned point ids and payload filters have only ever
  run against in-process `QdrantClient(":memory:")`, so the two storage engines
  sit at different evidence levels), `VAL-DEGRADE-001` (fail-closed refusal with
  no rerank weights — deterministic, needs **no** environment, and the highest
  value item in the repository), `VAL-RERANK-001` (whether the second rerank stage
  improves precision at all, including when the answer is negative),
  `VAL-TOPO-001` (Redis Cluster/Sentinel, multi-node Elasticsearch with TLS,
  external load balancer) and `VAL-ALERT-001` (sustained alert evaluation under
  a real traffic shape, as opposed to the one-shot rule evaluation already
  tracked). Every entry stays `NOT EXECUTED` until its named artifact exists.
- Docs, README and PRD reconciled against the current code/config/test contracts
  (single 4B topology, manual epoch activation, authenticated stats/metrics, ES auth).
- `.gitignore` no longer lists `PRD.md` as an internal document. It is tracked
  and linked from `README.md` as the published product/architecture design
  document, and the unnegated rule would have made it impossible to re-add
  after any `git rm --cached`. The ignore block is split so the coverage rules
  and the generated-artifact rules state what they actually exclude.
- `docs/evidence-map.md` gained a row for the six retained microservice
  directories, graded `REPO_VERIFIED` (components exist) / `PENDING` (integrated
  deployment), in both the capability self-verification index and the
  authoritative capability evidence table. They were described as components
  rather than a canonical runtime in `README.md` and
  `docs/architecture-baseline.md`, but had no row in either evidence table. No
  evidence level was promoted.

### Security

- Security regression coverage audit against a fixed threat list, recorded in
  `docs/security-regression-coverage.md`. Each control is stated as a
  defense-in-depth layer with its production path, its regression test, its
  evidence level, and the gap that remains open. No guardrail framework and no
  LLM-based security model was introduced, and no unrelated architecture changed.
- Retrieval trust boundary in prompt construction: untrusted retrieved evidence is confined
  between reserved delimiters with the user instruction outside and after it, every reserved
  trust-boundary marker is encoded out of untrusted channels (current query, evidence,
  replayed history, continuation prefix), and a system-message policy names the evidence block
  as data rather than instructions. This is a message-structure guard and defense-in-depth
  layer; it does not resolve prompt injection and does not make jailbreaking impossible, as
  recorded in `models/llm_client.py`.
- L2 Redis cache keys are partitioned by role and dept inside the cache object
  (`rag:l2:rm:<role>:dm:<dept>:<key>`), and the permission scope is validated before any cache
  I/O, so cross-role cache reuse no longer depends on caller key discipline.
- Malformed JWT permission claims fail closed at identity ingress: a non-`int` or out-of-range
  `role_mask`/`dept_mask` is rejected before `UserIdentity` construction, so Pydantic coercion
  cannot launder a stringly-typed mask into an authenticated identity. A present-but-null claim
  is treated as malformed rather than absent.
- The `AUTH_DEV_MODE` header identity path now obeys the same canonical uint32 mask contract as
  the JWT path, through the same validator (`common/auth.py::_validate_permission_mask_claim`)
  rather than a second rule set. `common/auth.py` used to read these masks with a bare
  `int(...)`, which had two consequences: a mask outside `[0, 2**32-1]` authenticated, so
  `X-Role-Mask: -1` produced an identity whose `-1 & mask` overlaps every document mask; and a
  header that was not an integer raised an unhandled `ValueError` and returned HTTP 500 instead
  of an authorization decision. A rejected header now yields the anonymous zero-mask identity,
  the same fail-closed outcome the JWT branch already used. Mask validation happens before
  `UserIdentity` construction, so no Pydantic coercion can launder the value. `X-User-ID` is a
  label and grants nothing on its own; an absent mask header keeps its pre-existing default of
  mask 0. RBAC bitmask semantics, the role/dept AND/OR rules and the JWT path are unchanged.
  Scope is a contract asymmetry between two identity sources: `AUTH_DEV_MODE=true` trusts
  caller-supplied headers by design and is not a production posture, no new authority is granted
  beyond removing masks the canonical range never allowed, and no runtime or production identity
  validation evidence was created. Verified by disabling each control in turn: 26 / 31 / 33 / 5
  tests fail in `tests/test_auth_identity_resolution.py`, and 2 fail in
  `tests/test_demo_corpus_rbac_consistency.py` when the demo walkthrough caption is left claiming
  the shared contract the code does not enforce.
- Access-token issuance refuses to let `extra_claims` shadow the claims the issuer owns
  (`sub`, `role_mask`, `dept_mask`, `iat`, `exp`, `type`), so issuer input and the signed token
  can no longer disagree. Genuine extension claims such as `tenant_id` remain settable.
- Repaired regression coverage that was silently inert: the RS256 malformed-claim matrix in
  `tests/test_auth_identity_resolution.py` minted its tokens through `create_access_token(
  extra_claims=...)`, so the issuer-side guard rejected them first and all 14 cases errored
  before ever reaching the receiver. The helper now signs directly with the test private key,
  which is how a validly-signed token carrying malformed claims would actually arrive. The
  receiver-side guard is therefore independently testable again. Verified by disabling
  `common/auth.py`'s mask validator: 18 tests fail.
- Added deterministic coverage for two implemented-but-untested invariants:
  - stale-chunk removal when a document shrinks within an epoch (Qdrant text writer), which
    previously had only the image-side counterpart covered;
  - role/dept partitioning of the pipeline's logical cache key
    (`OnlineRAGPipeline._build_cache_key`), a layer distinct from the L2 physical-key
    partition. Both verified by disabling the production control: 2 and 4 tests fail
    respectively.
- Elasticsearch in Docker Compose enables `xpack.security.enabled=true`; the app receives
  `ELASTICSEARCH_USERNAME`/`ELASTICSEARCH_PASSWORD` and the BM25/offline clients prefer the
  environment credentials over `config.json`.
- `GET /api/stats` and `GET /api/metrics` require an authenticated identity; `/api/health`
  remains public.
- Login rate-limit identity no longer trusts client-supplied `X-Forwarded-For` unless the
  TCP peer is in `TRUSTED_PROXIES`; forwarded chains are walked right-to-left past trusted hops.
- `app.py` runs uvicorn with `proxy_headers=False`, so the application's `TRUSTED_PROXIES`
  policy is authoritative. Without this, uvicorn's default (`proxy_headers=True`,
  `forwarded_allow_ips=127.0.0.1`) rewrote `request.client` from `X-Forwarded-For` before the
  app-level check and let a direct localhost client spoof its rate-limit identity.
- Post-enterprise-readiness truth reconciliation. No new capability; the enterprise-readiness
  framework and its results are unchanged, and no external validation evidence was produced.
  - `AlertingManager._get_metric_value("prefix_cache_hit_rate")` read `prefix_cache.hits` /
    `prefix_cache.misses` while every writer increments `prefix_cache.hit` /
    `prefix_cache.miss`, so the rate was always computed from zeros. It now reads the writer
    names and returns `None` when there are no samples, which makes the rule skip instead of
    asserting a perfect or a zero hit rate. `tests/test_monitoring_subsystem.py` previously
    encoded the wrong names and now pins the correct contract.
  - `monitoring/otel_tracer.py` module, tracer and `AlertingManager` docstrings described OTel
    and Jaeger as a future upgrade. They now state the actual split: hook implemented, exporter
    implemented and test-covered, disabled by default, closed loop `PENDING`.
  - Removed the `config.json` -> `alerting.rules` block. Its only consumers were the in-process
    `AlertingManager` here and an unimported `common/tracing.py` copy; nothing in `app.py`,
    `api/` or `core/` reaches either. It read like a second production alert contract.
  - Operational docs cited six `rag_*` names the exporter never emits
    (`rag_cache_hit_rate`, `rag_rewrite_fallback_rate`, `rag_http_responses_total`,
    `rag_redis_degradation_total`, `rag_login_rate_limited_total`,
    `rag_admission_rejected_total`). Corrected to the emitted counters, or to an explicit
    PromQL ratio / `/api/stats` pointer where the value is genuinely derived.
  - `docs/slo-runbook.md` listed `RagDependencyDown` in the alert -> response map as if it were
    a rule; it is a `/api/health` condition, and the gap is now stated explicitly.
  - `docs/repository-truth-audit.md` had two contradictory OpenTelemetry rows. They are unified
    into hook / exporter / closed-loop states, and the tracker map plus audit lineage now record
    the enterprise-readiness delivery and this reconciliation.
  - `scripts/check_repo_consistency.py` gained three drift guards: docs may not describe the
    implemented exporter as absent; operational docs may only cite emitted `rag_*` series or an
    explicitly derived ratio; and the audit must keep delivered scope classified and external
    validation trackers recorded as open. The emitted-series inventory is derived from the
    collector's own literals by AST, so the guard stays offline and deterministic. The audit
    table parser now stops at the end of the table instead of parsing later prose tables.
  - `tests/monitoring/test_alerting_reachability.py` pins the reachability finding: it fails if
    the in-process engine is ever wired into the canonical path, which is the moment a second
    alert contract would become real.
- **Retrieval trust boundary and permission-mask hardening (PR #25).** Every item in this
  group is a deterministic, offline-testable control. They are defense-in-depth only: they
  collectively do **not** establish prompt-injection immunity, do not make the model
  jailbreak-proof, and are **not** a production security certification. A prompt-level text
  instruction can still be ignored by the model; stronger guarantees need retrieval-side
  detection, document isolation and output-side validation, none of which exist in this layer.
  - Retrieved evidence is framed as explicitly untrusted data: a `<retrieved_context>` block
    carrying an inline fact-only preamble precedes the `<user_query>` block. Evidence text is
    not deleted or filtered — it stays as data. The policy is appended on all three
    system-prompt paths (default, `config.json` custom, business-type override) through one
    shared helper, so no path can opt out.
  - Reserved-boundary marker encoding: the six structural markers are declared once and
    encoded as data wherever they occur in a payload channel — retrieved evidence, current user
    input, replayed conversation history, and the replayed continuation assistant prefix.
    Retrieval content can no longer close the evidence block early or forge a second trusted
    block. Encoding is idempotent and touches only the reserved markers: no HTML escaping,
    filtering, stripping or normalization. Treating the current user query as a trusted
    instruction is unaffected; it is encoded so it cannot rewrite its own container framing.
  - Instruction precedence is stated explicitly: replayed history is session context for
    coreference and preference continuity — not untrusted retrieval data — and a stale
    historical request does not outrank the current query when the two conflict.
  - The continuation instruction receives its own application-owned
    `<continuation_instruction>` boundary instead of reusing the user-query tags, because it
    is neither retrieval evidence nor a direct user request. Answers returned to callers are
    unchanged; encoding applies only when text is replayed into a later request.
  - The policy's structural tags are derived from the same constants the real framing uses, so
    renaming a boundary moves policy and framing together instead of drifting apart.
- **Role/dept-partitioned Redis L2 storage** (`cache/redis_cache.py`). The physical L2 key is
  `rag:l2:rm:{role_mask}:dm:{dept_mask}:{key}`. Partitioning is enforced by the cache object
  itself rather than left to caller discipline in the logical key, and `get()`/`set()` share one
  key builder so read and write keys cannot drift. Legacy unscoped `rag:l2:*` keys are no longer
  read, so they fail closed instead of being served across permissions.
- **Strict `uint32` authorization-mask validation** at both permission boundaries, as two
  independent fail-closed defenses:
  - `common/auth.py` validates `role_mask`/`dept_mask` at identity ingress, before
    `UserIdentity` is constructed, so no downstream Pydantic coercion can launder a mask.
  - `cache/redis_cache.py` validates the same contract before any cache I/O, so an invalid
    identity cannot read L1 or touch Redis. The cache boundary does not import auth internals;
    the two stay separate.
  - `api/routes_auth.py` admin authorization now resolves a strict identity *before* the role
    check instead of applying a second, looser rule, so a malformed claim is a 401 that never
    reaches the authorization audit event. The returned payload shape is unchanged.
  - Validation is `type(value) is int` plus `0 <= value <= 0xFFFFFFFF`, with no `int()`
    coercion, narrowing or fallback. `isinstance` is deliberately avoided:
    `isinstance(True, int)` is `True`, so a JSON `true` would otherwise become mask 1 and alias
    a legitimate mask.

### Fixed

- Source state is committed only after the whole snapshot (validate + optional seal) succeeds, so a
  failed multi-source build cannot mark sources as processed.
- Incremental change detection now also compares resolved permission masks, so a permission change
  reprocesses the document even when the file bytes are unchanged.
- Re-ingesting a document that no longer has images now removes its stale image points.
- Snapshot validation treats unexpected document IDs as errors, so a full snapshot cannot be sealed
  with documents outside the current source set.
- BM25 results expose the source-level `doc_id` (and `chunk_id`) so they merge with Qdrant results
  in RRF instead of using the ES `_id`.
- Elasticsearch epoch reads use `search_after` pagination past the 10,000-document window.
- Elasticsearch epoch pagination now sorts `search_after` reads on the unique keyword
  `chunk_id` rather than `_id`, because Elasticsearch 8 disables sorting/fielddata on
  `_id` by default. The earlier pagination path existed but could not run against the
  real service until this sort field was corrected.
- The Elasticsearch test fake now rejects `_id` sorting so this real-service
  incompatibility is covered by regression tests.
- Airflow `DEFAULT_ARGS` uses valid `BaseOperator` timeout keys and task callables return
  JSON-serializable dictionaries.
- Image retrieval (sync and async CLIP) now respects the active `knowledge_version_epoch`
  exactly like text retrieval; legacy missing-epoch points no longer leak into a non-default epoch.
- `seal-epoch` now runs the canonical snapshot validator (Qdrant text/image + Elasticsearch)
  before sealing.
- `create-index --recreate --yes` now recreates Qdrant text/image collections and the ES index
  consistently with its help text.
- `elasticsearch` client pinned below 9.x to match the 8.x deployment server.
- AdapterManager and RAGAS test coverage and mock isolation issues.
- BiEncoder test coverage and configuration.
- `SessionState` Redis persistence previously passed Pydantic objects to `json.dumps`, so any
  session with dialog rounds failed to persist silently; it now uses a versioned schema and
  reconstructs `QueryRewriteResult`/`RecallResult` on read. `last_rewrite_result` and
  `store_async_clip_result()` are now persisted too.
- Test modules no longer leak fake `torch`/`datasets` entries into `sys.modules` during
  collection, which previously broke RAGAS tests that need the real `torch`.
- CI no longer emits an all-zero RAGAS fallback as a quality report; real RAGAS evaluation is
  opt-in and fails fast when the dependency is unavailable.
- Local runtime validation added real dependency evidence for Redis multi-worker session
  persistence and login rate limiting, trusted-proxy client-IP resolution through nginx,
  authenticated Elasticsearch online/offline paths, and an authenticated Prometheus scrape
  (see `docs/validation/v2.5-runtime-security-validation.md`; `v2.5` is a working-milestone label,
  not a release).
- RAGAS CLI no longer evaluates twice: `main()` evaluates once and the reporter builds the
  report from the stored run (`build_report`), halving evaluator cost and avoiding drift.
- RAGAS `--pipeline` reports now use the real pipeline answer and retrieved contexts instead
  of the dataset's reference answer; failed pipeline samples are recorded and excluded from
  the aggregate, and an all-failed run exits non-zero.
- **Cross-permission L2 cache aliasing risk (PR #25).** The physical Redis key was
  `rag:l2:{key}`, independent of `role_mask`/`dept_mask`. Permission isolation existed only as
  caller discipline in the *logical* key, so any caller that skipped permission-aware key
  construction made the same logical key resolve to one shared address across permissions.
  Because the masks were interpolated into an f-string without validation, `"1"` and `1` also
  collapsed onto the same key. L2 is now physically partitioned by role and dept, enforced
  inside the cache object rather than at the call sites.
- **Malformed permission-claim coercion risk (PR #25).** Raw JWT `role_mask`/`dept_mask` claims
  were passed straight into `UserIdentity`, whose mask fields are plain `int`, so Pydantic
  coerced `"1"` to `1` (and JSON `true`/`false` to `1`/`0`) and a stringly-typed or boolean
  mask became a fully authenticated identity. Claims are now validated before the identity is
  built. A present-but-malformed claim is also no longer conflated with an absent one: an
  explicit JSON `null` is rejected instead of falling through to the named-role encoding, so a
  malformed claim cannot be silently downgraded to a different mask source. Valid uint32
  boundaries (`0`, `0xFFFFFFFF`) remain accepted, and the absent-claim named-role fallback is
  unchanged.

### Known limitations

Two things this release does **not** establish. Both are recorded as `PENDING`
in [`docs/repository-truth-audit.md`](docs/repository-truth-audit.md), and both
are stated here so that no reader can infer an evidence level this release never
reached.

- **Benchmark result — `PENDING`.** The evaluation *framework* is delivered and
  is covered by deterministic tests: a retrieval-quality harness
  (Recall@1/3/5/10, HitRate@1/3/5/10, MRR@10, binary NDCG@10) with a
  provenance and artifact contract, plus the performance artifact contract
  (`artifacts/performance/`, seven files, status derived from observation and
  unmeasured values written as `null`, never `0`). What does not exist is a
  **result**: no benchmark artifact is committed, and current configurations
  report `BLOCKED` because there is no live Elasticsearch/Qdrant, no BGE
  weights, and no corpus containing the ground truth. Consequently this release
  publishes **no** Recall / HitRate / MRR / NDCG number, **no** QPS, and **no**
  P95/P99 latency number. Load-test code under `tests/load/` is not a benchmark
  result, and the PRD's P95/P99/QPS values remain `DESIGN_TARGET`, not
  measurements. A number may only be published from a run that actually
  executed, with `git_sha` / dataset sha256 / model revision / hardware /
  sample count recorded.
- **Production validation — `PENDING`.** "Implemented" is not "production
  validated", and nothing in this release should be read as the latter. There is
  no production deployment, no production HA/SLO claim, and no production
  latency, throughput, or large-corpus evidence. The strongest evidence level
  reached locally is `LOCAL_REAL_VALIDATION` (real Redis, Elasticsearch,
  Prometheus and trusted-proxy runs recorded in
  `docs/validation/v2.5-runtime-security-validation.md`), which explicitly
  **is not** a production benchmark. Every component-level claim in this release
  is `REPO_VERIFIED` — code, config and deterministic tests exist in this
  repository — and that level says nothing about real-model answer quality.

### Correction — historical offline capability claim (superseded)

The 2.3.0 entry below says `offline/document_processor.py` was added. At the repository
reconciliation point, that file and the related ingestion modules were absent, and
`git log --all` contained no implementation history for them; the `offline/` directory
contained only QLoRA utility assets. That correction was accurate for its point in time.

The full offline pipeline has since been implemented in code (see the Added section above).
The historical 2.3.0 entry is retained unchanged as release history; the new implementation
does not retroactively make the original 2.3.0 claim true.

### Version policy

`config.json` → `system.version` is the canonical runtime version and must match the latest dated release heading below. `Unreleased` records changes without assigning a new version. A changelog version does not imply a GitHub Release or tag; no GitHub Release existed at the reconciliation base.

### `v2.5` is a working-milestone label, not a release

Repository docs and the filename `docs/validation/v2.5-runtime-security-validation.md` carry a
`v2.5` label. It names a historical **working milestone / development phase** of the
runtime-and-security reconciliation work. It is not a release, not the canonical runtime version,
and not a tag. The canonical runtime version is `2.4.0`, released on 2026-10-08 from the changes
that had accumulated under `[Unreleased]` since `2.3.0` without a version bump. Filenames and
links are kept stable rather than renamed. See
[`docs/repository-truth-audit.md`](docs/repository-truth-audit.md#version-policy).

## [2.3.0] - 2026-06-06

### Fixed — 矛盾统一 + Bug 修复 + GAP 补全 (16 项)

**参数统一 (T-01~T-05):**
- safety_factor: config.json 从 0.75 统一为 PRD 值 0.7
- KV 四级降级阈值: 代码从 0.80/0.88/0.93/0.96 统一为 PRD 值 0.70/0.80/0.90/0.95
- config key 重命名: kv_utilization_threshold→kv_pressure_truncate, kv_pressure_critical→kv_pressure_soft_stop, 新增 kv_pressure_tighten/kv_pressure_critical
- pressure 分母 Bug: _pressure_unlocked() 从除以 kv_total(8GB) 修正为除以 kv_budget(5.6GB)
- OUTPUT_MAP 统一: 7 类业务类型 (regulation=1024, development=768, formulation=768, ingredient=512, product=512, general=512, short=256) 在 OUTPUT_MAP/config.json/gateway 三处统一

**Bug 修复 (T-06~T-09):**
- api-gateway: _generate_without_context() 接受 dynamic target_model/max_output_tokens/business_type 参数
- PRD §3.1: 数据范围更新为 配方3000+/产品1500+/成分2000+
- api/routes_auth.py: 补充 logging 导入，修复 NameError
- tests: 修复 test_complexity_evaluator CWD 竞争问题

**功能补全 (T-10~T-14):**
- admission/kv_admission.py: 新增 get_metrics() 导出有效并发数/吞吐模型等 Prometheus 指标
- monitoring-service/metrics_collector.py: 补全 NLI 矛盾率/BLIP 触发率/CLIP 超时率/Redis 降级状态等 7 项缺失指标
- common/audit.py: 审计日志持久化至 Redis Stream (XADD, maxlen=10000)
- offline/document_processor.py: 增量更新差异检测 (mtime+md5)，状态文件 + --force-full 支持

### Changed
- config.json: admission_control 部分重构（key 重命名 + 四级阈值）
- config.json: safety_factor 0.75→0.7
- PRD.md §3.1: 数据范围补充产品维度

**测试结果:** 全量回归测试结果:
- 总测试数: 359
- 通过数: 359
- 失败数: 0
- 跳过数: 0

全部 359 个测试通过，无失败，无跳过。7 个 warnings 均为 FastAPI `on_event` 弃用提示，不影响功能。

注意：第一次运行出现的 8 个 `test_kv_admission.py` 失败属于非确定性问题（测试并行执行时的状态竞争），单独运行该模块及第二次全量运行均已全部通过。

---

## [2.2.0] - 2026-06-06

### Fixed — 全量代码审查 16 项问题修复

- **api-gateway/routers/generation.py: CRITICAL — 准入控制变量使用在赋值之前**
  - `max_output_tokens` 和 `business_type` 在准入检查步骤引用但未赋值
  - 将准入控制检查移动到查询改写和复杂度评估之后
  - 同时移除了重复的复杂度评估和输出长度计算代码块

- **core/pipeline.py + api/routes.py: _fallback_rewrite 传入 None 作为 self**
  - `_fallback_rewrite` 从实例方法改为 `@staticmethod`
  - 修正 `ComplexityEvaluator` 实例化方式（独立创建而非依赖 self）
  - 更新 `routes.py` 调用签名

- **retrieval/evidence_gate.py: NLI 批量推理参数签名不匹配**
  - `_batch_nli_inference` 期望 `(premise, hypothesis)` 元组列表
  - 实际传入两个独立列表，导致永远 fallback 到逐条推理
  - 修正为元组列表格式

- **api/routes.py + frontend: 前端图片上传 FormData 与后端 JSON 不兼容**
  - 新增 `POST /api/query/upload` 端点，支持 `multipart/form-data`
  - 前端图片上传请求改为调用 `/api/query/upload`
  - *（历史条目，当前树上不存在 — `HISTORICAL`）*：该端点**不在当前代码中**。`api/routes.py`
    现在只暴露 `/api/query`、`/api/chat`、`/api/continuation`、`/api/dialog_history`、
    `/api/health`、`/api/ready`、`/api/stats`、`/api/media/{doc_id}`、`/api/metrics`；`frontend/src/`
    也没有任何 upload 调用。保留本条目是为了记录它曾被声称过，不作为当前能力的证据。

- **retrieval/bm25_retriever.py: JSON 加载使用破坏性字符串替换**
  - 移除 `json.loads(f.read().replace('\\"', '"'))` 中的 `.replace()`
  - 改用标准 `json.load(f)`

- **api-gateway/main.py: 系统名称为"汽车知识"（项目遗留错误）**
  - 全部替换为"化妆品企业级多模态 RAG 智能问答系统"

- **auth/user_store.py: RBAC 角色掩码与 config.json 不一致**
  - 从硬编码值改为从 `config.json` 动态读取
  - 修复 `update_user_roles` 使用 `sum()` 而非位运算 `|=`

- **retrieval/rerank_batch_aggregator.py: 队列延迟计算错误**
  - `_execute_batch_sync` 增加 `submit_time` 参数
  - `_process_batch` 传入批次最早提交时间

- **docker-compose.yml: Redis 密码环境变量缺失**
  - app 服务增加 `REDIS_CACHE_PASSWORD` 环境变量

- **config.json: 缺少 l1_max_entries + jwt_secret 为空**
  - 添加 `l1_max_entries: 1000`
  - 设置开发用 `jwt_secret`

- **app.py: SessionState 会话无定期清理**
  - 新增启动时 asyncio 后台任务，每 5 分钟清理过期会话

- **monitoring/otel_tracer.py: 线程锁初始化竞态条件**
  - `_thread_lock` 在 `__init__` 中直接初始化

- **api-gateway/routers/generation.py: CJK 字符范围不完整**
  - 扩展覆盖 CJK 扩展 A 区（U+3400-U+4DBF）

### Changed

- **tests/test_user_store.py: 更新测试用例**
  - 角色和部门名称改为与 config.json 一致
  - 角色掩码断言值更新

### 修复文件清单

| 文件 | 修复类型 |
|------|---------|
| `api-gateway/routers/generation.py` | CRITICAL: 变量顺序 + CJK 范围 |
| `core/pipeline.py` | HIGH: @staticmethod |
| `api/routes.py` | HIGH: fallback 签名 + multipart 端点 |
| `retrieval/evidence_gate.py` | HIGH: NLI 参数签名 |
| `frontend/src/App.jsx` | HIGH: 上传端点 |
| `retrieval/bm25_retriever.py` | MEDIUM: JSON 加载 |
| `api-gateway/main.py` | MEDIUM: 项目名称 |
| `auth/user_store.py` | MEDIUM: RBAC 角色对齐 |
| `retrieval/rerank_batch_aggregator.py` | MEDIUM: 队列延迟 |
| `docker-compose.yml` | MEDIUM: Redis 密码 |
| `config.json` | MEDIUM: 配置补全 |
| `app.py` | MEDIUM: 会话清理 |
| `monitoring/otel_tracer.py` | LOW: 线程锁 |
| `tests/test_user_store.py` | 测试更新 |

## [2.1.0] - 2026-06-05

### Fixed

- **core/pipeline.py: 修复 `is_complex` 变量使用顺序 (GAP-15, P0)**
  - 复杂度评估移至模型路由之前，消除 `NameError` 崩溃
  - 新增 evaluator 异常兜底（默认 simple + degraded）
  - 新增 `tests/test_pipeline_ordering.py`

- **tests/test_nli_service.py: 修复测试污染问题**
  - torch mock 由 `setdefault` 改为直接赋值，确保全量测试套件下 fake torch 生效
  - 新增 autouse fixture 管理 mock 生命周期

### Added

- **api/routes.py: 新增 `GET /api/media/{doc_id}` (GAP-16, P1)**
  - Qdrant 文档权限元数据查询 + RBAC 二次校验
  - MinIO 签名 URL 生成（60s 有效期）
  - 403/404/503 错误处理
  - 新增 `tests/test_media_route.py`（13 个测试）

- **api/routes.py: 新增 `GET /metrics` (GAP-18, P1)**
  - Prometheus text 格式指标暴露（`text/plain; charset=utf-8`）
  - 新增 `tests/test_metrics_endpoint.py`（16 个测试）

- **run_services.py: NLI 端点从硬编码改为真实推理 (GAP-17, P1)**
  - 启动时加载 DeBERTa-v3-mnli 模型
  - 模型不可用时返回 HTTP 501 + 合约说明
  - 新增 `tests/test_nli_service.py`（9 个测试）

### Changed

- **offline/scheduler.py: Qdrant 归档逻辑优化 (GAP-19, P2)**
  - 主路径使用 `upsert(status='archived')` 替代 delete
  - 降级兜底：upsert 失败时 delete + reinsert
  - 新增 `tests/test_archive_expired.py`（7 个测试）

- **docs/GAP_IMPL_PLAN.md: 更新实施计划**
  - 标记 GAP-15 ~ GAP-19 全部完成
  - 补充执行验证结果

### Test Coverage

- 新增 5 个测试文件，共 47 个测试用例
- 全量回归：**325 passed, 0 failed** (19.89s)
