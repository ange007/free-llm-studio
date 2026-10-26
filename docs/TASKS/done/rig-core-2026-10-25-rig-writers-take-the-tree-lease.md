---
id: rig-core-2026-10-25-rig-writers-take-the-tree-lease
project: free-llm-studio
source: operator
severity: major
priority: P2
estimate_h: 6
depends_on: []
evidence:
  - "Design 2026-10-25 project sources and sync, 4.3: every rig writer into a canonical tree enters one context manager and a test greps for git add|commit|merge|checkout|reset outside it. The writers: merge/finish.py:503, panel/taskclose.py:158, panel/taskwrite.py:174-181, panel/pageactions.py:343, split.py:842, scout.py:899 (via split.commit_files)."
  - "v2 (s9-s10, 2026-10-25) built the sync side only: an rclone job takes `<root>/.rig-leases/<unit>.json` for its whole run (`projectsource.lease_take` / `lease_drop`, projjobs.execute) and waits up to two minutes for a writer's lease. No rig writer takes one yet: a merge can land in a unit while its bisync runs."
  - "Today this is covered by the canary rule (BISYNC_CANARY = 1, a non-MEGA unit) and by bisync itself (a change seen next run, or a conflict whose loser is kept in the backup dir)."
acceptance: "One context manager (`projectsource.lease_take`/`lease_drop` under a `held(project)` wrapper in rigcore) is entered by all six writers; a writer that meets a sync lease does not wait (the merge pass retries next pass, a panel write answers 409 with the seconds left); a grep test fails on a git write against a canonical root outside it; a unit test holds a merge back while a fake sync lease is held. Required before BISYNC_CANARY is raised above 1."
generated_by: operator
status: done
resolved_on: 2026-10-26
outcome: "rigcore.common.treelease.held is entered by commit_files (split, scout, panel edits), the merge, the task write and the task close; the flock is gone; a ratchet test greps for git writes (conflict-patch and revert doors are listed, not covered)."
proposed_on: 2026-10-25
---

# The rig's own writers take the tree lease before a second unit bisyncs

The sync jobs already take and honour the lease (v2). The writers in the canonical trees do not, so the lease protects nothing from the rig's
side yet. Wrap the six writers listed in design 4.3 in one context manager over `projectsource.lease_take`, and add the grep test.
