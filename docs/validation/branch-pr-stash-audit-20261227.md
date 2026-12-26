# Branch, PR and Stash Audit Snapshot — 2026-12-27

Dated repository-truth snapshot for followup ticket #03. It records read-only
local Git and GitHub state observed on **2026-12-27** only. It is not a release,
runtime, deployment or model-quality claim. Evidence vocabulary follows
[`docs/evidence-map.md`](../evidence-map.md); run outcomes are listed separately
and never replace an evidence level. No branch was deleted, no stash was dropped,
no PR was merged and nothing was pushed for this snapshot.

## Snapshot metadata

| Field | Value |
|---|---|
| Repository | `Xander-Xai/Beauty-Industry-RAG-QA-System` |
| Default branch | `main` |
| `origin/main` exact SHA at snapshot | `4598a2419e141c2a8b67c57799f02059d4e3ea7d` |
| `origin/main` commit time | `2026-12-06T02:08:33+08:00` |
| Local working branch | `Xander-Xai/crinoid` |
| Base HEAD before this record | `b17243c30e732ee69d28b6d83d6b00ab7aa21223` (`b17243c`) |
| Snapshot check date | `2026-12-27` |
| Latest formal GitHub Release | `v2.4.0` |
| Production deployment evidence | `PENDING` |

## Evidence summary

| Item | Evidence level | Run outcome | Notes |
|---|---|---|---|
| Local branch, commit, stash and PR metadata inspection | `REPO_VERIFIED` | `EXECUTED` | Read-only `git log` / `git show` / `git stash show` / `git diff` / `gh pr view` / `gh issue list` checks |
| PR #189 local commits and Issue #190 signed-review state | `REPO_VERIFIED` (local history) / `PENDING` (business-quality acceptance) | `EXECUTED` (inspection) / `NOT RUN` (evaluation) | 31 evaluation samples still `PENDING_HUMAN_REVIEW`; keep unmerged as reviewed business-quality evidence |
| PR #195 overlap comparison against `Xander-Xai/crinoid` | `REPO_VERIFIED` | `EXECUTED` | File overlap and merge-order analysis only; no merge action |
| PR #194 and PR #196 state | `REPO_VERIFIED` (metadata snapshot) | `EXECUTED` | #194 `CLEAN`; #196 `BLOCKED` on dependency scan |
| Local stash inventory (`stash@{0}`, `stash@{1}`, `stash@{2}`) | `REPO_VERIFIED` | `EXECUTED` | Three stashes inspected; none dropped |
| Open Issues classification (11) | `REPO_VERIFIED` | `EXECUTED` | 3 require human sign-off/decision; 8 require external assets or runtime |
| Repository consistency and public-boundary guards after this record | `REPO_VERIFIED` | `PASS` | See verification receipt below |

## PR #189 local commits and Issue #190

Local branch `feat/knowledge-graph-and-rule-engine-20261129` has unpushed commits
on top of remote PR #189 head `61c276c`. GitHub currently reports PR #189 as
`OPEN` with `mergeStateStatus: BEHIND`; Issue #190 is `OPEN` with label
`enhancement`.

Read-only `git log --stat dd753ba a55404e 773c0a5 -n 3` recorded:

