# 02 — generated and supplementary fixtures inline provenance

**Status:** done
**Blocked by:** `01-golden-set-inline-provenance.md`
**Parent:** `.scratch/engineering-closeout/spec.md`

## What to build

Finish record-level `_data_class` provenance for the three remaining synthetic assets:

- `tests/evaluation/answer_eval_set.jsonl` (12 rows)
- `offline/finetune_data.json` (40 objects in a JSON array)
- `tests/evaluation/golden_set_v2/annotation_workpackage_v1.jsonl` (70 rows; generated)

For `answer_eval_set.jsonl` add top-level `"_data_class": "SYNTHETIC"` to every row while preserving all existing values. For `offline/finetune_data.json` add top-level `"_data_class": "SYNTHETIC"` to every object while preserving all existing fields and readable formatting. For the workpackage, do not hand-edit the committed JSONL: update `scripts/validation/build_annotation_workpackage.py` so the generated records include `_data_class` derived from the source dataset's `DATA_MANIFEST.json` `class` (use `benchmarks.provenance.declared_data_class` / `UNCLASSIFIED_DATA_CLASS`), then regenerate the committed file.

Generator rules:

- A source declared `SYNTHETIC` produces records with `"_data_class": "SYNTHETIC"`.
- An unclassified source (not in the manifest) must not receive `SYNTHETIC` or any invented class; omit `_data_class`.
- The generator's existing candidate/unscorable/no-annotator/no-corpus-identity invariants remain intact; no schema version bump unless a test requires it.
- Update existing tests that call `build_records(...)` directly to pass the manifest-derived class (and add a CLI test for an unclassified temporary dataset that asserts `_data_class` is absent).

Update `DATA_MANIFEST.json` entries for these three assets:

- `record_marker`: `"inline:_data_class"`
- remove `record_marker_absent_reason`

Extend `tests/evaluation/test_fixture_inline_provenance.py` (created in ticket 01) to cover all six assets mentioned in the spec, requiring each record's `_data_class` to equal the manifest `class`. Add generator-specific coverage in `tests/test_annotation_workpackage.py` (or a clearly related test) for classified vs unclassified source behavior.

Documentation updates:

- `DATA_PROVENANCE.md`: replace the “仍然存在的缺口” paragraph with a 2026-12-26 closure note for all six assets, while keeping the residual field-level limitation (`jq .contexts` or pasted field projections still lose the marker) explicit.
- `docs/finalization/DATA_REVIEW_BACKLOG.md`: add a dated 2026-12-26 closure/execution section for §1.4 covering all six assets and note that original dated analysis is preserved; update any “still open” pointer in that dated snapshot with a dated correction rather than silently rewriting history.
- `tests/evaluation/DATA_PROVENANCE.md`, `tests/evaluation/golden_set_v2/DATA_PROVENANCE.md`, and `offline/DATA_PROVENANCE.md` only where needed to state that raw records now carry `_data_class` and the sidecar still applies; keep wording concise and accurate.

## Acceptance criteria

- [x] All six spec-listed assets have every record carrying `_data_class` equal to the manifest `class` (`SYNTHETIC`).
- [x] `DATA_MANIFEST.json` has no `record_marker: "none"` for those six assets and declares `inline:_data_class` with no absent reason.
- [x] Committed `annotation_workpackage_v1.jsonl` equals generator output; generator derives class from manifest and omits it for unclassified sources.
- [x] Workpackage invariants (unscorable, no annotator/reviewer/date, no fabricated corpus identity) still pass.
- [x] `answer_eval_set.jsonl` loader and `offline/finetune_qlora.py` loader still work with unknown `_data_class` keys; existing fields unchanged.
- [x] `DATA_PROVENANCE.md` and dated backlog docs record closure plus remaining field-projection limit.
- [x] Boundary and consistency guards pass; relevant tests pass.

## Verification

- Red: run updated inline-provenance/workpackage tests before data/generator changes and capture failures for missing markers / missing generator field.
- `python3 scripts/validation/build_annotation_workpackage.py --dataset tests/evaluation/golden_set.jsonl --out tests/evaluation/golden_set_v2/annotation_workpackage_v1.jsonl --markdown tests/evaluation/golden_set_v2/ANNOTATION_WORKPACKAGE.md`
- `python3 -m pytest tests/test_annotation_workpackage.py tests/evaluation/test_fixture_inline_provenance.py tests/evaluation/test_answer_eval.py tests/offline/test_training_provenance.py tests/test_finetune_pipeline.py tests/validation/test_annotation_backlog_disclosure.py tests/validation/test_regulatory_review_checklist.py tests/test_check_public_repository_boundary.py -q`
- `python3 scripts/check_public_repository_boundary.py`
- `python3 scripts/check_repo_consistency.py`
- Commit referencing this ticket filename.

## Status history

- 2026-12-26 — created; blocked by ticket 01.
- 2026-12-26 — moved to in-progress; extending inline-provenance and generator tests first.
- 2026-12-26 — done. Red run: 7 failed, 7 errors, 9 passed (missing markers and missing `build_records` field support). Added `_data_class` to 12 rows of `answer_eval_set.jsonl` and 40 objects of `offline/finetune_data.json`, preserving all existing values; updated the generator to derive class via `declared_data_class` / omit unclassified, and regenerated the 70-row workpackage. Green run: `python3 -m pytest tests/test_annotation_workpackage.py tests/evaluation/test_fixture_inline_provenance.py tests/evaluation/test_answer_eval.py tests/offline/test_training_provenance.py tests/test_finetune_pipeline.py tests/validation/test_annotation_backlog_disclosure.py tests/validation/test_regulatory_review_checklist.py tests/test_check_public_repository_boundary.py tests/test_check_repo_consistency.py -q` → 868 passed in 26.40s. `check_public_repository_boundary.py` and `check_repo_consistency.py` both exited 0. Record-level closure documented; field-level projection limitation remains documented.
