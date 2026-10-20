# validate-refused-is-not-a-fail

Was `rig/.validate-refused-is-not-a-fail.py` (509 KB) - a whole-file patch: the script carried a
base64/gzip copy of the entire pre-patch `devtools-stacks/oh-telegram/bridge.py`, checked in as its
own "anchor" (an md5 of the whole file), against the rig-change rule of exact anchors plus
replacement hunks. That is noise for grep and for agents reading `rig/`; the change itself already
shipped and lives in git history.

- Fix commit: `4332c83` - "feat: the gate checks changed files before review, and lints them where
  the project configures a linter"
- Target it patched: `devtools-stacks/oh-telegram/bridge.py` (a validate REFUSED, i.e. the checker
  never ran, was being scored the same as a real FAIL; a bare/extension-less diff path was sent to
  `validate_code` at all)
- Task record: `docs/TASKS/done/rig-bridge-2026-09-29-changed-files-are-not-checked-before-review.md`

To see the actual diff: `git show 4332c83 -- devtools-stacks/oh-telegram/bridge.py`. The original
whole-file script is still recoverable from history: `git log --follow -- rig/.validate-refused-is-not-a-fail.py`.
