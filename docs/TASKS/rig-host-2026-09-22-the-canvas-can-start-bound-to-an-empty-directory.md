---
id: rig-host-2026-09-22-the-canvas-can-start-bound-to-an-empty-directory
project: free-llm-studio
source: measurement
severity: critical
depends_on: []
evidence:
  - "After LXC 109 rebooted on 2026-09-21 at ~23:44 (following the VM 105 NFS deadlock), `/proc/mounts`
    on 109 carried **two** mounts stacked on the same point, in this order:
    `/dev/mapper/pve-root /mnt/mega ext4 rw` and then
    `192.168.1.247:/opt/data/cloud/mega/Domains /mnt/mega nfs4 rw,...,soft,fatal_neterrors=none`.
    The host therefore saw the real tree (`ls /mnt/mega` listed @foundation, auctia, components, ...),
    because the NFS was on top."
  - "`agent-canvas` started **before** the NFS was mounted, so Docker resolved its
    `${WORKSPACE_ROOT}:/workspace` bind against the empty local directory that was the top mount at
    that moment, and stayed pinned to it. Measured inside the container:
    `ls /workspace` showed only what pve-root held, `ls -ld /workspace/.worktrees` answered
    `No such file or directory`, and `/proc/mounts` in the container read
    `/dev/mapper/pve-root /workspace ext4` - the hypervisor's own root disk, not the shared tree."
  - "The visible symptom was every per-conversation event route answering 500. The traceback names the
    real cause: `event_service.py:1010 start` calls `Path.mkdir(parents=True)` on the room's working
    dir, walks up `/workspace/.worktrees/<uuid>/pie-js` -> `/workspace/.worktrees/<uuid>` ->
    `/workspace/.worktrees`, and fails there with `PermissionError: [Errno 13]`, because the container
    runs as uid 10001 and that path is on a directory it does not own."
  - "This was **misdiagnosed as a deleted worktree** while it was happening. The worktree was never
    deleted: `ls -ld /mnt/mega/.worktrees/902c23b8-.../pie-js` on the host answered normally
    throughout. Host and container simply disagreed about what `/workspace` was."
  - "Recreating the container once the NFS was on top fixed it completely:
    `docker compose up -d --force-recreate agent-canvas`, after which `ls /workspace` listed the real
    projects, `/workspace/.worktrees` existed, and `events/count` went from **500 to 200**."
acceptance: "LXC 109 is rebooted deliberately while VM 105 is slow to answer, and `agent-canvas` either
  refuses to start or starts bound to the real tree - proven by `ls /workspace` inside the container
  naming real projects, not by inspecting unit ordering."
generated_by: measurement
proposed_on: 2026-09-22
priority: P0
estimate_h: 1
triage: "10-19 CT 109 restart was clean but not a race (mount up since 09-27); acting half written 2026-10-19 on fix/canvas-empty-workspace: canvas-workspace-guard (recreates on a filesystem mismatch), docker.service wait drop-in, rig-ship rows, tests; open: ship + enable the timer, and the race drill (owner consent)"
---

# The canvas can start bound to an empty directory, and nothing notices

A bind mount is resolved once, when the container starts. If the NFS tree is not mounted at that
instant, Docker binds whatever is at that path instead - here, an empty local directory - and the
container keeps that view for its whole life, even after the real tree appears on top.

Every room created in that state would have worked in an empty `/workspace` on the hypervisor's local
disk: no projects, no worktrees, and writes landing somewhere no one would think to look. **The
dispatcher was armed while this was true.** It was stopped again as soon as the mount was measured,
but only because someone was looking.

## Why it is critical rather than major

The failure is silent and it inverts a safety property. The rig's whole isolation story is "a room
edits its own worktree under the shared tree"; a room in this state edits a lookalike directory that
is not the shared tree at all. Nothing in the room, the bridge or the panel can tell - they all ask
the container, and the container answers confidently about the wrong filesystem.

The 500s that exposed it were luck. They came from an *existing* room whose worktree the container
could no longer see. A fresh room would have created its worktree happily in the empty directory and
reported success.

## The fix has two halves

**Ordering.** Docker must not start the stack until `/mnt/mega` is the NFS. A systemd dependency on
the mount unit is the blunt version; it has to survive the case this incident actually produced,
where the mount point is *occupied by something else* rather than missing, so "the path exists" is
not a sufficient test.

**A guard that checks content, not existence.** The shared tree has a known marker - `/mnt/mega/.keepme`
exists, and so do the project directories. A check that `/workspace` contains the projects, run at
container start and refusing to serve if it does not, turns a silent wrong-filesystem into a loud
failure to start. This rig already has the notion of an empty-mountpoint guard from the 2026-08-26
incident (`nfs-hard-deadlock`); this is the same guard one layer up, for the container rather than
the host.

Also worth removing: the phantom `/dev/mapper/pve-root /mnt/mega ext4` mount underneath the NFS. It is
shadowed and harmless while the NFS is on top, and it is exactly what the bind resolved to when the
NFS was not.

## Status, 2026-09-27: both halves of the fix are live; the acceptance test itself is still outstanding

