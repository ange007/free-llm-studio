---
id: rig-bridge-2026-10-31-the-bridges-tree-lease-is-a-file-only-it-sees
project: free-llm-studio
source: measurement
severity: important
depends_on: []
touches: [rigcore/common/treelease.py, rigcore/common/config.py, devtools-stacks/studio-bridge compose]
evidence:
  - "CT 109, 2026-10-31: `docker exec studio-bridge python3 -c 'import rigcore.common.config as c, rigcore.common.treelease as t; print(c.projects_root(),
    t.target(c.projects_root() + \"/components/vue-block-builder\"))'` -> `/mnt/mega ('/mnt/mega', 'components')`. The container has no
    /opt/data/projects (`ls: cannot access`); its leases are written to /mnt/mega/.rig-leases inside the container."
  - "The host writers (review-server: panel.improvefile, taskwrite, taskclose, split.commit_files) and rig-projsync lease
    /opt/data/projects/.rig-leases/<unit>.json. So `merge.finish.git_finish_branch`'s lease excludes nobody on the host, and its unit key is
    `components` (the registry is not readable there), not the project's unit."
  - "Consequence measured: review-server's improvement-task commit landed on vue-block-builder master (7295edb, 19:23:06) inside ced26954's merge
    (19:23:00-19:23:29); the merge was refused 'Diverging branches'. The merge now builds again on a moved base
    (rig-bridge-2026-10-31-consecutive-merges-are-refused-as-diverging), but a project SYNC (bisync) running during a merge is not excluded either."
acceptance: "Inside studio-bridge, `treelease.target(<projects root>/<project>)` names the same lease file the host and rig-projsync use (same
  directory, the project's unit key), proven by a lease taken on the host making the bridge's `treelease.held` raise TreeBusy; a test on CT 109."
generated_by: operator
proposed_on: 2026-10-31
---

# The bridge's tree lease is a file only it sees

## Why
The tree lease (`rigcore.common.treelease`, design 2026-10-25 4.3) is the one lock between the rig's writers into a project's canonical tree and
a project sync. The bridge runs in a container that does not mount the projects tree (it reaches the tree only through the canvas shell), so
its lease is a private file under /mnt/mega and protects nothing: neither from review-server's commits nor from a bisync.

## What changes
- Give the bridge the lease directory: bind-mount `<projects root>/.rig-leases` into studio-bridge at the projects-root path the host uses and
  set `PROJECTS_ROOT` there (compose, through the rig's install scripts), or take the lease through the canvas shell (the canvas sees the tree)
  - one scheme, chosen by measurement of what the canvas sandbox can write.
- The unit key must come from the registry the host reads (`projectsource.registry()`), not fall back to the first path segment.

## Out of scope
The merge's own retry on a moved base (done); the writers' list (`tests/test_tree_lease_2026_10_26.py`).
