# Glossary

Canonical domain and evidence terms for this repository. Keep definitions short and link to the owning document for detail.

| Term | Meaning |
|---|---|
| **Working memory** | Request-scoped state in `RequestContext`, valid only for the current request. |
| **Short-session memory** | Owner-scoped `SessionState` retaining the latest six dialogue rounds; never a source of regulatory facts. |
| **Query Rewrite** | The step that resolves follow-up referents against authorized session context and decides `requires_context`. Cache lookup happens only after this step. |
| **Retrieval authorization** | Filtering candidate passages by current role/department permission masks and active knowledge epoch before evidence enters a prompt. |
| **Evidence Gate** | Deterministic check that retrieved evidence supports an answer; failure produces a refusal rather than an unsupported response. |
| **Answer Gate** | Post-generation check that citations and claims stay inside the evidence contract; failure degrades or refuses. |
| **Knowledge epoch** | Identifier for the active knowledge version and permission snapshot; cached answers are bound to it. |
| **Locked document IDs (`locked_doc_ids`)** | Historical record of documents shown in an earlier turn. Not an authorization token and not fresh evidence. |
| **Cross-Encoder (CE)** | Reranking model scored per query/passage pair; cold-start mappings are uncalibrated scores, not validated probabilities. |
| **Real Corpus V1** | Dated public-document corpus `real-v1-20261019` with its own manifest and frozen baseline reports; a historical snapshot, not current regulation. |
| **Synthetic fixture** | Test data created to exercise retrieval, gates and refusals. Not legal advice and not current regulation. |
| **`_data_class`** | Top-level per-record field on synthetic fixtures that declares the record's data class, currently `"SYNTHETIC"`. |
| **Canonical document** | A current source-of-truth document listed by `scripts/check_repo_consistency.py` and indexed from [docs/README.md](docs/README.md). |
| **Evidence level** | One of the classifications owned by [docs/evidence-map.md](docs/evidence-map.md): `HISTORICAL`, `REPO_VERIFIED`, `LOCAL_REAL_VALIDATION`, `DESIGN_TARGET`, `PENDING` (and retained `HISTORICAL_PRODUCTION`). |
| **Run outcome** | Command result such as passed, failed or `NOT_RUN`; not an evidence level. |
| **Deferred runtime validation** | External-asset or production checks tracked in [docs/deferred-runtime-validation.md](docs/deferred-runtime-validation.md) with the required asset and promotion criteria. |
