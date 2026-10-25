---
id: rig-host-2026-10-25-the-operators-hand-steps-of-the-day-become-script-steps
project: free-llm
source: operator
severity: major
status: done
resolved_on: 2026-10-25
outcome: "69027393 rig-projects ensure, 531d90ad registry + .dart_tool, 25e655c1 rclone stack retired, 51b81a39 secrets 0640; live 2026-10-25 21:5x: rig-projects ensure (dry) on VM 105 - 10 pairs, kontrl-mobile mirror and git ok, 0 changes planned"
priority: P2
estimate_h: 3
depends_on: []
evidence:
  - "Owner rule 2026-10-25 (docs/OPERATOR.md section 1, 'Everything installs through the repo's scripts'): no manual host step; a fresh install must get the same rig."
  - "Hand steps the operator made on VM 105 on 2026-10-24/25: (1) `mega-sync /opt/data/cloud/mega/Domains/kontrl-mobile /Develop/Flatter/kontrl` (a pair whose local and remote paths differ); (2) `git init --bare /srv/git/kontrl-mobile.git`, a push of the owner's `main`, and `git init` + fetch + `reset origin/main` in the canonical tree; (3) `-dnG:.dart_tool` appended to its .megaignore; (4) `chmod 640 /opt/data/cloud/mega/Domains/free-llm/keys.md` (was 0644); (5) `/opt/stacks/rclone/compose.yaml` renamed to `compose.yaml.disabled-2026-10-25` (its sync.sh mirrors MEGA onto the live projects one-way with deletes)."
acceptance: "Each hand step is reproduced by a script/data change of this repo that a fresh install runs: a project registry entry (path, MEGA remote, mirror name) from which the MEGAcmd pair, the bare mirror and the canonical tree's git are created idempotently (the project-sync design docs/design/2026-10-25-project-sources-and-sync.md owns the pairs and the ignore files - reuse it, do not build a second path); a permissions rule that keeps secret files 0640/0600 (shared-perms-guard's PRIVATE_WORDS skip is not enough: it never narrows an already-wide file); the old rclone stack is removed by the installer (or the sync design's s1). Tests for each; a dry run on VM 105 shows no change against today's state."
generated_by: operator
proposed_on: 2026-10-25
---

# The operator's hand steps of the day become script steps

Five changes were made by hand on VM 105 while adding kontrl-mobile and acting on the sync design's findings. Under the owner's rule they
must live in the repo's install scripts, or a fresh install will not have them.
