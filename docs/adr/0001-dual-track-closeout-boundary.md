# ADR 0001: Dual-Track Closeout Boundary and Ticket-Driven Execution

- **Date**: 2026-12-26
- **Status**: Accepted

## 背景

本仓库已完成模块化单体主链路、确定性测试套件、Real Corpus V1 BM25 离线可复算证据以及多项本地真实依赖验证，但仍存在三类未收口事项：

1. 公开仓边界守卫（`scripts/check_public_repository_boundary.py`）禁止向公开 git 树提交任何个人非工程材料；仓库内还存在待决 PR（`#189`、`#194`、`#195`、`#196`）和未关闭 Issue（含 `#190` 未具名签署、`#104` 历史边界待拍板）。
2. PR `#196` 的 `pip-audit 依赖漏洞扫描` 在 2026-12-23 报告 `Pillow 13.0.0` `CVE-2026-137940`（`ImageMath` 整数溢出）且暂无上游修复版本，需要有据可查的可达性核查，而不是忽略扫描或修改门禁。
3. 缺少统一的术语表、ADR 与面向外部读者的带日期收尾就绪快照；同时工程代理工作流（`.scratch/`）需要与公开仓提交隔离，避免草稿和临时探针进入 `main`。

## 决策

1. **双轨物理隔离**：所有工程收尾证据（一致性门禁修复、CVE 可达性核查、PR/Issue 状态分诊、确定性测试复跑记录）留在公开仓并接受 `check_repo_consistency.py` 与 `check_public_repository_boundary.py` 检查；任何个人外部展示材料一律写入仓库目录之外的独立路径，禁止暂存或提交进 git。
2. **证据诚实与 `#189` 冻结**：严格遵守 [`docs/evidence-map.md`](../evidence-map.md) 的六级证据词汇，未执行项一律标注 `NOT_RUN` / `PENDING`；在 `#190` 完成具名人工签署前，`#189` 保持不合并为业务质量证据。
3. **文档分类与守卫闭环**：新增的 `docs/agents/` 与 `docs/adr/` 纳入 `scripts/check_repo_consistency.py` 的 `CANONICAL_DOCS`，保证新文档与旧文档受同等一致性校验；`.scratch/` 写入 `.gitignore`。
4. **单票独立会话执行**：按 Local markdown tracker（[`docs/agents/issue-tracker.md`](../agents/issue-tracker.md)）拆解纵向切片票，每张票通过全新的 `opencode run` 会话执行，并在完成后通过独立无历史会话进行 Standards / Spec 双轴评审。

## 后果

- **正面**：公开仓保持零私人材料泄漏、所有新文档受守卫保护、`CVE-2026-137940` 和未关闭 PR 状态可审计且可复核；外部材料可基于真实文件与 commit 自由组织而无触发 CI 阻断的风险。
- **代价**：双轨维护需要人工核对仓外材料与仓内快照的引用一致性；受外部权重/GPU 缺失限制，Dense/Hybrid/RAGAS/vLLM 验证继续保持 `PENDING` 而不会在本轮闭合。
- **回退条件**：若未来取得真实模型权重或 `#190` 完成具名签署，应以新的带日期验证记录与 ADR 更新证据等级，而不是回写本快照。

## 更新记录

- **2026-12-28**：PR `#194`–`#199` 已合并，Issue `#104`、`#190` 已关闭；`CVE-2026-137940` 由 `.github/pip-audit-waivers.json` 中有到期日（2027-01-10）的 fail-closed 豁免覆盖，仍不是上游修复，到期前需升级 Pillow 或重新评估。本文 2026-12-26 的决策与背景保留为历史快照。
