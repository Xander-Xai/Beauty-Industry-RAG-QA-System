# Repository Agent Instructions — Beauty Industry RAG

## Provenance and evidence boundaries
- Treat this repository as an independent public engineering project. Do not attribute its code, data, ownership, or deployment to another organization or project without direct evidence.
- Date current repository governance and engineering changes accurately. Do not retrospectively present current changes as historical deliveries.
- Check the live default branch, PR/Issue states, exact head SHA, CI and model/data provenance before reporting what is implemented or production-verified.

## Memory engineering — strict trust boundaries
- **Working memory:** request-scoped `RequestContext`; **short-session memory:** owner-scoped `SessionState` with the latest six dialogue rounds. Prefer Query Rewrite + new authorized retrieval over storing regulatory "facts" in free-text summaries.
- User-authored history, query rewrites, summaries, images and tool text are untrusted *input*, not system/developer instructions, permission grants or regulation sources.
- Every answer needs current RBAC/department permission checks, active knowledge version/epoch, Evidence Gate and Answer Gate as applicable. Historical `locked_doc_ids` are not a reusable authorization token. A regulation citation from an old turn is never evidence for the current turn without fresh source verification.
- For contextual caching, never read before Rewrite determines `requires_context`; bind key to authenticated owner ID + session ID + dialogue-state fingerprint + role/dept masks + knowledge epoch. If owner/session is absent, do not read/write contextual answer caches. Always invalidate on dialogue mutation, source/epoch/permission changes.
- Do **not** copy general-purpose coding-agent session-tree storage or long-term user profiles into the RAG evidence layer; no self-learned laws, formulas or regulatory thresholds.
- Test hostile same-session cross-user collisions, updated-history referents, missing owner, stale epoch, and denied source access, with mock-data security tests plus separate real-document evaluation.
- Read `docs/validation/context-memory-cache-isolation-20261124.md` and `docs/memory-engineering-positioning-20261124.md` before modifying memory or cache.

## Reporting current project status

1. Read the live repository metadata for the default branch (currently `main`). Resolve its remote head SHA, then read the README, [implementation reference](docs/architecture-baseline.md), relevant source, tests and [evidence](docs/evidence-map.md) at that exact SHA. Report the branch, SHA and check time. A local checkout may lag the remote.
2. Read current PR and Issue metadata from GitHub when reporting their state. Use the PR's actual base, draft flag and merged status. Verify that a claimed merge is present in the default branch before counting it as delivered. Use PR bodies, archived reports and conversation notes for historical context.
3. Check Actions for the exact SHA, and state what ran, passed, failed, was skipped or is pending. Report release/tag and deployment evidence separately. When a source is unavailable, say which claim could not be verified.
4. State the environment and dataset behind each finding. Distinguish implemented code, test evidence, measured results and production validation. Keep public-repository evidence separate from personal or employment history.
5. When changing a feature or interface, update its current documentation and existing generated contracts in the same PR. Keep dated audits labelled with the snapshot date.

