# Evidence Map

This file separates what this repository can honestly claim from what it can
actually prove. It exists because "real production experience"
and "publicly reproducible repository results" are different kinds of evidence
and must never be mixed.

The map is derived from the current code, configuration, collected tests and
the local real-dependency validations. It is not a product feature list and it
does not introduce new capabilities.

## Classification vocabulary

This table is the **single canonical evidence taxonomy** for this repository. Every
current repository-truth document classifies its claims with
these levels and no others — including the `Status` column of
[the repository truth audit](repository-truth-audit.md) and the `Evidence level`
columns of the validation records. A document that needs a state this table does
not define must extend this table (and the guard that reads it) rather than invent
a local status word.

| Level | Meaning | Safe framing | Must not say |
|---|---|---|---|
| `HISTORICAL_PRODUCTION` | Legacy evidence classification retained for compatibility only; do not publish third-party production facts here. | "Legacy category only" | "Measured by this repository" |
| `HISTORICAL` | A superseded implementation, configuration, design or compatibility artifact **in this repository**, retained only for historical lineage. It is not a current capability, and it is not evidence of former-employer production usage. | "This is a superseded repository path retained for historical/compatibility context" | "This is a current production capability" |
| `REPO_VERIFIED` | Code/config exists and is covered by collected deterministic tests or CI in this repository. | "This is implemented and test-covered" | "This is production-validated" |
| `LOCAL_REAL_VALIDATION` | Exercised in this repository against real external dependencies (Redis, nginx, authenticated Elasticsearch, authenticated Prometheus, or a real single-host Qdrant server) on a single local host. | "Validated locally against the real dependency" | "Production cluster / HA / SLO verified" |
| `DESIGN_TARGET` | Recorded target/design in PRD or plans; no implementation or no reproducible benchmark. | "The design target was ..." | "The running system achieves ..." |
| `PENDING` | Code may exist, but the real asset/runtime/credential needed to validate it is unavailable here. | "Implemented; real validation is pending" | "Already validated" |

Rules:

1. A level may only be upgraded with new evidence: new executable test or
   artifact for `REPO_VERIFIED`, a new local real-dependency run for
   `LOCAL_REAL_VALIDATION`, or a reproducible artifact for benchmark/model
   quality.
2. `LOCAL_REAL_VALIDATION` is never a substitute for production cluster, HA,
   latency/QPS or model-quality evidence.
3. Deterministic fake embedders, fake OCR providers and mocked Redis clients are
   not real-model or real-infrastructure validation.
4. Superseded plans, formerly stored under `docs/superpowers/` and removed from
   the current branch, are not evidence. They survive only in Git history, so a
   reader cannot open them as a current source — and their absence from the tree
   is itself the record, not a gap.
5. `HISTORICAL` and `HISTORICAL_PRODUCTION` are not interchangeable.
   `HISTORICAL` is about this repository's own superseded code/config/design;
   `HISTORICAL_PRODUCTION` is a legacy classification and not a channel to publish organization-specific facts.
   Neither one may be presented as the other, and neither is a current capability.
6. No document may define a second status vocabulary. A superseded in-repository
   artifact is `HISTORICAL`, never a local word such as "stale" or "partial"; a
   capability whose real asset is missing is `PENDING`, never a local word such as
   "planned" or "blocked". Reconciling to this table never upgrades evidence: it
   only names the level the evidence already had.
7. Retiring a superseded artifact records it as `HISTORICAL`; it does not delete
   the record of it. `HISTORICAL` keeps the lineage visible while withholding the
   claim, and it must never be promoted to `REPO_VERIFIED` or `HISTORICAL_PRODUCTION`
   because the code is still readable in the tree.
8. **A successful CI build is not runtime evidence.** For the frontend this splits
   into four claims that are graded separately and must never be merged:

   | Claim | Level | Evidence |
   |---|---|---|
   | (A) React client + API metadata contract | `REPO_VERIFIED` | `frontend/src/App.jsx`, `tests/test_auth_metadata.py` |
   | (B) `npm ci` + `npm run build` in GitHub Actions | `REPO_VERIFIED` | `.github/workflows/ci.yml` job `frontend-build` |
   | (C) frontend + real backend end-to-end runtime | `PENDING` | no committed browser artifact against the real monolith |
   | (D) production deployment | `PENDING` | deployment-specific state, outside this repository |

   (B) compiles a bundle. It observes no browser, no real backend and no deployed
   environment, so a green `frontend-build` may never be stated as "end-to-end
   validated", "browser-verified against the real backend" or "deployed". The
   committed Playwright demo capture runs the **real UI** against the synthetic
   `docs/demo/mock_api.py`, which makes it a demo capture and explicitly not (C).
   `scripts/check_repo_consistency.py` enforces all four rows and rejects a
   document that denies (B) or inflates it into (C)/(D).

## Run outcomes that are not evidence levels

Some columns describe **what one execution did**, not **how much evidence exists**.
Those tokens are recorded here so they are never mistaken for a level, and so that
reconciling the taxonomy does not have to rewrite an artifact contract's own enum
(which lives in application code and is out of scope for documentation changes).

| Token | Vocabulary | Meaning |
|---|---|---|
| `EXECUTED` | performance/benchmark artifact run status | the declared workload ran to completion |
| `PARTIAL` | performance/benchmark artifact run status | part of the declared workload ran; unmeasured values stay `null`, never `0` |
| `BLOCKED` | performance/benchmark artifact run status | the run could not start, and `blocked_reason` says why |
| `PASS` | validation record stage outcome | the recorded check for that stage succeeded |
| `NOT RUN` | validation record stage outcome | the stage was not executed, so it carries no evidence |
| `NOT EXECUTED` | deferred-validation index status | the validation was not executed, so it carries no evidence; equivalent to `NOT RUN`, and used by [the deferred runtime validation index](deferred-runtime-validation.md) |
| `SYNTHETIC DEMO` | synthetic-fixture provenance | the value comes from a deliberately fabricated fixture used to exercise a code path (the committed demo figure and its corpus), not from a measurement of anything. It is a statement about **where a number came from**, not about how much evidence exists — which is why it is not a level: a synthetic figure cannot be promoted, demoted, or re-validated, and it can never satisfy an upgrade path |

Rules:

1. A run outcome never appears in an evidence-level column. A doc that wants to
   report both says the outcome and then classifies the evidence separately, e.g.
   "`PASS` in the results column, `LOCAL_REAL_VALIDATION` in the evidence column".
2. `PARTIAL` here means "the workload did not finish". It never means "the evidence
   is partial" — that is the job of a compound level such as
   `REPO_VERIFIED` (framework) / `PENDING` (result), which states which half is missing.
3. `BLOCKED` and `NOT RUN` describe this run. They do not convert a `PENDING`
   capability into a validated one, and a blocked run produces no publishable number.
