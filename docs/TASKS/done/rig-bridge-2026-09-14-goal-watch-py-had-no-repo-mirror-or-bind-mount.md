---
id: rig-bridge-2026-09-14-goal-watch-py-had-no-repo-mirror-or-bind-mount
project: free-llm
source: measurement
severity: minor
evidence:
  - "Found while fixing rig-bridge-65 (a room with no branch in its own record never gets reviewed):
    /data/tools/goal-watch.py runs inside the oh-telegram container on LXC 109, is loaded by
    reference from bridge.py's own compose.yaml volume (`./data:/data`), and is architecturally as
    important as bridge.py itself - it `importlib`-loads bridge.py directly and drives the whole
    commit/review/merge-ask sequence bridge.py's own event hook (`wake_watcher`) triggers it for."
  - "bridge.py has an explicit, deliberate mirror: compose.yaml binds `./bridge.py:/app/bridge.py:ro`
    and devtools-stacks/oh-telegram/bridge.py in this repo is that same file, kept in sync on
    purpose (stated directly in rig-bridge-65's own task text: \"mirror ... in this repo — live is
    authoritative, keep both in sync\"). goal-watch.py had no equivalent: before this task,
    devtools-stacks/oh-telegram/ held only bridge.py, compose.yaml, Dockerfile, mcp-health.py and a
    data/ directory tracking a single state.json - no goal-watch.py anywhere, and no compose.yaml
    volume line binding a repo path over /data/tools/goal-watch.py the way bridge.py's line does."
  - "rig-bridge-65's own fix touched goal-watch.py live (patched in place on LXC 109 at
    /opt/stacks/oh-telegram/data/tools/goal-watch.py, backed up as
    goal-watch.py.bak-goal-watch-branch-tag-fallback) and, separately, added
    devtools-stacks/oh-telegram/goal-watch.py to this repo as a plain snapshot (md5-verified equal to
    the live file at the time it was added) - but that snapshot is not wired to stay in sync the way
    bridge.py's bind mount keeps it in sync. A future edit made only on one side (a live hotfix under
    time pressure, or a repo-only edit never deployed) will silently diverge, exactly the failure
    mode bridge.py's own bind mount exists to prevent."
acceptance: "either (a) compose.yaml gains a volume line binding
  devtools-stacks/oh-telegram/goal-watch.py (or a data/tools/ subpath) over
  /data/tools/goal-watch.py the same way it already does for bridge.py, and the live file is
  confirmed to still be the one served after a restart - or (b) a one-line, deliberate decision is
  recorded (here or in compose.yaml's own comments) that goal-watch.py is intentionally
  container/data-volume-local and not bind-mounted from the repo, with the reason stated - either
  way, the current silent gap (no mirror, no mount, no comment explaining why not) is resolved one
  way or the other, not left as an accident."
generated_by: measurement
proposed_on: 2026-09-14
---

# `goal-watch.py` had no repo mirror and no bind mount, unlike `bridge.py` right next to it

`bridge.py` and `goal-watch.py` are two halves of the same mechanism - `goal-watch.py` even loads
`bridge.py` by path (`importlib.machinery.SourceFileLoader("bridge", "/app/bridge.py")`) to reuse its
functions directly - and only one of them had the deployment discipline that keeps a live file and its
git history from silently drifting apart. `compose.yaml`'s own comment on the `bridge.py` bind mount
says why it exists: "the code is mounted over what is baked into the image: otherwise an edit to
bridge.py only takes effect after a rebuild, and that is exactly why three patches were inert today."
Nothing said the same for `goal-watch.py`, and nothing bound it either - it simply lived on the `/data`
volume, edited in place on the host across dozens of `.bak-*` patches (visible directly next to it:
`goal-watch.py.bak-commitwire`, `.bak-deadrows`, `.bak-enum`, and over twenty others), never checked
into git at all until this task added one snapshot.

This was fixed for the immediate case (`rig-bridge-65` needed to touch `goal-watch.py` and did, adding
a repo copy so the change is at least visible in history), but the snapshot added is exactly that - a
snapshot, not a live mirror. Whether the right fix is a bind mount matching `bridge.py`'s, or a
recorded decision that this file is deliberately host-local (perhaps because `/data` as a whole is
meant to be operational state rather than code, in which case `goal-watch.py`'s presence there at all
is the thing worth questioning), is a decision this task did not make - it only noticed the asymmetry
while making an unrelated fix, which is exactly the kind of neighbouring problem that belongs in its
own task rather than folded into another one's commit.

## Closed 2026-10-11

Resolved: goal-watch.py is mirrored at devtools-stacks/oh-telegram/goal-watch.py and deployed together with bridge.py by the rigcore installer (devtools-stacks/rig-core/install lines 13-16, 43; 508b3083 (archive: «fix: the rigcore installer backs up goal-watch.py like bridge.py and…») backs it up and restores it on --rollback). The container runs the installed copy (/data/tools/goal-watch.py, called by goal-watch-run).
