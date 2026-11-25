---
id: rig-host-2026-10-25-three-host-only-scripts-name-the-kit-and-live-in-no-repository
project: free-llm-studio
status: done
resolved_on: 2026-11-26
outcome: "sk-backup-copies and app-stacks-backup are devtools-stacks/app-host-scripts files and model-audit-report is a devtools-stacks/host-scripts file (adopted earlier), each with its service and timer; all six units and scripts are listed in rig-ship (app-host-scripts for the app host, host-scripts for serv1). The two app-host scripts read the kit through rigconf (the app host root plus KIT_DIR, as rig-ship does) and sk-backup-copies refuses to make a directory when the kit is not there; model-audit-report asks CT 109 for rigconf.py kit. The units and model-audit-report are byte-identical to the live files, so a ship rewrites only the two app-host scripts."
priority: P2
severity: minor
source: operator
estimate_h: 2
files: devtools-stacks/app-host-scripts/sk-backup-copies, devtools-stacks/app-host-scripts/app-stacks-backup, devtools-stacks/host-scripts/model-audit.timer, tests/test_host_only_scripts_are_shipped_2026_11_26.py
check: rig/slot-test <slot> tests/test_host_only_scripts_are_shipped_2026_11_26.py
evidence:
  - "Two backup scripts of the app host and the weekly model-audit script of the hypervisor were installed by hand and were in no repository; rig-ship did not know them, so a rename of the kit never reached them. All three spelled the old projects root and the kit by literal."
acceptance: "The three scripts live in devtools-stacks, are installed by rig-ship, and read the kit's path through rigconf. rig/rig-rename-kit check lists no literal for them."
---

# Three host-only scripts name the kit and live in no repository

The three scripts are now in devtools-stacks with their units, listed in rig-ship, and name the kit through rigconf. tests/test_host_only_scripts_are_shipped_2026_11_26.py holds the lists and the absence of a root or kit literal.
