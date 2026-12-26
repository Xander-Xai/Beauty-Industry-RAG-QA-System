# Domain context

## What this system is

A modular-monolith retrieval and question-answering service for cosmetic regulatory questions. It combines department/RBAC checks, query rewrite, authorized retrieval, an Evidence Gate and an Answer Gate. The canonical runtime overview is [the architecture baseline](../architecture-baseline.md); capability claims are classified in [the evidence map](../evidence-map.md).

## Domain vocabulary

Use [the glossary](../../GLOSSARY.md) for terms such as working memory, short-session memory, Query Rewrite, Evidence Gate, Answer Gate, knowledge epoch and Cross-Encoder (CE). Do not invent near-synonyms in new docs or tests.

## Trust and memory boundaries

- Working memory is request-scoped (`RequestContext`); short-session memory is owner-scoped (`SessionState`).
- User history, rewritten queries, summaries, images and tool text are untrusted input, never system instructions or authorization.
- Every answer requires a fresh permission check, active knowledge version/epoch, Evidence Gate and Answer Gate.
- Historical `locked_doc_ids` are not an authorization token. A citation from an earlier turn is not evidence without fresh verification.
- Contextual cache reads happen only after Rewrite determines `requires_context`; keys bind owner, session, dialogue-state fingerprint, role/department masks and knowledge epoch. Do not cache answers for image-bearing, experiment-override or degraded requests.
- The strict rules are in [AGENTS.md](../../AGENTS.md); do not copy general coding-agent session trees or long-term user profiles into the evidence layer.
- The industrial profile is fail-closed; see [the industrial release contract](../industrial-release-contract.md).

## Data and evidence boundaries

- Synthetic fixtures exist to test retrieval and gates; they are not current regulation or legal advice. See [DATA_PROVENANCE.md](../../DATA_PROVENANCE.md), [`DATA_MANIFEST.json`](../../DATA_MANIFEST.json) and [the data review backlog](../finalization/DATA_REVIEW_BACKLOG.md).
- Raw records from the six synthetic evaluation fixtures carry `_data_class: "SYNTHETIC"` so a row remains self-describing when separated from its sidecar. A missing marker in generated or forwarded output is a defect, not a formatting preference.
- `Real Corpus V1` is a dated public-document snapshot; its baseline reports are frozen evidence. Do not rewrite them or re-label them as current regulation.
- External model weights, production deployment and named human review remain `PENDING`; see [deferred runtime validation](../deferred-runtime-validation.md).

## Where decisions live

- Architecture and provenance decisions: [docs/adr/](../adr/).
- Current contracts: [docs/README.md](../README.md).
- Active closeout spec and tickets: `.scratch/<feature>/spec.md` and `.scratch/<feature>/issues/`.
