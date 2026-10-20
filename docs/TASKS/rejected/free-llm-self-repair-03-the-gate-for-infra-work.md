---
id: free-llm-self-repair-03-the-gate-for-infra-work
project: free-llm
source: owner-request
severity: major
depends_on:
  - free-llm-self-repair-02-a-verdict-a-machine-can-read
  - rig-canvas-24-branch-helpers-assume-master
evidence:
  - "`rig-canvas-23-ask-merge-wired-guarded` (done, 2026-09-12) established the current gate and it is the
    right one: `maybe_redrive_goal` returns `\"plan_closed\"`, `maybe_offer_merge` reads the branch's real
    state with `branch_is_empty`, and only a branch holding a real commit gets `ask_merge`'s card. An empty
    branch gets an honest notice naming `rig-canvas-19`; an unreadable branch gets neither and is retried
    next poll. Nothing auto-merges, and the card's own docstring records why the gate sits in
    `merge_allowed` rather than in the question: four different paths do the merging."
  - "`rig-canvas-25` (commit 4056acc (archive: «Native worktree branch rename + tags, and an independent review…»), tonight) added the second half - a «незалежний рев'ювер» button on
    `ask_merge`'s keyboard that starts `start_reviewer`, plus `collect_reviewer_verdicts` called from
    `events_loop`, which is the missing caller that turns a reviewer's finished verdict into the task's own
    card. Before it, `reviewer_verdict`/`say_verdict`/`retire_reviewer` had zero callers beyond their own
    definitions."
  - "It is still a **button**, and `rig-canvas-19` already names the gap: `start_reviewer` has no
    on-completion trigger - \"nothing calls `start_reviewer` when a room's `execution_status` becomes
    `finished`. So a review never starts unless a person happens to try to merge first, and every one of
    tonight's seven rooms sat with `reviews: 0` simply because nobody had pressed that button.\" Its revised
    acceptance lists this as item (2) of three."
  - "`merge_allowed` (bridge.py:7753) requires `review_ok` **and** `test_green is True`, with one escape:
    `test_green is None` falls through to `diff_is_docs_only`, and \"a diff with no code (text only)\" is
    merged with no run at all. Its comment says why - \"a suite that does not exist for this project is not
    'unknown' - it is inapplicable\" - which is sound for an application repository and is not sound for
    this one, where `docs/TASKS/*.md` is the rig's own audit trail and `SETUP-NEW-RIG.md` is an instruction
    a person follows on a real host."
  - "`rig-canvas-24-branch-helpers-assume-master` (open): `branch_load`/`branch_summary`/`diff_is_docs_only`
    hardcode `master`. `/srv/git/free-rig.git`'s `symbolic-ref HEAD` is `refs/heads/main` (read live,
    2026-09-12). So without `rig-canvas-24`, every free-llm room lands in exactly the `components/pie-js`
    hole `rig-canvas-23` documented: `rev-list --count master..<branch>` fails with \"unknown revision\",
    `branch_load` reads it as `None`, and `maybe_offer_merge` silently does nothing, every poll, forever."
  - "Blast radius is not symmetric with the application projects, and it is measurable: `room_keys.py`
    records that every caller on this rig - \"the bridge, the panel, the conversation MCP, all seven rooms\" -
    goes through the LiteLLM gateway on 104. A wrong React component breaks a page. A wrong gateway config
    stops every canvas room, the bridge that would report it, and the independent reviewer that would have
    caught it - the reviewer runs on the thing it is reviewing."
  - "`room-outcome-audit.timer` fires every 5-9 minutes on 109 and can delete a room and dispatch a fresh
    one against the same task unattended (`rig-canvas-19`'s flag; already fired for four tasks this
    session, per `room-audit.json`). It is keyed on tasks, not on projects."
acceptance: "a free-llm room's finished state starts an independent review automatically rather than waiting
  for a button; `merge_allowed` refuses a free-llm branch that has no bridge-measured red-before-green pair,
  with no docs-only escape for any diff touching `docs/TASKS/`; `ask_merge`'s card for a free-llm branch
  names the base and head verification lines and the reviewer's verdict, so the person pressing it is
  deciding on evidence rather than on a room's say-so; approving the branch and pushing it to
  `/srv/git/free-rig.git`'s `main` are two separate taps, not one, so a merge decision never silently writes
  to the mirror; `room-outcome-audit` never re-dispatches a task whose project is `free-llm`; and merging is
  not deploying - no room, no timer, and no push button on this card runs `oh-apply-config`,
  `stacks-backup`, `systemctl restart litellm` or any write under `/etc/litellm`."
