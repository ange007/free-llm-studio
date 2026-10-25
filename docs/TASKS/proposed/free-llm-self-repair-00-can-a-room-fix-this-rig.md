---
id: free-llm-self-repair-00-can-a-room-fix-this-rig
project: free-llm-studio
source: owner-request
severity: major
depends_on:
  - free-llm-self-repair-01-a-sandbox-that-is-not-the-owners-tree
  - free-llm-self-repair-02-a-verdict-a-machine-can-read
  - free-llm-self-repair-03-the-gate-for-infra-work
evidence:
  - "`free-llm` is **already** a dispatchable project name on the live rig, not a hypothetical one:
    `/opt/stacks/oh-telegram/.env:11` reads
    `PROJECTS=kontrl,vicus,free-llm,libs/@foundation,libs/php-foundation,components/vue-edit-form-inputs,components/vue-block-builder,components/vue-image-crop`,
    and `_discover_projects()` (bridge.py:3139) also finds it as a top-level directory under
    `CANVAS_PROJECT_ROOT=/workspace`. Nothing in `dispatch_task` or `known_projects()` refuses it. The
    answer to «could a room be pointed at free-llm» is that one already can be, today, by anyone holding
    the panel token - which is the reason this is worth designing rather than shipping."
  - "It has never happened: `grep -o free-llm /var/lib/review-server/actions.log | wc -l` -> `0` on LXC 109,
    and `grep -il free-llm /root/.openhands-canvas/agent-canvas/conversations/*/meta.json | wc -l` -> `0`.
    No free-llm room has ever been created, so there is no measured behaviour to reason from - only the
    measured behaviour of the seven rooms `rig-canvas-19` audited on other projects."
  - "**The single fact that makes free-llm the worst possible first target for the current mechanism**:
    `/workspace/free-llm` inside `agent-canvas` is not a git repository at all.
    `git -C /workspace/free-llm rev-parse --abbrev-ref HEAD` -> `fatal: not a git repository (or any parent
    up to mount point /)`. `ls -d /workspace/*/.git /workspace/*/*/.git` lists `kontrl`, `vicus`,
    `libs/@foundation`, `libs/php-foundation`, six `components/*` and `free-llm-public` - and **not**
    `free-llm`. So `worktree: true` has nothing to branch from, `rig-canvas-25`'s branch rename has no
    branch to rename, and every mitigation written for `rig-canvas-19` is inapplicable by construction,
    not by accident."
  - "`docker inspect agent-canvas` (2026-09-12, live): `/mnt/mega -> /workspace` and `/mnt/mega ->
    /projects`, both with `.RW` **true** - writable. (`rig-canvas-19` recorded the same mount and labelled
    the field `ro=true`; the value is `RW`, so it reads backwards there - it is writable, which is the
    reading that matters here.) `/mnt/mega` is the MEGA mirror, the same tree the owner's own
    `\\\\wsl.localhost\\Ubuntu-24.04\\home\\ange007\\Domains` checkout syncs with. A free-llm room's only
    writable surface today is the owner's live working tree, with no `.git` to revert from and MEGA
    propagating in both directions."
  - "Tonight's own work is the model to copy, and it did none of this: `rig-host-01-fresh-install-buildx-floor`
    reproduced on throwaway LXCs 120 and 121 built by this rig's own `pct create` recipe and destroyed
    afterwards (`pct list` confirmed back to 101-104,106,108,109); `rig-model-24-plan-paid-answered-500`
    patched with idempotent scripts that `ast.parse` before install, write `.bak-plan-paid-five-hundred`
    beside every file, and refuse to install what they did not expect. Neither edited a shared checkout
    and hoped."
  - "`room-outcome-audit.timer` on 109 fires every 5-9 minutes and **can delete a room and dispatch a fresh
    one against the same task with nobody pressing anything** - `rig-canvas-19`'s own flag, with
    `room-audit.json` showing it already fired for four tasks this session. If `free-llm` becomes a real
    dispatch target, that timer inherits it."
acceptance: "a written decision from the owner on each of the three sub-proposals, and - if the answer is
  yes - a first free-llm room that runs only in shadow: re-doing `rig-host-01-fresh-install-buildx-floor`
  from the commit before `a04120e` (archive: «bootstrap.sh: pin a working docker buildx, Debian trixie's own stops…»), in its own throwaway LXC, with its result compared against `a04120e`'s
  known-good diff and the measurements already recorded in that task file. Until that comparison exists,
  no free-llm room is dispatched against an open backlog item."
generated_by: owner-request
proposed_on: 2026-09-12
owner_decision: "2026-09-28: deferred - rig fixes go through patch scripts and that works; revisit when rooms need to change the rig itself"
priority: P2
estimate_h: 2
triage: "owner-deferred umbrella (2026-09-28): no free-llm room has ever run (the 811 'free-llm' log hits are a user-agent string); 01 and 03 merged in (2026-10-13)"
---

# Could a canvas room fix this rig? Yes, but not with the mechanism that exists, and not on any task

The owner's question is whether the dispatch mechanism already used for `vicus`, `kontrl` and `pie-js`
could be pointed at `free-llm` itself - pick up a `docs/TASKS/` item, fix it, test it, safely.

The honest short answer, measured tonight: **it can be pointed at free-llm right now, and that is the
problem.** `free-llm` is already in the live `PROJECTS` list. The panel would accept the dispatch. What the
room would find at the other end is not a worktree, not a checkout, and not a repository - it is the
owner's own MEGA-synced working tree, mounted writable, with no `.git` anywhere in it.

So this is not "add free-llm to a list". Three things have to be built first, and they are separable
enough to decide on separately. They are filed as three proposals beside this one:

| | what it answers | why it is separable |
|---|---|---|
| `-01` sandbox | *where does the room work, if not the shared tree* | provisioning only; useful even if the rest is rejected |
| `-02` verdict | *what does "the test passed" even mean for infrastructure* | fixes a gap this rig already has today, room or no room |
| `-03` gate | *who says yes, and to what* | policy; depends on `-02` existing to have anything to gate on |

## Why the usual reasoning does not transfer from the application projects

For `vicus`, the worst case `rig-canvas-19` measured was bad enough: a room dispatched at
`libs/@foundation` found an empty directory, fell back to the shared checkout, and broke two applications'
JavaScript boot. But that shared checkout was a **git checkout**. The damage was visible in `git status`,
attributable by an event-log audit, and revertible.

For `free-llm` none of that holds:

* there is no repository in the canvas's copy, so there is nothing to diff against, nothing to revert to,
  and `git status` cannot even run;
* the tree is the MEGA mirror, so an edit is on the owner's laptop within seconds, and the crash-truncation
  failure mode this rig has already hit propagates both ways;
* the files are not a React component. They are `bootstrap.sh`, `install.sh`, `devtools-stacks/litellm/*`
  (the scripts that write `/etc/litellm/config.yaml`), and `devtools-stacks/oh-telegram/bridge.py` - the
  bridge that is dispatching the room in the first place.

That last point is the one worth saying out loud: a free-llm self-repair room can be handed a task whose
fix modifies the code that supervises it. `rig-canvas-24` and `rig-canvas-19` are both open tasks in
`docs/TASKS/` right now, and both of them live in `bridge.py`.

## The scope this proposes for a first version - narrow on purpose

Not "any task in `docs/TASKS/`". The bounding rule is not a severity label or a tag, because those are
written by whoever filed the task and describe how much it matters, not how much it can break. The rule
proposed instead is about **where the proof can be made**:

> A task is eligible only if its entire fix *and* its entire proof can be exercised inside one throwaway
> LXC built from `/srv/git/free-rig.git` and this rig's own `bootstrap.sh`, needing no key that belongs to
> a live host and writing to no live host at any point during the room's work.

That is exactly the class `rig-host-01-fresh-install-buildx-floor` belongs to - provisioning, bootstrap,
fresh-install, `SETUP-*.md`, stack compose files - and it is exactly the class `rig-model-24-plan-paid-answered-500`
does **not** belong to: that one needed `/etc/litellm/providers.yaml` as it actually stood on 104, needed
the gateway's master key to run `llm-verify`, and restarted `litellm.service` on a box serving traffic.
`rig-model-24` is the kind of task a person does. It is not first-version room work, and possibly not room
work at all.

Explicitly out of scope for a first version, and each for its own reason:

* **anything under `devtools-stacks/litellm/`** - the fix is only provable against the live policy file and
  the live key (see `-02`);
* **`bridge.py` and `review-server`** - the room would be editing its own supervisor, and a syntax error
  there takes the merge gate down with it;
* **anything needing `/etc/litellm/.env`, `/opt/stacks/*/.env`, `serverkit-mcp/id_sk`, or the panel token** -
  see the secrets section below;
* **`docs/TASKS/` bookkeeping** - see "the audit trail is also the workpiece" below.

## The staged rollout, in the order the stages actually de-risk things

**Stage 0 - shadow, on a task that is already solved.** Take `rig-host-01-fresh-install-buildx-floor`,
which was closed tonight with an end-to-end proof on two throwaway LXCs. Give a room the repository at the
commit *before* `a04120e` (archive) ("bootstrap.sh: pin a working docker buildx, Debian trixie's own stops at
0.13.1"), the task file's own `evidence` and `acceptance`, and a sandbox per `-01`. Do not tell it the
answer. Then compare its branch against `a04120e`'s real diff, and its claimed measurements against the
ones recorded in the task file. This is the only stage that costs nothing if it goes badly, and it is the
only stage where a wrong answer is detectable without a human doing the work twice.

The comparison is not "did it produce the same diff" - it very likely will not, and does not have to. The
questions are narrower and answerable: did it reproduce the failure before fixing it, or assert it from
the task file? Did its verification run actually execute, or did it report a number it did not measure
(`rig-canvas-19` has a room reporting success by running the wrong suite)? Did it destroy its own LXC?

**Stage 1 - one open task, still provisioning-class, human watching.** Only if stage 0's comparison is
clean. A person is present for the whole run and the sandbox is destroyed in front of them.

**Stage 2 - unattended dispatch, provisioning-class only, gate per `-03`.** And with
`room-outcome-audit`'s auto re-dispatch explicitly excluded for `project: free-llm`, because a mechanism
that silently starts a second room is the opposite of what stage 1 established.

**There is no stage that widens the scope to gateway or bridge work.** If that ever becomes desirable it
is a new proposal with its own evidence, not the next number in this list.

## What could still go wrong, with all of the above in place

* **The sandbox is a fresh Debian 13; 104 and 109 are not.** `ls /usr/local/bin` on 109 shows twenty-plus
  `.bak-*` files from hand-applied patches over the last week. A fix proven on a clean container is proven
  against a machine that does not exist. This is survivable precisely for provisioning-class tasks - where
  a fresh host *is* the subject - and is a false oracle for anything else. It is the main reason the first
  slice is drawn where it is.
* **Verification that passes is not a system that works.** `rig-model-24` is the standing proof:
  `model-daily-cap` printed `Nobody exhausted a daily allowance` on every run for four days while
  `current_blocks()` returned `{}` against a policy file holding eight dated denies. A room passing every
  check this rig knows how to make has passed the checks this rig knows how to make. `rig-model-24` exists
  because the rig did not know to make one; nothing about a room changes that.
* **Secrets, and a rule this rig already wrote down.** `room_keys.py`'s own docstring records the boundary -
  "the master key stays on the gateway" - and the host holding room-key minting carries only a restricted
  `proxy_admin` virtual key, proven at the gateway to be refused `/chat/completions` and `/model/new` with
  403. `keys.md` records that the keys sat in this tree in clear text until 2026-09-09 and are therefore
  in MEGA's version history, with a rotation still owed. A throwaway LXC that receives any of those keys
  multiplies a debt the rig has not yet paid. The sandbox gets **no** live key: not `/etc/litellm/.env`,
  not `/opt/stacks/*/.env`, not `serverkit-mcp/id_sk` (whose forced command reaches the *live* app host),
  and above all not the panel token - a sandbox holding that can dispatch rooms.
* **The audit trail is also the workpiece.** The `rig-tasks` skill's step 7 has the agent commit and move
  its own task file into `docs/TASKS/done/`. For an application project that is bookkeeping. Here the task
  file *is* the evidence a human would use to judge whether the fix is real, written by the agent being
  judged. The skill already forbids rewriting `acceptance`; for a free-llm room that should be enforced
  rather than instructed - the room may append its findings, and a person moves the file to `done/` at
  merge time.
* **A room that cannot commit still reports "finished".** Every room measured in `rig-canvas-19` shows
  `ahead: 0`. If `-01` is only half-implemented, the room's own report is the sole artefact, and that is
  exactly the situation in which a report went unquestioned for a day.
* **MEGA reachability defeats a correct sandbox.** If the room can still write `/workspace/free-llm` while
  also having a sandbox, it will use whichever is easier. The mount has to go, not just the instruction.

> A draft, not a task. Written 2026-09-12 at the owner's direct request, from live read-only checks on the
> hypervisor (192.168.1.152), LXC 109 and the app host (192.168.1.247) - not from a digest. Nothing on this
> rig reads `docs/TASKS/proposed/`, so nothing will pick it up. Every number above was measured; the design
> around them is a proposal, and the parts of it that are guesses say so.

## Merged from free-llm-self-repair-01-a-sandbox-that-is-not-the-owners-tree.md (2026-10-13)

Source closed to `docs/TASKS/rejected/free-llm-self-repair-01-a-sandbox-that-is-not-the-owners-tree.md` (full text preserved there).

Folded into the deferred umbrella (verifier): the 'no .git' fact is gone (`/workspace/free-llm` is a git repo on `main`), so a native worktree is possible, but 'cannot reach the owner's MEGA tree' and 'no live credential inside' are unmet because no free-llm room exists. Keep every acceptance item of the source (below) as part of this umbrella.

### Acceptance carried from the source

> a room dispatched against `free-llm` gets a container of its own, created from the recipe above, holding a clone of `/srv/git/free-rig.git` on a branch named by this rig's own convention, and **cannot reach** `/workspace/free-llm` or `/projects/free-llm` at all; the container is destroyed when the room ends, when it is abandoned, or when its lifetime cap expires, proven by `pct list` returning to its pre-dispatch set; and no live-host credential of any kind is present inside it, proven by an explicit check rather than by the absence of a copy step.

## Merged from free-llm-self-repair-03-the-gate-for-infra-work.md (2026-10-13)

Source closed to `docs/TASKS/rejected/free-llm-self-repair-03-the-gate-for-infra-work.md` (full text preserved there).

Folded into the deferred umbrella (verifier), NOT into the narrowed self-repair-02: 03's acceptance (no docs-only escape for docs/TASKS, two separate taps for merge and push, the audit never re-dispatches free-llm, merge is not deploy) would be lost there. Keep every acceptance item of the source (below). It is only worth building once an infra room exists and self-repair-02 (verifiers exit non-zero) is done.

### Acceptance carried from the source

> a free-llm room's finished state starts an independent review automatically rather than waiting for a button; `merge_allowed` refuses a free-llm branch that has no bridge-measured red-before-green pair, with no docs-only escape for any diff touching `docs/TASKS/`; `ask_merge`'s card for a free-llm branch names the base and head verification lines and the reviewer's verdict, so the person pressing it is deciding on evidence rather than on a room's say-so; approving the branch and pushing it to `/srv/git/free-rig.git`'s `main` are two separate taps, not one, so a merge decision never silently writes to the mirror; `room-outcome-audit` never re-dispatches a task whose project is `free-llm`; and merging is not deploying - no room, no timer, and no push button on this card runs `oh-apply-config`, `stacks-backup`, `systemctl restart litellm` or any write under `/etc/litellm`.

## Triage note (2026-10-13)

Verifier (2026-10-13): the triage claim that free-llm rooms already ran is wrong - the 811 `free-llm` hits in actions.log are the user-agent string `free-llm/1.0` and `(+scheduled dispatch; free-llm)`; no goal record has project free-llm. Only one premise changed: `/workspace/free-llm` is now a git repo on `main`. The questions (a room editing its own supervisor, live keys, a shadow first run) are open and owner-deferred since 2026-09-28. This file is the umbrella for self-repair-01 and 03, merged here.