| Commit | Summary | Recorded change scope |
|---|---|---|
| `dd753bab0306464dd421eb87645a1054599318b2` (`dd753ba`) | `fix(graph): isolate the graph retrieval payload per request` | 13 files, 604 insertions, 42 deletions. Removes manager-level `ParallelRecallManager._last_graph_result` sharing by returning `ParallelRecallOutcome(results, agreement_score, graph_result)` and `GraphPathOutcome`; passes `GraphBudget.timeout_ms` to the graph statement timeout and surfaces timeout as explicit degradation; adds a request-isolation test module under `tests/` (414 lines; tests/test_graph_request_isolation.py on the PR branch) covering concurrent identities, ordinary query after graph query, disabled graph switch, timeout, exception-after-success and async concurrency. |
| `a55404e274ec80c631a081c768483a1eb370f084` (`a55404e`) | `fix(graph): align the structured arms and close the rule-engine capability` | 11 files, 1561 insertions, 91 deletions. Aligns SQL/property-graph ablation arms to one shared plan (seed epoch filter, hub check, node authorization predicate, no repeated relation, null validity bound, truncation reporting); closes online rule-engine capability behind release contract and refuses industrial activation while disabled; adds SQL-store semantics tests (400 lines) and online rule-engine contract tests (329 lines) under `tests/` on the PR branch. Recorded relational re-run matched property-graph facts on 10/10 samples (45 facts, 0 differences); property-graph arm was not re-executed (no reachable Neo4j service), so that reference remains historical measurement context rather than a new live run. |
| `773c0a59b40170a25edfed21ae0d92ad372028e3` (`773c0a5`) | Merge `origin/main` into `feat/knowledge-graph-and-rule-engine-20261129` | Merge commit with parents `a55404e` and `4598a24`; aligns the branch with `origin/main` (`4598a24`). |