4. A `SYNTHETIC DEMO` value sits beside the evidence column, never inside it. The
   token explains where a number came from; the evidence column still states what
   this repository can prove. A synthetic fixture exercises a code path — it is not a
   measurement, and it can never satisfy an upgrade path.

## Capability self-verification index

> A 10-second lookup: pick a capability, this table gives the
> honest claim, the code, the test, the evidence level, the boundary and the
> open question a reader is most likely to raise. It is a navigation index over
> the same facts as the
> [capability evidence](#capability-evidence) table below, not a second evidence
> source; when the two disagree, the table below wins and this index is wrong.

| Capability | Honest claim | Level | Implementation | Tests | Runtime artifact | Known boundary | Open question and current answer |
|---|---|---|---|---|---|---|---|
| Dynamic hybrid retrieval (2–4 way) | Recall is dynamic: 2 ways for simple questions, 3 with a rewrite variant, 4 when a visual judge selects CLIP. | `REPO_VERIFIED` | `retrieval/parallel_recall.py`, `core/pipeline.py` | `tests/test_parallel_recall.py` | none (the Real Corpus V1 result is single-path BM25; no multi-path artifact) | Real relevance metrics for the dynamic 2–4 path selection are `PENDING` | Path count selection — the complexity and visual judges choose per request; `retrieval.parallel_paths[path].enabled` additionally gates each path, so a supported configuration can run fewer than 2–4 paths |
| Dense retrieval (BGE + Qdrant) | Dense recall is BGE text vectors in Qdrant, permission-filtered before fusion. | `REPO_VERIFIED` (adapter + Qdrant) / `PENDING` (real BGE weights) | `offline/embeddings.py`, `offline/qdrant_writer.py`, `retrieval/parallel_recall.py` | `tests/offline/`, `tests/test_parallel_recall.py` | none | Real BGE weights smoke is `PENDING` | Embedding model and dimension — configured in `config.json`; real weights not in this repository |
| BM25 (Elasticsearch) | Lexical recall is Elasticsearch BM25 with status/epoch/role/dept pushed down. | `REPO_VERIFIED` | `retrieval/bm25_retriever.py`, `offline/elasticsearch_writer.py` | `tests/test_bm25_retriever.py`, `tests/offline/` | [Real Corpus V1 approved BM25 run](validation/real-v1-approved-bm25-run.md) | Multi-node/TLS ES is deployment-specific | RBAC filtering — pushed down as status/epoch/role/dept filters in the Elasticsearch query |
| CLIP visual recall | Visual recall is CLIP image vectors in a separate Qdrant collection, only for visually-relevant requests. | `REPO_VERIFIED` (adapter) / `PENDING` (real weights) | `offline/embeddings.py`, `offline/image_processor.py` | `tests/offline/test_image_processing.py` | none | Real CLIP smoke `PENDING` | Visual-relevance decision — a separate visual judge selects the CLIP path |
| Query rewrite variant | A rewrite variant is an extra recall path for complex questions. | `REPO_VERIFIED` | `rewrite/`, `retrieval/parallel_recall.py` | `tests/test_parallel_recall.py` | none | Quality gain unmeasured here | Rewrite contribution — unmeasured here; the variant path is selected for complex questions only |
| Weighted RRF fusion | RRF fuses paths once, in `ParallelRecallManager.execute()`, with query-aware weights: regulation raises BM25 to 1.5, visual raises CLIP to 2.0. Nothing downstream re-scores or reorders the fused list. | `REPO_VERIFIED` | `retrieval/parallel_recall.py`, `core/pipeline.py` | `tests/test_rrf_fusion.py`, `tests/test_parallel_recall_rrf_weights.py`, `tests/test_architecture_contract.py` | none | Weight values are design choices, not tuned on a committed benchmark | Fusion choice — rank fusion avoids score calibration between BM25 and vector backends; a single fusion entry is required because a second pass with query-independent weights would cancel the per-query boosts |
| BiEncoder wide-keep | BiEncoder keeps the top 150 before the expensive rerank. | `REPO_VERIFIED` (implementation) | `retrieval/bi_encoder.py`, `core/pipeline.py` | `tests/test_bi_encoder_rerank.py` | none | Real model weights not validated | Two-stage rationale — the wide-keep stage is cheap, the CrossEncoder stage is not |
| Dual CrossEncoder rerank | Two CrossEncoders ensemble down to top 10, batch-predicted within the request. | `REPO_VERIFIED` (implementation) | `retrieval/cross_encoder_ensemble.py` | `tests/test_bi_encoder_rerank.py` | none | Cross-request micro-batch is not on the main path; real GPU batch measurement `PENDING` | Ensemble rationale — model agreement raises robustness at the 150→10 stage only |
| Evidence Gate | Before generation, an evidence gate reads top-1, top-3 mean, path agreement and doc agreement and can refuse. | `REPO_VERIFIED` | `retrieval/evidence_gate.py` | `tests/test_architecture_contract.py` | none | Thresholds not tuned on real labeled data | Signal weighting — design values in `config.json`, not tuned on labeled data |
| Answer Gate | After generation, an answer gate checks the answer against core evidence; regulation contradictions refuse. | `REPO_VERIFIED` | `retrieval/answer_gate.py` | `tests/test_architecture_contract.py` | none | NLI model quality unmeasured | Gate error handling — refusal is a designed outcome; NLI quality unmeasured here |
| Citation / provenance fields | Answers carry citations and audit fields back to the source chunk. | `REPO_VERIFIED` | `core/pipeline.py`, `api/routes.py` | `tests/test_pipeline_ordering.py` | none | — | Citation granularity — `RecallResult` / `RerankResult` carry `doc_id` plus content and no span offset, and the API returns `evidence_doc_ids`; the prompt evidence text is truncated at 300 characters, so a citation identifies the source chunk rather than a character range |
| Complexity routing | Complexity judgement runs in parallel with rewrite and selects the model tier. | `REPO_VERIFIED` (routing contract) | `router/stateless_router.py`, `core/pipeline.py` | `tests/test_architecture_contract.py` | none | Tier accuracy unmeasured | Complexity definition — heuristic judge in `models/complexity_evaluator.py`; accuracy unmeasured |
| 4B / 14B model routing | A shared 4B endpoint serves rewrite and simple generation; complex requests route to 14B. | `REPO_VERIFIED` (routing contract) / `PENDING` (real GPU) | `router/stateless_router.py`, `models/llm_client.py`, `config.json` | `tests/test_architecture_contract.py` | none | Real vLLM 4B/14B GPU deployment `PENDING` (weights absent, `vllm` not installed) | KV-pressure handling — truncation, degrade or refuse per the resilience contract |
| RS256 authentication | Browser login issues RS256 tokens; malformed claims fail closed. | `REPO_VERIFIED` | `common/auth.py`, `auth/jwt_auth.py`, `api/routes_auth.py` | `tests/test_jwt_auth.py`, `tests/test_auth_identity_resolution.py` | none | `verify_token` validates signature/expiry only by design | Algorithm choice — asymmetric signing so verification needs no shared secret |
| uint32 RBAC | Role and department are uint32 bitmasks; Elasticsearch pushes them down and Qdrant is re-filtered in Python before fusion, so no result escapes the permission filter. | `REPO_VERIFIED` | `common/auth.py`, `auth/bitmask_rbac.py`, `retrieval/parallel_recall.py` | `tests/test_bitmask_rbac.py`, `tests/test_retrieval_authorization_contract.py` | none | Production policy audit deployment-specific | Representation choice — Elasticsearch pushes the masks down as filters; Qdrant pre-filtering cannot express the bitmask, so `build_qdrant_filter` filters status/epoch only and `is_allowed()` re-filters in Python before fusion |
| Cache isolation | L2 cache keys are partitioned by knowledge epoch and permission fingerprint; contextual answers are owner/session/history scoped. Image, A/B, regulatory and request-degraded answers bypass shared cache reuse/writes; explicit CE fallback cannot write. | `REPO_VERIFIED` | `core/pipeline.py`, `retrieval/parallel_recall.py`, `cache/` | `tests/test_cache.py`, `tests/test_context_memory_cache_scope.py`, `tests/test_pipeline_ordering.py::test_partial_recall_failure_marks_response_degraded_and_skips_cache`, `tests/test_clip_path_contract.py::TestDegradationReporting::test_concurrent_requests_do_not_overwrite_clip_failure_status` | none | Live multi-worker cache outage/revocation behavior remains deployment validation | Request-local backend failure status — execution exceptions are not confused with successful empty results; partial answers are not written for reuse |
| Rate limiting | Login is limited to 5/min, counted in Redis across workers, with XFF trusted only from configured proxies. | `LOCAL_REAL_VALIDATION` | `api/routes_auth.py`, `common/auth.py`, `app.py` | `tests/integration/test_login_rate_limit_runtime.py` | local Redis 7.4.9 run record | Production LB topology not validated | XFF spoofing — the header is read only when the TCP peer is in `TRUSTED_PROXIES` |
| Structured audit | Critical actions persist a redacted 9-field event to daily JSONL before mutation; Redis Stream is a bounded buffer, not the authority. Ordinary query logs are best-effort. | `REPO_VERIFIED` (implementation) / `LOCAL_REAL_VALIDATION` (Redis buffer + filesystem path) | `common/audit.py` | `tests/test_audit_log.py`, `tests/integration/test_audit_storage_runtime.py` | 2026-11-27 isolated Redis 7 real-service run; disposable local JSONL directory | Production archiving, retention schedule, and cross-host log forwarding are not verified | Redis unavailable — the durable JSONL event still persists; critical sink failure rejects pre-audited admin mutations; terminal-event failure leaves a `started` record for reconciliation |
| Offline ingestion | Parse → clean → chunk → embed → write Qdrant + ES, with file-state/content-hash incremental updates. Parser contract tests cover generated TXT/PDF/DOCX/XLSX and OCR hand-off fixtures. | `REPO_VERIFIED` (fixture contracts) / `PENDING` (authorized real-document fidelity and real OCR) | `offline/`, `run_offline.py` | `tests/offline/`; [dated parser fidelity audit](validation/parser-fidelity-audit-20261126.md); [machine-readable parser matrix](validation/parser-capability-matrix-20261126.json) | No representative real-document parser comparison in this audit | Cross-page tables are not reconstructed; DOCX merged-cell anchors may repeat; XLSX formulas are not evaluated; real OCR accuracy remains `PENDING` |
| Industrial release admission | Fail-closed manifest, current identity, required dependency, and persisted Qdrant text/image/trust-manifest seal checks are implemented; actual release acceptance is pending. | `REPO_VERIFIED` (implementation) / `LOCAL_REAL_VALIDATION` (isolated seal admission) / `PENDING` (real release) | `common/release_contract.py`, `api/readiness.py`, `api/routes.py`, `core/pipeline.py`, `core/pipeline_context.py` | `tests/test_industrial_release_contract.py`, `tests/test_industrial_release_wiring.py`, `tests/test_industrial_runtime_contract.py`, `tests/test_chat_history_contract.py`, `tests/integration/test_dual_index_runtime.py` | isolated Qdrant/ES seal-marker run | Only synthetic manifests have been tested; no independently reviewed current corpus, real industrial deployment or external fault-injection evidence exists. SHA256 is not a digital signature or legal review. | Release decision — requires an operator-provided approved manifest bound to the active epoch and real runtime evidence; see [industrial release contract](industrial-release-contract.md) and [#125](https://github.com/Xander-Xai/Beauty-Industry-RAG-QA-System/issues/125) |
| Multimodal ingestion | Image/OCR provider contracts preserve page and image identity into OCR text chunks; CLIP vectors remain a separate image representation. | `REPO_VERIFIED` (deterministic provider contract) / `PENDING` (real model behavior) | `offline/image_processor.py`, `offline/snapshot_builder.py` | `tests/offline/test_image_processing.py`; [dated parser fidelity audit](validation/parser-fidelity-audit-20261126.md) | none | Real OCR ordering/numeric accuracy and real CLIP weights are not measured | Alignment — page number and image index are preserved on deterministic OCR chunks; OCR text and image vector remain separate records |
| OCR (PaddleOCR) | OCR is behind a provider interface; the real PaddleOCR runtime smoke is pending. | `PENDING` | `offline/image_processor.py` | deterministic provider tests; [dated parser fidelity audit](validation/parser-fidelity-audit-20261126.md) | none | Real PaddleOCR smoke `PENDING` | OCR engine — behind a provider interface; the real PaddleOCR runtime and accuracy are `PENDING` |
| Knowledge version / epoch / seal / activation | A candidate seals only after both indexes pass exact chunk/payload parity validation; activation remains a manual config switch. Industrial startup rejects an active epoch without Qdrant text/image seal markers and the persisted source-trust manifest. | `REPO_VERIFIED` (build/seal) / `LOCAL_REAL_VALIDATION` (industrial seal admission) | `offline/snapshot_builder.py`, `offline/validator.py`, `common/release_contract.py` | `tests/offline/test_snapshot_builder.py`, `tests/integration/test_dual_index_runtime.py`, `tests/test_industrial_release_contract.py` | Local real Qdrant/ES test verified incomplete-candidate refusal and previous-epoch availability; full production cutover/rollback remains deployment validation | Rollback — switch to the previously sealed epoch; never activate an unsealed staging epoch |
| Ingestion trust & quarantine | Imported sources carry a persisted trust record; unapproved content can be staged but not sealed, and approval is explicit, attributed and content-hash bound. | `REPO_VERIFIED` | `offline/source_trust.py`, `offline/validator.py`, `run_offline.py review-source` | `tests/offline/test_source_trust_contract.py`, `tests/offline/test_cli.py` | none | Provenance, not content inspection; retrieval-side scan exists but prompt-injection resistance `PENDING` | Injection resistance — provenance gating plus retrieval-side literal-signature scan (below); real adversarial-model / prompt-injection resistance is `PENDING` |
| Retrieval-side injection signature scan | Literal, enumerated signatures are scanned after reranking and before the Evidence Gate with graded per-request actions (flag / downweight / quarantine / optional refuse). Quarantined documents are removed before evidence scoring, evidence locking and prompt formatting; affected responses skip shared answer-cache writes and `run_report` records `injection_scan` / `rejected_by_injection_scan`. | `REPO_VERIFIED` (deterministic, structure-level) / `PENDING` (real adversarial-model resistance) | `retrieval/injection_scan.py`, `core/pipeline.py`, `core/run_report.py` | `tests/test_retrieval_injection_containment.py`, `tests/test_pipeline_ordering.py`, `tests/test_run_report.py` | none | Signatures are literal and heuristic; paraphrase/translation/encoding can bypass them and no false-positive rate is measured. Quarantine/refusal is per-request and non-persistent; ingestion-side content scanning is still absent and this is not prompt-injection immunity | Defense-in-depth containing specific literal signatures; real adversarial-model validation and ingestion-side scanning remain `PENDING` — see [Security regression coverage](security-regression-coverage.md) row L |
| RAGAS evaluation | The harness is implemented, but no real evaluator run exists, so no score is claimed. | `PENDING` (harness `REPO_VERIFIED`) | `tests/evaluation/ragas_eval.py` | evaluation guard tests | none | Needs an approved evaluator provider | Evaluator score — none claimed; no real evaluator run exists |
| Retrieval benchmark framework | The framework computes retrieval metrics deterministically. A real BM25 result over a real Elasticsearch corpus with human-signed ground truth now exists on `main`, and is recomputable from committed per-sample evidence without a cluster. | `REPO_VERIFIED` (framework) / `LOCAL_REAL_VALIDATION` (BM25 result on `main`; Dense/Hybrid result on PR #189 branch, unmerged) | `benchmarks/`, `benchmarks/source_approval.py`, `docs/validation/evidence/` | `tests/benchmark/`, `tests/validation/test_benchmark_evidence_package.py` | `docs/validation/real-v1-approved-bm25-run.md` | On `main` only BM25 is published; PR #189 branch records a real n=27 A/B/C run with local `BAAI/bge-base-zh-v1.5` weights and a real Qdrant, unmerged to `main`, small-sample and not claimed as statistically significant, with CrossEncoder single/dual-CE ablation `NOT_RUN` | BM25 `standard`: Recall@10 0.7037, MRR@10 0.4088, NDCG@10 0.4698 (n=27, on `main`). Dense: 0.9630 / 0.6725 / 0.7376; Hybrid RRF: 0.8889 / 0.7253 / 0.7586 (same 27 samples on PR #189 branch, real local BGE weights and Qdrant; see [dated graph and rule evaluation](validation/graph-and-rule-evaluation-20261129.md)). Publication additionally requires every indexed document to carry an attributed reviewer approval |
| Performance artifact framework | The framework records unmeasured values as null, never zero; no real performance run exists. | `REPO_VERIFIED` (framework) / `PENDING` (result) | `benchmarks/performance.py`, `artifacts/performance/` | `tests/performance/` | none | Needs a live stack | P50/P95/P99 — none claimed; unmeasured values are recorded as `null`, never zero |
| Prometheus metrics endpoint | `/api/metrics` exposes `rag_*` series from a metrics collector; scraping requires a token. | `REPO_VERIFIED` | `api/routes.py`, `monitoring/otel_tracer.py` | `tests/monitoring/` | none | No running Prometheus in the repo | Exported series — the `rag_*` families the application actually emits |
| Prometheus alerts | Seven alert rules reference only emitted series; thresholds are design targets, including `RagInjectionScanRefusals` over `rag_injection_scan_action_refused` (present from startup at 0). | `REPO_VERIFIED` (config) / `PENDING` (fired) | `monitoring/prometheus/alerts.yml` | `tests/monitoring/test_prometheus_alerts.py`, `tests/monitoring/test_ticket07_observability.py` | none | No production Prometheus evaluated them | Firing — never evaluated by a running Prometheus in this repository |
| Grafana dashboard | A 10-panel dashboard uses only emitted metrics; it has never been imported into a live Grafana. | `REPO_VERIFIED` (JSON) / `PENDING` (live) | `monitoring/grafana/dashboards/rag-overview.json` | `tests/monitoring/` | none | No live stack | Live import — the JSON has never been loaded into a running Grafana |
| OTLP exporter | The exporter is implemented and disabled by default; the runtime closed loop is pending. | `REPO_VERIFIED` (implementation) / `PENDING` (closed loop) | `monitoring/otel_exporter.py` | `tests/monitoring/test_observability.py` | none | No span ever queried from a backend | Runtime closed loop — exporter implemented and disabled by default; no span ever queried from a backend |
| Docker Compose | Compose is the canonical deployment form; the app, Redis, Qdrant, MinIO and Elasticsearch come up together. | `REPO_VERIFIED` (configuration) | `docker-compose*.yml`, `Dockerfile` | CI Dockerfile + compose checks | none | Not a production HA topology | Canonical form — Compose; the K8s directory is a second, non-canonical deployment form |
| Kubernetes manifests | A minimal K8s contract exists for the FastAPI monolith (not the api-gateway/ component); static checks pass and a real cluster run is pending. | `REPO_VERIFIED` (manifests, statically checked) / `PENDING` (cluster) | `deploy/k8s/`, `api/readiness.py` | `tests/deploy/test_k8s_manifests.py` | none | Real cluster admission `PENDING` | Cluster run — not here; manifests are statically checked only |
| Retained microservice components | Six service directories are retained as readable components, but the canonical runtime is the FastAPI monolith `app.py`. | `REPO_VERIFIED` (components exist) / `PENDING` (integrated deployment) | `api-gateway/`, `retrieval-service/`, `generation-service/`, `monitoring-service/`, `cache-service/`, `rewrite-service/` | none — no service is started by the canonical path | none | A retained directory proves the component is readable, **not** that a microservice deployment was ever assembled or run against the current frontend. Do not present the directory count as an architecture claim. The gateway's `retrieval.py` / `rewrite.py` routes have no inbound auth, `/v1/recall` trusts caller-supplied RBAC masks, and these routes do not attach the downstream service token; do not expose `docker-compose.microservices.yml` — see the [deployment guide](deployment-guide.md#1-当前推荐部署路径). | Architecture classification — the FastAPI monolith is canonical; the six directories are retained components only |
| Domain ontology (YAML + Pydantic) | The cosmetics domain schema declares 12 entity types, 12 relation types, property constraints, relation domain/range, validity windows and a version fingerprint. It is a **domain semantic schema**, not an RDF/OWL ontology, and it performs no formal semantic reasoning. | `REPO_VERIFIED` | `ontology/`, `ontology/versions/cosmetics-ontology-v1.yaml` | `tests/ontology/test_ontology_schema.py` | none | No OWL/RDF reasoner and no SHACL shapes; validation is hand-written deterministic checking | Scope — a domain schema, not a formal ontology. Never describe it as OWL, RDF or SHACL validated |
| Knowledge graph build (Neo4j property graph) | The approved corpus is extracted deterministically into 717 nodes and 832 typed edges with a full provenance envelope, written to a real Neo4j 5.26.0 server and sealed behind a version marker. | `REPO_VERIFIED` (implementation) / `LOCAL_REAL_VALIDATION` (real Neo4j build and traversal) | `knowledge_graph/extraction.py`, `knowledge_graph/store.py`, `knowledge_graph/snapshot.py`, `offline/graph_ingestion.py` | `tests/knowledge_graph/test_graph_core.py` | [dated graph and rule evaluation](validation/graph-and-rule-evaluation-20261129.md) | The approved corpus contains no product, formula, supplier or second-market records, so those entity types have no instances | Fact model — a typed edge with a provenance envelope; multiple sources, permission masks and regulation versions coexist instead of overwriting |
| Graph retrieval path | A `graph_retrieval` recall path is registered on the existing topology, runs only for questions that link to a graph entity, is bounded by a relation whitelist, a depth cap, a result cap and a timeout, and joins the existing single RRF fusion entry. Typed facts travel beside the flat list as `ctx.graph_result`. | `REPO_VERIFIED` (implementation) / `LOCAL_REAL_VALIDATION` (real traversal) / `PENDING` (production) | `retrieval/graph_retriever.py`, `knowledge_graph/routing.py`, `retrieval/parallel_recall.py`, `core/pipeline.py` | `tests/test_architecture_contract.py`, `tests/knowledge_graph/test_graph_core.py` | [dated graph and rule evaluation](validation/graph-and-rule-evaluation-20261129.md) | The 31-case graph evaluation set is signed `REVIEWED` by `Xander-Xai` (2026-12-28, Issue #190 closed, commit `26d3d29`; 16 `DERIVED_FROM_CORPUS` + 15 `SYNTHETIC_FIXTURE`), but the committed evidence JSON is the immutable 2026-11-29 pre-sign-off snapshot bound to dataset SHA-256 `03fc2d13…`; the post-sign-off live rerun on `da19db46…` is `NOT_RUN`. The path is **disabled by default** (`graph.enabled = false`) and is refused in the industrial profile | Activation — the path ships off. The measured gain over a relational store on this corpus is zero, so expansion is not justified; see [ADR-002](decisions/ADR-002-knowledge-graph.md). 15 `SYNTHETIC_FIXTURE` cases (including 5 `HISTORICAL` `rule_check` cases) are engineering-mechanism verification only, not business-quality or compliance determinations |
| Deterministic regulation rule engine | Modelled, reviewed rules are evaluated with exact decimal arithmetic and five verdicts (PASS / FAIL / UNKNOWN / NOT_APPLICABLE / CONFLICT). Missing inputs yield UNKNOWN, never a default pass. The engine does not depend on the graph database. | `REPO_VERIFIED` (implementation) / `LOCAL_REAL_VALIDATION` (real rule set over the approved corpus) | `rules/`, `rules/catalog.py`, `rules/engine.py`, `rules/units.py` | `tests/rules/test_rule_engine.py` | [dated graph and rule evaluation](validation/graph-and-rule-evaluation-20261129.md) | The only modelled rules come from the 2021 catalogue's historical maximum-usage column, which is not a legal limit and was removed from the catalogue on 2025-06-23, so every verdict is a historical reference rather than a compliance determination | Authority — a rule only yields a compliance determination when its authority level is `BINDING_LIMIT`; the modelled rules are `HISTORICAL_REFERENCE` and never are |
| Entity disambiguation for cosmetics ingredients | Chinese names, INCI names and CAS numbers are normalised and matched; a merge happens only on a strong identifier. The approved corpus contains real collisions (CI 42090 three times, CI 15985 twice, 神经酰胺 EOP twice) that stay separate; a shared name is reported as ambiguous instead of merged. | `REPO_VERIFIED` | `knowledge_graph/disambiguation.py` | `tests/knowledge_graph/test_graph_core.py` | none | Name similarity alone never merges; generic names marked with `*` in the catalogue stay pending human review | Merge policy — catalogue number, CAS number, or an exact Chinese+INCI pair |
| Structured query over the same facts (relational comparison) | The same facts are stored in two SQLite tables and answered with a recursive CTE under the same authorisation predicate, depth and result caps. On the approved corpus it answers the structured questions with the same quality as the property graph, a strict superset of hits, and roughly a quarter of the latency. | `LOCAL_REAL_VALIDATION` | `knowledge_graph/sql_store.py` | `tests/knowledge_graph/test_graph_core.py` | [dated graph and rule evaluation](validation/graph-and-rule-evaluation-20261129.md) | Built as the comparison arm of the ablation, not as a shipping path | Comparison — the relational arm is the reason the graph capability ships disabled |

## Capability evidence

| Capability | Level | Repository evidence | Upgrade path |
|---|---|---|---|
| FastAPI canonical path | `REPO_VERIFIED` | `app.py`, `api/routes.py`, `core/pipeline.py`; `tests/test_architecture_contract.py`, `tests/test_pipeline_ordering.py` | None needed for the contract |
| Offline ingestion | `REPO_VERIFIED` | `offline/document_processor.py`, `offline/embeddings.py`, `offline/image_processor.py`; `tests/offline/` deterministic suites | Real corpus throughput is PENDING (see below) |
| Industrial release admission | `REPO_VERIFIED` (implementation; PR #161 exact-head CI/Lint/Security passed) / `LOCAL_REAL_VALIDATION` (isolated seal-marker guard) / `PENDING` (real release acceptance) | `common/release_contract.py`, `api/readiness.py`, `api/routes.py`, `core/pipeline.py`, `docker-compose.industrial.yml`; synthetic negative and wiring tests plus isolated real Qdrant/ES epoch lifecycle | Requires an independently reviewed current corpus, matching indexed epoch, model assets, real identity/dependency fault injection and deployment evidence; SHA256 manifest digest does not authenticate legal approval |
| Ingestion trust and quarantine | `REPO_VERIFIED` (provenance + approval + seal gate) | `offline/source_trust.py` (canonical trust record, approval ledger bound to a content hash), `offline/validator.py` (seal gate re-derived from persisted provenance), `run_offline.py review-source`; `tests/offline/test_source_trust_contract.py`, `tests/offline/test_cli.py` | Human review of real documents, an ingestion-time content scan, and adversarial-model / prompt-injection resistance are all outside what these tests measure and remain `PENDING` — see [Security regression coverage](security-regression-coverage.md) |
| Retrieval-side injection signature scan | `REPO_VERIFIED` (deterministic, structure-level) / `PENDING` (real adversarial-model resistance) | `retrieval/injection_scan.py` (literal signatures + heuristic weights, per-request flag/downweight/quarantine/optional refuse), `core/pipeline.py` (`_apply_injection_containment` after rerank, before Evidence Gate; cache-write skip), `core/run_report.py` (`injection_scan` stage, `rejected_by_injection_scan`); `tests/test_retrieval_injection_containment.py`, `tests/test_pipeline_ordering.py`, `tests/test_run_report.py` | Signatures are literal and can be evaded by paraphrase/translation/encoding; no false-positive rate is measured. Quarantine/refusal is non-persistent and ingestion-side content scanning is still absent. Row L of [Security regression coverage](security-regression-coverage.md) records the boundary |
| Dependency audit waiver | `REPO_VERIFIED` (fail-closed CI gate) / `PENDING` (upstream Pillow fix) | `.github/pip-audit-waivers.json`, `scripts/security/run_pip_audit.py`, `.github/workflows/security.yml`; `tests/test_pip_audit_waivers.py` | The Pillow 13.0.0 `CVE-2026-137940` waiver expires 2027-01-10 and fails closed if expired, malformed, or if `ImageMath` appears in any scanned path. A waiver is time-bounded mitigation, not a vulnerability fix |
| BGE text embedding | `PENDING` (adapter contract `REPO_VERIFIED`) | Adapter + pooling contract in `offline/embeddings.py`; deterministic tests only | Real configured BGE smoke on real weights |
| CLIP image embedding | `PENDING` (adapter contract `REPO_VERIFIED`) | `offline/embeddings.py`; deterministic embedder tests | Real configured CLIP smoke on real weights |
| OCR (PaddleOCR) | `PENDING` | `offline/image_processor.py` provider interface; deterministic provider tests | Real PaddleOCR runtime smoke |
| Qdrant text/image | `LOCAL_REAL_VALIDATION` (real-server run) / `REPO_VERIFIED` (deterministic coverage); historical real-service run in the development lineage — see [Qdrant evidence: two states, kept apart](#qdrant-evidence-two-states-kept-apart) | `offline/text_ingestion.py`, `offline/qdrant_writer.py`; current deterministic regression coverage is the in-memory `QdrantClient` (`QdrantClient(":memory:")`), and a current single-host real-server run is captured in [the Qdrant validation record](validation/qdrant-local-real-validation.md). PR #6/#7 also records a real local Qdrant service run performed together with Elasticsearch, retained as development lineage only | Qdrant cluster/HA/throughput remain `PENDING` |
| Elasticsearch (writer + BM25) | `REPO_VERIFIED` | `offline/elasticsearch_writer.py`, `retrieval/bm25_retriever.py`; fake + real ES integration tests | Multi-node/TLS topology is deployment-specific |
| Elasticsearch security | `LOCAL_REAL_VALIDATION` | `tests/integration/test_es_auth_runtime.py`; local authenticated ES 8.11 (unauth/wrong creds 401) | Multi-node ES/TLS + production credentials |
| RBAC (uint32 bitmask) | `REPO_VERIFIED` | `common/auth.py`, `retrieval/parallel_recall.py`, `api/routes.py`; `tests/test_bitmask_rbac.py`, `tests/test_retrieval_authorization_contract.py` | Production policy audit is deployment-specific |
| Redis session persistence | `LOCAL_REAL_VALIDATION` | `tests/integration/test_redis_session_runtime.py`; real Redis 7.4.9 multi-process write/restore/TTL | Redis Cluster/Sentinel production topology |
| Redis login rate limit | `LOCAL_REAL_VALIDATION` | `tests/integration/test_login_rate_limit_runtime.py`; real Redis 7.4.9 cross-process 429 + window expiry | Production load-balancer topology |
| Trusted proxy / client IP | `LOCAL_REAL_VALIDATION` | `tests/integration/test_trusted_proxy_runtime.py`; real nginx single + multi-hop; `app.py` `proxy_headers=False` | Non-nginx proxies, cloud LB topologies |
| Prometheus metrics scrape | `LOCAL_REAL_VALIDATION` | `tests/integration/test_metrics_auth_runtime.py`; authenticated scrape (no token 401, bearer 200, `up == 1`) | Long-run Prometheus/Grafana operations |
| RRF fusion | `REPO_VERIFIED` | `retrieval/parallel_recall.py`; `tests/test_rrf_fusion.py`, `tests/test_parallel_recall.py` | Relevance benchmark is PENDING |
| BiEncoder rerank | `REPO_VERIFIED` (implementation) | `retrieval/bi_encoder.py`, `core/pipeline.py`; `tests/test_bi_encoder_rerank.py` | Real model weights + evaluation |
| CrossEncoder ensemble | `REPO_VERIFIED` (implementation) | `retrieval/cross_encoder_ensemble.py`; architecture-contract tests | Real model weights + GPU batch measurement |
| Evidence Gate | `REPO_VERIFIED` | `retrieval/evidence_gate.py`; architecture-contract tests | Threshold tuning against real labeled data |
| Answer Gate | `REPO_VERIFIED` | `retrieval/answer_gate.py`; architecture-contract tests | NLI model quality on real assets |
| 4B routing | `REPO_VERIFIED` (routing contract) | `router/stateless_router.py`, `models/llm_client.py`; `tests/test_architecture_contract.py` | Real vLLM 4B GPU deployment |
| 14B routing | `REPO_VERIFIED` (routing contract) | `router/stateless_router.py`, `config.json` `gpu0.models.gen_14b`; contract tests | Real vLLM 14B GPU deployment |
| RAGAS evaluation | `PENDING` (harness `REPO_VERIFIED`; evaluator security admission blocked) | `tests/evaluation/ragas_eval.py`; deterministic guard; `--require-ragas` requires `RAGAS_SECURITY_APPROVED=1` before evaluator import or credentials | A clean strict audit of the exact isolated dependency set, then approved evaluator/data + real run |
| Performance benchmark | `PENDING` | Load-test utilities under `tests/load/`; no checked-in artifact | A reproducible benchmark artifact (see criteria below) |
| Performance artifact contract | `REPO_VERIFIED` (framework) / `PENDING` (result) | `benchmarks/performance.py`, `artifacts/performance/`; seven-file contract with `EXECUTED`/`PARTIAL`/`BLOCKED` derived from what happened; unmeasured values are `null`, never `0`; `tests/performance/` | A real run against a live API, LLM and retrieval stack |
| Performance real run | `PENDING` | No artifact is committed. `tests/load/locustfile.py` blocks on an unreachable API or a missing bearer token and records `blocked_reason` | Execute the declared workload and commit one artifact |
| Structured enterprise audit | `REPO_VERIFIED` (implementation) / `LOCAL_REAL_VALIDATION` (isolated Redis buffer + filesystem) | `common/audit.py`; stable 9-field schema, forced redaction, request-id correlation; critical JSONL-first, `started` record before admin mutations, source-trust decisions and epoch seal, Redis bounded best-effort buffer; `tests/test_audit_log.py`, `tests/integration/test_audit_storage_runtime.py` | Define and operate production retention/archive/access controls, test restore, and forward to a SIEM if required |
| SLO + incident runbook | `REPO_VERIFIED` (document) / `DESIGN_TARGET` (objectives) | `docs/slo-runbook.md`; 5 objectives, 12 incident procedures written against the degradation paths that exist in code (including `InjectionRefusal`) | Meet an objective in a real environment |
| Prometheus alert rules | `REPO_VERIFIED` (configuration) / `PENDING` (fired in production) | `monitoring/prometheus/alerts.yml`; 7 alerts over metrics verified as emitted, including `RagInjectionScanRefusals` over `rag_injection_scan_action_refused`; thresholds are `DESIGN_TARGET` | A production Prometheus instance evaluating these rules |
| Grafana dashboard | `REPO_VERIFIED` (JSON) / `PENDING` (validated against a live stack) | `monitoring/grafana/dashboards/rag-overview.json`; 10 panels, only metrics this application emits; no hallucination-rate, live-RAGAS or GPU panel | Import it into a running Grafana and confirm the panels populate |
| Prometheus metrics endpoint | `REPO_VERIFIED` | `api/routes.py` serves `/api/metrics` from `monitoring/otel_tracer.py::MetricsCollector`, which emits ~30 `rag_*` series across counters, histograms and gauges (`rag_http_*`, cache, rewrite, `rag_injection_scan_*`, `rag_evidence_score_seconds`, `rag_nli_contradiction_score_seconds`, `rag_blip_*`, `rag_prefix_cache_*`, `rag_admission_total`, `rag_kv_pressure`, `rag_redis_degraded_mode`, `rag_otel_exporter_enabled`, …) plus the vLLM-resilience `rag_vllm_generation_*` family. **Ratios are never published as series** — no `*_rate` series exists; a ratio is either a PromQL expression over emitted counters or a computed field on `/api/stats`. Only a subset is consumed: the 7 alert rules and the 10 dashboard panels reference a fraction of them, and `rag_kv_pressure`, `rag_blip_*`, `rag_evidence_*`, `rag_nli_*`, `rag_prefix_cache_*` and `rag_admission_total` have neither an alert nor a panel. `tests/monitoring/` asserts every alert metric exists | A scrape job in a running Prometheus |
| QLoRA fine-tuning | `PENDING` | `offline/finetune_qlora.py`; utility + mocked tests only | Reproducible training run + adapter artifact |
| Airflow scheduling | `PENDING` | `dags/knowledge_base_dags.py`; DAG registration tests only | Real Airflow DAG execution |
| OpenTelemetry tracing hook | `REPO_VERIFIED` (hook wired) | `core/pipeline.py` → `monitoring/otel_tracer.py`; the tracer runs on the OTel SDK `TracerProvider` and reduces span attributes to an allow-list; `tests/test_monitoring_otel.py` and `tests/monitoring/test_observability.py` cover the collector, the local and OTel span paths, and the export switch | A recorded span from a real request |
| OTLP exporter | `REPO_VERIFIED` (implementation) | `monitoring/otel_exporter.py`; opt-in via `OTEL_EXPORT_ENABLED` (**disabled by default**), non-fatal on failure, span-attribute allow-list; optional dependency isolated in `requirements-otel.txt`; `.env.example` documents the switch; `tests/monitoring/test_observability.py` | Install the exporter package and enable it against a real collector; the end-to-end runtime evidence is tracked separately and is still `PENDING` |
| OTLP backend closed loop | `PENDING` | No committed closed-loop runtime evidence artifact exists in this repository. Export state is observable as `rag_otel_exporter_enabled`. `docker-compose.observability.yml` can start a collector and a backend, but starting them is not evidence a span arrived | Application -> exporter -> collector -> backend -> a span actually queried |
| Retained microservice components | `REPO_VERIFIED` (components exist) / `PENDING` (integrated deployment) | `api-gateway/`, `retrieval-service/`, `generation-service/`, `monitoring-service/`, `cache-service/`, `rewrite-service/`. Readable components only; the canonical runtime is the FastAPI monolith `app.py`, and no service in these directories is started by the canonical path. `docker-compose.microservices.yml` exists but no compose run against the current frontend has been recorded | Assemble and run the services as an integrated deployment against the current frontend; until then the directory count must not be presented as an architecture claim |

## Qdrant evidence: two states, kept apart

Qdrant has two independent evidence states in this repository's record. They are
both true, and collapsing either into the other is a false statement:

1. **Current, reproducible evidence has two committed parts.** The deterministic
   Qdrant coverage in this repository uses the in-process `QdrantClient`
   (`QdrantClient(":memory:")`) in `tests/test_offline_text_ingestion.py`,
   `tests/offline/test_offline_end_to_end.py`, `tests/offline/test_snapshot_builder.py`
   and `tests/offline/test_image_processing.py`. On top of that, a single-host run
   against a real Qdrant server is captured under
   `artifacts/qdrant/2026-10-09-qdrant-v1.12.0/metadata.json` and recorded in
   [the Qdrant validation record](validation/qdrant-local-real-validation.md)
   (`VAL-STORE-001`, `LOCAL_REAL_VALIDATION`): epoch-versioned point ids, payload
   filters, RBAC re-filter, text+image `rrf_fusion` merge and Qdrant-down
   degradation, with deterministic vectors (not BGE/CLIP).
2. **The development lineage recorded in PR #6/#7 includes a real local Qdrant
   service/container integration execution**, performed in the same round as the
   real local Elasticsearch execution (PR #7 exists because `search_after` sorted
   on `_id` and failed against a real Elasticsearch 8). That is part of how this
   codebase was developed. It is a historical record of a past execution, with no
   committed artifact.

They do not license each other:

- The historical execution is **not** itself a current reproducible artifact; the
  current real-server evidence is state 1's second part, not PR #6/#7.
- State 1 establishes the storage engine, the payload filters, the RBAC re-filter
  and the fusion contract. It establishes **nothing** about production Qdrant HA
  or cluster topology, cluster performance, retrieval or model quality, QPS or
  latency. The query vectors are deterministic, so no embedding-model quality is
  measured.
- The Elasticsearch result recorded alongside the historical Qdrant run is likewise
  development lineage; the *current* `LOCAL_REAL_VALIDATION` for Elasticsearch is
  the separate, re-runnable authenticated-ES round recorded in
  [v2.5 working-milestone runtime/security validation](validation/v2.5-runtime-security-validation.md).
- Production Qdrant cluster, HA, throughput and TLS remain `PENDING`.

Framing:

> "The Qdrant writers are covered by deterministic tests against the in-process
> Qdrant client, and a current single-host run against a real Qdrant server
> validates the epoch point ids, payload filters, RBAC re-filter and text+image
> fusion. During the work that landed in PR #6/#7 the same writers were also run
> against a real local Qdrant service alongside a real local Elasticsearch; that
> earlier run is development history rather than a checked-in artifact. Neither
> run says anything about Qdrant cluster, HA, throughput or model quality."

Must not say, in either direction:

- Claiming "Qdrant has only ever been tested in memory" is wrong: a real local
  service run happened in the development lineage, and a current real-server run
  is now committed.
- Claiming "Qdrant is validated in production / at cluster scale" is wrong: the
  committed run is a single local host, cluster / HA / throughput / TLS are
  `PENDING`, and no embedding-model quality is measured.

## Data provenance and evaluation boundary

This codebase does not publish any organization-specific production inventory, traffic, deployment hardware or proprietary corpus. Illustrative datasets are for engineering tests only. Repository benchmark claims require reproducible, provenance-bound artifacts. See [DATA_PROVENANCE.md](../DATA_PROVENANCE.md).

## Benchmark artifact acceptance criteria

A number may only be described as a repository-reproducible benchmark when a
checked-in artifact records at least:

```text
git_sha
dataset_path
dataset_sha256
config_sha256
model_name
model_revision
hardware
CUDA
dependency versions
sample count
retrieval metrics
latency metrics
success/failure counts
commands
timestamp
limitations
```

Anything less is `PENDING`, a design target, or a production observation — never
a repository benchmark.

| Retrieval benchmark | `REPO_VERIFIED` (framework) / `LOCAL_REAL_VALIDATION` (BM25 result on `main`; Dense/Hybrid result on PR #189 branch, unmerged) / `PENDING` (Dense/Hybrid on `main`; CrossEncoder CE ablation `NOT_RUN`) | `benchmarks/`; `tests/benchmark/`; recomputable evidence under `docs/validation/evidence/`; raw run artifacts stay local under `artifacts/benchmarks/` | On `main` only BM25 is published and Dense/Hybrid remain `PENDING`; PR #189 branch records n=27 Dense/Hybrid RRF with local `BAAI/bge-base-zh-v1.5` weights and a real Qdrant (unmerged, small-sample, not statistically significant). CrossEncoder single/dual-CE assets and ablation remain absent (`NOT_RUN`) |

## Known claim risks to avoid

- Describing `LOCAL_REAL_VALIDATION` as production cluster / HA / SLO.
- Collapsing the two Qdrant states in either direction: claiming a real Qdrant
  service is currently verified (no artifact is committed), or claiming a real
  Qdrant service was never exercised (PR #6/#7 records that run). See
  [Qdrant evidence: two states, kept apart](#qdrant-evidence-two-states-kept-apart).
- Describing deterministic fake models as real BGE/CLIP/OCR validation.
- Presenting third-party production scale as `REPO_VERIFIED`. This repository
  publishes no third-party traffic, corpus-size, hardware-topology or
  model-migration figures; see [`DATA_PROVENANCE.md`](../DATA_PROVENANCE.md).
- Using any prior production model-serving experience as evidence that this
  repository's 4B/14B vLLM topology was validated. It was not; that remains
  `PENDING`.
- Treating an award or recognition as runtime technical validation of this codebase.
- Claiming OpenTelemetry/Jaeger export is closed-loop. The exporter is implemented
  and test-covered but disabled by default, and no span has ever been queried from a
  backend.
- Presenting default-zero monitoring gauges without hooks as live metrics.
- Citing a `rag_*` series the exporter does not emit. There is no
  `rag_cache_hit_rate` and no `rag_rewrite_fallback_rate`; the exporter publishes raw
  counters and the ratios are either a PromQL ratio over them or a computed field on
  `/api/stats`.
- Quoting a retrieval metric without its scope. The Real Corpus V1 BM25 result
  **does** exist on `main` — `LOCAL_REAL_VALIDATION`, n = 27, `standard`
  Recall@10 0.7037 / MRR@10 0.4088 / NDCG@10 0.4698 — and it is recomputable
  from the committed per-sample evidence under `docs/validation/evidence/`.
  On `main` Dense and hybrid remain `PENDING`; PR #189 branch records n = 27
  Dense (0.9630 / 0.6725 / 0.7376) and Hybrid RRF (0.8889 / 0.7253 / 0.7586)
  with local `bge-base-zh-v1.5` weights and a real Qdrant, unmerged to `main`,
  small-sample, and with no CrossEncoder single/dual-CE ablation (`NOT_RUN`).
  The legacy 301-row dataset still has no attributable metric at all. Always
  name the scope, the sample count and the limits together with the number, and
  never let a scope-A number stand in for a scope-B claim.
- Presenting the graph evaluation run as post-sign-off or business-quality
  evidence. The 31-case `graph_eval_v1.jsonl` set is signed `REVIEWED` by
  `Xander-Xai` (2026-12-28, Issue #190 closed, commit `26d3d29`, SHA-256
  `da19db46…`), but `docs/validation/evidence/graph-and-rule-evidence.json`
  remains the immutable 2026-11-29 pre-sign-off snapshot bound to `03fc2d13…`,
  and the live rerun on `da19db46…` is `NOT_RUN`. The 15 `SYNTHETIC_FIXTURE`
  cases and 5 `HISTORICAL` `rule_check` cases are engineering-mechanism
  verification only; graph/rule stays default-off.
- Saying "performance is verified" as one phrase. The artifact *framework* is
  `REPO_VERIFIED`; no performance *result* exists.
- Saying "alerting is in place" as if alerts had fired. The rules exist as
  configuration; no production Prometheus evaluates them.
- Saying "tracing is closed-loop". The exporter is implemented; no
  application -> collector -> backend -> queried-span run is recorded.
- Saying "the SLO is 99.5%". Every objective is a `DESIGN_TARGET`.
