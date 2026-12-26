# Spec: engineering-closeout

- **Recorded:** 2026-12-26
- **Workflow:** Matt Pocock local-markdown ticket chain (`.scratch/<feature>/issues/`)
- **Entry evidence:** [step0-demo-assumptions.md](step0-demo-assumptions.md), [GLOSSARY.md](../../GLOSSARY.md), [ADR 0001](../../docs/adr/0001-canonical-modular-monolith-and-evidence-gates.md), [ADR 0002](../../docs/adr/0002-synthetic-fixture-inline-provenance.md)

## Problem Statement

The repository already has a tested modular-monolith RAG path, a frozen Real Corpus V1 BM25 baseline, and strong provenance guards. Three closeout gaps remain for an evaluator who is seeing the repository cold:

1. The six synthetic evaluation fixtures still declare `record_marker: "none"`, so a raw record forwarded or copied without its sidecar can be read as real regulatory material (tracked in `docs/finalization/DATA_REVIEW_BACKLOG.md` §1.4).
2. The root README does not yet state a one-sentence demo, the assumptions the demo depends on, and the non-goals that keep synthetic/gated evidence from being read as production or legal advice.
3. The workflow configuration, domain context, glossary, decision records and closeout verification trail are not yet part of the guarded documentation surface.

## User Stories

1. As a maintainer, I can find the local-markdown issue tracker configuration and domain rules from [AGENTS.md](../../AGENTS.md), and those documents pass the same consistency and public-boundary guards as other canonical docs.
2. As a domain reviewer, I can read [GLOSSARY.md](../../GLOSSARY.md) and the ADRs to understand working/short-session memory, Query Rewrite, Evidence Gate, Answer Gate, `PENDING` evidence and synthetic fixtures without reverse-engineering code.
3. As a maintainer, I can open the closeout spec and tickets, see blockers and status, and verify that dependencies are acyclic.
4. As a reviewer, I can inspect any single record from `golden_set.jsonl`, `golden_set_expanded.jsonl`, `sample_golden_set.jsonl`, `answer_eval_set.jsonl`, `annotation_workpackage_v1.jsonl` or `offline/finetune_data.json` and see `_data_class: "SYNTHETIC"` on the record itself.
5. As a maintainer, I can run the boundary checker and it verifies the manifest `record_marker: "inline:_data_class"` against every record instead of trusting a file-header sidecar.
6. As a maintainer, I can regenerate the annotation workpackage from any source dataset and the generator derives `_data_class` from `DATA_MANIFEST.json`; an unclassified source does not get a false `SYNTHETIC` claim.
7. As an evaluator, I can open the root README and see a concrete demo sentence, an assumptions table with evidence levels and links, and explicit non-goals, so I can distinguish `REPO_VERIFIED` code, existing dated runs and `PENDING` external assets.
8. As a maintainer, I can read a dated verification record with exact commands and outcomes, plus a fresh-context code review, without any fabricated measurement.

## 非目标

- 不提供法律意见、现行法规结论或监管时效性判断；不新造或替换法规数值。
- 不新增真实用户数据、生产凭据、第三方私有语料、模型权重或 GPU/生产部署。
- 不提升 Dense/Hybrid/真实 CrossEncoder 指标，不把 `PENDING` 资产改成已测。
- 不修改冻结的 Real Corpus V1 报告、逐样本证据或人工签署标注；不改 `annotations_v1_reviewed.jsonl`。
- 不改变 canonical 模块化单体架构、权限/缓存/证据门控边界或结算阈值。
- 不引入 Spec Kit、额外 Agent 框架或第二个 issue tracker。

## Implementation Decisions

- Issue tracking is local markdown; no GitHub Issue API call is part of the ticket chain.
- Inline provenance is a metadata-only addition: one top-level `_data_class` key per record; existing question/context/answer/ground-truth/expected fields and row order stay byte-identical in value.
- `DATA_MANIFEST.json` is the source of truth for the class value; `build_annotation_workpackage.py` resolves the source path through `benchmarks.provenance.declared_data_class` (or `dataset_data_provenance`) and omits the field when the source is unclassified.
- Hash pins and recorded hashes are updated together; the contract result must remain `0/301` with exit `1`; no threshold or contract field is changed to make it pass.
- Existing records of historical decisions are preserved as dated audits; closure notes are added with the new date rather than rewriting history as if it had always been true.
- README assumptions use the canonical evidence levels from `docs/evidence-map.md`; missing external assets stay `PENDING`.

## Testing Decisions

- Use the existing boundary guard (`scripts/check_public_repository_boundary.py`) as the manifest/record contract seam, and add focused tests that assert every record in the six assets carries the exact class value from the manifest.
- Extend annotation-workpackage tests to cover: classified source receives `_data_class`, unclassified source does not, regenerated committed file matches the generator, and unscorable/no-annotator invariants remain.
- Keep `tests/validation/test_golden_set_evidence_docs.py` remeasurement behavior; update only the expected dataset hash and doc references, not the validator or `0/301` assertion.
- Add a workflow-doc test asserting the critical README closeout sentence/assumptions/non-goals and that tracked workflow docs are present and linked. Run guard scripts and targeted tests after each ticket, then the full suite at closeout.
- Environment note: local `ruff` is 0.4.0 while `requirements-dev.txt` requires `ruff>=0.11,<1`; record accurate run outcomes instead of silently treating old-ruff output as code failure.

## Acceptance Criteria

- [x] `docs/agents/issue-tracker.md`, `docs/agents/domain.md`, `GLOSSARY.md`, two ADRs and the closeout spec/tickets exist and pass guards.
- [x] All six synthetic assets carry top-level `"_data_class": "SYNTHETIC"` in every record; `DATA_MANIFEST.json` declares `inline:_data_class` and no `record_marker_absent_reason` for those six.
- [x] `scripts/check_public_repository_boundary.py` passes on the committed tree and rejects a missing marker in the inline case.
- [x] The annotation workpackage generator derives the marker from the source dataset's manifest class and does not label an unclassified source synthetic; committed workpackage matches regeneration.
- [x] Golden-set pinned SHA is updated consistently in `tests/validation/test_golden_set_evidence_docs.py`, `docs/validation/rag-eval-readiness.md` and regenerated `HUMAN_ANNOTATION_BACKLOG.md`; total remains 301 with `0/301` valid and validator exit 1.
- [x] `DATA_PROVENANCE.md`, the backlog and fixture-specific notes state that record-level inline markers are closed while field-level projection limits remain.
- [x] Root README includes the one-sentence demo, assumptions table with evidence levels, and non-goals, checked by a test.
- [x] Verification record lists exact commands/outcomes from the final tree, including full pytest and the ruff environment mismatch; no fabricated results.
- [x] Fresh-context code review covers Standards and Spec axes; findings are either fixed or recorded with justification.
- [x] No forbidden career/private-content or fabricated-authority findings in the boundary guard.

## Closing record

- 2026-12-26: [verification.md](verification.md), [code-review.md](code-review.md), [retrospective.md](retrospective.md).
