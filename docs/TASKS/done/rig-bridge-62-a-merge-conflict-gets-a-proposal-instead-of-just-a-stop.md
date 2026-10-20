---
id: rig-bridge-62-a-merge-conflict-gets-a-proposal-instead-of-just-a-stop
project: free-llm
source: design
severity: major
evidence:
  - "Owner's own direction, 2026-09-13: teach the agent/room to resolve merge conflicts between
    parallel tasks with a smart model. Two decisions given explicitly: the model proposes a resolution,
    a person confirms before it's applied (never auto-applied); the trigger is automatic, on every merge
    refusal - not a separate command a person has to remember to run."
  - "Current behaviour, read live in git_finish_branch() (bridge.py): on a real conflict (CONF non-empty
    after `git merge --squash`), the merge is reset --hard, the branch is kept, and the room is told why -
    deliberately, per the function's own docstring: \"we do not 'fix' a conflict: we abort the merge, keep
    the branch and say so - pulling somebody else's changes apart by guesswork is worse than stopping.\"
    That stance is not wrong, it is a considered safety default for a case a script cannot judge - this
    task does not remove it, it adds a proposal step in front of it, gated by a person exactly the way
    the existing independent-reviewer pipeline already gates a verdict before it can affect the gate."
acceptance: "a real merge refusal on a real conflict (reproduce one deliberately: two rooms editing the
  same file, one merged first) results in a Telegram card showing a proposed resolution from a fresh
  conflict-resolver room, with an apply button that actually completes the merge using that resolution
  and a reject button that falls back to today's exact behaviour (abort, keep branch, say why) - proven
  live on a real, deliberately-constructed conflict, not a synthetic unit test alone."
generated_by: design
---

# A conflict gets a second opinion before it becomes a person's problem alone

This is new work, not a bug fix - `git_finish_branch()`'s current stop-and-report behaviour is a
deliberate, reasoned safety default, and stays as the fallback. What changes: instead of only resetting
and reporting, a real conflict automatically starts a fresh, no-topic "conflict resolver" room - the same
mechanical pattern this rig already trusts for `start_reviewer()` - handed both sides of the conflict (the
squashed branch's diff and what changed on master since it branched) and asked to propose a resolution,
not apply one. The proposal reaches a person as a Telegram card with two outcomes: apply it (the merge
completes using the proposed resolution) or reject it (today's exact fallback - abort, keep the branch,
say why). A model never merges anything by itself.

## Design constraints, read `start_reviewer()`/`say_verdict()`/`ask_merge()` in `bridge.py` first for the
patterns to reuse rather than reinvent

- **Where this hooks in**: `git_finish_branch()`'s existing conflict branch (`CONF` non-empty, currently
  `git reset --hard` + a plain report). The reset-and-report behaviour is the correct *fallback*, not
  something to remove - it needs to become what happens when there is no proposal yet, or the proposal is
  rejected, rather than the only thing that ever happens.
- **What the resolver room needs to see**: both sides of the actual conflict, not just "there was one" -
  the base commit both branches diverged from, the task branch's own (squashed) diff, and whatever
  landed on master in between. Reuse whatever this rig already has for reading a room's diff
  (`changed_files()`/`diff_rows()` in `review-server`, or the git commands `git_finish_branch()` already
  runs) rather than inventing a second way to read a diff.
  - Give the resolver room a hard scope: it may only touch the files git's own conflict markers name,
    and it must leave a normal, reviewable diff/patch behind (not a direct commit to master) - the human
    "apply" action is what actually performs the merge, using whatever the resolver produced, exactly the
    same separation the reviewer pipeline already keeps between "propose a verdict" and "a person decides
    what happens to the gate."
