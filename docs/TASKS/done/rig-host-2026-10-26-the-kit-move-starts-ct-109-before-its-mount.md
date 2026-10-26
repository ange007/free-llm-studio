---
id: rig-host-2026-10-26-the-kit-move-starts-ct-109-before-its-mount
project: free-llm-studio
status: done
resolved_on: 2026-10-26
outcome: "rig-rename-kit starts the projects mount (named through rigconf, journaled with its undo) before pct start 109; the runbook has the popup limit and the CT 109 recovery"
source: operator
severity: major
depends_on: []
evidence:
  - "Phase B window, 2026-10-26 00:46-00:47: `rig-rename-kit move --apply` finished the app part (VM 105: pair re-added and proved, 5133 files), then the hv part ran `pct start 109` while rig-layout's quiesce still held `mnt-pve-projects.mount` masked on serv1. CT 109's start-pre waits for that mount (pve-container@109.service.d/10-wait-for-mega.conf), timed out after 90 s, and the window stopped with CT 109 down - panel, bridge and canvas off until the operator unmasked and started the mount and started the CT by hand."
  - "The window script's popups never showed: msg.exe answered 'Invalid parameter(s)' - its message was longer than msg accepts."
acceptance: "The kit's hv move starts CT 109 only after the projects mount is active (it unmasks and starts the mount unit itself, journaled with its undo, or it asks rig-layout's unquiesce for the hv part); a fixture test holds the order. Any window script's desktop popups stay under msg.exe's limit (a short line; the detail stays in the log), with a test or a dry call. The runbook says what to do if CT 109 does not come up."
generated_by: operator
proposed_on: 2026-10-26
priority: P2
estimate_h: 1
---

# The kit move starts CT 109 before its mount

The phase B move asked serv1 to start CT 109 while the quiesce still held the projects mount masked. The CT cannot start without that mount,
so the window stopped with the devtools host down. The core's rename window will reuse this tool, so the order is fixed before it runs.