generated_by: owner-request
proposed_on: 2026-09-12
owner_decision: "2026-09-28: deferred with self-repair-00"
---

# The human gate stays, and for infra it gets stricter, not looser

`rig-canvas-23` did the right thing two days ago: a merge is only ever *proposed* to a person, the proposal
is gated on the branch actually holding a commit, and an empty branch gets an honest notice instead of a
decorative button. `rig-canvas-25` then wired the independent reviewer to that same keyboard. Nothing in
this proposal weakens either. The argument here is that for free-llm both need to be **stronger**, and the
reason is not caution in the abstract - it is a specific asymmetry.

## The asymmetry, plainly

When a vicus room gets a change wrong, the reviewer still works, the bridge still reports, the panel still
renders, and a person finds out. `rig-canvas-19`'s own worked example is exactly this: a room broke two
applications' JavaScript boot, and an audit found it - late, but it found it, using tools that kept
working because nothing the room touched was underneath them.

free-llm is underneath them. `room_keys.py` records that the bridge, the panel, the conversation MCP and
every room all call the same gateway. A wrong change to `devtools-stacks/litellm/*` or `bridge.py` takes
down the mechanism that would have reported it, including the independent review subagent - which is an LLM
call, through that gateway. **The reviewer cannot be relied on to review a change that, if wrong, disables
the reviewer.**

This is the concrete reason `-00` draws the first scope at provisioning-class tasks and keeps gateway and
bridge work out. It is also why the gate below is arranged so that the *human* is deciding on evidence
rather than on a verdict, because the verdict's independence is exactly what a bad infra change can remove.

## What is proposed

### 1. The review starts on `finished`, not on a button - for free-llm, mandatorily

`rig-canvas-19`'s revised acceptance already names this as item (2), and `rig-canvas-25` built everything
needed for it: `start_reviewer` works, `collect_reviewer_verdicts` is now called from `events_loop`, and
`retire_reviewer` closes it out. The missing piece is the trigger.

For application projects, making review automatic on `finished` is a judgement call about noise. For
free-llm it is not optional: a room whose work nobody reviewed and whose merge card nobody pressed sits
indefinitely, and `room-outcome-audit` may meanwhile delete and re-dispatch it (see 5).

### 2. No docs-only escape for the audit trail

`merge_allowed`'s `diff_is_docs_only` bypass is correct for `vicus`: text cannot break a PHPUnit suite. It
is wrong here in two different ways.

* `docs/TASKS/` is this rig's evidence. A room editing the `evidence:` or `acceptance:` of the task it is
  being judged by is editing the ruler. The `rig-tasks` skill already forbids rewriting `acceptance`
  ("that is swapping the criterion") and already instructs the agent to move its own file into `done/` at
  step 7 - which for a self-repair room means the room closes its own case. Proposed: a free-llm room may
  append findings to its task file and must not move it; a person moves it to `done/` at merge time, which
  is also the moment they have read the diff.
* `SETUP-NEW-RIG.md`, `bootstrap.sh`'s documented steps and `keys.md` are instructions a person executes on
  a real machine. "Text" is not "harmless" in a repository whose text is an operating procedure.

Concretely: for `project: free-llm`, `diff_is_docs_only` returns `True` only when the diff touches nothing
under `docs/TASKS/` and nothing named in a small list of operational documents. Everything else needs the
pair from `-02`.

### 3. `rig-canvas-24` first, or none of this fires at all

`/srv/git/free-rig.git` is on `main`. `branch_load` asks for `master..<branch>`. That is the pie-js failure
verbatim, and `rig-canvas-23` already documented how it degrades: `None`, "do nothing this cycle, try again
next poll" - safe, and silent forever. A free-llm self-repair pipeline built on top of it would appear to
work and would never produce a single merge card. `rig-canvas-24` is listed as a dependency rather than a
note for that reason.

### 4. The card carries the evidence, not the conclusion

`ask_merge`'s card for a free-llm branch should show, in the message a person actually reads:

