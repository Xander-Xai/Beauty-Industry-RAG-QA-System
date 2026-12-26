# Retrospective — engineering-closeout

- **Date:** 2026-12-26
- **Branch:** `threadfin`
- **Method:** Matt Pocock local-markdown workflow (Step 0 README/assumptions → setup → grill/domain docs → spec → tickets → one subagent per ticket with TDD → fresh-context code review → verification).
- **Outcome:** Closeout complete; see [verification.md](verification.md) and [code-review.md](code-review.md).

## What went well

- Writing the demo sentence, assumptions and non-goals before editing made the README section evidence-bounded instead of a feature pitch.
- The local-markdown ticket chain stayed small and vertical: three dependent tickets, each with a red test before edits, exact commands, and a commit referencing the ticket filename.
- Fresh-context review caught two real documentation/guard precision issues (`GLOSSARY.md` outside `CANONICAL_DOCS`; ADR 0002 attributing class-value verification to the boundary guard instead of the focused test) without finding data or behavior defects.
- Keeping the metadata-only nature explicit preserved all existing fixture values and the `0/301` contract result.
- The boundary guard, focused provenance tests and regenerated annotation backlog made the old `record_marker: "none"` gap mechanically closeable.

## What was hard / what to keep in mind

- Dataset hashes and docs are coupled in several places; updating golden-set bytes requires touching the pin, readiness record and regenerated backlog together.
- The workpackage generator needed a manifest-derived class parameter so an unclassified operator dataset is not falsely labeled `SYNTHETIC`; this required updating its unit test call sites rather than hand-editing the generated JSONL.
- Local tool versions (Python 3.10.12, pytest 8.4.2, ruff 0.4.0) differ from repository requirements (Python 3.11, pytest 9.2.0, ruff >=0.11). A compliant ruff 0.17.8 wheel was used for lint/format verification; this should be made consistent in the developer environment.

## Follow-ups (not part of this closeout)

- Align the local dev environment with `requirements-dev.txt` (and run the suite on Python 3.11 with pytest 9.2.0).
- Consider a small helper to regenerate/update dataset hash references to avoid manual hash edits.
- The field-level projection limit (pasted `contexts`/`question`) remains by design; solving it would require changing the measured text itself.
- Real model weights, production deployment, remote CI/Actions check and named human review remain `PENDING`/external.

## Process notes

- No Spec Kit, extra Agent framework or duplicate service path was added.
- No frozen Real Corpus V1 evidence, reviewed annotations, permissions, cache, evidence-gate thresholds or scoring contracts were changed.
- All changes are committed on `threadfin`; the final evidence/spec docs commit is local and not pushed by this session.
