# changed-files-gate-bridge

Was `rig/.changed-files-gate-bridge.py` (508 KB) - a whole-file patch: the script carried a
base64/gzip copy of the entire pre-patch `devtools-stacks/oh-telegram/bridge.py`, checked in as its
own "anchor" (an md5 of the whole file), against the rig-change rule of exact anchors plus
replacement hunks. That is noise for grep and for agents reading `rig/`; the change itself already
shipped and lives in git history.

- Fix commit: `4332c83` - "feat: the gate checks changed files before review, and lints them where
  the project configures a linter"
- Target it patched: `devtools-stacks/oh-telegram/bridge.py` (`validate_gate_run()`: runs
  `validate_code` on a branch's changed files before the reviewer starts; a FAIL blocks
  `merge_allowed()` the same way a red test run does)
- Task record: `docs/TASKS/done/rig-bridge-2026-09-29-changed-files-are-not-checked-before-review.md`

To see the actual diff: `git show 4332c83 -- devtools-stacks/oh-telegram/bridge.py`. The original
whole-file script is still recoverable from history: `git log --follow -- rig/.changed-files-gate-bridge.py`.