Applied and verified without disturbing the running canvas or any of its 17 rooms:

- **Ordering.** `pve-container@109.service.d/10-wait-for-mega.conf` (scoped to instance 109 only -
  the generic `pve-container@.service` template every other guest uses is untouched) adds
  `Requires=`/`After=mnt-pve-mega\x2ddomains.mount`. Verified with `systemctl show pve-container@109.
  service -p Requires -p After` after `daemon-reload`; `pve-container@109.service` stayed `active`
  throughout - this only changes what happens on the *next* start of 109 (a real reboot, or a manual
  `pct start 109`/`systemctl restart`), which by definition could not be exercised without one.
- **Content guard.** `devtools-stacks/agent-canvas/compose.yaml` gained a `healthcheck:` testing
  `/workspace/.keepme` (the marker this file names, present only on the real NFS-backed tree). Applied
  by recreating `agent-canvas` after confirming 0 rooms `running` via `/api/dash/rooms` immediately
  before - `docker inspect` now reports `health=healthy`, both cipher-shim log lines from
  `ROLLBACK-20260912-2200.md`'s own post-upgrade checklist are present, and all 17 rooms were still
  listed afterward. This makes a bad bind *loud* (`unhealthy`, monitorable); it does not - cannot -
  undo one already made, which is the whole reason the ordering half above exists too.

**Not done, and not attempted without asking first:** deliberately rebooting LXC 109 while VM 105 is
made to answer slowly, which is what the acceptance line above actually asks for and explicitly does
not accept "inspecting unit ordering" as a substitute. Stopping or destabilising a guest on purpose is
listed as an owner-consent action in `rig-change`, and this pass did not have that consent for 105 or
109. Left in `proposed/`, not moved to `done/` - the two mitigations reduce the chance and the
silence of the failure, but the file's own bar is not yet met.

## Status, 2026-10-19: the 10-19 restart was clean, the acting half is written (ship pending), the race drill is still not run

**What the 2026-10-19 CT 109 stop/start showed (read-only).** Hypervisor journal: `pve-container@109` stopped 01:44:55,
started 01:45:24 (EEST). `mnt-pve-mega\x2ddomains.mount` had been mounted since 2026-09-27 01:15 and was never touched, so
the host's `ExecStartPre` wait returned at once and nothing raced. Inside 109 (boot 22:45:24 UTC): dockerd 22:45:27, the
containers 22:45:30, `/mnt/mega` already the NFS (`192.168.1.247:/opt/data/cloud/mega/Domains`, nfs). The running
`agent-canvas` (StartedAt 2026-10-19 08:43 UTC, RestartCount 0) has `/workspace` and `/projects` bound from `/mnt/mega`,
`/proc/mounts` in the container shows the same NFS for `/workspace`, `.keepme` and `.worktrees` are there, health `healthy`
with a 0 streak. So the start was clean - and it was the easy case: the mount existed before 109 started, so it proves the
normal path only, not the race this task is about.

**What was open.** The ordering half exists (host drop-in, deployed and identical to the repo, md5 1d5f2ace...), and so does
the healthcheck, but (a) it waits 300 s and then starts anyway, and when it does start with the tree absent the canvas
stays bound to the empty directory forever: `restart: unless-stopped` does not act on `unhealthy`, and nothing recreated it
once the tree came back; (b) nothing inside 109 held dockerd for the tree; (c) no test file, and neither drop-in had a
`rig-ship` row (a ship would have refused it as an unknown file).

**What this change adds.** `devtools-stacks/host-scripts/canvas-workspace-guard` + `.service`/`.timer` (2-min timer):
recreates the canvas when the filesystem under its `/workspace` differs from the host's root filesystem (after two
passes, once an hour at most, never when the host root is itself unpopulated), notifies, resumes rooms;
`devtools-stacks/systemd/docker.service.d/10-wait-for-mega.conf` (dockerd waits up to 300 s for the marker); `rig-ship`
rows for the script, its units and both drop-ins; `tests/test_canvas_workspace_guard.py` (real incident mount lines, the
decision table, two-pass recreate / failed recreate / `--check`, both drop-ins' shell run against a fixture tree). Live,
read-only: `canvas-workspace-guard --check` on 109 answers `ok` for the running canvas.

**Still not proven.** The acceptance's drill - 109 started while the tree is genuinely absent - has not been run: it needs
a deliberate unmount or a stopped VM 105, an owner-consent action. After the ship, the cheapest honest drill is the owner's
call; until then the race path is covered by fixtures only.

## Audit 2026-10-26 (PARTLY)

Mechanism installed and survived a real reboot: agent-canvas has a healthcheck on /workspace/.keepme (compose.yaml:27) and CT 109's docker.service drop-in 10-wait-for-mega.conf waits up to 300 s for the marker, then starts anyway (a Wants-style rule, so CT 109 is never held down by 105). CT 109 booted 2026-10-25 22:56; 2026-10-26 `docker exec agent-canvas ls /workspace` lists the real projects and the container is (healthy). Remains: the deliberate reboot with VM 105 slow that the acceptance names; owner-scheduled, risk of an outage, so it stays last.
