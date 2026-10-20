# rig-autodispatch-2026-09-27-breaker-replaces-cap-and-gap

Was `rig/.rig-autodispatch-2026-09-27-breaker-replaces-cap-and-gap.py` (118 KB) - a whole-file patch:
the script's own docstring says why ("fragmenting that into a dozen brittle string anchors across a
1300-line file was a worse bet than one whole-file swap gated on an exact pristine-md5 match"), but the
result is still a full copy of the pre-patch target sitting in `rig/`, against the rig-change rule of
exact anchors plus replacement hunks. The change itself already shipped and lives in git history.

- Fix commit: `e270a55` - "fix: rig-autodispatch's daily cap and dispatch gap throttled real work now
  that a failure breaker bounds it"
- Target it patched: `devtools-stacks/host-scripts/rig-autodispatch` (`MAX_PER_DAY` 4 -> 200,
  `MIN_GAP_MIN` 45 -> 0 plus a new `FAILURE_MIN_CALLS` breaker, `BUSY_STATES` gains
  `waiting_for_confirmation`) - confirmed present at `FAILURE_MIN_CALLS`, `MAX_PER_DAY = int(os.environ.get("AUTODISPATCH_MAX_PER_DAY", "200"))`
  and `waiting_for_confirmation` in `BUSY_STATES` on `origin/main`.
- Task record: `docs/TASKS/done/rig-host-2026-09-27-a-handover-room-with-no-project-tag-slips-the-lock.md`

To see the actual diff: `git show e270a55 -- devtools-stacks/host-scripts/rig-autodispatch`. The
original whole-file script is still recoverable from history:
`git log --follow -- rig/.rig-autodispatch-2026-09-27-breaker-replaces-cap-and-gap.py`.
