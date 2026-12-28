# Branch retention manifest

Produced by the finalization governance pass. It records every branch that
existed at the start of the pass, the SHA it pointed at, its disposition, and a
recovery SHA, so a deleted branch can be reconstructed without a force-push or a
history rewrite.

## Decision rule

A branch was deleted only when **all** of these held:

1. its commits are present in `main` (verified by ancestry where possible, and by
   tree identity where the integration was a squash merge);
2. it has unique, un-integrated work of its own — none;
3. no open PR references it (the PR was merged or closed first);
4. it is not the current work tree.

Branches with unique work, unknown provenance, or an open reference were
retained.

## Before → after

| ref | kind | SHA at start | disposition | recovery |
|---|---|---|---|---|
| `main` | default | `f3d03054d1f108d9ce82abb4499f65a4e0967e46` | **retained** | — |
| `finalize/engineering-closeout` | remote + local | `9546495c282ab971d5e1584868e4b7eb1407c6fd` | **deleted** — integrated (squash #92); auto-deleted by `delete_branch_on_merge` | `refs/pull/92/head`, and `main` tree `1dfd71a` is identical |
| `fix/engineering-audit-p0` | remote + local | `c88b180a79396100a841775650f6de0448ec53c6` | **deleted** — PR #90 closed as superseded; commits contained in `main` via #91→#92 | `refs/pull/90/head` |
| `fix/rerank-gate-reliability-audit` | remote + local | `7d30f3856b13b381d1462d8bfaa9126193193b4a` | **deleted** — PR #91 closed as superseded; commits contained in `main` via #92 | `refs/pull/91/head` |
| `docs/final-governance-closeout` | local (this pass) | branch head | **retained until merged**, then deleted | its PR ref |

Remote heads after cleanup: `main` only. Local `main` matches `origin/main`.

## Integration proof for the deleted branches

The integration was a squash merge, so the deleted heads are not ancestors of
`main`. Equivalence was established by tree identity and ancestry:

```text
#90 head c88b180a  is ancestor of  #91 head 7d30f385   (merge-base --is-ancestor → true)
#91 head 7d30f385  is ancestor of  #92 head 9546495c   (merge-base --is-ancestor → true)
main f3d0305 tree == #92 head 9546495c tree == 1dfd71ad88c2dda259a55fe417801b1efb999b0f
```

Therefore every commit reachable from `c88b180a` and `7d30f385` is represented
in `main`'s tree.

## Not performed

- no force-push;
- no history rewrite;
- no deletion or rewriting of `main` or any tag (`v2.4.0`,
  `safety-pre-merge-dirty`, `archive/*` were all left untouched);
- no deletion of any branch carrying unique or unknown work.

## 2026-12-29 Governance Pass (addendum)

Baseline `origin/main`: `60734a08085b27ce360be04454a1429e7a273fdc`.

| ref | kind | SHA at start | disposition | recovery |
|---|---|---|---|---|
| `main` | default | `60734a08085b27ce360be04454a1429e7a273fdc` | **retained** | — |
| `feat/knowledge-graph-and-rule-engine-20261129` | remote + local | `19f39fc8c3bc9c6689c8a54103c8f517d339f119` | **retained** — open PR #189 (`8/8` required CI green, pending Owner merge decision) | PR #189 head |
| `origin/threadfin` | stale remote-tracking ref (already deleted on GitHub) | `3069ab9f339d707bbaa0e5f4bb93937e0d3e9764` | **pruned locally** after archiving local tag (branch carries unique README closeout section, `tests/validation/test_workflow_docs.py`, old ADR) | local tag `archive/threadfin-3069ab9` |
| `Xander-Xai/crinoid` | local branch | `9269e085fdd949bca55670590957c6e876e2c7a4` | **deleted locally** — tree `b379e88` is byte-identical to squash commit `ddbfb42` (PR #197, ancestor of `main`) | local tag `archive/Xander-Xai-crinoid-9269e08` |

Local remote-tracking refs after cleanup: `origin/main` and `origin/feat/knowledge-graph-and-rule-engine-20261129` only. No force-push, history rewrite, remote tag push, PR merge, or Issue closure was performed.
