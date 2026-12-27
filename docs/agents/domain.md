# Domain Reading Order

Before planning, writing specs, splitting tickets, or implementing changes, read:

1. [`AGENTS.md`](../../AGENTS.md) — repository trust boundaries, architecture freeze, and workflow hard gates.
2. [`GLOSSARY.md`](../../GLOSSARY.md) — one-line canonical definitions of key domain and evidence terms.
3. [`docs/architecture-baseline.md`](../architecture-baseline.md) — single canonical runtime architecture and freeze rules.
4. [`docs/evidence-map.md`](../evidence-map.md) — canonical evidence classification vocabulary (`REPO_VERIFIED`, `LOCAL_REAL_VALIDATION`, `DESIGN_TARGET`, `PENDING`, `HISTORICAL`).
5. Relevant ADRs under `docs/adr/` (created as decisions are recorded).

## Evidence rule
- Never promote an unmeasured claim to verified. Report unrun checks as `NOT_RUN`.
- Do not add personal or recruiting material inside the public repository; keep such artifacts outside the repository directory.
