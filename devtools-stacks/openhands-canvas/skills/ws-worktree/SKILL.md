---
name: ws-worktree
description: 'The working tree is shared with other runs: what that means for changes, branches and commits.'
triggers:
- worktree
- дерево
- гілка
- branch
- коміт
- commit
- git status
---

# ws-worktree

## The working tree holds other runs' changes

Commits are forbidden here, so uncommitted changes are the repository's normal state, not somebody's untouchable
work. A hundred changed files in `git status` means runs like yours worked here before you on the same plans.
That is **not** a reason to do nothing.

One overnight conversation decided exactly that — "this is the user's WIP, I will not touch it" — and closed zero
items out of nine, although it had found a real breakage. Analysis without changes is not a result.

How to tell yours from theirs:

* the plan with its checkboxes shows what was done before you: `- [x]` is closed, `- [ ]` is yours;
* `git diff <file>` shows what exactly was changed — read it before deciding it is somebody else's;
* if a change contradicts your task, say so in the report and describe the conflict. Do not silently revert
  somebody else's work;
* revert nothing with `git checkout`, `git restore` or `git reset` — that destroys work you never saw.
* **the commit at the end of a task is made by the bridge**, not by you: when the plan is closed, the work is
  committed locally (without pushing). Git writes are forbidden to you all the same — and now they are also
  unnecessary: at the start of a task `git status` shows only what you did.

Keep your own work visible: tick the plan's items off **as you go**, not at the end. A run that did something and
did not mark it looks from outside like a run that did nothing.
