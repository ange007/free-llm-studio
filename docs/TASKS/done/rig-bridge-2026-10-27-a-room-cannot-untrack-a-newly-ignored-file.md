---
id: rig-bridge-2026-10-27-a-room-cannot-untrack-a-newly-ignored-file
project: free-llm-studio
source: measurement
severity: important
depends_on: []
evidence:
  - "Room 0e114731 (components/pie-js, pie-js-untrack-example-bundles) ended `blocked`: 'git rm --cached on the 7 bundles is refused by the tool
    hook (all git writes reserved for rig commit). Non-git changes complete: .gitignore has examples/pie-*.js ...'. The room before it, 26a4895e,
    ended `partial` for the same reason ('blocked by the git-write hook (rule 27)')."
  - "deny-git-writes.py ALWAYS holds `rm`: every `git rm`, `--cached` included, is refused, by design (a room never writes git)."
  - "git.git_commit_task (git.py:454-460 on installed) stages with `git add -A` then resets the junk pathspecs: `add -A` never removes a
    tracked file that is still on disk, ignored or not, so no room's work could ever take a file out of the index."
acceptance: "The rig's commit removes from the index (keeping on disk) every tracked file the branch's own .gitignore newly ignores - a rule
  line the branch's merge-base with the base branch lacks - and nothing the base already tracked-and-ignored; bounded; the hook answers
  `git rm --cached` with how to do it. tests/test_owner_fix_lands_2026_10_27.py (C), with a real repository on CT 109."
generated_by: operator
proposed_on: 2026-10-27
done_on: 2026-10-27
---

# A room cannot untrack a newly ignored file

## Fix
- `git.untrack_newly_ignored_cmd(root)`, run by `git_commit_task` after the junk reset: tracked files the ignore rules match now
  (`ls-files -ci --exclude-standard`) whose matching rule (`check-ignore -v --no-index`) is a line of an in-tree `.gitignore` that the
  merge-base with the base (`base_branch_cmd`, the one base rule) does not have -> `git rm --cached` (at most `UNTRACK_MAX` = 500). Rules from
  `info/exclude` / `core.excludesFile`, quoted paths and files the base already tracked while ignoring are left alone. One log line names them.
- `deny-git-writes.py`: `git rm --cached` is still refused, with "add it to .gitignore; the rig's commit untracks what your branch newly
  ignores". No raw git write is opened to rooms; no client tool changed.
- Not done: "explicitly named by the room" (a file to untrack that is not ignored) - no channel exists without a tool change; nothing asked
  for it beyond the .gitignore case.

## After shipping (operator)
0e114731's branch already holds the .gitignore line; its next rig commit untracks the 7 bundles. The room is `finished` (blocked), so that
commit comes with a fix round: press "fix" on its card (the owner's fix now resumes it with his authority when pie-js has a place), with
the note that `git rm --cached` is no longer needed - finish and report done.
