# Owner access to the projects tree through the rig (design, 2026-10-11)

Status: design, not built, not yet reviewed. Host facts below were read on 2026-10-11 (read-only) on VM 105
(192.168.1.247) and host 109; code facts at this checkout. The owner's idea: reach the project directories through the
rig (SMB and/or SFTP) instead of MEGA sync / the WSL copy, and block writes to work in progress "rationally".

Verdict: **go, narrowed.** One Samba share served by VM 105 itself, owner-only, with Samba's own audit log as the
attribution of `person`. Static protection for room worktrees. **No blocking lock for the merge window at first**:
measure collisions, and add a lock only if they occur. SFTP and FUSE are rejected as the main path (section 4).

## 1. What is measured today

- **The owner's git is not the rig's git.** MEGA syncs files and excludes `.git` (`-dnG:.git`). The owner's WSL
  `vicus` has its last commit 5 weeks ago (13c6007) and 389 status lines; VM 105's `vicus` is at 5ec38b2 (6 h ago,
  a room's merge), 3 status lines. So every edit the owner makes reaches the rig as an uncommitted file in 105's
  main tree, carried by MEGA (root, `mega-cmd-server`), and nothing can tell it from a room's leftover.
- **`person` is never recorded.** On 109 `/root/.openhands-canvas/dirt-writes/` holds only `unknown-reported.json`
  (8 projects with unattributed changes: vicus, kontrl, libs/@foundation, libs/php-foundation, free-llm-core, three
  components). No `person.jsonl` and no `room-*.jsonl` exist: `rig-dirt mine` has never been used.
- **A third owner write route already exists:** `code-server` on 109 (PUID=0, `/mnt/mega` mounted rw, port 8443), with
  client connections in its log on the day of inspection. Its writes reach 105 through nfsd, exactly like a room's.
- **Topology.** The tree is ext4 on 105 (`/opt/data/cloud/mega/Domains`, `user_xattr,acl`, disk 86% full). 109 mounts
  it over NFSv3 `soft`; the export is `192.168.1.0/24(rw,no_root_squash)`. Room worktrees are one level up from the
  projects: `Domains/.worktrees/<cid>/<leaf>` (57 now), outside every MEGA sync pair (pairs are per project folder).
  The merge runs from the canvas container (`oh_post /bash/execute_bash_command`): built in a detached integration
  worktree, then `git merge --ff-only` into the main tree, after `record_writes(..., "tool")` names the write targets.
- **105 has no Samba, no auditd, no non-root user.** sshd allows root with a password. MEGA shows 3 open sync issues
  (two free-llm state files, `vicus/php-foundation` symlink). 14 267 files in vicus+kontrl outside node_modules/vendor/.git.

## 2. Where it runs: VM 105, on the host, not 109, not a container

| place | for | against |
|---|---|---|
| **105 host package** | the filesystem owner: local ext4, Samba's change-notify sees nfsd/MEGA writes, no extra hop; journald for the audit log | one more daemon on the app host |
| 105 container (samba image) | isolated | audit to docker logs, bind-mount uid quirks, one more image to update; no gain |
| 109 re-sharing `/mnt/mega` | next to the bridge | SMB on top of a `soft` NFS mount: change-notify blind to other writers, EIO on NFS hiccups, NFS-deadlock history ([nfs-hard-deadlock]); refused |

Rooms keep NFS from 109; nothing about the export changes for them. The owner never goes through 109.

## 3. Identity and attribution: the protocol is the identity

The share is the owner's only channel and only the owner can authenticate to it, so **every write Samba logs is the
owner's**. That avoids uid games: everything else that writes the tree (MEGA, nfsd for rooms and the merge, rig tools
over ssh) runs as root with no login identity that a kernel audit rule could separate from an owner ssh session
(rig tools also arrive as `root` over ssh, auid 0). Compared:

| mechanism | who it can name | cost | verdict |
|---|---|---|---|
| **Samba `vfs_full_audit`** (success ops: `openat` with write, `pwrite`, `renameat`, `unlinkat`, `mkdirat`, `fntimes`) to syslog | the SMB user, share-relative path | stock module, one tailer | **chosen** |
| inotify/fanotify watcher on 105 | a path; fanotify adds a pid | sees nfsd/MEGA writes too, cannot say who unless pid->process mapping | rejected as identity; fine as cross-check |
| auditd `-F dir=... -F perm=wa -F euid=<owner>` | a uid | needs a non-root owner uid + ACLs on a root:root tree that MEGA rewrites 0600 (mask kills named ACLs) | only if a non-root owner account is wanted (open question 3) |
| SFTP `internal-sftp -l INFO` in `Match User owner` | ssh user, absolute path | no Windows mapped drive without SSHFS-Win/WinFsp; same uid/ACL problem as auditd | secondary, not stage 1 |

