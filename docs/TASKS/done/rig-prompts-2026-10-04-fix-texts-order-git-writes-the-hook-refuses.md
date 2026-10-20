---
id: rig-prompts-2026-10-04-fix-texts-order-git-writes-the-hook-refuses
project: free-llm
source: independent-review
severity: major
depends_on: []
evidence:
  - "rigcore/gate/hygiene.py:322-324: the hygiene fix text says 'Прибери це з дерева (`git rm`, або поверни
    видалене з бази) і подай знову'. deny-git-writes.py refuses `git rm` (its verb list, lines 58 and 112)."
  - "rigcore/gate/rounds.py:416-419: the pre-review text says 'Поверни тести (`git checkout <база> --
    <файл>`)'. deny-git-writes refuses `checkout`."
  - "rigcore/merge/conflicts.py:73: the conflict brief's step 1 is `git merge --squash`. deny-git-writes refuses
    `merge`. It is dormant (0 conflict-resolver records on 109), so it fails on its first use."
  - "Measured on the 91 newest conversations on 109 (2026-10-04): 69 user messages in 36 rooms carry the hygiene
    text. 16 terminal git-write attempts and 12 `git write refused by hook` observations come after a hygiene
    message in the same room."
  - "deny-git-writes.py:121-126 answers every refusal with '... Report what changed (`git status`, `git diff`)
    and stop there.' For a weak model 'stop there' reads as 'stop the task'."
  - "Four texts tell the room to write a root PLAN file: workspace skill rules 38-39 (`PLAN.md`), i18n
    `ladder_save_plan` (PLAN.md), `rereading_files` (`PLAN-*.md`) and dedupe-reads.py:186 (`PLAN-*.md`). Hygiene marks any new root file outside HYGIENE_ROOT_CONFIG_ALLOW (bridge.py:5509) as
    'новий файл у корені проєкту, не зі знаних конфігів' (hygiene.py:209-219). 12 delivered fix messages in the
    91 rooms flagged a root `PLAN*.md`. findings_task already uses docs/plans/PLAN-review-<cid>.md."
acceptance: "(1) A tier-1 test feeds every model-facing fix text (hygiene, pre-review, done-refusal, conflict
  brief) and every hook refusal through deny-git-writes' own classifier, and none of them names a command it
  refuses; (2) hygiene does not flag `docs/plans/PLAN-*.md`, and every text that asks for a plan names that
  path (grep test over i18n.py, the skill template and dedupe-reads.py); (3) over the next 15 rooms that get a
  hygiene or pre-review fix, git-write refusals after the fix message are 0 (baseline 12 in 91 rooms)."
generated_by: independent-review
proposed_on: 2026-10-04
---

# Fix texts order git writes the hook refuses

## Why

The rig's own fix messages tell the room to run `git rm`, `git checkout` and `git merge`. The git hook refuses all three, then tells the room to "stop there". The room also gets told to keep a plan in a root `PLAN.md`, and the hygiene gate then sends that file back as junk.

A weak model given two orders that cannot both be obeyed spends the round on them. This is part of why only 5 of 81 rejections are ever followed by an approval.

## Stages (one slice)

- **Fix texts.** Replace them with commands the hooks allow (`docs/research/2026-10-04-model-instructions-by-role.md` R9):
  - a new root or junk file: `rm <path>`;
  - a deleted test: `git show <base>:<path> > <path>`;
  - drop "подай знову": nothing can be submitted.
  - The conflict brief: the bridge prepares the squash-merge in the resolver's tree before the room starts. Step 1 becomes "run `git diff --name-only --diff-filter=U`".
- **Hook text.** `reason_git` per R12: say what the rig does and how to undo a file, then end with "Keep working."
- **One plan path.**
  - `docs/plans/PLAN-<task>.md`, in skill rules 38-39, `ladder_save_plan`, `rereading_files` and `dedupe-reads`.
  - Hygiene ignores `docs/plans/`.
  - `records.plan_names`/`open_plan_items` already find a plan by name under any directory.
- **Test.** For every model-facing fix text and hook reason, run each command it shows in backticks through `deny-git-writes.judge_text`; none may raise `Refuse`.

## Out of scope

- The fix-round message as a whole (which task, which round): `rig-prompts-2026-10-04-a-fix-round-forgets-the-task-and-restates-old-fixes`.
- Moving these texts to English is part of `rig-prompts-2026-10-04-injected-hints-contradict-the-brief`. Do the wording here, in whichever language the file holds today.

## Outcome (2026-10-04): built and tested, not installed

Moved to `done/` on the owner's instruction; acceptance (1) and (2) are met by tests, (3) counts the next 15
rooms that get a hygiene or pre-review fix after the install (steps in
`rig-prompts-2026-10-04-a-fix-round-forgets-the-task-and-restates-old-fixes`, Outcome).

**What changed.**
- Hygiene (`gate/hygiene.hygiene_fix_note`): one numbered English line per file - `rm <path>` for a root or
  junk file or a big binary, `git show <base>:<path> > <path>` (with the listing command) for a mass delete.
  No "submit again". `is_plan_path`: nothing under `docs/plans/` is ever junk.
- Pre-review (`gate/rounds.pre_review_fix_note`): a deleted or emptied test is restored with
  `git show <base>:<path> > <path>`; a dependency missing from the lock file is removed or `install_deps(app,
  worktree)` is called. The round-reset message and its reasons are English (`worse_reasons(lang="en")`; the
  card keeps the Ukrainian ones).
- Conflict resolver: the bridge runs the squash-merge in the resolver's tree before its first message
  (`merge.conflicts.prepare_conflict_tree`, `start_conversation(before_brief=...)`); step 1 is now
  `git diff --name-only --diff-filter=U`. The brief is 173 words (was 463) and no longer needs "ignore the
  outbox note", because a resolver gets none.
- `deny-git-writes.reason_git` (R12): what the rig does, how to undo a file (`git show HEAD:<path> > <path>`,
  `rm <path>`), "Keep working." The `git write refused by hook` prefix stays, so refusals are still countable.
- One plan path, `docs/plans/PLAN-<task>.md`: skill rule 37, `ladder_save_plan`, `rereading_files`,
  `dedupe-reads`. `big-read-guard` names `rg -n` and both `view_range` and `sed -n`, without "say so out loud".
- Skill rule 41: how to undo a file without git writes.

**Tests:** `tests/test_fix_texts_order_no_refused_git_write.py` (8) runs every backticked command of every
model-facing fix text, hook refusal, hint and the skill through the real hook's `decide()`: none is refused
(the hook's own echo of the refused command excepted); the same check over the pre-fix files finds `git rm`,
`git checkout` and `git merge --squash`; hygiene keeps flagging a root `PLAN.md` and never `docs/plans/`; every
plan path in the skill, the hints and dedupe-reads is `docs/plans/PLAN-...`. Pre-fix code: 6 of 8 fail (the
two that pass are the skill check - the old skill showed no refused command - and the pre-fix proof itself).
