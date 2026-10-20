---
id: free-llm-self-repair-01-a-sandbox-that-is-not-the-owners-tree
project: free-llm
source: owner-request
severity: critical
depends_on: []
evidence:
  - "`/workspace/free-llm` inside `agent-canvas` is not a repository:
    `git -C /workspace/free-llm rev-parse --abbrev-ref HEAD` -> `fatal: not a git repository (or any parent
    up to mount point /). Stopping at filesystem boundary (GIT_DISCOVERY_ACROSS_FILESYSTEM not set).`
    `ls -a /workspace/free-llm | head` shows `.debris .github .gitignore .megaignore .openhands` and no
    `.git`. Meanwhile `ls -d /workspace/*/.git /workspace/*/*/.git` returns twelve entries - `kontrl`,
    `vicus`, `libs/@foundation`, `libs/php-foundation`, `components/{pie-js,poster-gen,vue-block-builder,vue-edit-form-inputs,vue-image-crop,JQueryFormStyler-Modern,jQuery.myData}`
    and `free-llm-public`. free-llm is the one project on this rig whose canvas-visible copy has no history
    at all."
  - "That copy is writable and it is the owner's: `docker inspect agent-canvas` shows `/mnt/mega ->
    /workspace` and `/mnt/mega -> /projects`, both `.RW` true, and `/mnt/mega` is the MEGA mirror that syncs
    with the owner's own `Domains/free-llm` checkout. An agent edit there is not isolated from anything - it
    is on the owner's machine, and there is no `git checkout -- .` available to undo it."
  - "A clean provisioning source already exists and is current: `/srv/git/free-rig.git` on the app host
    (192.168.1.247), a bare mirror whose `symbolic-ref HEAD` is `refs/heads/main` and whose tip is
    `4056acc` (archive) - identical to the working tree's HEAD. `/srv/git` also holds `free-llm.git`, `kontrl.git`,
    `vicus.git`, `php-foundation.git`, `pie-js.git`, `vue-block-builder.git`. No MEGA, no shared checkout,
    no `.git` masking."
  - "The `pct create` recipe this rig actually uses for throwaway hosts is recorded twice and was exercised
    twice tonight - `docs/TASKS/rig-repo-05-core-and-canvas.md:183` (LXC 110) and
    `docs/TASKS/done/rig-host-01-fresh-install-buildx-floor.md` (LXCs 120 and 121, both destroyed, `pct
    list` confirmed back to 101-104,106,108,109):
    `pct create <id> local:vztmpl/debian-13-standard_13.1-2_amd64.tar.zst --hostname <name> --cores 4
    --memory 6144 --swap 2048 --rootfs local-lvm:40 --net0 name=eth0,bridge=vmbr0,ip=dhcp --features
    nesting=1,keyctl=1 --unprivileged 1 --start 1`."
  - "The provisioning tooling is already running and reachable: `/opt/stacks/proxmox-mcp-http` on the app
    host (`ghcr.io/rekklesna/proxmoxmcp-plus`, `PROXMOX_MCP_MODE: mcp-http`), which exposes container
    create/start/stop/delete and `execute_container_command` as MCP tools. Nothing new has to be written to
    make or destroy a container."
  - "`pct list` on the hypervisor, 2026-09-12: `101 runtipi, 102 autobrr (stopped), 103 mediamanager
    (stopped), 104 openwebui, 106 pihole, 108 ironclaw, 109 devtools`. 105 is the app-host VM. Everything at
    or above 110 is currently free, and tonight's throwaways used 110/113/120/121."
acceptance: "a room dispatched against `free-llm` gets a container of its own, created from the recipe
  above, holding a clone of `/srv/git/free-rig.git` on a branch named by this rig's own convention, and
  **cannot reach** `/workspace/free-llm` or `/projects/free-llm` at all; the container is destroyed when the
  room ends, when it is abandoned, or when its lifetime cap expires, proven by `pct list` returning to its
  pre-dispatch set; and no live-host credential of any kind is present inside it, proven by an explicit
  check rather than by the absence of a copy step."
generated_by: owner-request
proposed_on: 2026-09-12
owner_decision: "2026-09-28: deferred with self-repair-00"
---

# A free-llm room must not work where every other room works

`rig-canvas-19` established that a canvas room, given a worktree that is not a worktree, falls back to
editing the shared checkout - and that this is not a theoretical failure but the measured behaviour of
seven rooms across four projects. For the application projects, the fix is the one already in flight:
native `worktree: true` plus `rig-canvas-25`'s branch rename, which give a room a real, isolated tree
inside a real repository.

**That fix cannot reach free-llm, because free-llm has no repository on that side to make a worktree in.**
It is not that the mechanism is broken for free-llm; it is that there is nothing for the mechanism to
operate on. `git worktree add` needs a `.git`, and `ls -a /workspace/free-llm` has none.

So the question "should free-llm self-repair wait for Phase 4 of the native-canvas migration?" has a
different answer than expected: **no, because Phase 4 does not help here.** Phase 4 lands real per-room
worktrees for projects that are repositories in `/workspace`. free-llm is not one, and making it one would
mean putting a `.git` into the MEGA-synced tree - which is a decision with its own consequences (sync
volume, the crash-truncation failure mode this rig has already hit, `.git` object files being written by
two machines) and is not obviously the right one. This proposal takes the other road: free-llm work does
not happen in `/workspace` at all.

## What is proposed

### 1. A per-room container, created at dispatch

Reusing what exists rather than writing a provisioner: the Proxmox MCP already running at
`/opt/stacks/proxmox-mcp-http` on the app host has container create/start/delete and
`execute_container_command`. The recipe is this rig's own, unchanged from the one that built 110, 120 and
121:

```
pct create <id> local:vztmpl/debian-13-standard_13.1-2_amd64.tar.zst \
  --hostname rigfix-<cid8> --cores 4 --memory 6144 --swap 2048 --rootfs local-lvm:40 \
  --net0 name=eth0,bridge=vmbr0,ip=dhcp --features nesting=1,keyctl=1 --unprivileged 1 --start 1
