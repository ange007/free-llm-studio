---
id: rig-core-2026-09-30-move-tool-never-qualifies-a-tuple-unpacked-constant
project: free-llm
source: measurement
severity: moderate
depends_on: []
evidence:
- 'rig-core-2026-09-29-step-32 (rigcore.panel.settings), 2026-09-30: `review-server:6662` reads
  `PROJECT_PARALLEL_MIN, PROJECT_PARALLEL_MAX, PROJECT_PARALLEL_DEFAULT = 1, 3, 1` - one
  tuple-unpacking assignment, three names. `rig/rigcore-move --source devtools-stacks/host-scripts/
  review-server --names project_policy_entry,...` moved three functions that read all three names,
  and left every reference to them completely bare (no `_legacy_panel.` prefix at all) - unlike
  `PROJECT_POLICY_DEFAULT` (a plain `NAME = "auto-review"` assignment two lines above), which the
  same run correctly qualified in the same functions.'
- 'The dry run''s own stderr bundles the miss into a message that reads as harmless: `rigcore-move:
  project_policy_entry: left bare (builtin/stdlib import/local, verify by hand): PROJECT_PARALLEL_
  DEFAULT, PROJECT_PARALLEL_MAX, PROJECT_PARALLEL_MIN, TypeError, ValueError, bool, dict, int,
  isinstance, max, min, str` - a real, unmoved review-server constant sits in the same list as
  `TypeError`/`bool`/`str`, with nothing to tell a mover which of the ~10 names actually needs hand
  verification and which are genuinely free (builtins, stdlib). Only running the moved code (`rig/
  run-tests`, not the tool''s own dry run or `rigcore-move-check`) surfaced it, as a `NameError` in
  `tests/test_project_parallel_dispatch.py` (6 of its tests).'
acceptance: rig/rigcore-move's own reference-qualifier recognises a name assigned by a tuple-
  unpacking statement (`A, B, C = 1, 2, 3`) as a known module-level constant the same way it already
  recognises a plain `NAME = value` assignment - proven by a regression test fixture moving a
  function that reads a tuple-unpacked constant, asserting the generated file qualifies it
  (`_legacy_panel.NAME` or the real target module, as appropriate), shown failing against the
  pre-fix tool and passing after. Until fixed, `rigcore-move`'s own dry-run message should at least
  separate "verify by hand" constants from genuinely free builtin/stdlib names, so this class of
  miss cannot hide in the same line as harmless noise.
generated_by: measurement
proposed_on: 2026-09-30
---

# The move tool never qualifies a tuple-unpacked constant

Found and hand-fixed while moving review-server's settings area
(rig-core-2026-09-29-step-32-the-panels-side-areas-move-to-rigcore-panel, fourth area) - not fixed in
`_movelib.py` itself (not this session's file, shared with the bridge-track agent); documented here so
the next mover on either track knows to grep for a comma-separated assignment target before trusting a
clean dry run.

## What happened

`review-server:6662` (before this session's moves) reads:

```python
PROJECT_PARALLEL_MIN, PROJECT_PARALLEL_MAX, PROJECT_PARALLEL_DEFAULT = 1, 3, 1
```

`rig/rigcore-move --source devtools-stacks/host-scripts/review-server --names project_policy_entry,
project_policy_schema,settings_write,...` moved three functions that read all three of these names.
The generated `rigcore/panel/settings.py` correctly qualified every OTHER free reference to a
review-server global it knows about (`_legacy_panel.PROJECT_POLICY_DEFAULT`,
`_legacy_panel.PROJECT_PARALLEL_SAFE_DEFAULT`, `_legacy_panel.known_projects()`, and everything
`rigcore.panel.notices` already owns, correctly resolved to `_notices.notice_destinations()` etc.) -
but left `PROJECT_PARALLEL_MIN`/`_MAX`/`_DEFAULT` completely bare, three times each, across three
functions. The generated code parsed fine (`ast.parse` - a bare name is valid Python) and
`rig/rigcore-move-check` passed (it only checks that every original def/constant still exists
somewhere, AST-equal - it does not execute anything or check that a *reference* resolves). The first
real signal was `rig/run-tests`: six `tests/test_project_parallel_dispatch.py` tests failed with
`NameError: name 'PROJECT_PARALLEL_MAX' is not defined`.

## Root cause (read, not run - `_movelib.py` was not touched)

`PROJECT_POLICY_DEFAULT = "auto-review"` is a plain `ast.Assign` with a single `Name` target. The
tuple-unpacking line has one `ast.Assign` whose single target is an `ast.Tuple` of three `Name` nodes.
Reading `_movelib.py`'s own "which names count as this file's module-level constants" pass (used both
to decide what `--constants` may name and to decide what a moved function's own free references
should resolve against), it walks `module.body` for `ast.Assign` nodes and reads `node.targets[0].id` -
which raises/fails an `isinstance` check for a `Tuple` target and is skipped, silently, rather than
being unpacked into its three element names. A single-name assignment is caught; a multi-name one is
invisible to this pass entirely - not merely "left for later", genuinely never seen.

## Why the dry run did not stop it

`plan_move`'s own dry-run message groups every name a moved function reads that is not itself part of
the batch into one list, with one caveat: "left bare (builtin/stdlib import/local, verify by hand)".
That phrasing already tells a mover to check each name - the design's own discipline (`_movelib.py`'s
own docstring, and this task's own evidence) was followed reading review-server's `cached`/`_CACHE`
question in the earlier `rig-core-2026-09-30-move-tool-resolves-an-already-moved-name-against-the-
wrong-source` finding - but a list of ten names, seven of them (`TypeError`, `bool`, `dict`, `int`,
`isinstance`, `max`, `min`, `str`) genuinely free and three of them a real miss, gives no way to tell
which three need attention without independently re-deriving "is this a review-server global at all"
for every name in the list by hand, every time. The tool's own message does not distinguish "I found
this name is a genuine Python builtin, ignore it" from "I could not resolve this the way I resolve
other constants, and I am telling you so you can check" - both read identically.

## What is NOT proposed here

Not proposing to make the tool refuse a move whenever it sees a "left bare" name it cannot fully
resolve - most of that list, every time, is genuinely free names needing no action (as measured across
all four areas moved so far), and a refusal there would make the tool unusable for exactly the case it
exists for. The acceptance line above asks only for the tool to actually *recognise* a tuple-unpacked
constant the same way it recognises a single-name one - which removes this specific miss - and,
separately, for the dry-run message to split "known Python builtin/stdlib, ignore" from "an unresolved
name in your own source, check it", so the next miss of this shape is not indistinguishable from noise.

## Closed 2026-09-30

Fixed in `_movelib.py` (`multi_target_consts`): names bound by tuple/list-unpacking or chained assignment count as
module constants and are qualified like a plain assignment. `rig/rigcore-move` now prints builtins (ignore) and
"NOT builtin ... VERIFY BY HAND" names on separate lines (`split_unresolved`). Tests `test_move_qualifies_a_tuple_unpacked_constant`
and `test_dry_run_separates_builtins_from_names_to_verify` failed against the pre-fix tool on 109 and pass now
(tests/test_rigcore_move_tool.py 19 passed; move-check OK).
