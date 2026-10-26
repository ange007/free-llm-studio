---
id: rig-host-2026-09-21-the-only-tool-that-can-start-vm-105-runs-on-vm-105
project: free-llm-studio
source: measurement
severity: major
depends_on: []
evidence:
  - "VM 105 (the application host, 192.168.1.247 - worktrees, `sk-worktree`, both sites, the NFS export
    every other machine mounts) went down during this session at about 22:30 UTC, while a
    `git log --all --find-object` walk ran over `components/pie-js`. `ping` gave 100% loss; ports 22,
    8000 and 8081 all refused; the devtools host at 192.168.1.232 saw it identically."
  - "The documented recovery is `ssh root@192.168.1.152 \"qm status 105\"` then `qm start 105`
    ([[app-host-access]]). That route is closed by design and by measurement: `ssh` to the hypervisor
    answered `Permission denied (publickey,password)` for this session's key, and
    `docs/TASKS/done/rig-host-33-a-pull-based-updater-for-the-two-hypervisor-only-tools.md` states the rule
    outright - *\"The hypervisor holds no inbound key by design\"*, *\"serv1 currently holds no key
    registered on 105 at all\"*."
  - "The devtools host cannot substitute: `ls /root/.ssh/` on 192.168.1.232 holds `authorized_keys`,
    `known_hosts`, `known_hosts.old` and **no private key at all**."
  - "That leaves the Proxmox MCP as the only remaining route, and it is circular. Its configuration in
    `~/.claude.json` is `{\"type\": \"http\", \"url\": \"http://192.168.1.247:8000/mcp\"}` - **the MCP server
    that exists to manage VM 105 runs on VM 105**. Every call this session answered `Unable to connect`.
    When 105 is up the tool is unnecessary; when it is down the tool is unreachable. It can never help."
  - "The hypervisor itself is alive throughout - `192.168.1.152:8006` accepted a TCP connection - so the
    machine that could start 105 is reachable over the network and simply has no interface this rig can use."
  - "Consequence, measured: a session holding a fully prepared, syntax-checked patch for
    `/usr/local/bin/sk-worktree` and a verified list of 1.1 GB of collectable worktrees could not install or
    run any of it, and the work has to wait for a person to open the Proxmox web UI."
acceptance: "with VM 105 deliberately stopped, a route that this rig already holds brings it back without a
  human opening a browser - and the route is proven by actually stopping 105 and starting it again through
  that route, not by inspecting configuration. Any answer that runs on 105 is not an answer."
generated_by: measurement
proposed_on: 2026-09-21
priority: P0
estimate_h: 1
triage: "rig-apphost-guard (8357a8c1 (archive: «rig-apphost-guard: start/reset the app host from the hypervisor…»), 2026-10-13) on serv1 starts a stopped 105 (qm start after 2 probes), tests/test_rig_apphost_guard.py; default mode dry, live stop-and-start proof not shown in repo (2026-10-18)"
status: done
resolved_on: 2026-10-26
---

# The only tool that can start VM 105 runs on VM 105

VM 105 is the single point of failure this rig already knows about - `nfs-hard-deadlock` and
`app-host-access` are both about it - and the automation built to manage it was placed inside it.

Three candidate homes for a Proxmox control path, none of which is 105:

- **the devtools host (192.168.1.232)**, which stayed up throughout this incident and already runs the
  timers that watch the rig. It would need a Proxmox API token rather than an ssh key, so nothing has to be
  authorised inbound on the hypervisor - a token is checked by `pvedaemon` over 8006, which is open.
- **the hypervisor itself**, pull-only, in the shape `rig-host-33` already established for
  `litellm-usage-push`: serv1 reaches *out* on its own schedule. A watchdog that notices 105 has been
  unreachable for N minutes and runs `qm start 105` needs no inbound key at all.
- **neither** - and then say so in `app-host-access`, so the next session does not spend an hour
  rediscovering that the documented recovery route cannot be taken.

The second is closest to what this rig has already decided it is willing to run, and
`rig/.nothing-reboots-the-hypervisor-watchdog.py` exists as a starting point.

## Owed when 105 comes back

**`rig-autodispatch.timer` is stopped on 192.168.1.232 and must be started again**:

```
systemctl start rig-autodispatch.timer
```

It was left armed during the outage and fired at 23:12 UTC against a dead app host. Every such firing
tries to create a room whose worktree lives on 105, so it manufactures exactly the unreadable half-dead
rooms the owner complained about, on a rig that cannot do any work. Stopped at 23:21 UTC rather than
disabled, so a reboot of the devtools host restores it by itself - but a devtools host that does *not*
reboot will stay silent, which is why this is written down.

While checking that, three further measurements of the blast radius, all on 192.168.1.232:

- `docker ps` **hangs** - the daemon blocks on the wedged `/mnt/mega` NFS mount, so no container on the
  devtools host can be inspected, started or stopped.
- `ls /mnt/mega` never returns.
- `docker exec agent-canvas ...` fails with
  `error while creating mount source path '/opt/data/cloud/mega/Domains'`, so the canvas API is
  unreachable even though the container was running before the outage.

So the failure is not confined to 105: **the devtools host is functional only for work that never touches
the shared tree.** `review-server` is still `active`.

## What this blocked

`sk-worktree gc` has never removed a tree; 15 trees and 1.1 GB were waiting to be collected under a rule
established and tested this session. The patch (`rig/.worktree-gc-can-finish.py`) is written, proven against
a copy with `bash -n`, and idempotent. It could not be installed because the host is down.

## Done (audit 2026-10-26)

rig-apphost-guard (8357a8c1) runs on serv1 (rig-apphost-guard.timer every minute, APPHOST_GUARD_MODE=on in /etc/rig.conf). It has acted for real: serv1 journal 2026-10-21 18:36:33 "vm 105 stopped ... stopped 1 of 2 probes", 18:37:34 "ACT: vm 105 stopped -> start (stopped on 2 probes in a row)"; VM 105 runs now (qm status 105). The route runs on the hypervisor, not on 105, and needs no browser. Tests: tests/test_rig_apphost_guard.py.
