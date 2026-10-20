---
id: rig-core-2026-09-30-move-tool-resolves-an-already-moved-name-against-the-wrong-source
project: free-llm
source: measurement
severity: moderate
depends_on: []
evidence:
- 'rig-core-2026-09-29-step-32 (rigcore.panel.notices), 2026-09-30: `rig/rigcore-move --source
  devtools-stacks/host-scripts/review-server --names ...,known_task_ids,...` rewrote
  `known_task_ids()`''s own call to `cached(...)` as `_common.cached(...)` (a real import of
  `rigcore.common`, since `moves.json["cached"] == "common"` from bridge.py''s own step 02) -
  but review-server''s own `cached()` (review-server:123, its own `_CACHE`/`_CACHE_LOCK`, no
  backend prefix) is a materially different function from `rigcore.common.cached`
  (`rigcore/common/__init__.py:19`, keyed by `_backend.cur_backend()`, no lock) - the design''s own
  step-31 task evidence already names `cached` as one of 5 diverged, not-identical pairs between
  bridge.py and review-server. Using rigcore.common.cached from review-server would silently drop
  review-server''s own thread safety (review-server is multi-threaded; bridge.py is "one process,
  one thread pair" per its own module docstring) and read/write the wrong, unshared `_CACHE` dict.'
- 'moves.json is one flat, bare-name-keyed dict shared by both sources (`_movelib.py`), with no
  per-source distinction for "this name already moved FROM THIS SOURCE" vs "a same-named,
  independent function happens to already exist as a moved name from the OTHER source" - the
  lookup that requalifies an unmoved bare reference in a --source review-server run does not check
  which source the moves.json entry itself came from.'
acceptance: rig/rigcore-move, resolving a bare name during a --source review-server run, only
  requalifies it against an already-moved rigcore module when that name was itself moved FROM
  review-server (or is one of the design's own confirmed-identical pairs, section 1.2/8's list:
  render_outcome_section, _trim_note, crlf_only_dirt, latinize, outcome_tool_call) - never against
  a bridge.py-sourced move of a same-named but independent function - proven by a regression test
  fixture moving review-server's own `cached` (or an equivalent same-named, different-bodied pair)
  and asserting the generated file references `_legacy_panel.cached`, not `_common.cached`.
generated_by: measurement
proposed_on: 2026-09-30
---

# The move tool resolves an already-moved name against the wrong source

Found and hand-fixed while moving review-server's notices area
(rig-core-2026-09-29-step-32-the-panels-side-areas-move-to-rigcore-panel, first area, commit
`dad4880` (archive: «refactor: rig-core step 32 - the panel's notice feed moves to…»)) - not fixed in `_movelib.py` itself, since that file is not this session's (it is shared
with the bridge-track agent, per this session's own file-ownership rule); documented here so the next
mover, on either track, does not repeat the hand-fix from scratch and so `_movelib.py`'s own owner can
decide whether to make the lookup source-aware.

## What happened

`rig/rigcore-move --source devtools-stacks/host-scripts/review-server --names ...,known_task_ids,...`
moved `known_task_ids()`, whose body calls `cached("known_task_ids", 120, produce)`. The tool's own
`plan_move`/`apply_move` looks up `cached` in `devtools-stacks/rig-core/moves.json`, finds the entry
`"cached": "common"` (written by bridge.py's own step-02 move, `rig-core-2026-09-29-step-02-*`, done
weeks earlier on the bridge track), and rewrites the call to `_common.cached(...)` - a real,
resolvable import of `rigcore.common`, so nothing about this is a syntax error or an obvious refusal.

It is wrong anyway: `rigcore.common.cached` is bridge.py's own function, moved verbatim from
bridge.py's own body. Review-server has always had its **own**, textually-identical-named but
behaviourally different `cached()` (its own module-level `_CACHE = {}` / `_CACHE_LOCK =
threading.Lock()`, no backend prefix - see review-server:119-132). The design document's own evidence
for step 31 already measured and named this: bridge.py and review-server share 10 names, 5 identical
and 5 genuinely diverged, and `cached` is one of the 5 diverged ones (docs/research/2026-09-29-rig-
core-module-design.md section 8: "The diverged pairs (tag_fit, starting_instruction, known_projects,
branch_state, cached) are reconciled one per commit, as fixes with tests, not inside a move").

Had this shipped: `known_task_ids()` (called from every notice's `notice_links()`, so on every
`/api/dash/notices` page load) would have silently started sharing bridge.py's own cache dict and
key-prefixing scheme, in a **different process on a different host**, calling `_backend.cur_backend()`
(a bridge.py/canvas concept meaningless in review-server's own context) on every lookup - and losing
review-server's own thread lock, in a real multi-threaded `ThreadingHTTPServer`. A slow-burn race
condition and a wrong cache key, not a crash - the kind of bug that would not show up in
`rig/run-tests` at all (tests are single-threaded and never populate the two caches identically), only
under real concurrent load.

## Why the tool did not catch it

`rig/rigcore-move-check` (the tool's own proof of correctness) only checks that every def/constant of
the base ref still exists exactly once, AST-equal, across the current source and every `rigcore/`
file - it does not check *which* rigcore name a requalified reference now points at, only that SOME
definition with that qualified name exists somewhere. `_common.cached` passes that check just as
cleanly as `_legacy_panel.cached` would have - the check proves no code vanished, not that a
cross-reference resolved against the right owner.

## What is NOT proposed here

Not proposing to merge review-server's `cached`/`cache_last_ok`/`cached_warm` with bridge.py's
`cached`/`cache_drop` - they solve different problems (review-server's own also serves a stale value
while refreshing, `cached_warm`; bridge.py's own is deliberately "one process, one thread pair", no
lock). That reconciliation, if ever wanted, is its own fix-with-tests, per the design's own section 8
sentence quoted above - out of scope for a move-tool safety fix.

## Closed 2026-09-30

Fixed in `devtools-stacks/rig-core/_movelib.py`: a name found in moves.json that THIS source still defines itself
(and that is not one of the design's confirmed-identical pairs) qualifies against this source's `_legacy` alias, not the
other source's rigcore module. Regression test `test_move_requalifies_a_name_the_other_source_moved_against_this_sources_own_copy`
(plus the opposite direction, `test_move_still_uses_the_moved_name_when_this_source_no_longer_has_it`) failed against the
pre-fix tool on 109 and passes now; the whole of tests/test_rigcore_move_tool.py is 19 passed, `rig/rigcore-move-check`
OK for both sources, tier 1 otherwise unchanged (one unrelated pre-existing failure, test_litellm_usage_push_*).
