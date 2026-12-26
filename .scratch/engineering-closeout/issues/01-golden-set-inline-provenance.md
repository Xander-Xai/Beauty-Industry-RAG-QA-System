# 01 — golden-set fixtures inline provenance

**Status:** done
**Blocked by:** none
**Parent:** `.scratch/engineering-closeout/spec.md`

## What to build

Add top-level `"_data_class": "SYNTHETIC"` to every record in:

- `tests/evaluation/golden_set.jsonl` (301 rows)
- `tests/evaluation/golden_set_expanded.jsonl` (301 rows)
- `tests/evaluation/sample_golden_set.jsonl` (5 rows)

The value comes from each asset's `class` in `DATA_MANIFEST.json`. Preserve every existing field value, row order and count; do not touch `question`, `contexts`, `answer`, `ground_truth` or any other value. Prefer appending the key to each parsed record and serializing in the file's existing compact JSON style.

Update the three `DATA_MANIFEST.json` entries for these assets:

- `record_marker`: `"inline:_data_class"`
- remove `record_marker_absent_reason`

Update the contract hash and dated records in the same change:

- `tests/validation/test_golden_set_evidence_docs.py`: replace the pinned SHA with the new `golden_set.jsonl` SHA-256; keep the `0/301` and exit-1 assertions unchanged.
- `docs/validation/rag-eval-readiness.md`: update the two recorded SHA-256 references to the new hash, note that this was a metadata-only revision on 2026-12-26 (old hash `36cdaf44…c7df`), and keep the `0/301` contract coverage result unchanged. Do not invent new retrieval metrics.
- Regenerate `tests/evaluation/golden_set_v2/HUMAN_ANNOTATION_BACKLOG.md` via `scripts/validation/audit_annotations.py` so its source dataset hash matches.
- Add a dated execution note to `docs/finalization/DATA_REVIEW_BACKLOG.md` §1.4 (do not rewrite the dated historical text): three golden-set assets now carry `_data_class`; the remaining three assets are ticket 02.

Add or extend a focused test module (for example `tests/evaluation/test_fixture_inline_provenance.py`) that asserts for these three files that every record has `_data_class` equal to the manifest `class` (`SYNTHETIC`), and that each manifest entry declares `record_marker: "inline:_data_class"` with no `record_marker_absent_reason`. The same test must fail before the data changes and pass after.

## Acceptance criteria

- [x] Each of the three golden-set family files keeps its row count/order and all pre-existing field values; every record gains top-level `_data_class: "SYNTHETIC"`.
- [x] `DATA_MANIFEST.json` declares `record_marker: "inline:_data_class"` and no `record_marker_absent_reason` for the three assets.
- [x] Golden-set SHA pins in test, `rag-eval-readiness.md` and regenerated annotation backlog all match the new file hash.
- [x] Golden-set contract remains `0/301` valid with validator exit 1; no contract/threshold code changed.
- [x] Backlog has a dated execution note; original §1.4 analysis remains readable.
- [x] New test fails before implementation and passes after; boundary and consistency guards pass.

## Verification

- Red: run the new test before editing data and capture the failure showing missing `_data_class` / manifest mismatch.
- `python3 -m pytest tests/evaluation/test_fixture_inline_provenance.py tests/validation/test_golden_set_evidence_docs.py tests/evaluation/test_ragas_eval.py -q`
- `python3 scripts/validation/validate_golden_set_contract.py --dataset tests/evaluation/golden_set.jsonl` — expected exit 1 and `0/301` valid.
- `python3 scripts/validation/audit_annotations.py --allow-empty --backlog tests/evaluation/golden_set_v2/HUMAN_ANNOTATION_BACKLOG.md`
- `python3 scripts/check_public_repository_boundary.py`
- `python3 scripts/check_repo_consistency.py`
- Commit referencing this ticket filename.

## Status history

- 2026-12-26 — created as ready-for-agent; no blockers.
- 2026-12-26 — moved to in-progress; adding failing inline-provenance test first.
- 2026-12-26 — done. Red: new test failed 6 cases (manifest `record_marker: none`, missing `_data_class`). Green: new test 6 passed; targeted suite 63 passed (1 warning); validator exit 1 with valid 0/invalid 301; boundary and consistency guards passed; backlog regenerated.
