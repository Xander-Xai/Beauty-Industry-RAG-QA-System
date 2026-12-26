# ADR 0002: Inline record-level provenance for synthetic evaluation fixtures

- **Status:** Accepted
- **Date:** 2026-12-26
- **Tracking:** [Data review backlog, synthetic fixture marker gap](../finalization/DATA_REVIEW_BACKLOG.md)

## Context

At decision time (2026-12-26), six synthetic evaluation assets still declared `record_marker: "none"` in [`DATA_MANIFEST.json`](../../DATA_MANIFEST.json): `golden_set.jsonl`, `golden_set_expanded.jsonl`, `sample_golden_set.jsonl`, `answer_eval_set.jsonl`, `annotation_workpackage_v1.jsonl` and `offline/finetune_data.json`. When a single record is copied or a field projection is forwarded without the sidecar, the remaining text can be mistaken for real regulatory data. The prior deferral recorded loader compatibility and hash/version risk.

Loaders ignore unknown keys; `golden_set` sample IDs derive from line order and `_sample_hash` hashes sorted contexts, not the whole record. Adding a constant top-level field does not change retrieval inputs, questions, answers, contexts or expected behavior.

## Decision

1. Every record in the six synthetic assets carries top-level `"_data_class": "SYNTHETIC"` matching the manifest `class`.
2. `DATA_MANIFEST.json` changes those entries to `record_marker: "inline:_data_class"` and removes `record_marker_absent_reason`.
3. The annotation workpackage generator derives the value from the manifest entry for the source dataset instead of hardcoding `SYNTHETIC`; an unclassified source does not receive a synthetic claim.
4. Update pinned dataset hashes, generated annotation backlog and documentation in the same change; keep the `0/301` golden-set contract result and record-content semantics unchanged.
5. File-level content hashes for existing benchmark evidence stay untouched; this is a metadata-only revision of working fixtures, not a rewrite of frozen Real Corpus V1 evidence.

## Consequences

- Raw rows and single-record forwards remain self-describing. `check_public_repository_boundary.py` verifies the declared inline field is present in every record, while `tests/evaluation/test_fixture_inline_provenance.py` verifies its value matches the manifest `class`.
- Field-level projections that keep only `question`/`contexts` still lose the marker; the residual limitation is documented rather than hidden.
- Any future loader that rejects unknown keys must explicitly allow `_data_class`, and any dataset content change still requires its own review and new hash evidence.
