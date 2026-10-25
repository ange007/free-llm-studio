---
id: rig-host-2026-10-25-three-host-only-scripts-name-the-kit-and-live-in-no-repository
project: free-llm-studio
source: operator
severity: minor
depends_on: []
evidence:
  - "VM 105 /usr/local/bin/sk-backup-copies:10 `DEST=/opt/data/cloud/mega/Domains/free-llm/devtools-stacks/app-host-scripts`, then `mkdir -p \"$DEST\"`. It runs daily from sk-backup-copies.timer. It is in no repository (no file of that name in this repo)."
  - "VM 105 /usr/local/bin/app-stacks-backup:20 `DEST=/opt/data/cloud/mega/Domains/free-llm/devtools-stacks`. It runs daily from app-stacks-backup.timer and is in no repository."
  - "serv1 /usr/local/bin/model-audit-report:12 `REPORT=/mnt/mega/free-llm/model-audit.md`. serv1 has no /mnt/mega (its mount is /mnt/pve/projects), so the report has nowhere to go today. model-audit.timer runs weekly. It is in no repository."
  - "All three spell an old root and the kit's old name. After the phase B rename, sk-backup-copies' `mkdir -p` would make a new, empty `free-llm` directory in the projects root. rig/rig-rename-kit rewrites the two VM 105 copies in the window as a stopgap."
acceptance: "The three scripts live in devtools-stacks, are installed by rig-ship, and read the kit's path through rigconf (`python3 /usr/local/lib/rigconf.py kit`). `rig/rig-rename-kit check` lists no `literal` for them, and model-audit-report writes its report where CT 109's checkout holds it."
generated_by: operator
proposed_on: 2026-10-25
priority: P2
estimate_h: 2
---

# Three host-only scripts name the kit and live in no repository

Three scripts are not in this repository: `sk-backup-copies` and `app-stacks-backup` on VM 105, and `model-audit-report` on serv1. All
three spell an old root and `free-llm` as literals. rig-ship does not know them, so no rename ever reached them. The owner's rule is that
everything installs through the repository's scripts.

Bring each into `devtools-stacks/` with a rig-ship table row, read the kit's path through rigconf, and retire the hand-placed copies.
