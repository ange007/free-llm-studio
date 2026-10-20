---
id: rig-overseer-2026-10-18-overseer-drafts-land-untracked-and-nothing-triages-them
project: free-llm
source: measurement
severity: important
depends_on: []
evidence:
  - "Where the drafts go (read 2026-10-18): devtools-stacks/host-scripts/rig-overseer:93,104 - `RIG = $RIG_ROOT or /mnt/mega/free-llm`, `PROPOSED = $RIG/docs/TASKS/proposed`. That is the MEGA-synced tree, i.e. the owner's working checkout. The script writes the file and never runs git (grep: no `git` call in the file), so every draft is an untracked file in the checkout, on whatever branch or detached HEAD it happens to be on."
  - "State of the main checkout on 2026-10-18: 46 untracked files in docs/TASKS/proposed/, 20 of them overseer drafts (2026-09-24 .. 2026-10-16) that existed nowhere in git, the rest owner-requested or agent drafts. Next to them 27 untracked STALE copies of tasks git already holds in done/ or docs/TASKS/ with newer text (MEGA sync brought them back). The overseer's `already_filed()` (rig-overseer:781) lists the directory, so a resurrected stale copy counts as 'filed'."
  - "Nothing reads them: the draft's own footer says 'no mechanism on this rig reads docs/TASKS/proposed/'; the unit rig-overseer.service/.timer (20:40 daily) only writes; the only consumer is the owner-started rig-proposals skill. Result: the same fault came back for 8 passes ('Seen again ... pass 8', 2026-10-01 review-lane probe draft) with nobody deciding."
  - "Value of what was filed, measured by triaging all 20 on 2026-10-18 against the live rig: 0 still true, 20 rejected (9 duplicates of tasks that already exist, 5 already fixed or already as wanted, 6 noise or by design; 10 of the 20 trace to the digest stating a fact wrongly - see rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults). The flow costs a person one verification per draft and has produced no accepted work."
  - "The dedup is blind to closures: `already_filed()` reads only proposed/, and the prompt's ALREADY FILED block (rig-overseer:672-674,812) never shows done/ or rejected/, so a fault closed as noise is re-filed under a new title the next night (deepseek-v4.1-flash was filed on 10-08 and again on 10-12)."
acceptance: "After one nightly pass that names a finding, (1) `git status` of the canonical tree shows no untracked overseer file: the draft reaches git in a commit of its own (or the proposals list of the panel, rig-panel-2026-09-27-the-owner-can-read-and-decide-proposals-in-the-panel) within that pass; (2) the pass's prompt carries the ids and one-line reasons of every task closed or rejected in the last 30 days, and a finding that restates one of them is recorded as a recurrence line on the closed file instead of a new draft; (3) a draft older than 7 days with no decision is reported once in the daily message with its age. Proven by two passes over the same unchanged digest: one committed draft, zero untracked files, no second file."
generated_by: claude
proposed_on: 2026-10-18
priority: P1
estimate_h: 4
triage: "2026-10-19: built and installed (merge ff0bc1c8 (archive: «Merge branch 'fix/overseer-drafts' into ship/ov»), fix/overseer-drafts): host-scripts/overseer_drafts.py commits each draft to the branch overseer-drafts with plumbing (the checkout is untouched), the prompt's ALREADY FILED block reads closed and queued ids from git, a draft undecided after 7 days is named once; tests/test_overseer_drafts.py; rig-overseer, overseer_drafts.py and overseer_facts.py on CT 109 match the repo (rig-overseer md5 d3ba3b8a, 2026-10-19). Awaiting live proof: no nightly pass has run since the install (next 20:40); the acceptance is two passes over the same unchanged digest giving one committed draft, zero untracked files and no second file. Also open: a fetch in the canonical checkout so main's closures reach the prompt"
---

# Overseer drafts land untracked in the owner's checkout and nothing triages them

## Why

The overseer was designed so a person sees the draft without logging in, so it writes into the MEGA tree.
The cost is that a draft is a loose file: not reviewed, not in history, resurrected by sync after it is
moved, and invisible to the repo's own listing (`BACKLOG.md`, `git ls-tree`). It also never learns what
was decided about its earlier drafts, so it refiles.

## What to do

1. **Landing.** Keep writing under `docs/TASKS/proposed/` but commit it: after `write_drafts`, the
   pass commits the new `rig-overseer-*.md` files through the bridge's task-file git path (the one that
   already commits task files in a commit of its own and refuses a dirty tree except for CR-only dirt),
   on the branch the rig repo's line uses. If the panel proposals page lands first, post the draft there
   and let the page do the commit.
2. **Close the loop.** Build the ALREADY FILED block from `proposed/` plus the ids and `triage:`/`outcome:`
   lines of `done/` and `rejected/` from the last 30 days. `note_recurrence` then also accepts a closed id.
3. **Do not let a draft rot.** The daily message lists drafts with no decision after 7 days, once.

## Not in scope

Deciding drafts automatically. A person (or the rig-proposals skill) still verifies and promotes or
rejects; this only makes sure there is something to decide on and that a decision is remembered.

## Implementation (2026-10-19, branch fix/overseer-drafts - not installed yet)

Smaller than the plan above, because no proposals page exists (rig-panel-2026-09-27 is still a draft) and committing into the
owner's checkout is unsafe: the live canonical tree stands on a detached HEAD with 34 untracked and several modified live files.

- **Landing.** `host-scripts/overseer_drafts.py::land` makes ONE commit on the branch `overseer-drafts` with git plumbing (private
  index, `commit-tree`, compare-and-swap `update-ref`). The checkout's HEAD, index and working tree are not touched, so `git status`
  has no overseer file, and nothing races the owner's edits. It stacks on the branch tip while that tip is unmerged, else starts
  from the line. A person merges the branch (or cherry-picks a commit) to promote. When the panel proposals page lands it should
  list this branch next to `proposed/`.
- **Close the loop.** `read_index` reads queued, proposed and closed ids from git on `HEAD installed main origin/installed
  origin/main` (+ the drafts branch), never the working tree. The prompt's ALREADY FILED block lists every task closed in the last 30
  days with its `outcome:`/`triage:` line, plus the queued and proposed ids. A restating finding (the pass's `same_as`, or a title slug that
  matches an overseer id) becomes a dated "Seen again" line on the closed or proposed file in the same commit; a queued task is
  never written; an unreadable index writes nothing.
- **Do not let a draft rot.** The daily message names each overseer draft undecided after 7 days once (`state.json` `aged_reported`).
- Tests: `tests/test_overseer_drafts.py` (throwaway git repos; the whole pass twice over one digest leaves one commit and a clean
  `git status`; closed, queued and slug restatements; unreadable index; 7-day note).
- Left for the operator: install (`rig/rig-ship`: the script plus two helper files to `/usr/local/lib/free-llm` on CT 109), a live
  `rig-overseer --force --no-send` reading, and `git fetch` in the checkout so the operator's `main` closures reach the prompt. Close
  this file as done after that proof.