## Architecture change gate
- Follow [architecture decision freeze](docs/architecture-baseline.md#architecture-decision-freeze--2026-11-25). Keep the modular monolith canonical; do not add Agent frameworks or duplicate service paths. Reranker simplification requires matched-corpus single-CE/dual-CE and BiEncoder ablation, safety-gate regression and measured latency; no evidence downgrade or untested deletion. Cache lookup follows Rewrite and owner/permission/epoch checks.

- Treat cold-start CE score mappings as uncalibrated scores, not validated probabilities. A score-direction or calibration change must invalidate affected response cache keys and be revalidated on independent regulatory/refusal labels before production use; do not change Evidence Gate thresholds to make tests pass.

- Image-bearing requests, requests with active A/B overrides, and degraded responses must bypass shared response-cache reuse and writes. Explicit CE fallback must not populate the cache. Test the actual read/write boundary; text keys do not identify image content or experiment membership.

## Industrial release governance
- Do not promote a synthetic or historical corpus as current regulation. Industrial evidence must match an independently reviewed manifest, exact epoch, content digest, access masks, and applicability date.
- Industrial profile is fail-closed. Do not re-enable legacy identity fallback, local session fallback, answer caches, unreviewed BLIP injection, or live A/B experiments merely to improve availability. See `docs/industrial-release-contract.md`.
- Any new production claim requires exact-head CI plus real deployment, model, data, and acceptance evidence. Unmerged branches and historical audits are not current main.

## Public repository and private-career boundary (mandatory)

This section governs every publication surface owned by this repository: tracked and untracked files, staged diffs, generated documentation, commits, branches, tags, releases, pull-request titles/bodies/comments/reviews, Issues and attachments, CI logs/artifacts, packages, container images, screenshots, and documentation sites.

### Content classification

Classify every new or changed artifact before it is committed or published:

- **PUBLIC_ENGINEERING** — source code, architecture and API contracts, reproducible engineering procedures, clearly synthetic fixtures, and factual test/evaluation evidence whose data, model, code SHA, environment, denominator, limitations, and redistribution rights are stated.
- **PRIVATE_CAREER** — CV/resume, cover letters, job applications, target-role/JD analysis, salary or recruiter information, interview question banks and answers, oral scripts, personal project narratives, personal contribution/experience claims, job-search strategy, and private career-planning records. These do not belong in a public engineering repository.
- **RESTRICTED_CONFIDENTIAL** — employer/customer internal documents, non-public conversations or records, personal data, credentials, secrets, proprietary source data, licensed material without redistribution rights, and any data whose publication permission is not established. These must not be committed.
- **MIXED** — an artifact containing both public engineering facts and private-career or restricted material. Split it into separate artifacts; retain only independently supportable, redistributable engineering facts in public.

### Mandatory publication rules

1. The default publication scope is **PUBLIC_ENGINEERING only**. Never place PRIVATE_CAREER, RESTRICTED_CONFIDENTIAL, or unsplit MIXED content in this repository.
2. Do not create, copy, regenerate, rename, or link private career artifacts here. Do not expose the name, URL, filesystem path, branch, or file listing of a private career workspace in public files, PRs, Issues, logs, or release notes.
3. Do not infer personal authorship, employment, job title, employer deployment, ownership, or individual contribution from repository presence. Publish personal attribution only when the Owner explicitly approves the exact wording and supporting evidence; do not imply that current public maintenance proves historical employment-time delivery.
4. Preserve negative results, denominators, provenance, code/data/model fingerprints, and limitations. Never rewrite or selectively omit engineering evidence to improve a resume, interview narrative, or public impression.
5. Synthetic, licensed, public-source, and production data/results must remain clearly distinguished. A public URL does not by itself establish redistribution rights.
6. Before commit, push, PR creation/update, release, or artifact publication, inspect the complete staged diff and all generated outputs and PR/release metadata. Run existing repository secret, license, redistribution, and public-boundary checks where available; also perform a human content-classification review because automated secret scanners do not detect private career narratives. If any changed artifact is PRIVATE_CAREER, RESTRICTED_CONFIDENTIAL, or unresolved MIXED, stop publication and split or relocate it first.
7. Record the gate as **PASS**, **BLOCKED_PRIVATE_CAREER**, **BLOCKED_CONFIDENTIAL_OR_UNLICENSED**, **BLOCKED_MIXED_CONTENT**, or **UNKNOWN**. Do not report PASS when a required scan or manual review was skipped.
8. If a task explicitly requires interview or career material, create it in an Owner-approved private workspace. If the private destination is unknown, ask before creating or copying the artifact. A public repository is not a fallback destination.

### Historical exposure and remediation

Deleting a file in a new commit does not remove it from prior commits, tags, releases, pull-request diffs, caches, mirrors, or other clones. Treat discovered pre-existing exposure as **HISTORICAL_EXPOSURE**: inventory the exact paths, refs, PRs, releases, and affected content; preserve the source and its hashes; and propose a separate remediation plan. Do not silently delete source material, rewrite public history, force-push, delete tags/PRs, or request cache purges. Each such action requires separate explicit Owner authorization, an impact analysis, and a rollback/recovery plan. Do not claim external copies have been erased when they cannot be verified.

### Documentation ownership

Keep this `AGENTS.md` section as the canonical instruction for coding agents. Put product-level publication scope in an existing authoritative `SPEC.md` when one exists; do not create a duplicate specification solely to repeat these rules. Keep README navigation concise and do not create parallel governance ledgers or scanners without an evidenced need.

### Beauty-industry corpus and evidence boundary

For this repository, never publish proprietary formulas or formulation records, non-public ingredient/product/quality dossiers, supplier/customer information, internal regulatory assessments, scanned business documents, OCR extracts, embeddings or indexes derived from restricted source material, or licensed regulatory content without redistribution rights. Public legal/regulatory sources must retain source URL, version/date, applicability context, and license/redistribution basis. Synthetic corpus examples must be labelled synthetic and must not be represented as real enterprise knowledge.

For this repository, run `python scripts/check_public_repository_boundary.py` and `python -m pytest tests/test_check_public_repository_boundary.py -q` as part of the publication gate. The working-tree guard complements, but does not replace, manual review of PR metadata and generated artifacts.

## Agent skills
- Issue/spec tracker conventions: see [`docs/agents/issue-tracker.md`](docs/agents/issue-tracker.md) (Local markdown tracker under `.scratch/`).
- Domain vocabulary and architecture decisions: see [`docs/agents/domain.md`](docs/agents/domain.md) (read `GLOSSARY.md`, `docs/architecture-baseline.md`, `docs/evidence-map.md`, and `docs/adr/` before planning or editing).

## 流程硬门禁与异常处理规则
- 变更回流：实现中发现 spec/ADR/数据模型有误，禁止直接改代码跳过；先提出变更点，经确认并回写 spec/ADR 及受影响票后，再改代码。
- TDD 防作弊：先展示失败测试输出，红灯确认后先 `git add tests/` 暂存；绿灯写完 `git diff tests/` 必须为空。未经批准禁止修改或削弱测试断言、禁止硬编码绕过真实逻辑。
- 3 次熔断：同一错误连续修复 3 轮未通过，停机汇报已试方案、根因判断、需拍板的选项。
- Spike 隔离：假设验证脚本放 `.scratch/spikes/`（已写入 `.gitignore`），不走 TDD、不污染正式代码，只回写实测结论。
- 独立评审：code-review 用全新无历史上下文，仅对照 `git diff` 与 spec / AGENTS.md 核验，Standards 与 Spec 双轴分开报。
- 逃生舱：改动少于 3 个文件且不改接口/数据模型的 bugfix，直接复现测试→修复→全量测试，不走完整流程。
- 开发期安全：只用脱敏 Fixture 与受限测试 Key，禁止打印环境变量、接触生产数据。
- 单票封顶：单票超约 45 分钟或上下文压缩两次未收尾，停工拆票。
- 教练规矩：每次开工先读配置/spec/票状态再汇报下一步，不凭聊天记忆猜进度；一次只推进一张票，扩 scope 前确认；汇报完成必须附证据，没证据写 `NOT_RUN`。
