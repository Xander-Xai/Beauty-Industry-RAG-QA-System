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
