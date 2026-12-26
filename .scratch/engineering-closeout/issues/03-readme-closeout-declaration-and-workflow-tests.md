# 03 — README closeout declaration and workflow tests

**Status:** done
**Blocked by:** `02-generated-and-supplementary-fixture-provenance.md`
**Parent:** `.scratch/engineering-closeout/spec.md`

## What to build

Add a concise, evidence-bounded closeout section to the root `README.md` (near the top or before the detailed architecture sections) covering the three Step 0 items from `.scratch/engineering-closeout/step0-demo-assumptions.md`:

1. **One-sentence demo** — a concrete local demo sentence describing permission check → Query Rewrite → authorized retrieval → Evidence Gate → Answer Gate → cited answer or refusal, with missing real models/production/external review kept `PENDING`. Do not claim a production deployment or legal advice.
2. **Assumptions table** — assumptions the README/demo depends on, each with `current evidence level` from `docs/evidence-map.md` (`REPO_VERIFIED`, `LOCAL_REAL_VALIDATION`, `DESIGN_TARGET`, `PENDING`, etc.) and a verification/link column. Reuse the Step 0 assumptions; after tickets 01/02 the inline-marker assumption should point at the now-implemented guard/tests rather than remain `DESIGN_TARGET`. Keep external model/deployment/human-review items `PENDING`.
3. **Non-goals** — legal/current-regulation advice, production credentials/real data, production deployment/real model metrics, frozen Real Corpus V1 evidence, and new agent frameworks/duplicate paths.

Add `tests/validation/test_workflow_docs.py` covering the workflow surface and this README contract. It should assert at minimum:

- `docs/agents/issue-tracker.md`, `docs/agents/domain.md`, `GLOSSARY.md`, `docs/adr/0001-canonical-modular-monolith-and-evidence-gates.md`, `docs/adr/0002-synthetic-fixture-inline-provenance.md`, `.scratch/engineering-closeout/spec.md` and all tickets under `.scratch/engineering-closeout/issues/` exist.
- `AGENTS.md` contains an `## Agent skills` section linking the issue tracker, domain docs, glossary and ADRs.
- `docs/README.md` indexes the agents docs, glossary and both ADRs.
- `.gitignore` ignores `.scratch/spikes/`.
- Each ticket has `**Status:**` with an allowed status and `**Blocked by:**`; dependency references resolve and the graph is acyclic.
- Root `README.md` contains the closeout section, the demo sentence/heading tokens, assumptions table with canonical evidence levels, and the non-goals; it must not promote `PENDING` external assets to verified claims.
- The inline-marker statement in README matches the implemented guard/tests from tickets 01/02.

The test must fail before the README section is added (red), then pass after implementation. Keep test assertions structural/factual rather than brittle full-sentence matches where possible, but require the key Chinese headings/terms `收尾`, `一句话演示`, `假设`, `非目标` and `PENDING`.

## Acceptance criteria

- [x] Root README has the closeout section with demo sentence, assumptions table (correct evidence levels/links), and non-goals, and does not overclaim.
- [x] `tests/validation/test_workflow_docs.py` covers workflow docs, AGENTS link section, docs index, gitignore spike rule, ticket format/blocker acyclicity, and README closeout contract.
- [x] New test is observed red before the README change and green after.
- [x] `tests/validation/test_workflow_docs.py` and existing guard tests pass; boundary and consistency guards pass.
- [x] No forbidden career/private-content wording is introduced.

## Verification

- Red: run `python3 -m pytest tests/validation/test_workflow_docs.py -q` before adding the README section and capture failure.
- `python3 -m pytest tests/validation/test_workflow_docs.py tests/test_check_repo_consistency.py tests/test_check_public_repository_boundary.py -q`
- `python3 scripts/check_public_repository_boundary.py`
- `python3 scripts/check_repo_consistency.py`
- Commit referencing this ticket filename.

## Status history

- 2026-12-26 — created; blocked by ticket 02.
- 2026-12-26 — moved to in-progress after ticket 02 done; writing the red workflow-docs test before adding the README closeout section.
- 2026-12-26 — observed red (`test_readme_closeout_declaration_matches_contract` failed: missing closeout heading), then added the README closeout section and tests; green: 750 passed across `tests/validation/test_workflow_docs.py`, `tests/test_check_repo_consistency.py`, and `tests/test_check_public_repository_boundary.py`; `check_public_repository_boundary.py` and `check_repo_consistency.py` passed; marked done.
