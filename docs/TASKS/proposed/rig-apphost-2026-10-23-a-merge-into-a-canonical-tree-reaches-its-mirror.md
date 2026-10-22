---
id: rig-apphost-2026-10-23-a-merge-into-a-canonical-tree-reaches-its-mirror
project: free-llm
source: review
severity: major
depends_on: []
evidence:
  - "The vicus review of 2026-10-23: after `git merge --ff-only` in /opt/data/cloud/mega/Domains/vicus on VM 105, /srv/git/vicus.git did not move; the hook that updates the mirror runs on commit only. The agent pushed master to the mirror by hand."
  - "The same day kontrl, components/vue-edit-form-inputs and components/vue-block-builder took fast-forward merges of op/* branches the same way; their mirrors may be behind too."
  - "Checked 2026-10-23 by the operator: pie-js mirror was behind (9cc0580 vs 532c98b; the panel's owner commits of task moves do not fire the hook) and was synced by hand; libs/@foundation and components/vue-edit-form-inputs have no mirror at all."
acceptance: "Any change of a branch in a canonical tree on VM 105 (commit, fast-forward merge, reset, rebase) updates its /srv/git/<name>.git mirror: a post-merge and reference-transaction (or post-rewrite) hook installed by the same installer as the commit hook; a test on a scratch repo pair proves a ff-merge and a reset reach the mirror; a one-off check lists every canonical tree whose mirror is behind today, and they are synced; libs/@foundation and components/vue-edit-form-inputs get a mirror."
generated_by: review
proposed_on: 2026-10-23
priority: P1
estimate_h: 3
---

# A merge into a canonical tree reaches its mirror, not only a commit

The mirrors are where clones and backups come from; a fast-forward merge left them behind silently.
