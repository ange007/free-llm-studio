---
name: rig-proposals
description: Review, verify and act on proposed changes in the free-llm rig - the drafts in docs/TASKS/proposed/ written by the overseer (rig-overseer), measurement passes, agents and owner requests. Read what was proposed, re-check whether it still holds, then promote it to the work queue, fix it directly, merge it into another, or reject it with a reason. Use when asked what the overseer or agents proposed, to triage the proposals backlog, or to change or implement a proposal.
---

# Proposals: from draft to decision

## Where proposals live and what the states mean

| state | place | who reads it |
|---|---|---|
| draft | `docs/TASKS/proposed/<id>.md` | nobody automatically. The overseer commits its drafts on the branch `overseer-drafts` of the rig repo (never into the checkout); `draft_path` refuses anything outside `proposed/`. Merge that branch into the line, then decide |
| queued | `docs/TASKS/<id>.md` | `rig-autodispatch` picks ready tasks from here (and the panel lists them) |
| closed | `docs/TASKS/done/<id>.md` | history. Frontmatter `status: done` or `status: rejected` or `status: superseded`, plus `outcome:` |

These are in the rig repo `~/Domains/free-llm-studio` (read `origin/future`; the local checkout lags).
Application projects keep their own `docs/TASKS/` too.

**Authors, from `generated_by:`:**
- `rig-overseer` / `overseer-opus-pass`: the overseer's daily digest pass (`devtools-stacks/host-scripts/rig-overseer`). Its drafts are on the branch `overseer-drafts` (`git log -p HEAD..overseer-drafts`, in the checkout the overseer runs against); the daily message names the commit and any draft waiting 7+ days. A closed task it restated carries a "Seen again" line - read it with the close reason before deciding.
- `measurement`, `analysis`, `investigation`: agent passes.
- `owner`, `owner-request`, `owner-report`: the owner's own words. **Never reject these without asking.**

## Listing
Use `rig-ops proposals` when the MCP has it. By hand:

```bash
cd ~/Domains/free-llm-studio && git fetch -q
for f in $(git ls-tree --name-only origin/future docs/TASKS/proposed/); do
  git show origin/future:$f | awk -v f="${f##*/}" '/^(severity|generated_by|proposed_on):/{printf "%s ", $2} END{print f}'
done | sort
```

Sort by severity first (major/blocker, then important, moderate, minor), then by age. Show the owner
the one-line problem sentence, which is the id, not the whole file.

## Verifying one proposal (always, before any decision)
A proposal is a claim from the day it was written. Many are already fixed, or were wrong.
1. **Read its `evidence`.** Re-measure the one or two facts the proposal rests on, today, on the live
   host (`rig-triage` has the routes).
2. **Search for a fix already made.** Run `git log origin/future --oneline -i --grep "<key words>"`, look
   in `docs/TASKS/done/` for the same problem under another id, and check the live code at the named
   file:line.
3. **Search for duplicates in `proposed/`.** One problem often has two or three drafts from different
   passes.
4. **Check its `acceptance`.** It must be one checkable sentence. If it is vague, rewrite it before
   promoting it. `rig-ops task_check(project, id)` runs the queue's own readiness check on it and says in sentences what a
   room could not do with it (promoting a task that fails it is refused on the Proposals page too); how to rewrite a task
   so that it passes is `.claude/skills/rig-task-writing/SKILL.md`, and a new task is filed with `rig-ops task_propose`, never by
   writing the file.

## Deciding

| finding | action |
|---|---|
| still true, worth doing, needs a room | **promote**: `git mv proposed/<id>.md docs/TASKS/<id>.md`. Add `depends_on:` if another task must land first. Autodispatch then picks it up. |
| still true, small and safe | **fix it now** with the `rig-change` skill, then close it as `status: done` with an outcome |
| already fixed | close: `status: done`, `outcome: "fixed by <commit> on <date>; re-measured: <fact>"` |
| wrong, or no longer relevant | close: `status: rejected`, `outcome: "<why, with the measurement>"` - **ask the owner first** if `generated_by` is an owner value, or if the change is a product decision |
| duplicate | close the weaker one: `status: superseded`, `superseded_by: <id>`. Carry any unique evidence into the survivor. |
| needs an owner decision | leave it in `proposed/`, add a `## Question for the owner` section, and ask |

- Closing always means `git mv` to `docs/TASKS/done/` plus the frontmatter change. Never delete a
  proposal; its history is evidence.
- **Order matters:** first `git mv`, then edit the frontmatter, then `git add` the **destination**
  path. `git mv` stages the file's content as it was at the moment of the move, so an edit made before
  the move stays unstaged. That happened on 2026-09-27 (c880509 moved two drafts without their `status`).
  Check `git diff --cached` before committing.
- Editing a proposal is fine: sharpen the evidence, fix the acceptance, split one into two. Keep the id
  stable. Rename only if the problem sentence was wrong, and then leave `superseded_by` behind.
- Commit through a temp worktree on `origin/future`, with a message like
  `triage: promote 3, close 5 (already fixed), reject 1 - <one line why>`.

## A triage pass (when asked to "go through the proposals")
1. List all of them and group them by area (the `rig-<area>-` prefix) and by problem.
2. For each group, verify, then decide as above.
3. Batch the questions that are the owner's to decide into one message. Do not ask one at a time.
4. Report numbers: promoted N, fixed N, closed as done N, rejected N, superseded N, waiting for the owner N, each with ids.
