# Closeout Readiness Snapshot — 2026-12-26

Dated repository-truth snapshot for closeout triage. It records GitHub and local
repository state observed on **2026-12-26** only. It is not a release, runtime,
model-quality or deployment claim. Evidence vocabulary follows
[`docs/evidence-map.md`](../evidence-map.md); run outcomes are listed separately
and never replace an evidence level.

## Snapshot metadata

| Field | Value |
|---|---|
| Repository | `Xander-Xai/Beauty-Industry-RAG-QA-System` |
| Default branch | `main` |
| `origin/main` exact SHA | `4598a2419e141c2a8b67c57799f02059d4e3ea7d` |
| `origin/main` commit time | `2026-12-05T18:08:33Z` |
| Local closeout branch | `Xander-Xai/crinoid` |
| Included ticket #01 commit | `07820b02931c98223e32ebed94da5546f8ad7ea9` (`07820b0`) |
| Snapshot check date | `2026-12-26` |
| Latest formal GitHub Release | `v2.4.0` |
| Production deployment evidence | `PENDING` |

Checks executed for this snapshot:

- Local working tree: `git rev-parse origin/main`, `git log`, `git merge-base`,
  `git status`, and repository text searches described below.
- GitHub metadata via `gh`: open pull requests, open issues, Actions runs for
  branch `main`, failed `pip-audit` job log, and releases.

## Evidence summary

| Item | Evidence level | Run outcome | Notes |
|---|---|---|---|
| Exact-head CI, Lint and Security workflows on `origin/main` `4598a24` | `REPO_VERIFIED` | `PASS` | Push-triggered CI — 测试, Lint — 代码风格 and Security — 依赖安全扫描 all `success`; subsequent periodic Security scans on the same SHA also `success` |
| `Pillow>=13.0.0` dependency floor and Python-runtime alignment guard | `REPO_VERIFIED` | `EXECUTED` | `requirements.txt` line 43 and `scripts/check_repo_consistency.py` `MINIMUM_SECURITY_FLOORS` / `check_runtime_python_is_audited` inspected |
| `CVE-2026-137940` (`ImageMath`) repository reachability search | `REPO_VERIFIED` | `EXECUTED` | Search commands and raw output recorded below; no `ImageMath` call found in application code |
| Open PR and Issue triage | `PENDING` | `NOT EXECUTED` | Snapshot only; no merge, close, approval or history action was performed |
| Core tests and offline evidence recomputation | `PENDING` | `NOT RUN` | Reserved for ticket #03; see the receipt section below |
| Production deployment evidence | `PENDING` | `NOT EXECUTED` | No deployment-specific artifact in this repository |

## GitHub state on `origin/main` (`4598a24`)

- **Actions**: for SHA `4598a2419e141c2a8b67c57799f02059d4e3ea7d`, the
  push runs `CI — 测试` (run `47551923013`), `Lint — 代码风格` (run
  `47551923005`) and `Security — 依赖安全扫描` (run `47551923037`) are all
  `success`. Scheduled Security runs on the same SHA (for example run
  `50858901510` on 2026-12-21, `49463039020` on 2026-12-15 and `47922046884`
  on 2026-12-07) are also `success`.
- **Release**: the latest formal GitHub Release is `v2.4.0` (tag `v2.4.0` is
  present locally; the release is dated 2026-10-08T13:56:56Z).
- **Deployment**: production deployment evidence is `PENDING`. CI success is
  not deployment evidence.

## `Pillow 13.0.0` / `CVE-2026-137940` (`ImageMath`) reachability check

### Dependency declarations

- `requirements.txt` declares the floor `Pillow>=13.0.0` and documents that
  13.0.0 is the floor because it fixes the eight advisories carried by 12.3.0
  and because upstream dropped Python 3.10 in that release; the image, CI
  matrix and `pip-audit` job run Python 3.11 so the audited set is the shipped
  set.
- `scripts/check_repo_consistency.py` records the same floor in
  `MINIMUM_SECURITY_FLOORS = {"Pillow": "13.0.0"}` and checks that the
  Dockerfile runtime, CI test matrix and `pip-audit` job agree on Python 3.11.
