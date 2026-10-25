---
id: rig-host-2026-10-25-a-megacmd-server-runs-outside-its-unit
project: free-llm
source: operator
severity: major
status: done
resolved_on: 2026-10-25
outcome: "mega-quit on VM 105 at 17:22 UTC: the unit took over (MainPID 1774625 = the only mega-cmd-server), ten pairs Running; rig-layout check asks MEGAcmd only while the unit runs alone (mega_server, shared with rig-rename-kit), test added"
depends_on: []
evidence:
  - "VM 105, read 2026-10-25 16:22 UTC: `ps` shows pid 1418950 `mega-cmd-server --do-not-log-to-stdout`. Its ppid is 1 and it started Sun Oct 25 14:54:53 2026. That is a server a `mega-*` client spawned by itself, outside systemd."
  - "journalctl -u mega-cmd.service: 14:54:15 Stopped (rig-layout quiesce). 14:55:17 Started. Then every 10-15 s: 'Another instance of MEGAcmd Server is running', status=254, 'Scheduled restart job'. `systemctl show -p NRestarts` = 345 at 16:22."
  - "So the ten sync pairs have run since 14:54 in a process with no restart policy and without the unit's drop-in /etc/systemd/system/mega-cmd.service.d/10-rig-root.conf (RequiresMountsFor: MEGAcmd never starts against an empty alias directory)."
  - "Likely cause: rig/rig-layout `check` (app part) calls `mega-sync` whatever the unit's state is (rig/rig-layout:462). A MEGAcmd client spawns a server when none answers. Any `mega-*` command typed during the quiesce does the same."
  - "Second trap, 2026-10-25: MEGAcmd 2.5.2 PAUSED the sync aF3o_ZsVew4 when it was named together with --output-cols (`mega-sync --output-cols=... aF3o_ZsVew4` printed 'Sync paused'). It was re-enabled at once (`mega-sync -e`): Running/Synced, 5048 files, 338 dirs, no transfers."
acceptance: "On VM 105 `pgrep -x mega-cmd-server` equals the unit's MainPID, the unit is active with NRestarts no longer rising, and the ten pairs are Running. rig/rig-layout calls no `mega-*` command unless mega-cmd.service is active and no other server runs (the guard rig/rig-rename-kit's mega_state uses), and it never names a sync in a listing. A test holds both."
generated_by: operator
proposed_on: 2026-10-25
priority: P1
estimate_h: 1
---

# A MEGAcmd server runs outside its unit since the phase A window

The quiesce stopped `mega-cmd.service` at 14:54:15. At 14:54:53 a `mega-*` client call found no server and started one itself, outside
systemd. At 14:55:17 the unquiesce started the unit. It cannot take the lock, and it has restarted every 10-15 s since. The stray server
runs the pairs without the unit's restart policy and without its `RequiresMountsFor` drop-in.

Repair, on VM 105: run `mega-quit`. That stops the server the client talks to, the stray one. The unit's `Restart=always` starts its own
within 10 s. Check that `pgrep -x mega-cmd-server` equals `systemctl show -p MainPID --value mega-cmd.service`, and that `mega-sync` (the
whole list) shows the ten pairs Running.

The fix in rig-layout: its `check` asks MEGAcmd only when the unit is active and no other server runs (the same three reads as
`rig/rig-rename-kit`'s `mega_state`). It lists all syncs and never names one: naming one together with `--output-cols` pauses it.
`rig/rig-rename-kit` refuses its move while a stray server runs. Phase B is blocked on this repair.
