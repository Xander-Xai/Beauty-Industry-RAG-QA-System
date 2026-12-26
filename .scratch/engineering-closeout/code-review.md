# Code review — engineering-closeout

- **Reviewed commit:** `d76d1e48507e627186ebc9a80b20f9afbf03cb95` (`threadfin`)
- **Base commit:** `7b804562a597ce130e8fbf637e0ea41c8d764f18`
- **Reviewed range:** `7b804562a597ce130e8fbf637e0ea41c8d764f18..d76d1e48507e627186ebc9a80b20f9afbf03cb95` (includes bootstrap commit `7b80456`, tickets 01-03; bootstrap parent is `4598a24`)
- **Review date:** 2026-12-26
- **Axes:** Standards and Spec
- **Verdict:** `PASS WITH NOTES`

## Findings

No blocker or should-fix findings were found.

### Note 1 — `GLOSSARY.md` is outside the consistency guard's canonical document set

- **Severity:** note
- **Axis:** Standards
- **Evidence:** `scripts/check_repo_consistency.py:56-78` adds `docs/agents/*.md` and `docs/adr/*.md` to `CANONICAL_DOCS` (lines 73-76) but does not list root `GLOSSARY.md`. `check_markdown_links` and `check_documented_paths` run only over `CANONICAL_DOCS` (`scripts/check_repo_consistency.py:5258-5261`). `tests/validation/test_workflow_docs.py:13,127-148` checks that `GLOSSARY.md` exists and is referenced by `AGENTS.md` and `docs/README.md`, and the public-boundary checker scans all tracked text, but broken local links/paths inside `GLOSSARY.md` are not checked by the consistency guard.
- **Explanation:** Spec problem statement §3 names the glossary as part of the guarded documentation surface. It is currently partially guarded by workflow tests rather than by the same consistency guard as `docs/agents` and `docs/adr`. A non-destructive check confirmed that appending `ROOT / "GLOSSARY.md"` to `CANONICAL_DOCS` still passes `check_repo_consistency.py`.
- **Suggested action:** Add `ROOT / "GLOSSARY.md"` to `CANONICAL_DOCS` in `scripts/check_repo_consistency.py`, or record a deliberate scope justification. Non-blocking.

### Note 2 — ADR 0002 wording is stale and overstates the boundary checker

- **Severity:** note
- **Axis:** Standards
- **Evidence:** `docs/adr/0002-synthetic-fixture-inline-provenance.md:9` says in present tense that the six assets declare `record_marker: "none"` in `DATA_MANIFEST.json`; at the reviewed commit all six declare `record_marker: "inline:_data_class"`. `docs/adr/0002-synthetic-fixture-inline-provenance.md:23` says `check_public_repository_boundary.py` verifies the manifest declaration against every record, but `scripts/check_public_repository_boundary.py:556-578` verifies only that the named field is present in each record; exact value equality against the manifest `class` is asserted by `tests/evaluation/test_fixture_inline_provenance.py:54-61`.
- **Explanation:** The ADR reads partly as current-state documentation rather than decision-time context, and it attributes value verification to the boundary checker when that check lives in the focused test. `DATA_MANIFEST.json:101` is also potentially confusing after the change: it says `contexts` and `question` may not "receive an inline marker", which now needs to be read narrowly as field-level text projection because the record itself carries top-level `_data_class`.
- **Suggested action:** Phrase the ADR context as decision-time state ("At decision time... they declared `record_marker: "none"`") and say the boundary checker verifies field presence while the fixture test verifies the class value matches the manifest. Optionally clarify the manifest evidence sentence as field-level projection. Non-blocking.

### Note 3 — Acceptance criterion 8 verification record is not present at the reviewed SHA (deferred to Step 7)