- This snapshot does not modify any threshold, dependency floor or security
  gate.

### Commands and raw output

Repository-wide search excluding `.git`, `node_modules`, the uncommitted
`.scratch/` tracker and the repo's own ADR prose directory:

```text
$ grep -rn --exclude-dir=.git --exclude-dir=node_modules --exclude-dir=.scratch --exclude-dir=adr -E 'ImageMath|from PIL import|import PIL' .
./offline/image_processor.py:104:        from PIL import Image
./offline/embeddings.py:94:        from PIL import Image
./tests/test_demo_capture_pillow_fallback.py:78:    """Make `from PIL import Image` fail exactly as it does without Pillow.
./tests/offline/test_reconciliation_fixes.py:86:    from PIL import Image
./tests/offline/test_offline_end_to_end.py:14:from PIL import Image
./tests/offline/test_document_processor.py:31:    from PIL import Image
./tests/offline/test_image_processing.py:9:from PIL import Image
./models/blip_service.py:319:            from PIL import Image
./models/blip_service.py:422:            from PIL import Image
./docs/demo/capture_demo.py:705:        from PIL import Image
grep exit code: 0
```

`ImageMath`-only search with the same exclusions:

```text
$ grep -rn --exclude-dir=.git --exclude-dir=node_modules --exclude-dir=.scratch --exclude-dir=adr 'ImageMath' .
(no output)
grep exit code: 1
```

Application/runtime code search:

```text
$ grep -rn -E 'ImageMath|from PIL import|import PIL' app.py run_offline.py offline models api core retrieval router cache common auth benchmarks
offline/image_processor.py:104:        from PIL import Image
offline/embeddings.py:94:        from PIL import Image
models/blip_service.py:319:            from PIL import Image
models/blip_service.py:422:            from PIL import Image
grep exit code: 0

$ grep -rn 'ImageMath' app.py run_offline.py offline models api core retrieval router cache common auth benchmarks
(no output)
grep exit code: 1
```

### Reachability conclusion and disposition

- In the checked tree, Pillow is imported only as `from PIL import Image` for
  ordinary image decode/handling in application code and tests. No call to
  `PIL.ImageMath`, `ImageMath.lambda_eval` or related divide/modulo operators
  was found in application code.
- **未调用 `ImageMath` 不代表关闭漏洞，上游发布修复版本后须升级并重跑 `pip-audit`。**
- The `pip-audit` failure on PR #196 is a real dependency gate failure:
  `Pillow 13.0.0` `CVE-2026-137940` is reported with empty Fix Versions. The
  security gate must not be weakened or bypassed; keep the dependency gate
  fail-closed until an upstream fixed release is available, then upgrade the
  floor and re-run `pip-audit`.

## Open pull requests (4)

Read from `gh pr list --state open` on 2026-12-26. None was merged, closed or
approved in this snapshot.

| PR | Head branch | Draft | Merge state | Observed checks and triage |
|---|---|---|---|---|
| #196 | `dependabot/github_actions/trufflesecurity/trufflehog-3.100.2` | No | `BLOCKED` | 2026-12-23 `Security — 依赖安全扫描` / `pip-audit 依赖漏洞扫描` failed (run `51351387209`, job `158647643148`): `Pillow 13.0.0` `CVE-2026-137940`, Fix Versions empty; other checks succeeded. Keep `BLOCKED`; do not bypass the dependency gate. Wait for an upstream Pillow fix, then re-run `pip-audit`. |
| #195 | `docs/publication-boundary-governance-20261210` | Yes | `CLEAN` | Draft; checks green. Pending owner review of the boundary clauses before any merge action. |
| #194 | `dependabot/github_actions/actions/setup-node-7.2.0` | No | `CLEAN` | All checks green; ready for owner merge decision. |
| #189 | `feat/knowledge-graph-and-rule-engine-20261129` | No | `BEHIND` | Blocked by #190: 31 graph/rule samples remain unsigned (`PENDING_HUMAN_REVIEW`). Keep not merged as reviewed business-quality evidence until a named reviewer signs and re-runs the evaluation; see [the #189/#190 closeout decision](demo-closeout-20261202.md). |

