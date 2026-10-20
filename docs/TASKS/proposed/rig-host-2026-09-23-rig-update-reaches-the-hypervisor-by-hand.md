---
id: rig-host-2026-09-23-rig-update-reaches-the-hypervisor-by-hand
project: free-llm
source: measurement
severity: minor
evidence:
  - "rig-update (devtools-stacks/host-scripts/rig-update) and rig-update-status.{service,timer} were
    installed on serv1 on 2026-09-23 by `rig/.rig-update.py`, copied over by scp from a workstation.
    rig-hv-pull's MANIFEST lists only litellm-usage-push, so the next fix to rig-update that lands on
    main will not reach the hypervisor. rig-hv-pull's docstring describes exactly this: 2026-09-15,
    CONTRACT_VERSION was bumped and stayed undeployed for the same reason."
  - "The live rig-hv-pull on serv1 carries `.bak-rig-portability-five-scripts`, so its manifest may
    already differ from the repository's copy. Read both before adding a line."
acceptance: "rig-hv-pull's MANIFEST in the repo and on serv1 names devtools-stacks/host-scripts/rig-update ->
  /usr/local/bin/rig-update (0755, python), plus the two unit files if rig-hv-pull can carry units. A
  change to rig-update on main shows up on serv1 within one rig-hv-pull timer period, proven by
  `md5sum /usr/local/bin/rig-update` against `git show main:devtools-stacks/host-scripts/rig-update | md5sum`."
generated_by: measurement
proposed_on: 2026-09-23
priority: P2
estimate_h: 1
triage: "rig-hv-pull MANIFEST (live and repo) holds only litellm-usage-push (2026-10-13)"
---

# rig-update reaches the hypervisor by hand

rig-update is one line in rig-hv-pull's manifest away from updating itself the way litellm-usage-push
does. It was not added in the same pass because that meant editing and reinstalling rig-hv-pull on the
hypervisor too. That is a second live change, and its current live state was not read.