```

with three deliberate differences from tonight's manual runs:

* **a reserved VMID band**, proposed `150-159`, and a hard refusal to create or destroy anything outside
  it. The destroy path is the dangerous half: a reaper that can be handed a wrong id is a reaper that can
  delete 104. The band is the guard, checked on both create and destroy.
* **no `mp0` mount of `/mnt/pve/mega-domains`.** `rig-host-01`'s LXCs had `mp0 ... mp=/mnt/mega` because
  that pass was testing the provisioning scripts against the real mirror. A self-repair sandbox must not
  have it, for the same reason the room must not reach `/workspace/free-llm`.
* **`nesting=1` kept, because the work needs Docker.** `bootstrap.sh` and `oh-provision` build stacks; a
  sandbox that cannot run Docker cannot exercise the class of task this is scoped to.

### 2. The workpiece is a clone, once, then cut loose - no remote for the room's lifetime

```
git clone ssh://root@192.168.1.247/srv/git/free-rig.git /root/free-llm
git -C /root/free-llm checkout -b task/free-llm-<slug>-<cid8> origin/main
git -C /root/free-llm remote remove origin
```

The clone is what solves the problem a bare `git init` would not: seeding the sandbox from `/srv/git`'s real,
clean history instead of from `/workspace/free-llm`'s live state, which - per `rig-model-21` and every patch
script committed tonight - already carries an uncommitted backlog across roughly thirty files that no agent
has reconciled. An `init` taken from that tree bakes the backlog in as if it were the starting point; a clone
from the mirror does not.

But the clone is a one-time seed, not a standing connection. **The `remote remove` immediately after
checkout is the point, not a cleanup step**: for the room's entire lifetime there is no `origin` configured
at all, so `worktree: true` and every git operation the room performs - branch, commit, diff, `git worktree
add` for the native mechanism to use - work against a fully local repository with no address to push to,
fetch from, or leak into. This is stricter than a read-only credential, because there is nothing to
misconfigure: a room cannot push to the mirror by mistake or by a compromised key, because the command that
would do it has no destination. Section 3's "must not push" row is satisfied structurally by this, not by a
permission the room's key happens to lack.

`main`, not `master`. This matters beyond taste: `rig-canvas-24` records that
`branch_load`/`branch_summary`/`diff_is_docs_only` hardcode `master`, which is why every `components/pie-js`
room reads as "unknown" rather than as a number. `/srv/git/free-rig.git`'s `symbolic-ref HEAD` is
`refs/heads/main`, so free-llm rooms would land in exactly the pie-js hole unless `rig-canvas-24` is fixed
first. That dependency is stated in `-03`, where the gate lives.

The branch name follows the convention `rig-canvas-25` just established for native worktrees
(`task/<project>-<slug>-<id8>`), so a free-llm branch looks like every other branch a human reviews.

### 3. The room reaches the container, and nothing else

A per-room SSH key, minted at dispatch and revoked at teardown - the same discipline `room_keys.py` already
applies to gateway keys, and for the same reason it gives there: attributable, individually revocable,
and its disappearance does not touch anything else. Unlike `sk-run`'s key this one is **not** a forced
command: inside a throwaway that will be deleted, the room needs an ordinary shell. The containment is the
container, not the command filter.

What the room must not be able to reach, and how:

| must not reach | why | how |
|---|---|---|
| `/workspace/free-llm`, `/projects/free-llm` | the owner's MEGA tree, writable, no `.git` | the mount is scoped or removed for this room; not an instruction in the brief |
| `/etc/litellm/.env` on 104 | the gateway master key; standing rule, `room_keys.py` docstring | no route to 104 from the sandbox |
| `/opt/stacks/*/.env` on 109 | stack secrets | no route to 109 |
| `serverkit-mcp/id_sk` | its forced command reaches the **live** app host | not provisioned |
| the panel token | a holder can dispatch rooms | not provisioned |
| `/srv/git/*.git` **push** | a room pushing to the mirror bypasses the gate entirely | `git remote remove origin` right after the checkout in step 2 - not a credential the room might still hold, but the absence of any configured destination for the whole life of the container |

That last row used to be the one most likely to be got wrong in implementation - a read-only credential or a
fetch-only deploy key is still a credential, and a room that finds a way to add its own remote could still
try. Removing `origin` outright closes that off by construction: there is nothing to authenticate, scope, or
forget to lock down, because there is no remote configured to push to in the first place. The sandbox needs
the repository's history to work, once, at clone time, and must not be able to write to the mirror, ever - a
`git bundle` of the room's branch handed back at teardown keeps the direction of trust right, and `rig-repo-05` already used a
bundle for exactly this shape of transfer when it proved the core install on LXC 110.

### 4. Destruction is a reaper, not a promise

A room that finishes tidily destroying its own container is the easy case and the one that does not need
designing. The cases that need designing are the room that errors, the room that is abandoned, and the
room a person deletes from the panel. So: a state file recording `cid -> vmid -> created_at`, and a timer
that destroys any container in the band whose room is gone or whose lifetime cap has passed. `pct list`
returning to its pre-dispatch set is the acceptance, checked the way `rig-host-01` checked it tonight.

This also has to be reconciled with `room-outcome-audit`, which already deletes rooms unattended
(`rig-canvas-19`'s flag, four times this session). A deleted room whose container survives is a leak; a
deleted room whose container is destroyed mid-run loses the evidence of what went wrong. The proposal is:
the reaper destroys on room-gone, but writes the container's `/root/free-llm` diff and the room's own
verification output out first, to a path on 109 that is not MEGA-synced.

## What touches a live host, and when

During the room's work: **nothing.** Not 104, not 109, not 105. That is the whole point of drawing the
first scope at provisioning-class tasks in `-00` - it is the class whose proof genuinely fits inside a
fresh container.

After the human approves the merge (`-03`): a second, separate tap - "запушити в main", proposed in `-03`
item 7 - is what actually applies the room's bundle to `/srv/git/free-rig.git` and pushes `main` forward, so
that step happens in the same Telegram thread the reviewer's verdict was read in, not as a manual git command
the owner has to remember to run somewhere else. Separately again, later, as its own decision entirely: a
person runs whatever deploy that change implies (`oh-apply-config`, `stacks-backup`, a `bootstrap.sh --apply`
on a host that needs it). **Merge is not push, and push is not deploy.** No room and no timer runs either
step. This is already how tonight's work went: `rig-host-01`'s fix was proven on 121 and committed; nothing
auto-applied it to 109.

## What this proposal does not solve

* It does not give free-llm a repository in `/workspace`, and does not argue for one.
* It does not make the sandbox a faithful copy of 104 or 109. It cannot; see `-00`'s drift note. It makes
  the sandbox a faithful copy of a *fresh host*, which is the right oracle for exactly one class of task.
* It says nothing about how the room knows its fix worked. That is `-02`, and without `-02` this sandbox is
  a place where a room can work unsupervised and report anything it likes.

> A draft, not a task. Written 2026-09-12 at the owner's direct request. Every path, mount, branch name and
> container id above was read live and read-only from the hypervisor, LXC 109's `agent-canvas`, and the app
> host; nothing was created, changed or destroyed. Nothing on this rig reads `docs/TASKS/proposed/`.

## Closed 2026-10-13 (triage): merged into free-llm-self-repair-00-can-a-room-fix-this-rig

Every requirement and acceptance item was carried to the target under `## Merged from free-llm-self-repair-01-a-sandbox-that-is-not-the-owners-tree.md (2026-10-13)`.