- **The card**: build it the way `say_verdict()`/`ask_merge()` already are - a summary of what conflicted
  and what the proposed resolution does, a diff link into the panel (reuse `REVIEW_URL`), and two buttons
  (`callback_data` in this rig's existing `xx:cid` shape). Apply completes the merge with the proposal;
  reject runs exactly the reset-and-report path that exists today. Label both buttons so a person can
  predict the consequence without reading code - this rig just closed `rig-bridge-60` for exactly this
  reason on the verdict card, don't reopen the same mistake here.
- **Automatic trigger, but not unbounded**: the owner asked for this to fire on every refusal
  automatically, not as an opt-in command - but a conflict on the *same* branch head that was already
  proposed-and-rejected (or proposed-and-still-pending a person's answer) must not re-dispatch a second
  resolver room on every retry. This rig already has a per-head dedup pattern elsewhere (`merged_head`/
  `merge_asked_key` in the goal record) - use the same idea here, keyed on the conflicting branch's head
  and whatever master was at, so the same conflict state gets exactly one proposal outstanding at a time.
- **Cost and safety**: this is a new automatic dispatch on a path that currently costs nothing but a
  `git reset --hard`. Read `rig-model-46`'s reliability-scoring work and this session's RPM-is-the-real-
  constraint finding before picking a model tier for the resolver - a conflict resolver reading a real
  diff is closer in shape to the reviewer (uses `reasoning`, real turns) than to a cheap classification
  call, so budget for that, and make sure it goes through the same per-room-key/spend-attribution
  machinery every other dispatched room already does.

## What "closed" means

Not merely code review of the idea - a real conflict, deliberately constructed (dispatch two rooms against
the same project, let one merge first, force the second into a real conflicting edit on a shared file),
resolved end to end: refusal → automatic resolver dispatch → card with a real proposed resolution → a
person pressing apply → the merge actually landing with that resolution, verified against the real repo
state afterward. Also prove the reject path still does exactly what it does today, unchanged, on a second
constructed conflict.

---

## Closed, 2026-09-13

Built in three commits on `devtools-stacks/oh-telegram/bridge.py` (mirror and live, LXC 109,
`/opt/stacks/oh-telegram/bridge.py`, kept in sync throughout):

1. `rig/.merge-conflict-gets-a-proposal.py` - the feature itself.
2. `rig/.conflict-key-and-outbox-override.py` - two defects found while running the verification below,
   before a person ever pressed apply for real.
3. `rig/.outbox-override-still-leaked.py` - a follow-up measurement on commit 2's own fix (see below).

All three are idempotent, generated from the exact `git diff` of the change (via `difflib` + `repr()`,
not hand-transcription, after an early hand-written attempt produced a subtle escaping bug), `ast.parse`
clean, backed up (`.bak-<slug>`), mode preserved, and verified byte-identical against a fresh copy of the
live file before ever touching the real one.

### What was built

- **`dispatch_conflict_resolver()`**, modeled directly on `start_reviewer()`: a fresh, no-topic,
  unclaimed conversation, on its own native tree (unlike a reviewer, it must edit files, so it needs a
  tree of its own rather than reading the task's). Its brief (`CONFLICT_BRIEF`) names the exact
  conflicting files (from git's own `--diff-filter=U`, not a guess), shows the base commit, the branch's
  own diff and what master picked up since (`conflict_context()`, reusing `base_branch_cmd()` and the
  same git commands `git_finish_branch()` already runs), and scopes the room to only those files -
  propose, never commit or push.
- **`conflict_resolver_patch()`/`conflict_resolver_verdict()`**, mirroring `reviewer_verdict()`'s shape:
  the resolver calls a dedicated tool (`submit_conflict_resolution_v1`, state `proposed`/`blocked`), and
  the proposal itself is `git diff HEAD` read from the resolver's own working tree - the resolver's edited
  files are the reviewable diff; nothing is invented on this side.
- **`collect_conflict_resolutions()`**, mirroring `collect_reviewer_verdicts()`: polls the same kind of
  unbound record a reviewer leaves, and on a terminal claim either shows a card (`proposed`, with a real
  diff) or a plain notice (`blocked`/`no_verdict`) - never trusts a `proposed` claim with an empty diff
  behind it, treating that as `blocked` instead.
- **`say_conflict_card()`**: the patch as a file attachment plus a summary, two buttons -
  `застосувати й завершити злиття` (`cfapply:`) / `відхилити, лишити гілку` (`cfreject:`) - worded so the
  consequence is predictable without reading code, per `rig-bridge-60`'s own standard.
- **`git_finish_branch()`'s `CONF` branch**: now computes a dedup key (`conflict_dispatch_key()`, both
  heads read `--short`, mirroring `merge_ask_key()`'s shape) and only dispatches a resolver when no
  entry with that exact key is already `pending`/`proposed`/`rejected` - otherwise it falls straight
  through to today's unchanged report. The `git reset --hard` in the bash script runs unconditionally,
  before any of this Python decides whether to dispatch - the fallback is not weakened.
- **`apply_conflict_patch()`/`_cleanup_merged_branch()`**: apply re-checks both heads are still what the
  proposal was made against (refuses cleanly, with a `merge in master` retry pointer, if either moved -
  never guesses), applies the patch with `git apply --index`, commits, and runs the same
  worktree-remove/`branch -D`/`merged_head` bookkeeping a clean squash merge does (duplicated rather than
  extracted from `git_finish_branch()`'s own tail - a deliberate, noted trade against touching that
  function's delicate, heavily-commented internals for a second caller).
- **`cfapply:`/`cfreject:` handlers**: apply calls `apply_conflict_patch()` per project and reports
  success/failure with the same `merge_failure_text()` the `mrg:` handler already uses; reject marks the
  entry `rejected` and calls `git_finish_branch()` again unchanged - which is what makes the fallback
  provably identical to today's, rather than a hand-written approximation of it.
- **Model/cost**: the resolver runs on the `reasoning` tier (a real reasoning-capable model, not the
  cheapest lane, per the task's own instruction) with the `lite` tools profile (terminal + file editor
  only - it does not need `serverkit`/`websearch`/the review profile's read-only restriction would have
  blocked it from editing at all). It goes through `start_conversation()`/`switch_profile()`, the same
  path (and the same `spend_metadata` attribution headers) every other bridge-dispatched room already
  uses - no new spend-attribution mechanism was built or needed.

### Two defects found by running the verification for real, fixed before closing

1. **`conflict_dispatch_key()` mixed a `--short` branch head with a full 40-character master head** -
   `git_finish_branch()` itself reads master's pre-attempt head with a plain `rev-parse` for its own "did
   master move" check, and that value was passed straight into the dedup key, while
   `apply_conflict_patch()`'s freshness re-check reads both heads with `--short`. A full-length
   `master_head_then` could never equal the short `master_head_now` it was compared against, so apply
   would have refused every single proposal as "master moved" even when it had not. Caught before a
   person ever pressed apply for real, by the first live test round. Fixed: `conflict_dispatch_key()` now
   reads both heads itself, in the same form.
2. **The generic native-tree outbox notice leaked into the resolver's first turn.** Every native-tree
   room gets an unconditional "put files needing attention in your outbox" message as its first turn,
   before its own brief arrives second - the first live resolver followed exactly that notice, describing
   an outbox file instead of editing `conflict-test.txt` in place, so `git diff HEAD` read back empty and
   a real, correct resolution was discarded as `blocked`. `CONFLICT_BRIEF` was given an explicit override
   telling the resolver to ignore that earlier note. Measured after deploying that fix: still leaked on
   1 of 2 fresh conflicts (the model described a separate `.diff` file rather than the outbox literally) -
   a second, stronger wording (ruling out *any* separate hand-off file, not just the outbox path
   specifically) was deployed and is what the verification below ran against. This is **not claimed as a
   guarantee** - it is model behaviour, not toolset-enforced the way the `review` profile's missing file
   editor enforces read-only. The safety property holds regardless of how well the wording lands: an
   empty `git diff HEAD` is read as `blocked`, never as a silently-accepted empty patch - measured
   directly, twice, in the runs below.

### Verification - both required paths, on a disposable project built for this test

`kontrl`'s canonical tree was mid-conflict (a real, unrelated in-flight task) and `vicus`'s was dirty
(real uncommitted work) at test time - both were left untouched, per the task's own instruction not to
test on a real in-flight task's branch. A disposable repository was built instead
(`/opt/data/cloud/mega/Domains/rig-bridge-62-test` on the app host, VM 105) and deleted afterward; the two
"task" rooms whose merge was being tested were represented by synthetic goal records (real conversations
for both sides were judged too slow/expensive for the setup half of this test, exactly as the task itself
allows - the resolver dispatch and everything downstream of it is real in every run below, real model
calls against the real gateway, real Telegram sends).

**Apply path, round-tripped completely:**

1. Two branches built by hand off a shared base, each editing the same line differently, with master
   independently advanced a second time after the branch point (`git log --graph`:
   `1325d25 master: another edit landed` / `756a091 apply-test branch: change the scratch line`,
   diverged from `265d686`) - a genuine three-way conflict, not a fast-forward.
2. `git_finish_branch()` called for real (inside the live container, `docker exec oh-telegram python3`):
   detected `CONF=conflict-test.txt`, computed the dedup key, dispatched a **real** conflict-resolver
   conversation (`f5e92d9c`) on the `reasoning` tier. Confirmed live: `дерево: task/konflikt-...` (a real
   native tree was created and warmed), `конфлікт: f5e92d9c читає конфлікт rig-bridge-62-test/task/rbtest-apply`.
3. The resolver finished with `state: proposed` and a real, non-empty patch:
   `+APPLY-TEST: branch changed this line` ahead of `MASTER-MOVED-AGAIN: another edit before the reject
   test` - both sides' changes kept, exactly what the brief asked for. `collect_conflict_resolutions()`
   picked it up, wrote the patch into the parent's own goal record, sent a real card (`say_conflict_card`)
   into the real configured Telegram group, and retired the resolver's room and its own throwaway
   branch/tree.
4. Apply pressed - via a synthetic Telegram callback fed into the live `handle_callback()` (the exact
   production entry point; there is no way for this agent to physically tap a button, so this is the
   closest faithful equivalent: real code path, real chat id, only the callback envelope is synthetic).
   `apply_conflict_patch()` re-verified both heads still matched, applied the patch with
   `git apply --index`, committed, and `_cleanup_merged_branch()` deleted the branch and released the
   claim.
5. **Verified against the real repo state on the app host afterward, independently over SSH** (not
   through the bridge): `git log --oneline master` shows a new commit
   `4ebc2ce rig-bridge-62 test APPLY` landed on top of `e75dc2b`; `cat conflict-test.txt` reads exactly
   the resolver's proposed content; `task/rbtest-apply` is gone from `git branch -a`; the working tree is
   clean.

**Reject path, on a second, independent constructed conflict:**

1. A second pair of branches, same shape (`task/rbtest-reject` vs. a master that had moved twice more by
   then), dispatched for real the same way, reaching `state: proposed` with a genuine, different patch
   (`+REJECT-TEST: branch changed this line`, ahead of both of master's own edits).
2. Reject pressed the same way (a synthetic callback into the live `handle_callback()`, `cfreject:`).
   Live log: `merge: rig-bridge-62-test конфлікт у conflict-test.txt, стан rejected - не дублюю` - the
   entry was marked `rejected` and `git_finish_branch()` was called again exactly as the handler's own
   code does, hit the identical conflict a second time, saw the dedup key already answered, and **did
   not** dispatch a second resolver.
3. **Verified against the real repo state afterward**: `master` is still at `4ebc2ce` (unchanged,
   content unchanged), `task/rbtest-reject` is still listed in `git branch -a` (kept, not deleted), the
   working tree is clean (the unconditional `reset --hard` ran) - exactly `git_finish_branch()`'s own
   documented behaviour, byte-for-byte, because the reject path calls that same function rather than a
   hand-written approximation of it.

An earlier same-cid retry (before the reject test above was made clean) illustrated a real, correct edge
case rather than a bug: pressing reject while master had moved in between (because of the interleaved
apply-path test) produced a *fresh* dispatch instead of the fallback, because the dedup key had already
changed - the old "proposed" answer was for a conflict state that no longer existed. Re-running the test
without that cross-contamination (nothing else touching master between "proposed" and the reject press)
confirmed the fallback behaves exactly as designed.

**Cleanup**: the disposable repository was deleted from the app host; all three synthetic goal records
were removed from the container; the two conflict-patch files `say_conflict_card()` wrote were removed
from `/data/reviews`; no project claim was left held. The container was restarted cleanly after each of
the three installs (`docker logs` shows a clean `вебхук: слухаю порт 8099` / `бот: aaa_openhands_bot ...`
startup each time, no tracebacks) and continued serving the rig's real, unrelated in-flight tasks
throughout - confirmed live in the logs across all three restarts.

### Open items, disclosed rather than hidden

- The outbox-override wording is a measured improvement, not a proven guarantee - see defect 2 above.
  A future session repeating this verification a few more times would firm up the real leak rate; nothing
  in the current design depends on the wording being perfect, since an empty diff is always read as
  `blocked`.
- `apply_conflict_patch()`'s merge/cleanup bookkeeping is a deliberate duplicate of
  `git_finish_branch()`'s own tail, not a shared extraction - noted in the code itself as the trade taken,
  for a future session to reconsider if the two ever need to drift together.
- The Telegram card's diff link (`REVIEW_URL`) points at the room's own `cid`, exactly like
  `say_verdict()`/`ask_merge()` already do - it was not confirmed that the panel itself renders a
  conflict-resolver's diff specially (out of scope: the task's own bar for "reviewable as a normal diff"
  is met by the patch file `send_document()` already attaches to the card, which was verified delivered).
