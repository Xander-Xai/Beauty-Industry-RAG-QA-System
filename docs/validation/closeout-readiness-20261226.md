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
| Core tests and offline evidence recomputation | `REPO_VERIFIED` | `PASS` | Ticket #03 receipt below; BM25 evidence arithmetic recomputed, real retrieval not re-executed |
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
| #104 | `governance: historical non-engineering content handling decision` (exact title on GitHub) | `WAITING_FOR_OWNER_DECISION` | Owner decision recorded (2026-12-27): no public history rewrite; current tree and future commits remain enforced by the boundary guard. |
| #86 | `benchmark: fix golden-set identity and label gaps that make retrieval metrics unattributable` | `documentation`, `enhancement` | Keep open; requires attributable review data before metrics can be treated as controlled benchmark evidence. |
| #60 | `validation: run real browser-to-RAG end-to-end smoke` | `deferred-validation`, `external-runtime` | Keep open; real browser + real backend runtime evidence remains `PENDING`. |
| #54 | `validation: run real Kubernetes deployment and readiness smoke` | `deferred-validation`, `external-runtime` | Keep open; real cluster admission and readiness evidence remains `PENDING`. |
| #32 | `validation: defer real performance and observability runtime evidence` | `deferred-validation`, `external-runtime` | Keep open; live-stack performance and observability evidence remains `PENDING`. |
| #18 | `validation: execute real BM25 / Dense / Hybrid retrieval benchmark` | `deferred-validation`, `external-runtime` | Keep open for the remaining Dense/Hybrid work (real BGE weights are `PENDING`); the approved BM25 arm is already recorded as `LOCAL_REAL_VALIDATION` in the [Real Corpus V1 run](real-v1-approved-bm25-run.md). |
| #12 | `validation: run real RAGAS evaluation and 4B/14B vLLM GPU topology` | `deferred-validation`, `external-runtime` | Keep open; approved evaluator/data and real GPU weights remain `PENDING`. |
| #8 | `validation: external validation index + real BGE/CLIP/PaddleOCR/Airflow smokes` | `deferred-validation`, `external-runtime` | Keep open until real BGE/CLIP/PaddleOCR/Airflow assets are available; otherwise stays `PENDING`. |

## 核心测试与离线证据复算回执

> 本节为票据 #03 的实跑回填。检查日期：2026-12-27；未执行项统一标注为 `NOT RUN`（证据等级保持 `PENDING`），不产生证据；未修改任何测试断言、阈值或安全门禁。

### 精确环境版本

| Tool / asset | Observed value |
|---|---|
| `python3 --version` | `Python 3.10.12`（注意：仓库 CI / 镜像声明为 Python 3.11，本次为当前环境实测） |
| `pytest --version` | `pytest 8.4.2` |
| `node --version` | `v20.20.2` |
| `npm --version` | `10.8.2` |
| `ruff --version` | `ruff 0.4.0` |
| Docker CLI | `Docker version 29.5.2, build 79eb04c`；`docker ps` 退出码 `1`，daemon 不可用 |
| GPU | `nvidia-smi -L` 可见 `NVIDIA GeForce RTX 5060 Ti`；`vllm` 未安装（`False`），`torch`/`sentence_transformers` 可导入 |
| `frontend/node_modules` | 不存在 |
| 真实模型权重 | `./models/Qwen3-14B-Instruct`、`./models/Qwen3-4B-Instruct`、`./models/bge-base-zh-v1.5`、`./models/clip-vit-base-patch16`、`./models/cross-encoder-*`、`./models/nli-deberta` 均不存在；Hugging Face 缓存仅约 `112K`，无真实 BGE/CLIP/CrossEncoder/vLLM 权重 |

### 实跑命令与结果

| Receipt item | Evidence level | Run outcome | Status |
|---|---|---|---|
| Real Corpus V1 BM25 离线证据复算（`python3 scripts/validation/verify_benchmark_evidence.py`） | `LOCAL_REAL_VALIDATION`（既有结果）/ `REPO_VERIFIED`（复算校验） | `PASS` | 退出码 `0`；27 samples；4 组运行全部 12 项发布指标复算一致；仅验证算术与逐样本证据一致，未重跑真实检索 |
| 核心确定性 pytest 子集（9 个测试模块） | `REPO_VERIFIED` | `PASS` | 退出码 `0`；`869 passed, 0 skipped, 0 failed`（1 warning，33.47s） |
| 全量 pytest 套件 | `PENDING` | `NOT RUN` | 本次仅运行票据 #03 指定的 9 个模块，未跑全量套件 |
| 部署与运行时验收证据 | `PENDING` | `NOT EXECUTED` | 无仓库内真实部署证据；继续 `PENDING` |

BM25 复算原始关键输出：

