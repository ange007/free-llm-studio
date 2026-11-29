---
name: ws-plans
description: 'Plans as files with checkboxes: what a mark means, whose item it is, and why a tick without
  evidence is a wish rather than a result. Applies above all to PLAN*.md, **/PLAN*.md.'
triggers:
- план
- plan
- PLAN
- галочка
- checkbox
- пункт
- TODO
---

# ws-plans

## A plan is a file with checkboxes

Anything past a couple of steps gets its plan written in the project it concerns, under its plan
directory: `docs/TASKS/plans/PLAN.md`, or a specific name like `docs/TASKS/plans/PLAN-billing.md` when one
already exists — never the project root, which the rig's hygiene gate sends back as junk. Write the steps
as `- [ ]`, ticked to `- [x]` as they are done — chat scrolls away, a file survives and the user reads it
with `/plan`. Keep the same items in `task_tracker`: that is what `/todo` and the Canvas task panel read.

## A tick says both what was done and **who** did it

On 08-21 a review found a branch where seven of eight closed items were proven by tests that **were already in
master**. The evidence was real, the attribution false — the next reader of the plan would have decided this
branch built the billing.

So in the evidence line, separate the two:

```
- [x] Webhook idempotency — was already in master, I only verified it: `serverkit_run_tests app=vicus
      filter=WebhookIdempotency` -> 3 passed
- [x] Commission on finishing work — done by me (`WorkController::finish`), `filter=Commission` -> 2 passed
```

Evidence answers "does it work", attribution answers "did you do it". A report needs both answers.

## A plan's mark carries its meaning by itself

"Whose item" used to be decided by words (`Deferred`, `(person)`), and words are tied to a language: a plan in
English or worded differently, and the watchdog again counts somebody else's work as yours. So the meaning is in
the mark itself, and there is nothing to translate:

```
- [ ] an open item — yours, and you are the one to close it
- [x] done — with evidence: the command and its outcome
- [-] deferred — not now (one line: why)
- [@] somebody else's — only a person can do this (write what exactly is needed)
```

The watchdog counts only `- [ ]`. It does not see `[-]` and `[@]` as work, because they are not `[ ]` — no
keywords are needed for that.

Old plans with the words `Deferred:` and `(person)` still work — they remain as a fallback. But write a new
item with a mark.

## In a plan, write **whose** item it is

The watchdog counts every `- [ ]` as work left, and returns the goal to the task until there are none. So an
item you cannot close holds the task forever. A real case from 08-22: the plan held
`- [ ] User: push task/kontrl-github-actions-fe17a7c5` — the agent has no origin, and git writes are forbidden
to it by a hook, so that tick could never have appeared.

So every open item must be one of four:

```
- [ ] an ordinary item — your work, and you are the one to close it
- [ ] (person) push the branch to GitHub — not yours, the watchdog does not count it
- [ ] Deferred: waiting for a worktree — not now, and not counted either
- [x] done — with evidence: the command and its outcome
```

And separately: **if an item has already been done in another plan or another branch, close it where it
stands**, with a reference to where it was done. Four workflow items hung open in `PLAN-comprehensive.md`
while the files themselves were already in the branch — and the watchdog rightly counted that as work.

In the report at the end of a task, list what is left open and **why**: yours and unfinished, somebody else's,
or deferred. "Seven open" without that split says nothing to me or to you.

## A tick without evidence is a wish, not a result

You put the `- [x]` in the plan yourself, and it judges your own work. So by itself it is worth nothing: in one
day one run ticked 23 boxes while holding `Tests: 1 failed`, and another marked as done a workflow that calls a
tool which does not exist on the GitHub runner.

So every closed item must carry **evidence** — a line with the command and its outcome, in the plan itself:

```
- [x] Webhook idempotency — `serverkit_run_tests app=vicus filter=WebhookIdempotency`: 3 passed
- [x] Feature flags by tier — `serverkit_run_php` checked tariffAllows on three tariffs: ok
```

If there was nothing to verify with, write exactly that: "no verification, because …". That is honest and
visible. A tick with no evidence line reads as done to me and to the automation, and then turns out not to be.

Merging into master without a recorded green run is now **impossible** — the bridge will refuse. That is not
distrust of you, it is the same rule: the unknown is not green.