- **Severity:** note (intentionally deferred)
- **Axis:** Spec
- **Evidence:** `.scratch/engineering-closeout/` contains `spec.md`, `step0-demo-assumptions.md`, and `issues/`, but no closeout verification record. `spec.md:61` remains unchecked. Per the review task, the full test suite was not run; this review ran only targeted guards/tests listed below.
- **Explanation:** The spec requires a final verification record with exact commands/outcomes, including full pytest and the ruff environment mismatch, with no fabricated results. Relevant environment facts to record in Step 7: local interpreter `Python 3.10.12`, local `ruff 0.4.0` while `requirements-dev.txt:7` requires `ruff>=0.11,<1`, and repository CI/Docker target Python 3.11 (`Dockerfile:1`, `.github/workflows/ci.yml:124,198`). Step 0 says Python 3.10 (`step0-demo-assumptions.md:14`) while the README assumption says Python 3.11 (`README.md:36`); the final record should state the actual interpreter used rather than silently conflating them.
- **Suggested action:** Step 7 writes the closeout verification record from the final tree, records full-suite and environment outcomes, and closes the spec checkboxes accordingly. Not a code defect in this review checkpoint.

## Verification performed

- `python3 scripts/check_repo_consistency.py` -> exit `0` (`Repository consistency check passed.`). A non-destructive import/append check adding `ROOT / "GLOSSARY.md"` to `CANONICAL_DOCS` also exited `0`.
- `python3 scripts/check_public_repository_boundary.py` -> exit `0`.
- `python3 -m pytest tests/evaluation/test_fixture_inline_provenance.py tests/test_annotation_workpackage.py tests/validation/test_workflow_docs.py -q` -> `29 passed in 0.29s`.
- `python3 -m pytest tests/validation/test_golden_set_evidence_docs.py -q` -> `15 passed in 0.63s`.
- `python3 -m pytest tests/evaluation/test_answer_eval.py tests/offline/test_training_provenance.py tests/test_finetune_pipeline.py tests/test_check_public_repository_boundary.py -q` -> `179 passed in 15.42s`.
- `python3 scripts/validation/validate_golden_set_contract.py --dataset tests/evaluation/golden_set.jsonl` -> exit `1`, `301/301` invalid, `0/301` valid; SHA-256 `4b3b0f488430377b05df94e323a8dcb2599174d5f6033607e7a22be8a00e75b9`.
- Regenerated the annotation workpackage to a temporary path and compared with the committed file: workpackage JSONL byte-identical (`WP_DIFF_EXIT=0`), regenerated markdown byte-identical (`MD_DIFF_EXIT=0`).
- Verified all six synthetic assets have top-level `_data_class: "SYNTHETIC"` as the last key: `golden_set.jsonl` 301, `golden_set_expanded.jsonl` 301, `sample_golden_set.jsonl` 5, `answer_eval_set.jsonl` 12, `annotation_workpackage_v1.jsonl` 70, `offline/finetune_data.json` 40. Parsed comparison against the base commit found no existing field value, field order, or row-order changes; only the added top-level key.
- Confirmed `DATA_MANIFEST.json` entries for all six assets declare `record_marker: "inline:_data_class"` and have no `record_marker_absent_reason`.
- Confirmed the new golden-set hash is consistent in `tests/validation/test_golden_set_evidence_docs.py:72`, `docs/validation/rag-eval-readiness.md:44,61`, and `tests/evaluation/golden_set_v2/HUMAN_ANNOTATION_BACKLOG.md:7`.
- Confirmed the diff does not touch `corpus/real_v1/`, frozen validation evidence, or `annotations_v1_reviewed.jsonl`.
- Not run in this review: full `pytest`, `ruff`. The full-suite/ruff mismatch record is intentionally deferred to Step 7.

## Standards checklist summary