```text
manifest      : docs/validation/evidence/real-v1-approved-bm25-evidence.json
per-sample    : docs/validation/evidence/real-v1-approved-bm25-per-sample.jsonl (27 samples)
dataset sha256: 9621d150996f9144d7d4b8af486ec5f4cccfbf29dc3a31599b82c328349159d1
git sha       : c8e49e2db6383fd23c09a78c4408c1e9cbcd1166
ES version    : 8.11.0

--- ab_ik_smart  (run_id 20261019T190404Z-71e0863e)
    OK: all 12 published metrics reproduced from the committed evidence
        {"hit_rate_at_1": 0.296296, "hit_rate_at_10": 0.962963, "hit_rate_at_3": 0.481481, "hit_rate_at_5": 0.851852, "mrr_at_10": 0.462037, "ndcg_at_10": 0.575284, "recall_at_1": 0.259259, "recall_at_10": 0.962963, "recall_at_3": 0.462963, "recall_at_5": 0.851852}
--- ab_smartcn  (run_id 20261019T190332Z-c5140f03)
    OK: all 12 published metrics reproduced from the committed evidence
        {"hit_rate_at_1": 0.296296, "hit_rate_at_10": 0.925926, "hit_rate_at_3": 0.555556, "hit_rate_at_5": 0.814815, "mrr_at_10": 0.467372, "ndcg_at_10": 0.57705, "recall_at_1": 0.259259, "recall_at_10": 0.925926, "recall_at_3": 0.555556, "recall_at_5": 0.814815}
--- ab_standard  (run_id 20261019T190300Z-65d7f93c)
    OK: all 12 published metrics reproduced from the committed evidence
        {"hit_rate_at_1": 0.333333, "hit_rate_at_10": 0.703704, "hit_rate_at_3": 0.407407, "hit_rate_at_5": 0.518519, "mrr_at_10": 0.408789, "ndcg_at_10": 0.469825, "recall_at_1": 0.296296, "recall_at_10": 0.703704, "recall_at_3": 0.407407, "recall_at_5": 0.518519}
--- approved_standard  (run_id 20261019T190215Z-b679c73e)
    OK: all 12 published metrics reproduced from the committed evidence
        {"hit_rate_at_1": 0.333333, "hit_rate_at_10": 0.703704, "hit_rate_at_3": 0.407407, "hit_rate_at_5": 0.518519, "mrr_at_10": 0.408789, "ndcg_at_10": 0.469825, "recall_at_1": 0.296296, "recall_at_10": 0.703704, "recall_at_3": 0.407407, "recall_at_5": 0.518519}

All published metrics reproduced from committed evidence.
EXIT_CODE=0
```

pytest 原始关键输出：

```text
869 passed, 1 warning in 33.47s
EXIT_CODE=0
```

### 未执行项（`NOT RUN` / `PENDING`）

- 全量 pytest 套件：`NOT RUN`（只运行票据指定的 9 个模块）。
- `ruff` 完整静态检查：`NOT RUN`（`ruff 0.4.0` 已安装，但本次未执行全仓 lint）。
- `frontend` 依赖安装与构建（`npm ci` / `npm run build`）：`NOT RUN`（`frontend/node_modules` 缺失；仅确认 node/npm 可用）。
- Dense / Hybrid 检索、真实 BGE/CLIP/CrossEncoder 权重烟测：`NOT RUN`，证据等级 `PENDING`（权重资产缺失）。
- RAGAS 真实评测：`NOT RUN`，证据等级 `PENDING`。
- vLLM 4B/14B 真实 GPU 拓扑：`NOT RUN`，证据等级 `PENDING`（GPU 可见但权重与 `vllm` 缺失）。
- Docker 真实栈（Elasticsearch/Qdrant/Redis/MinIO）：`NOT RUN`，证据等级 `PENDING`（Docker daemon 不可用）。
- Kubernetes 真实集群验收：`NOT RUN`，证据等级 `PENDING`。
- 真实浏览器端到端烟测：`NOT RUN`，证据等级 `PENDING`。
- 生产部署验收：`NOT RUN`，证据等级 `PENDING`。

### 一键复跑命令

```bash
python3 --version && pytest --version && node --version && npm --version && ruff --version
python3 scripts/validation/verify_benchmark_evidence.py
pytest tests/test_architecture_contract.py tests/test_bitmask_rbac.py tests/test_context_memory_cache_scope.py tests/test_demo_corpus_rbac_consistency.py tests/validation/test_benchmark_evidence_package.py tests/test_pipeline_ordering.py tests/test_industrial_release_contract.py tests/test_check_repo_consistency.py tests/test_check_public_repository_boundary.py -q
python3 scripts/check_repo_consistency.py
python3 scripts/check_public_repository_boundary.py
```

## Guards and boundaries

- Repository consistency guard (`scripts/check_repo_consistency.py`) and
  public-boundary guard (`scripts/check_public_repository_boundary.py`) are
  recorded in the ticket #02 execution receipt; they are not security-gate
  weakening and do not replace `pip-audit`.
- No new production, deployment, model-quality or performance claim is made in
  this snapshot. Dense/hybrid retrieval, RAGAS, real OCR/CLIP/BGE weights,
  production deployment and the OTLP closed loop remain `PENDING`.
