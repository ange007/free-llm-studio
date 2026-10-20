---
id: rig-bridge-2026-09-30-a-blocked-room-with-artefact-only-branch-shows-mergeable
project: free-llm
source: measurement
severity: important
touches: [rigcore/merge/policy.py, rigcore/gate/hygiene.py]
evidence:
  - "Room 55e3c847 (task pie-js-25-the-desktop-e2e-suite-has-26-standing-failures, components/pie-js): the
    goal record says outcome `blocked` (\"the problem was not solved\"), yet /api/dash/rooms gave
    merge_ok=true, merge_why \"components/pie-js: Tests: 492 passed (492)\", hygiene \"чисто - нічого
    зайвого\", and the merge card opened with \"Задача закрила план\" and offered \"злити в future\"."
  - "Its branch holds two auto-commits adding test-results/.last-run.json, ~16 test-results/*/error-context.md
    and rebuilt examples/pie-core.js / examples/pie-element.js - no source fix."
  - "`merge_allowed` never read the room's own `outcome`; `HYGIENE_JUNK_DEFAULT` had `coverage/` but no
    Playwright/nyc artefacts; nothing asked whether the diff held any non-generated file."
acceptance: "merge_allowed is False with merge_why \"кімната сама каже: <state> - <note>\" for outcome
  blocked/partial/wrong-task; test-results/, playwright-report/, blob-report/, .nyc_output/, *.tsbuildinfo and
  .last-run.json are hygiene junk; a branch whose every changed path is junk or generated (examples/*.js,
  dist/, build/, vendor/, *.min.*, the project's .freellm/readignore) is refused as \"немає змін коду\"; a
  real source fix with outcome done stays mergeable. Unit tests for all four on LXC 109."
---

## What changes
- `rigcore/merge/policy.py`: `room_outcome_blocks(row)` (first check in `merge_allowed`, so
  `automerge_conditions` inherits it) and `branch_without_source_change(cid, projects, branch)`.
  An unreadable diff is unknown and blocks nothing.
- `rigcore/gate/hygiene.py`: `path_is_generated` (the read hook's notion in
  `canvas-workspace/deny-generated-reads.py`, restated because that script is not importable; keep the
  two in step) and `path_is_junk`.
- `bridge.py`: the six artefact patterns in `HYGIENE_JUNK_DEFAULT` (not moved yet); `ask_merge` opens with
  "Задача НЕ закрила план (<outcome>)" and "не готова до злиття" when the outcome blocks.
- `moves.json`: the four new public names.

## Not done
- `docs/TASKS/*.md` inside a branch counts as a source change (a `.md` is not junk or generated).
  55e3c847's diff against its merge-base carries the task file itself, so rule 3 alone would not have
  refused it; rule 1 does.
- An empty outcome (the room never called the tool) blocks nothing: older and manual rooms have none.

## Outcome (2026-09-30)
Tier 1 on LXC 109 (slot merge-gate): 1487 passed, 4 skipped; new file
`tests/test_merge_gate_blocked_and_artefact_branches.py` (9 tests). Live read-only check on 109 with the new
code: 55e3c847 now gets "кімната сама каже: blocked - ..." (was merge_ok=true). Not installed; the operator
deploys with `devtools-stacks/rig-core/install --ref <sha>` plus a bridge.py patch for the constants and card.
