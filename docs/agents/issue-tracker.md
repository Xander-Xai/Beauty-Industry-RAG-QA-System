# Issue tracking

This repository records closeout work as **local markdown** under `.scratch/`; there is no external issue tracker in the agent workflow.

## Locations

- Feature spec: `.scratch/<feature>/spec.md`
- Tickets: `.scratch/<feature>/issues/<NN>-<slug>.md`
- Feature-level evidence, review and retrospective notes stay beside the spec in `.scratch/<feature>/`.
- Spike notes belong in `.scratch/spikes/<H-id>/` and are ignored by git; they never become tickets or repository claims.

## Ticket format

Each ticket starts with these metadata lines:

```markdown
**Status:** ready-for-agent
**Blocked by:** none
**Parent:** `.scratch/<feature>/spec.md`
```

Allowed status values: `ready-for-agent`, `in-progress`, `blocked`, `done`.

The body must contain, in order:

1. `## What to build` — the vertical slice, named interfaces and observable outcome.
2. `## Acceptance criteria` — concrete checkboxes that can be verified from files and command output.
3. `## Verification` — exact commands and the failing-then-passing evidence expected.
4. `## Status history` — dated entries whenever status, scope or blockers change.

`Blocked by` names ticket filenames or `none`. A ticket is ready only when every blocker is `done`; cycles are invalid.

## Working rules

- Implement one ready ticket at a time, in dependency order, in a fresh agent session; use a separate worktree for parallel tickets.
- Before editing implementation, add or adjust the failing test and keep its output. If no test is possible, record why before proceeding.
- Do not change the acceptance criteria silently; add a dated note in `Status history` and keep the original intent traceable.
- After green verification, update the acceptance checkboxes and set `Status: done`, then commit with the ticket filename in the message.
- If blocked, set `Status: blocked` with the external asset or decision needed; do not mark partial work as done.