Share settings that carry the design: `valid users = owner` (a Samba-only account, `smbpasswd`, no shell),
`force user = root`, `force group = root` (the tree is root-owned 644/757; writing as root matches what MEGA does
today, so the app containers' view does not change), `create mask = 0664`, `directory mask = 0775`,
`hosts allow = <owner's LAN IP(s)>`, `interfaces`/`bind interfaces only` to the LAN NIC, `server min protocol = SMB3`,
`smb encrypt = desired`, `wide links = no` (the share root is `Domains`, so `vicus/php-foundation`-style links that
stay inside it still resolve).

The tailer (`rig-owner-audit`, ~80 lines, systemd on 105): follows the `full_audit` journald stream by cursor, drops
`node_modules/`, `vendor/`, `.git/` internals and editor temp names, maps a share path to (`project`, `path`) with the
same `project_of` rule, and appends `kind=person, note="smb"` rows. **Where they go:** a new folder
`Domains/.rig/dirt-person/person-smb.jsonl` on 105 (local disk for the writer, `/mnt/mega/.rig/...` for 109; outside all
MEGA pairs). `dirtledger.rows()` gains one extra read folder (`DIRT_LEDGER_EXTRA`). The ledger's rule "one writing side
per file" holds: 105's tailer is the only writer of that file. Journald keeps the stream, so a tailer that was down
replays from its cursor; nothing is lost, it is late.

## 4. Locks: what is enforced, and how

| zone | rule | enforcement |
|---|---|---|
| `Domains/.worktrees/` (rooms' trees) | owner can read, never write | **static**: `veto files = /.worktrees/` in the rw share + a second share `rooms` (`read only = yes`) on the same path. No runtime state, nothing to go stale |
| a project's main tree during a rig merge (seconds) | **not blocked at first**; measured | see below |
| files an approved, unmerged branch changes | writable; owner told at once | early flag (section 5) |
| everything else | writable | none |

Why the merge window is not locked at stage 1: the merge is already built away from the main tree and the main tree
only sees `git merge --ff-only`. Git checks the worktree before writing and refuses on any owner-modified file it would
touch (that refusal is the existing `перетин з незакоміченим` path, now correctly attributed `person`). The residual
race is a save landing between git's check and its write of that file: sub-second, per merge, on the exact files the
merge writes. Stage 2 measures it from data we will already have (owner audit rows vs the merge's `tool` rows on the
same path within +-10 s). Enforcement is built only if that count is above zero. Options compared for that case:

| mechanism | cost | reliability | verdict |
|---|---|---|---|
| per-project share, `read only` flipped + `smbcontrol smbd reload-config` | trivial | unproven whether open SMB sessions honour it before reconnect: measure first | first candidate |
| POSIX ACL toggled on the merge's write targets (<~50 files) | small | impossible with `force user = root` (root ignores ACLs); needs a non-root share user | only with open question 3 |
| ACL/chmod over the whole tree | seconds-minutes on 14k+ files | a crash leaves a stale read-only tree | rejected |
| `chattr +i` | trivial | blocks the merge's own write too | rejected |
| FUSE passthrough enforcing rules + logging | a new daemon on every owner byte | a FUSE crash takes the owner's drive down; slow on `git status`/search | rejected now; reconsider only if rules grow beyond these three |

Any lock that is built carries an expiry (`until`, 120 s) in the published state; an expired lock is no lock. The rig
being down can then never leave the owner locked out.

## 5. One source of lock state

The state already lives in one place: the goal records on 109 (`run-snapshots/<cid>.goal.json`: `projects`, `branch`,
`review_ok`, `merged`, `merged_head`). The bridge publishes a derived snapshot, never a second truth:
`Domains/.rig/hot-files.json` = `{generated_at, ttl_s: 300, projects: {vicus: {"path": {"cid", "task", "why":
"approved-unmerged" | "merging"}}}}`, rewritten by an existing bridge sweep (file list = `git diff --name-only
base...branch` for each approved, unmerged branch; `merging` entries added at `record_writes(..., "tool")` and removed
after ff-only). The 105 tailer reads it on each owner write; a match raises one notice per (cid, path) through
`rig-notify` into the room's topic ("you edited X; room Y's approved branch also changes it - its merge will stop on
this file"), and the room card shows it. A snapshot older than `ttl_s` is ignored: no flags, never a block.

## 6. MEGA, the WSL copy, NFS, code-server

- **The owner stops editing projects through MEGA/WSL.** Two live editing routes into the same tree is what makes
  attribution impossible and what spreads truncation both ways ([crash-truncation-recovery]). After stage 3 the
  project pairs on 105 switch from two-way `mega-sync` to one-way `mega-backup` (versioned offsite copy stays; nothing
  comes down any more, which also ends the 0600-download problem). The WSL `Domains` copy is archived, not deleted.
- **free-llm itself is different**: its working git is the WSL copy (pushes to `/srv/git/free-rig.git`); 105's
  `free-llm` is a stale carried copy (last commit 3 weeks ago, 647 status lines). This design covers the project
  trees rooms work in; whether free-llm moves too is open question 5.
- **NFS to 109 is unchanged.** Separately (own task): narrow the export from `192.168.1.0/24` to 109's address - a LAN
  host can mount the tree as root today, which makes any Samba ACL moot.
- **code-server on 109** is a rw route the ledger cannot see. Either retire it once the share works, or bind
  `/mnt/mega` read-only into it. Leaving it rw keeps an `unknown` class alive.
- **Cross-protocol caching**: Windows leases cache file data; a merge writing through nfsd does not break an SMB
  lease, so the owner could read a stale file. The projects share sets `oplocks = no`, `smb2 leases = no`; stage 1
  measures what that costs.

## 7. Windows client experience

Mapped drive `P:` = `\\192.168.1.247\projects`; Explorer, VS Code, any editor. Known limits, each measured in stage 1:
- **Git runs on 105, never from Windows over the share** (CRLF/autocrlf churn, index stat thrash with the rig's Linux
  git, `core.fileMode`). VS Code's git integration is turned off for `P:` (`git.enabled: false` in that workspace);
  commits through an ssh terminal to 105 or a VS Code Remote-SSH window.
- Executable bits: VS Code saves in place (mode kept); an editor that saves by rename creates a new file with
  `create mask` and drops `+x` (183 executable files in vicus alone). Measure with `git diff --summary | grep mode`.
- Search over SMB is slower than local; `search.exclude` for node_modules/vendor. Measure a full-text search.
- `npm install` from Windows over the share is out (same junction/symlink problem as WSL); builds run on 105/109.
- Claude Code sessions the owner runs today in WSL would work on `P:` too (slower greps) or over ssh on 105.

## 8. Failure modes

| failure | effect | answer |
|---|---|---|
| 109 / bridge down | share unaffected; `hot-files.json` goes stale | stale snapshot ignored after 300 s; attribution keeps landing on 105 |
| tailer down | writes not yet attributed -> `unknown` -> merge waits (safe) | systemd restart; replays journald from cursor |
| a lock left behind | none possible at stage 1-2; later only with `until` | expiry, no persistent lock |
| **105 down** | owner cannot edit at all (today the WSL copy keeps working offline) | a real regression; MEGA backup remains for recovery; open question 1 |
| owner LAN IP changes | share refuses | `hosts allow` by subnet + password as the fallback |
| disk full on 105 (86% now) | audit + journald growth | `SystemMaxUse`, audit only success write ops |

## 9. What it replaces

`rig-dirt mine` (never used; kept as a manual override, then deleted at stage 4 if still unused); the MEGA two-way
loop as the owner's editing route; the owner's stale local git; code-server's unattributed rw route; most of
`unknown-reported.json` (what remains is ssh-terminal edits by the owner, which still read `unknown` and wait - safe).

## 10. Staged rollout

0. **Baseline (read-only, now).** Per project: unknown-dirt files per week from `unknown-reported.json`; merges/day;
   code-server sessions/week.
1. **One project, one share** (a low-traffic one, e.g. `auctia`): Samba + full_audit + tailer + extra ledger folder +
   `.worktrees` veto. Accept when, over 3 days: every owner save appears as `person` within 10 s (compare against
   file mtimes), zero `person` rows for MEGA/nfsd writes, zero `+x` loss, save latency and full-text search time noted.
2. **All room projects + hot-files.json + early flag.** Accept when a deliberate test edit of an approved branch's file
   raises exactly one notice in that room's topic, and when 2 weeks of data give the count of owner writes inside a
   merge window. Count 0 -> no lock is built.
3. **Switch the owner over.** MEGA project pairs to `mega-backup`, WSL copy archived, code-server retired or read-only,
   NFS export narrowed. Accept when `unknown` dirt drops to ssh-terminal edits only for 2 weeks.
4. **Only if stage 2 counted collisions:** the cheapest lock from section 4 that measures as honoured by open sessions.

## 11. Risks

- `force user = root` makes the share as powerful as root on the tree (it already is via NFS `no_root_squash` to the
  whole /24). Mitigated by owner-only auth, `hosts allow`, SMB3 + encryption; the real hole is the NFS export.
- full_audit volume during big operations (unzip, mass rename): tailer filters and rate-limits; journald capped.
- The ledger's `rows()` reading two folders is a small change in a level-0 module everything reads; it needs its own
  test (a person row in the extra folder wins over an older room row).
- Moving the owner off the local copy removes offline work and the local Claude Code workflow habits; this is the
  owner's call, not a technical one.

## 12. Open questions for the owner

1. Is losing offline editing (when 105 or the LAN is down) acceptable, given MEGA stays as a one-way backup?
2. Which Windows client: mapped drive + local VS Code (git via ssh), or VS Code Remote-SSH to 105 (git native, but
   writes then need the auditd/non-root-account route of section 3)?
3. Do you want a non-root `owner` account on 105 (enables per-file ACL locks and auditd attribution; costs an ACL pass
   and the MEGA 0600 issue), or is the Samba-only identity enough?
4. Retire code-server on 109, or keep it read-only?
5. Does free-llm (the rig repo itself, whose real git is in WSL) move to the share too, or stay in WSL?