| Standard | Result | Notes |
|---|---|---|
| Provenance and trust boundaries | Pass | Synthetic fixtures remain explicitly `SYNTHETIC`; no new regulatory claims or frozen Real Corpus V1 changes. |
| Fail-closed behavior | Pass | Boundary guard rejects missing inline fields; generator omits `_data_class` for unclassified sources (`scripts/validation/build_annotation_workpackage.py:200-201,305-306`). |
| Data and evidence safety | Pass | No private/secret/career content found by boundary guard; no changes to review thresholds, scoring, permissions, cache, or evidence gates. |
| Data preservation | Pass | Existing fields, order, counts, and workpackage invariants preserved; only metadata key appended/regenerated. |
| Test integrity | Pass | Hash pin updated without threshold changes; focused tests cover all six assets, unclassified generator behavior, and workflow docs. Existing assertions were not weakened. |
| Scope discipline | Pass | 23 changed files align with tickets 01-03 and bootstrap; no new agent framework or duplicate service path. |
| Documentation accuracy | Pass with notes | ADR wording and GLOSSARY consistency-guard coverage noted above; README closeout section is factual and evidence-bounded. |
| Verification completeness | Not met at reviewed SHA | AC 8 record and full-suite/ruff outcomes intentionally deferred to Step 7. |

## Spec acceptance matrix

| Criterion | Status | Evidence |
|---|---|---|
| 1. Agents docs, domain docs, glossary, ADRs, spec/tickets exist and pass guards | Met | Required files exist; workflow tests pass; boundary and consistency guards exit 0; see Note 1 for partial consistency coverage of `GLOSSARY.md`. |
| 2. All six assets carry top-level `_data_class: "SYNTHETIC"`; manifest declares inline marker with no absent reason | Met | Direct record inspection and manifest inspection confirm all six; `tests/evaluation/test_fixture_inline_provenance.py` passes. |
| 3. Boundary checker passes and rejects missing inline marker | Met | Boundary guard exits 0; presence check at `scripts/check_public_repository_boundary.py:556-578`; `tests/test_check_public_repository_boundary.py` passed. |
| 4. Generator derives marker from manifest, omits for unclassified, committed workpackage matches regeneration | Met | `declared_data_class` wired at `scripts/validation/build_annotation_workpackage.py:55,305-306`; behavior tests pass; byte comparison matches. |
| 5. Golden-set SHA consistent in test, readiness doc, regenerated backlog; 301 total, 0/301 valid, validator exit 1 | Met | Pins at the three recorded locations match `4b3b0f48...75b9`; validator exits 1 with `301/301` invalid; evidence-doc tests pass. |
| 6. Provenance docs/backlog state record-level closure and remaining field-level limit | Met | `DATA_PROVENANCE.md:262-275`, `docs/finalization/DATA_REVIEW_BACKLOG.md:168-219,280`; fixture sidecars updated. |
| 7. Root README has demo, assumptions table, non-goals, checked by test | Met | `README.md:26-52`; `tests/validation/test_workflow_docs.py` passes. |
| 8. Verification record has exact commands/outcomes, full pytest, ruff mismatch | Not met at reviewed SHA — intentionally deferred | No verification record exists yet; Step 7 owns this. |
| 9. Fresh-context code review covers Standards and Spec; findings fixed or recorded | Met by this report | Findings recorded above; no code or data defects found. |
| 10. No forbidden career/private-content or fabricated-authority findings in boundary guard | Met | `check_public_repository_boundary.py` exits 0. |

## Residual risks / intentionally deferred

- Full `pytest` and `ruff` were not run in this review; Step 7 must record exact outcomes, acknowledging local Python `3.10.12` and `ruff 0.4.0` versus repository Python 3.11 / `ruff>=0.11,<1`.
- Step 7 still needs to add the final verification record and update spec checkboxes; AC 8 is the only open acceptance item at this checkpoint.
- Field-level projections (`jq .contexts`, pasted field values) still lose the record-level marker; this is documented and intentionally unresolved.
- Real model weights, production deployment, and named human review remain `PENDING` by design.
- `GLOSSARY.md` consistency-guard coverage and ADR 0002 historical wording are non-blocking follow-ups recorded in Notes 1-2.


## Follow-up (2026-12-26)

- Note 1 fixed: `GLOSSARY.md` is now in `CANONICAL_DOCS` in `scripts/check_repo_consistency.py`.
- Note 2 fixed: ADR 0002 now frames the `none` marker as decision-time state and separates field-presence checking (boundary guard) from class-value checking (fixture test); the golden-set manifest evidence sentence now says field-level text marker.
- Note 3 closed by `verification.md` (Step 7): final verification record written from the final code tree and spec acceptance criteria closed.