```
base <sha8>  Tests: 2 passed, 1 failed   (scope=bootstrap, LXC 15x)
head <sha8>  Tests: 3 passed, 0 failed   (scope=bootstrap, LXC 15x, same container)
reviewer: <verdict, one line>
files: <n> changed, none under docs/TASKS/
```

The base line is the one that matters and it is the one a person would otherwise never see. `rig-canvas-19`
caught a room that "reported success by running the wrong test suites"; a card that shows only the green
half reproduces that failure with better formatting. Both halves, measured by the bridge per `-02` part E,
or no card.

### 5. `room-outcome-audit` must not own free-llm

It is keyed on tasks. It has already deleted and re-dispatched four this session with nobody pressing
anything. A free-llm room being silently replaced by a fresh one - after `-01`'s reaper has destroyed the
first one's container, carrying its evidence - is a mechanism that converts a supervised experiment into an
unsupervised one. Proposed: an explicit project exclusion, checked in `replace_stranded()` and in the main
loop, not a convention.

### 6. Merge is not deploy, and this needs saying because it is currently implicit

Landing a branch on `/srv/git/free-rig.git`'s `main` changes nothing on 104, 109 or 105. Something has to
carry it there - `oh-apply-config`, `stacks-backup`, a `bootstrap.sh --apply`, a `docker restart`, a
`systemctl restart litellm`. Every one of those is a separate human decision, and tonight's own work is
already the pattern: `rig-host-01`'s fix was proven on throwaway LXC 121 and committed; nothing applied it
to 109 automatically.

No room runs a deploy step. No timer runs a deploy step on a room's behalf. The room's branch is a
proposal; the deploy is a person's action, taken after they have read the card in 4.

### 7. The room does not push - but a person can, with one more tap, in the same thread

Stated in `-01` and repeated here because it is a gate property, not a sandbox property: a room that can
push to `/srv/git/free-rig.git` has bypassed every item above. The branch comes back as a bundle at
teardown - but "landed by the human path" should not mean the owner drops out of Telegram and runs git by
hand, because that is exactly the kind of out-of-band step this rig's own history shows gets forgotten or
done inconsistently (`rig-model-21`'s stale-deny backlog, `rig-notify`'s uncommitted-mechanism gap - both
were real work that happened somewhere other than the tracked, reviewed path).

So: once `ask_merge`'s card is approved and (for free-llm, per item 1) the reviewer's verdict is positive,
the card gains a **second, separate** button - "запушити в main" - distinct from the merge decision itself.
Pressing "злити в master" only means *this branch is good*; it does not by itself write anything to
`/srv/git/free-rig.git`. Pressing the push button is what actually applies the bundle on the mirror side and
pushes `main` forward - a single, logged, attributable action, visible in the same thread as the review that
justified it, rather than a silent thing that happens elsewhere or a manual step the owner has to remember to
go do. If "запушити в main" is not pressed, the approved branch simply waits - same as an approved-but-unmerged
branch already can today.

This keeps the three decisions genuinely separate, each with its own tap: **is the branch good** (merge
card) -> **does it become part of `main`** (this button) -> **does `main` actually change anything on a live
host** (item 6, always a separate, later, manual action - `oh-apply-config`/`stacks-backup`/a restart -
never a button on this card, because that is a different risk class entirely and conflating it with "push"
is exactly the "merge is not deploy" mistake item 6 exists to prevent).

## What this deliberately does not propose

* **A stricter gate for the application projects.** Everything above is scoped to `project: free-llm`.
  `rig-canvas-23`'s behaviour for vicus/kontrl/pie-js is unchanged.
* **A second review mechanism.** `rig-canvas-25`'s commit message is explicit that the merge button's
  review-missing fallback and the new button call the same `start_reviewer` - "no second review mechanism".
  Adding one would be the wrong direction; the change here is a trigger, not a pipeline.
* **Any weakening of `merge_allowed`.** The only changes proposed to it are refusals.

> A draft, not a task. Written 2026-09-12 at the owner's direct request. `rig-canvas-23` and `rig-canvas-25`
> were read in full; the `main`-vs-`master` fact was read live from `/srv/git/free-rig.git` on the app host.
> Nothing on this rig reads `docs/TASKS/proposed/`.

## Closed 2026-10-13 (triage): merged into free-llm-self-repair-00-can-a-room-fix-this-rig

Every requirement and acceptance item was carried to the target under `## Merged from free-llm-self-repair-03-the-gate-for-infra-work.md (2026-10-13)`.
