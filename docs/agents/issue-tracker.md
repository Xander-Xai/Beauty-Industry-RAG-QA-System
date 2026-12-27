# Issue Tracker Convention (Local markdown)

This repository uses the **Local markdown** tracker convention for agent-driven delivery workflows.

## Paths
- Feature spec: `.scratch/<feature>/spec.md`
- Vertical-slice tickets: `.scratch/<feature>/issues/<NN>-<slug>.md`
- Spike experiments (never merged into `src/`): `.scratch/spikes/<H-id>/`
- Closeout retrospective: `.scratch/<feature>/retrospective.md`

Note: `.scratch/` is gitignored so working drafts, local ticket logs, and spikes are not committed to the public repository.

## Ticket format
Every ticket file includes:
- Title: `# <NN>: <concise title>`
- `**What to build:**` one-paragraph summary of the vertical slice
- `**Blocked by:**` `None` or comma-separated ticket numbers (must form a DAG)
- `**Status:**` one of `ready-for-agent`, `in-progress`, `blocked`, `done`
- Acceptance criteria as `- [ ]` checkboxes, each directly verifiable by a command or concrete inspection

## Execution rule
- Implement one ticket per fresh session (`opencode run`), naming the exact ticket path.
- Before claiming completion, verify tests, update `Status: done`, and run `scripts/check_repo_consistency.py` and `scripts/check_public_repository_boundary.py`.
