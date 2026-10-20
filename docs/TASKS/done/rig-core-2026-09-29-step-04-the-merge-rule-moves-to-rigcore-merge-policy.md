---
id: rig-core-2026-09-29-step-04-the-merge-rule-moves-to-rigcore-merge-policy
project: free-llm
source: measurement
severity: important
depends_on:
- rig-core-2026-09-29-step-03-the-gate-moves-to-rigcore-gate
evidence:
- 'measured 2026-09-29 on origin/main 8b0cc14 (archive «fix - automerge_conditions() asks whether the review read the whole…») with python ast (docs/research/2026-09-29-rig-core-module-design.md
  section 1.1, 4.2): merge is the most-churned cluster - touched by 17 of 43 bridge.py commits since 2026-09-22
  (380e934 (archive «fix - auto-merge asks whether the review read the diff, and four…») and 8b0cc14 on 09-29 alone); the policy half is ~18 functions, ~520 lines (merge_allowed 71, automerge_conditions
  ~55, automerge_* checks, publish_merge_gate, owner_merge_overlap 80, crlf_only_dirt 38).'
- merge_allowed is patched in 11 test sites and merge_tree_clean in 11; automerge_conditions() is the owner's 'why
  not merged' answer (docs/research/2026-09-29-panel-information-architecture.md).
acceptance: merge_allowed, publish_merge_gate, merge_tree_clean, diff_is_docs_only, owner_real_dirt, owner_merge_overlap,
  crlf_only_dirt, merge_failure_text, readable_subject and the automerge_* functions live in rigcore/merge/policy.py;
  `rig/rigcore-move-check` passes against the parent commit, `rig/run-tests` tiers 1-3 are green on Linux with the
  parent's test count plus this step's new tests (layer test and `_legacy` ratchet included), `devtools-stacks/rig-core/install`
  reports every module and bridge.py md5-equal to origin/main on 109, and after the install `rig/panel-smoke` passes,
  `automerge_conditions()` for three recently reviewed rooms prints the same before and after, the next goal-watch
  run exits 0 and one real room reaches its card with no Traceback in `docker logs oh-telegram`.
generated_by: measurement
proposed_on: 2026-09-29
---

# Step 04: The merge rule moves to rigcore merge policy

Part of `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`; design `docs/research/2026-09-29-rig-core-module-design.md`.

The owner asked for this first, and it is the most contended code in the rig. The step freezes
merge-policy edits while it runs.

`crlf_only_dirt` is byte-identical in review-server. It moves here as a pure predicate, and the panel
imports it in step 31.

Risk: `automerge_conditions` is read live by the owner. The before/after diff on three rooms is the proof
that it did not change.

## Closed 2026-09-29

Commit `9611ec9` (archive: «refactor: rig-core step 04 - the merge rule moves to…»). 17 functions moved (`merge_tree_clean`, `automerge_runaway_cap`,
`automerge_diff_check`, `automerge_key_shape_check`, `automerge_daily_path`, `automerge_daily_count`,
`automerge_capped`, `automerge_bump`, `automerge_conditions`, `merge_allowed`, `publish_merge_gate`,
`merge_failure_text`, `readable_subject`, `crlf_only_dirt`, `owner_real_dirt`, `owner_merge_overlap`,
`diff_is_docs_only`), 526 lines, into `rigcore/merge/policy.py`. bridge.py: 20,344 -> 19,819 lines.
`_legacy` ratchet 117 -> 153 (36 new occurrences, 19 distinct names - records/git/review/preview
names none of which have moved yet; the gate files stayed at 117, no overlap between the two call
graphs).

