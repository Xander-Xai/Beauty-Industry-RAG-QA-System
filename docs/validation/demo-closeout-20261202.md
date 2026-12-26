# Beauty RAG — #189 / #190 closeout decision (2026-12-02)

This is a **separate, earlier-phase repository** with its own code contributions
and metrics; it is not part of the Gaobao Advisor ledger. No merge, no paid call
and no model evaluation was performed in this closeout.

## Decision on PR #189

**Do not merge PR #189 as reviewed business-quality evidence.** The PR is open
and technically mergeable, but its own blocked item and issue #190 are decisive:

- [PR #189](https://github.com/Xander-Xai/Beauty-Industry-RAG-QA-System/pull/189)
  adds the cosmetics ontology, knowledge graph, graph retrieval and the
  deterministic `Decimal` rule engine. The graph is **default-off**
  (`graph.enabled=false`) and the PR states "图数据库没有带来可度量的收益"
  and that the capability is kept as a minimal verified implementation only.
- [Issue #190](https://github.com/Xander-Xai/Beauty-Industry-RAG-QA-System/issues/190)
  is **OPEN with zero comments** — there is no named human sign-off. All 31
  graph/rule cases are `PENDING_HUMAN_REVIEW`, with empty `reviewer` and
  `reviewed_at`. The graph-eval data dictionary on PR #189 head (lines 5–8)
  states that before named sign-off the results may only be described as
  "工程机制验证" and **not** as "已审核的业务质量证据". `DATA_PROVENANCE.md`
  likewise says mechanically derived labels are not ground truth.
- The 27 signed gold cases (2026-10-19) cover A/B/C document retrieval only;
  they do not sign off the 31 graph/rule cases (D/E/F arms).

**Release condition**: a named reviewer completes the 31-case work package
(the review workpackage and signing template under the graph_eval directory on
PR #189 head), re-runs the graph/rule evaluation, and updates the evidence
grade. Only then can #189 be merged as reviewed evidence — or, if the
ADR-002 stop condition is kept, merged solely as the explicitly default-off
engineering mechanism with that limited wording. Until then keep both #189 and
#190 open.

## Missing-scenario candidates — policy, not a generated gold set

There is no literal "缺失场景候选" dataset in the repository, and none was
fabricated here. The existing mechanism is the correct one to use:

- `offline/regression_candidates.py` + `tests/offline/test_regression_candidates.py`:
  accepted negative feedback becomes a `PENDING_REVIEW` candidate; only after a
  human supplies `expected_behaviour` and `expected_evidence` can it be
  `ACCEPTED` and exported. Model output is recorded under `provenance` as
  `observed` material for diagnosis and **never** seeds the expected fields —
  the module docstring states "Model output is never ground truth".
- Dedupe is by `normalize_question()` + `make_case_id(question, business_type)`,
  with `case_id` as a primary key; export fails closed on a tampered accepted
  row. No candidate database/dataset file is present, so freezing has not been
  executed.

For any scenario added later, require all of: source (authorized/synthetic
corpus or accepted negative feedback with `content_hash`), expected result,
failure criterion, deduplication, named human review, then an explicit freeze.
The 31 graph cases already carry sources and expected fields but remain
unreviewed; the 301 legacy `golden_set.jsonl` rows are human-constructed
fixtures with "0/301 可归因" and must not be relabelled as gold.

## Local evidence and boundaries

- Evidence on PR #189 head (not on `main`, so no local path is cited here): the
  graph_eval data dictionary, case set, review workpackage and signing template,
  plus the graph/rule validation report, its evidence artifact and ADR-002.
  Evidence available on `main`: `DATA_PROVENANCE.md` and
  `docs/validation/rag-eval-readiness.md`.
- The primary checkout (`feat/knowledge-graph-and-rule-engine-20261129`, 5
  commits ahead, three stashes) was not modified; this note lives in a separate
  clean worktree from `origin/main`.
- Code and metrics belong to `Beauty-Industry-RAG-QA-System`, not to Gaobao.
