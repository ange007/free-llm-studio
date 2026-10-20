---
name: safe-code-changes
description: >
  Change code so an interrupted conversation leaves nothing half-applied. Includes the
  never-commit-without-asking rule.
triggers: [git, commit, branch, revert, stash, uncommitted, diff, migration, crlf]
---

Nothing here is transactional. You edit files directly on a shared mount, and a
conversation can die mid-task — the LLM call times out, the sandbox is stopped,
the provider rate-limits. When that happens the half-finished edits stay on disk,
and a later conversation has **no memory** of what you were doing.

## The one hard rule: you do not commit

**Development here happens locally in the working tree. Nothing goes into git
without the user's explicit approval, every time.** Uncommitted changes are the
normal state of these repos, not a problem to be tidied away.

Forbidden without being asked, in any project repo:

```
git commit        git add / git stage      git switch / git checkout <branch>
git merge         git rebase               git push
git reset         git stash                git clean        git checkout -- <path>
```

`git add` is on that list deliberately: the staging area is how the user reviews
work before approving it, so putting things there speaks for them.

What you *may* run freely, because it only reads: `git status`, `git diff`,
`git log`, `git show`, `git branch --show-current`, `git ls-files`.

## Crash safety does not come from you

A timer on the host snapshots every project's sources into a **shadow git repo**
every 10 minutes — `/root/shadow-git/<project>.git`, with `--work-tree` pointed at
the project. It is a completely separate repository: it never touches the
project's own `.git`, index, branches, or `git status` output.

So a crash costs at most 10 minutes, and it costs it without needing you to
remember anything. Do not try to improve on this by committing.

If you have host shell access (LXC 109), the tools are:

```bash
shadow-status                          # all projects, snapshot count, last snapshot
shadow-log <project> [n]               # snapshot history
shadow-diff <project> [ref]            # working tree vs a snapshot
shadow-restore <project> <ref> <path>  # pull one file back (keeps a .before-restore copy)
```

From inside a conversation sandbox you generally cannot reach these. Report what
you need instead of improvising.

## Before touching anything: read the working tree, do not judge it

```
cd /workspace/<project>
git status --porcelain
git branch --show-current
```

Expect to find modified files that are not yours — that is the user's local work.
**Say what you see, then leave it alone.** Specifically:

- do not revert it, stash it, or "clean up" the tree
- do not commit it along with your own changes
- if your task overlaps a file that is already modified, say so before editing and
  let the user decide

## When you resume something

State out loud what you find before continuing:

```
git status --porcelain          # what is dirty now
git diff -- <files in scope>    # what the change currently looks like
```

If the working tree does not match what the task description expects, say so and
ask. Do not assume the earlier attempt finished, and do not start over on top of a
partial edit without pointing it out.

## Do not hand-roll "apply scripts"

Writing a shell script that re-applies edits is not safer: the script is one more
piece of unversioned state that can itself be half-run. The shadow snapshots
already cover this.

## Do not trust a large diff at face value

A diff that touches hundreds of files with **exactly equal** insertion and
deletion counts is almost never real work — it is a line-ending or encoding
rewrite. It has happened here at scale: 234 files, 31724 insertions and exactly
31724 deletions, all byte-identical once the CRs were stripped.

```bash
git diff --shortstat                       # equal +/- totals = suspicious
git diff --stat --ignore-all-space         # empty = whitespace only
diff <(git show HEAD:path | tr -d '\r') <(tr -d '\r' < path)   # authoritative
```

`--ignore-all-space` is **not** reliable for this — the byte-compare is. And note
that asymmetric totals mean real content is mixed into the noise: one package here
had 335 CRLF-only files hiding 18 files of genuine work.

Every repo carries `.gitattributes` with `* text=auto eol=lf`. Do not remove it,
and do not "fix" line endings by hand. Reporting a phantom diff is useful; acting
on one is not.

## Things that are NOT undone by a snapshot

- **Migrations already run.** Check `php artisan migrate:status` before assuming a
  migration still needs running; a partially applied one is visible there.
- **Installed dependencies** (`composer install`, `npm ci`) — re-running is safe
  and idempotent, so just re-run rather than reasoning about state.
- **Anything written outside a mounted project** — that is scratch and is
  discarded with the conversation.

## Generated output stays out of the tree

Regenerated on every run, never worth reporting as a change and never to be
committed: `playwright-report/`, `test-results/`, `storybook-static/`, `*.log`,
`storage/framework/views/*.php`, `storage/logs/*.log`, `tests/e2e/.auth/*`.

`tests/e2e/.auth/user.json` is a live session storageState — a credential. Projects here keep it
out of version control; if you find it ignored, leave it that way.

Do not delete the placeholder `.gitignore` files inside `storage/framework/views/`
and `storage/logs/`. Clear caches with `php artisan view:clear` / `cache:clear`,
never `rm -rf storage/framework/views/*` — that takes the placeholder with it and
un-ignores several dozen compiled templates.