One hand correction on the move tool's own output, needed to make this an actual pure move: the
tuple-assigned `VERDICT_OK` (`VERDICT_OK, VERDICT_CHANGES, VERDICT_DIAGNOSIS = ...`, still in
bridge.py) is invisible to `rig/rigcore-move`'s `top_level_defs()` by design (only a single
bare-Name target counts), so it was printed as "left bare, verify by hand" in `automerge_conditions`
rather than auto-qualified - hand-qualified to `_legacy.VERDICT_OK`, plus the stdlib imports
(`os`, `re`, `json`, `from datetime import datetime`) the tool does not add for names it leaves bare.

A second commit, `9bf91f6` (archive) (`fix: bridge.py's rigcore forwarding shim misses moves.json behind an
install symlink`), followed in the same session: running tier 1-3 directly on 109, as this step's own
MERGE-module brief requires ("Windows runs are not evidence"), found 22 Linux-only failures that
never showed on Windows. Root cause, confirmed by direct reproduction: `_rigcore_load_moves()` built
its `moves.json` candidate path with `os.path.abspath()` alone, which never follows a symlink -
`/usr/local/lib/free-llm/rigcore` is a symlink to `.rigcore-releases/<sha12>/rigcore`, and
`moves.json` sits one directory *below* `/usr/local/lib/free-llm/` (beside the release's own
`rigcore/`, not beside the symlink), so the candidate silently missed it and `_RIGCORE_MOVES` stayed
`{}` whenever a test process (running directly on 109, which - unlike Windows or a container without
an install - already has a real release in place) loaded any host script that inserts
`/usr/local/lib/free-llm` onto `sys.path` before a bridge-loading test ran. This has been true since
step 00 wrote the function; step 03's gate move already had 3 tests silently affected the same way
(confirmed identical on the parent commit before this fix), and step 04's own move exposed 6 more.
No effect on production (nothing sets an attribute on the bridge module object at runtime outside a
test) or on the Windows runs already recorded. Fixed with `os.path.realpath()`, proven by a new test
(`tests/test_rigcore_moves_json_survives_the_install_symlink.py`, skipped on Windows per the
skill's own symlink rule) that fails on the pre-fix function and passes after, verified directly
both ways.

Proof (both commits, in order, same session):
- `rig/rigcore-move-check origin/main`: OK at every stage.
- **Linux, on 109 itself** (Python 3.13.5, a real `git clone` of each commit via a bundle piped
  through `ssh root@192.168.1.152 "pct exec 109 -- ..."`, a portable Node v22.14.0, `uv` 0.12.19 and
  the Playwright chromium cache already present from an earlier session):
  - Before the fix (commit `9611ec9` (archive: «refactor: rig-core step 04 - the merge rule moves to…») alone): tier 1 pytest 22 failed/1316 passed/6 skipped - 16 of
    the 22 reproduced identically on the unmodified parent commit (`6629509` (archive: «file: a crashing usage generator stops every room without a word»), confirmed by running
    the identical suite against it first: 16 failed/1322 passed/6 skipped), leaving 6 newly-visible
    failures all tied to the merge-policy move (`test_auto_merge_conditions.py` x2, three in
    `test_changed_files_gate.py`, one in `test_merge_gate.py`) - bisected to the `_rigcore_load_moves`
    bug above by direct reproduction in an isolated script, not by inference.
  - After the fix (commit `9bf91f6` (archive: «fix: bridge.py's rigcore forwarding shim misses moves.json behind an…»)): tier 1 pytest **1 failed/1339 passed/6 skipped** - the one
    remaining failure (`test_task_branches.py::test_release_worktree_recovers_a_link_that_does_not_
    point_back`, `AttributeError: module 'conftest' has no attribute 'load_review_server'`)
    reproduces identically on the unmodified parent and is the same pre-existing conftest collision
    step 03's own Windows Outcome already recorded, unrelated to rigcore. Tier 1 node --test: 28
    passed. Tier 2: 32 passed. Tier 3: 50 passed/2 skipped - matches the Windows and step 03 baseline
    exactly. `tests/test_rigcore_layers.py` (7/7) and `tests/test_rigcore_move_tool.py` (13/13) green.
  - Windows: tier 1 pytest 1236 passed/10 failed (all pre-existing, confirmed identical against an
    unmodified `origin/main` worktree)/10 skipped; tier 1 node --test 28 passed; tier 2 32 passed;
    tier 3 50 passed/2 skipped.
- Live parity on 109, for both commits in turn (`install --ref <sha> --source-dir ...`, tree carried
  as a `git archive` tar piped through `ssh root@192.168.1.152 "pct exec 109 -- tee ..."`, since 109
  cannot reach the app host's git mirror): live md5 checked equal to the parent before installing
  each time; the container-side `import rigcore` check passed during both installs; a second `install`
  on the same ref printed "already installed" both times; `bridge.py`'s live md5 matches the commit
  exactly after each install; `review-server` correctly *not* restarted either time (`merge` is not
  HOST_SAFE).
- `docker logs --since Nm oh-telegram`: no Traceback, checked repeatedly across both installs and
  across two full goal-watch passes (~30 minutes of live activity total).
- `rig/panel-smoke` against the live panel: 0 findings, checked after each install.
- `automerge_conditions()` for the three named rooms (`479478ed-9869-4c00-b306-4108c3e54ebe`,
  `16e641ba-10ae-425c-a12a-dcc4e81fbfea`, plus `decbf9ea-0393-4c67-a69c-f2f5f90baa54` as the third
  live task record), captured before the first install and after each of the two installs:
  `16e641ba-...` byte-identical across all three captures (idle room). `479478ed-...` and
  `decbf9ea-...` kept the same 7 categories in the same order throughout; their individual values
  changed between captures only because real review rounds landed on those branches live during the
  session (`review_rounds` 7->8->8 and 13->14->14) - exactly what a room continuing real work looks
  like, not a regression (`rig/rigcore-move-check` already proves every moved function AST-identical
  to its pre-move body, so a different *output* here can only come from different *input*).
- `goal-watch.service`: **two** full clean passes observed end to end, one under each commit -
  `9611ec9` (archive: «refactor: rig-core step 04 - the merge rule moves to…») (13:22:16-13:36:55 UTC, "повернуто цілей: 0", "Deactivated successfully") and `9bf91f6` (archive: «fix: bridge.py's rigcore forwarding shim misses moves.json behind an…»)
  (14:17:44-14:32:15 UTC, same clean exit) - both ran the real fleet (dozens of rooms: validate/lint/
  autofix/hygiene/merge-gate all executing via the moved `merge.policy` functions, visible per-room in
  the journal, e.g. `13:36:07 картка: f902e502: verdict -> повідомлення 16067` /
  `13:36:28 картка: f902e502: merge -> повідомлення 16068`). Cards written strictly after each
  install's own timestamp confirmed by mtime (e.g. `f902e502-...json` at 13:36:28, `decbf9ea-...json`
  at 13:07:26) - real rooms reached their cards under the installed code, twice.
- **Merge-path proof: not exercised at this step.** The task brief's "prove a merge path end-to-end
  ... run `git_finish_branch`'s integration-worktree build in a DRY mode or against a scratch repo"
  names a function this step does not move - `git_finish_branch` stays in `bridge.py` until step 05.
  What step 04 *does* touch (`merge_allowed`, `automerge_conditions`, the automerge policy checks) was
  exercised live, repeatedly, by the two full goal-watch passes above and the gate-check log lines
  they produced for real rooms (`ворота: <cid>: ...`) - that is the honest substitute available before
  `git_finish_branch` itself has moved. The full dry-run/scratch-branch proof belongs to step 05, where
  it is directly meaningful.
- Deviation from the design's own estimate: `_legacy` ratchet landed at 153 raw occurrences (design
  estimated "part of 32" combined for steps 04-06, counting distinct call-graph edges rather than
  literal `_legacy.name` occurrences - same counting-unit gap step 03's own Outcome already recorded
  for gate).