## Open issues (11)

Read from `gh issue list --state open` on 2026-12-26. All remain open; this
snapshot performs no close or history action.

| Issue | Title | Labels / state | Suggested disposition |
|---|---|---|---|
| #190 | `人工审核：图谱与规则引擎评测集（31 条）待具名签署` | `enhancement` | Keep open until a named reviewer signs the 31-case package, re-runs the evaluation and updates the evidence grade; blocks #189 business-quality merge. |
| #154 | `architecture: decide minimal RAG ranking chain and isolate noncanonical deployment variants` | `deferred-validation`, `external-runtime` | Keep open for explicit architecture/owner decision; no code deletion or topology change without that decision. |
| #125 | `[V1.0 / P0-P1] 多模态知识工程与检索证据验收（不引入重复 Agent Runtime）` | `deferred-validation`, `external-runtime` | Keep open; acceptance remains `PENDING` on real assets and reviewed evidence. |
| #104 | `governance: decide the handling path for career-oriented content reachable in public history` | `WAITING_FOR_OWNER_DECISION` | Keep open; requires explicit maintainer/owner decision. Do not rewrite history or touch shared tags without that authorization. |
| #86 | `benchmark: fix golden-set identity and label gaps that make retrieval metrics unattributable` | `documentation`, `enhancement` | Keep open; requires attributable review data before metrics can be treated as controlled benchmark evidence. |
| #60 | `validation: run real browser-to-RAG end-to-end smoke` | `deferred-validation`, `external-runtime` | Keep open; real browser + real backend runtime evidence remains `PENDING`. |
| #54 | `validation: run real Kubernetes deployment and readiness smoke` | `deferred-validation`, `external-runtime` | Keep open; real cluster admission and readiness evidence remains `PENDING`. |
| #32 | `validation: defer real performance and observability runtime evidence` | `deferred-validation`, `external-runtime` | Keep open; live-stack performance and observability evidence remains `PENDING`. |
| #18 | `validation: execute real BM25 / Dense / Hybrid retrieval benchmark` | `deferred-validation`, `external-runtime` | Keep open for the remaining Dense/Hybrid work (real BGE weights are `PENDING`); the approved BM25 arm is already recorded as `LOCAL_REAL_VALIDATION` in the [Real Corpus V1 run](real-v1-approved-bm25-run.md). |
| #12 | `validation: run real RAGAS evaluation and 4B/14B vLLM GPU topology` | `deferred-validation`, `external-runtime` | Keep open; approved evaluator/data and real GPU weights remain `PENDING`. |
| #8 | `validation: external validation index + real BGE/CLIP/PaddleOCR/Airflow smokes` | `deferred-validation`, `external-runtime` | Keep open until real BGE/CLIP/PaddleOCR/Airflow assets are available; otherwise stays `PENDING`. |

## 核心测试与离线证据复算回执

> 本节为票据 #03 预留回填位置。当前会话未执行完整确定性测试套件，也未重算
> Real Corpus V1 离线证据包；在此之前以下项目保持未执行状态，不产生证据。

| Receipt item | Evidence level | Run outcome | Status |
|---|---|---|---|
| 核心确定性测试套件复跑 | `PENDING` | `NOT RUN` | 待票据 #03 回填 |
| Real Corpus V1 BM25 离线证据复算 | `PENDING` | `NOT RUN` | 待票据 #03 回填；已有 `LOCAL_REAL_VALIDATION` 记录不替代本次复算 |
| 部署与运行时验收证据 | `PENDING` | `NOT EXECUTED` | 无仓库内真实部署证据；继续 `PENDING` |

## Guards and boundaries

- Repository consistency guard (`scripts/check_repo_consistency.py`) and
  public-boundary guard (`scripts/check_public_repository_boundary.py`) are
  recorded in the ticket #02 execution receipt; they are not security-gate
  weakening and do not replace `pip-audit`.
- No new production, deployment, model-quality or performance claim is made in
  this snapshot. Dense/hybrid retrieval, RAGAS, real OCR/CLIP/BGE weights,
  production deployment and the OTLP closed loop remain `PENDING`.