**Business-quality boundary:** `tests/evaluation/graph_eval/graph_eval_v1.jsonl`
and `tests/evaluation/graph_eval/review_workpackage.jsonl` each contain 31
sample rows; all 31 rows carry `PENDING_HUMAN_REVIEW`. The 31-case package has
not been signed by a named reviewer and the evaluation has not been re-run for
this snapshot (`NOT RUN`). Per the
[2026-12-02 #189/#190 closeout decision](demo-closeout-20261202.md), PR #189 must
remain unmerged as reviewed business-quality evidence until that signed review
and re-evaluation happen. The commits above are local branch history only and
are not evidence of current `main` behavior or production quality.

## PR #195 overlap and recommended merge order

Read-only `gh pr view 195` / `gh pr diff 195` recorded:

| Field | Value |
|---|---|
| State | `OPEN`, draft (`isDraft: true`) |
| Base / head | `main` (`4598a24`) ← `docs/publication-boundary-governance-20261210` (`9d132f0`) |
| Merge state | `CLEAN` |
| Changed files | `.github/PULL_REQUEST_TEMPLATE.md` (+7), `AGENTS.md` (+38), `CLAUDE.md` (new, +5), `scripts/check_public_repository_boundary.py` (+8/-6), `tests/test_check_public_repository_boundary.py` (+12/-3) |
| Check rollup observed | All checks `SUCCESS` except the explicitly optional RAGAS evaluator smoke which is `SKIPPED` |

Comparison with current `Xander-Xai/crinoid` (diff against `origin/main`
`4598a24`, 70 files changed, 2971 insertions, 926 deletions):

| PR #195 file | Modified on `Xander-Xai/crinoid`? | Overlap assessment |
|---|---|---|
| `AGENTS.md` | Yes (+15 lines: `Agent skills` references plus `流程硬门禁与异常处理规则`) | **Direct overlap.** Both PR #195 and the local branch append new sections at the tail of `AGENTS.md` from the same base `4598a24`, so a textual conflict at the end of the file is expected. Both contents are complementary and must be preserved together. |
| `scripts/check_public_repository_boundary.py` | No | No overlap on the local branch. PR #195 extends the guard's policy-document exemption list to `AGENTS.md` and `CLAUDE.md` for the two personal-content checks only; credential, third-party identity, fabricated-authority, manifest and link checks still apply where scannable. |
| `tests/test_check_public_repository_boundary.py` | No | No overlap on the local branch. PR #195 parametrizes the policy-document exemption test and adds a test confirming agent policy files remain credential-scanned. |
| `.github/PULL_REQUEST_TEMPLATE.md` | No | No overlap. PR #195 adds the publication boundary checklist. |
| `CLAUDE.md` | No (file absent on both base and local branch) | No conflict. PR #195 adds a thin delegation file pointing to `AGENTS.md`. |

**Recommended merge order (owner decision, not executed here):**

1. Review and land PR #195 first once the owner accepts the boundary policy text
   and exact-head checks; it is currently draft and requires owner approval.
2. Then synchronize `Xander-Xai/crinoid` with the updated `main` (merge or
   rebase outside this ticket) and resolve the `AGENTS.md` tail conflict as a
   union: keep PR #195's publication-boundary section and keep the local
   branch's `Agent skills` and `流程硬门禁与异常处理规则` sections after it.
3. Re-run both `python3 scripts/check_repo_consistency.py` and
   `python3 scripts/check_public_repository_boundary.py` after the resolution,
   because PR #195 changes the boundary guard's exemption behavior for
   `AGENTS.md`.
4. If the owner instead lands the local branch first, PR #195 must be rebased
   onto the resulting `main` and the same union resolution applied; however PR
   #195 is already a clean standalone draft change against `4598a24`, so landing
   #195 first minimizes churn.

## PR #194 and PR #196 state

Read-only `gh pr view 194` and `gh pr view 196` observations on 2026-12-27:

| PR | Branch | Draft | Merge state | Observed checks and disposition |
|---|---|---|---|---|
| #194 | `dependabot/github_actions/actions/setup-node-7.2.0` (`9f5d101`) | No | `CLEAN` | `chore(deps): bump actions/setup-node from 7.1.0 to 7.2.0`. All listed checks `SUCCESS` except the optional RAGAS evaluator smoke `SKIPPED`. Awaiting owner merge decision; no merge performed here. |
| #196 | `dependabot/github_actions/trufflesecurity/trufflehog-3.100.2` (`a5541e7`) | No | `BLOCKED` | `chore(deps): bump trufflesecurity/trufflehog from 3.100.1 to 3.100.2`. `Security — 依赖安全扫描` / `pip-audit 依赖漏洞扫描` failed on 2026-12-23 (run `51351387209`, job `158647643148`): `Pillow 13.0.0` `CVE-2026-137940` with empty Fix Versions; other checks succeeded and the optional RAGAS evaluator smoke was skipped. Keep `BLOCKED`; do not bypass or weaken the dependency gate. Re-run after an upstream fixed Pillow release is available. |

## Local stash audit

Read from `git stash list` and `git stash show --stat` / `-p` for each entry.
No stash was dropped or applied.

| Stash | Description and base | Change scope | Safety review recommendation |
|---|---|---|---|
| `stash@{0}` | `On main: preserve 2026-11-27 pre-sync local edits` | 5 files, 18 insertions: `core/pipeline.py` (+6), `models/embedding_service.py` (+2), `models/llm_client.py` (+2), `offline/document_processor.py` (+5), `offline/snapshot_builder.py` (+3). All additions are explanatory Chinese comments about embeddings, chunking, prompt assembly and offline vector writing; no executable logic changes. | Low behavioral risk (comments only), but still local unreviewed text. Owner may inspect with `git stash show -p stash@{0}` and decide whether to keep or eventually discard; do not apply as functional change or treat comments as current contract. |
| `stash@{1}` | `WIP on main: 0dadfd8 ...` | 1 file, 83 insertions: `tests/monitoring/test_observability.py` adds PromQL selector extraction helper and tests asserting dashboard panels only reference emitted series. | Test-only addition. Before any reuse, note one assertion is written as `... == {"up"} or True`, which weakens that assertion into a tautology; a reviewer should fix or remove that branch rather than integrate as-is. No production path or config touched. |
| `stash@{2}` | `On final-canonical-runtime-audit: WIP preserved ... retrieval-side injection signature scan + tests + docs` (merge snapshot `10575fa`) | 11 files, 375 insertions, 50 deletions: `CHANGELOG.md` (+57), `README.md` (+39/-...), `common/config.py` (+24), `config.json` (+8), `core/pipeline.py` (+94/-...), `core/pipeline_context.py` (+12), `monitoring/otel_tracer.py` (+41), `docs/repository-metadata.md`, `docs/security-regression-coverage.md`, and two legacy walkthrough/architecture-baseline documents. | Contains partial wiring for a retrieval-side prompt-injection signature scan (config thresholds, context fields, pipeline choke point, audit/metrics hooks and documentation edits). However, the snapshot does **not** contain the retrieval-side scan module (retrieval/injection_scan.py) or the referenced test module, so applying it verbatim would leave unresolved imports and is not a self-contained change. Two changed documentation paths are legacy walkthrough/architecture-baseline paths that no longer exist in the current tree (renamed to neutral documents), and their old prose reflects a superseded snapshot; do not resurrect those paths or treat that text as current specification. Thresholds are heuristic priors, not calibrated measurements. Keep the stash untouched for owner review; any future reuse requires a fresh scoped port with real module and tests, and must not be counted as current validation evidence. |

## Integrated and redundant branches — owner-only cleanup commands

All commands below are for the repository owner to run manually after
verification. **None was executed for this snapshot.** They intentionally avoid
any push, history rewrite, tag/PR action, or remote deletion.

| Branch | Recorded state | Evidence of integration | Owner-only safe cleanup |
|---|---|---|---|
| `fix/cache-bypass-on-recall-degradation` | Head `a6f978f`; 2 commits (`b0a3170`, `a6f978f`). Local branch is not an ancestor of `main` because the integration landed as squash commits. | Corresponding changes are present on `main` as `7d6cfec` (#178) and `6d05439` (#179). Diff of the branch's changed files (`core/pipeline.py`, `retrieval/parallel_recall.py`, `tests/test_pipeline_ordering.py`, `tests/test_clip_path_contract.py`) against `main` is empty. | `git diff fix/cache-bypass-on-recall-degradation main -- core/pipeline.py retrieval/parallel_recall.py tests/test_pipeline_ordering.py tests/test_clip_path_contract.py` (confirm empty), then `git branch -d fix/cache-bypass-on-recall-degradation`. If Git refuses because the branch was squash-merged, use `git branch -D` only after the empty-diff check and explicit owner confirmation. |
| `docs/closeout-189-190-20261202` | Head `6973f59`; 2 commits (`6071768`, `6973f59`); checked out in worktree `/home/dev/projects/beauty-closeout`. | Corresponding content is on `main` as `cb8dadf` (#191); diff of `docs/validation/demo-closeout-20261202.md` against `main` is empty. | Check worktree status is clean, then `git worktree remove /home/dev/projects/beauty-closeout` and `git branch -d docs/closeout-189-190-20261202`. Do not force-remove a dirty worktree. |
| `threadfin` | Head `3069ab9`; checked out in worktree `/home/dev/orca/workspaces/Beauty-Industry-RAG-QA-System/threadfin`. | Substantive fixture inline-provenance work is already integrated on the local branch by `b15660c` (followup #01); the local branch's remaining public-scope differences are not part of that integration, and the branch still carries `.scratch/engineering-closeout/*` material that must stay out of the public tree. | First inspect `git log --oneline main..threadfin --stat` and the worktree status, confirm with owner that only out-of-scope workflow/closeout material remains, then (if approved) `git worktree remove /home/dev/orca/workspaces/Beauty-Industry-RAG-QA-System/threadfin` and `git branch -D threadfin`. Force branch deletion is destructive and requires explicit owner confirmation; alternatively keep the branch. |
| `fix/storage-governance-single-host-20261127` | Head `fdb6d4b`; 4 commits (`24b3537`, `72e841a`, `1016cf4`, `fdb6d4b`). | Cherry-picked on local `Xander-Xai/crinoid` as `5866c55`, `870d0c2`, `7f8b36a`, `b17243c` (followup #02); not yet merged to `main`. | Do not delete now. Only after the owner accepts/merges the crinoid integration and confirms the four cherry-picks are equivalent, run `git log --oneline main..fix/storage-governance-single-host-20261127` to confirm no unique public content remains, then `git branch -D fix/storage-governance-single-host-20261127` with explicit owner approval. |

Other observed branch state (not part of the cleanup list above):
`docs/real-knowledge-engineering-closeout-20261126` is listed as merged into
`main` and attached to a worktree; `main` is the default branch; and
`Xander-Xai/crinoid` is the current working branch. No action was taken on any
observed branch.

## Open Issues classification (11)

Read from `gh issue list --state open --limit 50` on 2026-12-27. All 11 remain
open; this snapshot performs no close or history action.

### Requires human sign-off or owner decision (3)

| Issue | Observed title / label | Disposition |
|---|---|---|
| #190 | `人工审核：图谱与规则引擎评测集（31 条）待具名签署` (`enhancement`) | Needs a named reviewer to sign the 31-case package, re-run the evaluation and update the evidence grade; this blocks treating PR #189 as reviewed business-quality evidence. |
| #104 | `governance: decide the handling path for ... content reachable in public history` (`WAITING_FOR_OWNER_DECISION`) | Requires explicit owner decision on the handling path for historical personal-background content reachable in public history; no history rewrite, branch/tag/PR deletion or cache action without separate authorization. |
| #86 | `benchmark: fix golden-set identity and label gaps that make retrieval metrics unattributable` (`documentation`, `enhancement`) | Requires attributable human review data and golden-set identity fixes before metrics can be treated as controlled benchmark evidence. |

### Requires external assets, weights, GPU, cluster or corpus (8)

| Issue | Observed title | Disposition |
|---|---|---|
| #8 | `validation: external validation index + real BGE/CLIP/PaddleOCR/Airflow smokes` | Keep open until real BGE/CLIP/PaddleOCR/Airflow assets are available; otherwise `PENDING`. |
| #12 | `validation: run real RAGAS evaluation and 4B/14B vLLM GPU topology` | Keep open; approved evaluator/data and real GPU weights are `PENDING`. |
| #18 | `validation: execute real BM25 / Dense / Hybrid retrieval benchmark` | Keep open for remaining Dense/Hybrid work (real BGE weights `PENDING`); the approved BM25 arm is already recorded as `LOCAL_REAL_VALIDATION` in [the Real Corpus V1 run](real-v1-approved-bm25-run.md). |
| #32 | `validation: defer real performance and observability runtime evidence` | Keep open; live-stack performance and observability evidence remains `PENDING`. |
| #54 | `validation: run real Kubernetes deployment and readiness smoke` | Keep open; real cluster admission and readiness evidence remains `PENDING`. |
| #60 | `validation: run real browser-to-RAG end-to-end smoke` | Keep open; real browser plus real backend runtime evidence remains `PENDING`. |
| #125 | `[V1.0 / P0-P1] 多模态知识工程与检索证据验收（不引入重复 Agent Runtime）` | Keep open; acceptance remains `PENDING` on real assets and reviewed evidence. |
| #154 | `architecture: decide minimal RAG ranking chain and isolate noncanonical deployment variants` | Keep open for explicit architecture/owner decision; no code deletion or topology change without that decision. |

## Verification receipt

Run after adding this record:

```text
$ python3 scripts/check_repo_consistency.py
Repository consistency check passed.
exit code: 0

$ python3 scripts/check_public_repository_boundary.py
Public repository boundary check passed.
exit code: 0

$ git status --short
(only the intended tracked documentation changes before commit; `.scratch/` is ignored and untracked content remains outside the commit)
```

No full pytest suite, real runtime validation, production deployment or model
evaluation was executed for this snapshot; those remain `NOT RUN` / `PENDING`
as scoped above. This record itself is a local documentation commit only and is
not a production claim.
