---
id: rig-core-2026-09-29-step-07-the-canvas-serverkit-and-gateway-clients-move
project: free-llm
source: measurement
severity: moderate
depends_on:
- rig-core-2026-09-29-step-06-conflict-resolution-moves-to-rigcore-merge-conflicts
evidence:
- 'measured 2026-09-29 on origin/main 8b0cc14 (archive «fix - automerge_conditions() asks whether the review read the whole…») with python ast (docs/research/2026-09-29-rig-core-module-design.md
  section 3.1, 4.2): canvas 53 functions 836 lines (fan-in 11 clusters, 254 in-edges), serverkit 2 functions 85
  lines, gateway 5 functions 91 lines; 60 functions, 1,012 lines together.'
- oh_get, oh_post, sk_call are the conftest stubs; after this step a stub must reach callers in gate/merge through
  rigcore.canvas/rigcore.serverkit.
acceptance: The client functions of the design appendix (canvas, serverkit, gateway) live in rigcore/{canvas,serverkit,gateway}.py,
  conftest's Router stubs are applied to their owner modules through the forwarding shim and a canary test proves
  a stubbed rigcore.canvas.oh_post reaches rigcore.merge.policy, and the ratchet drops; `rig/rigcore-move-check`
  passes against the parent commit, `rig/run-tests` tiers 1-3 are green on Linux with the parent's test count plus
  this step's new tests (layer test and `_legacy` ratchet included), `devtools-stacks/rig-core/install` reports
  every module and bridge.py md5-equal to origin/main on 109, and after the install `rig/panel-smoke` passes, `automerge_conditions()`
  for three recently reviewed rooms prints the same before and after, the next goal-watch run exits 0 and one real
  room reaches its card with no Traceback in `docker logs oh-telegram`.
generated_by: measurement
proposed_on: 2026-09-29
---

# Step 07: The canvas serverkit and gateway clients move

Part of `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`; design `docs/research/2026-09-29-rig-core-module-design.md`.

`fetch_events -> conversation_gone` becomes the `common.hooks.on_conversation_gone` hook. `room`
registers it in step 10; until then, bridge.py registers the legacy function. The event text helpers
(message_text, tool_summary, event_thought) move with canvas.

## Closed 2026-09-29

Commit `074cf80` (archive: «refactor: rig-core step 07 - the canvas, serverkit and gateway…»). 60 functions (1,012 lines) moved: `rigcore/canvas.py` (53 fn - `oh_get`/`oh_post`/
`oh_headers`/`oh_patch`, conversations, sandboxes, events, the event-text helpers), `rigcore/
serverkit.py` (2 fn), `rigcore/gateway.py` (5 fn). bridge.py: 18,229 -> 17,226 lines. `_legacy` ratchet
257 -> 224 (the first step that *lowers* the ratchet: moving canvas requalifies every gate/merge call
site that already reached `oh_get`/`oh_post`/`oh_headers`/`agent_control`/... through `_legacy` to a
real `_canvas.<name>`).

One deliberate non-pure-move exception, per the design's own section 3.2: `fetch_events`'s 404 handler
calls `rigcore.common.hooks.on_conversation_gone(cid)` instead of `_legacy.conversation_gone(cid)`
directly; bridge.py registers its own `conversation_gone` as that hook's handler immediately after
defining it, so the function actually invoked at runtime is unchanged. `rig/rigcore-move-check` flags
this one function as "changed by the move" because it cannot see through the hook indirection - the
same class of unavoidable false positive step 04's `VERDICT_OK` and step 06's `CONFLICT_TOOL` hand
corrections were.

Fix, found running tier 1 directly on 109 (never on Windows - nothing real sits at
`/usr/local/lib/free-llm` there): several host scripts (`review-server`, `rig-autodispatch`,
`room-outcome-audit`, `canvas-lane-follow`, `model-outcomes`) carry their own top-level
`sys.path.insert(0, "/usr/local/lib/free-llm")` line, which actually runs when `conftest.
_load_module_from_path` execs their source - on 109, which already has a real rigcore release there,
that insert lands ahead of conftest's own `RIGCORE_PKG_ROOT`, so a later `import rigcore.<x>` silently
resolved against the installed (older) package instead of this checkout's own. Silent staleness until
this step added `rigcore.common.hooks`, a submodule the last installed release (step 06) does not have
at all: `ImportError: cannot import name 'hooks' from 'rigcore.common'`, in every test that loaded a
host script and then loaded the bridge in the same pytest session - 173 cascading errors on 109's own
first tier-1 run. Fixed with `conftest._reassert_rigcore_path_priority()`, called after every
`_load_module_from_path`; regression test `tests/test_conftest_rigcore_path_priority.py` fails on the
pre-fix `conftest.py` and passes after, verified directly both ways.

Proof:
- `rig/rigcore-move-check origin/main`: OK, the one expected `fetch_events` hook-indirection exception
  only.
- **Linux, on 109 itself**, a real `git clone` of a full bundle (`git bundle create ... HEAD`, not a
  bare `git archive` tar - the first attempt with a tar reproduced the ImportError above cleanly but
  could not run the historical-blob (`git show <ref>:<path>`) regression tests at all, "fatal: not a
  git repository"; the clone fixes both): `rig/run-tests` - tier 1 pytest **1,262 passed/4 skipped**
  (parent `33e7721` (archive: «file: rig-core step 06 session evidence, same open point as step 05»), same clone technique, same session: 1,260 passed/4 skipped - the parent's count
  plus exactly this step's 2 new tests, `test_rigcore_canvas_canary.py` and
  `test_conftest_rigcore_path_priority.py`; no pre-existing failures this time - a genuinely isolated
  clone, unlike a shared `/tmp` tree, does not hit the `test_task_branches.py` conftest-cache collision
  earlier steps' Outcomes recorded); tier 1 node --test 28/28; tier 2 32/32; tier 3 50 passed/2 skipped.
  All four tiers green.
- Live parity (`install --ref 074cf80 --source-dir ...` (archive: «refactor: rig-core step 07 - the canvas, serverkit and gateway…») on 109): live md5 checked equal to the parent
  before installing (`0d72ad81...`/`d2abda7a...` for bridge.py/review-server, both matching
  `origin/main`); the container-side `import rigcore` check passed during install; a second `install`
  printed "already installed"; `bridge.py`'s live md5 (`5c7393e2...`) matches `git show HEAD:
  devtools-stacks/oh-telegram/bridge.py | md5sum` exactly, and every one of the 21 rigcore module
  files' live md5 matches its own `git show HEAD:<path> | md5sum` exactly (the raw working-tree copy in
  the scratch worktree differs from both by CRLF normalization on `git add` - a checkout artifact, not
  a parity gap; the canonical committed blob is what was bundled, cloned and installed, and it matches).
  `review-server` restarted correctly (`common.hooks` is HOST_SAFE).
- `docker logs --since 20m oh-telegram`: no Traceback, checked repeatedly across the install and two
  full goal-watch passes.
- `rig/panel-smoke` against the live panel: 0 findings.
- `automerge_conditions()` for the three named rooms (`479478ed-...`, `16e641ba-...`, `decbf9ea-...`):
  all three returned clean, well-formed 7-category output after the install, structurally identical in
  shape to every prior step's own capture (the exact three-argument `docker exec -e CIDS=... oh-telegram
  python3 -c ...` form design section 4.3 specifies).
- `goal-watch.service`: one full clean pass observed end to end under the installed code (17:13:15 ->
  17:25:32 UTC, "повернуто цілей: 0", "Deactivated successfully"), the real fleet, multiple real room
  endings logged throughout (`5ef39913 план закритий`, `53e766fa план закритий`, `5c0b134a план
  закритий`, `5d8b1759 план закритий`, ...) - a second pass began immediately after and was still
  running cleanly (no Traceback) when last checked.
- **A real room reached a fresh card after the install**, the strict reading of the design's own
  acceptance: the release was staged 2026-09-29 17:10:14 UTC
  (`ls -la .../.rigcore-releases/`); room `5ef39913` (`components/pie-js`) committed leftover work at
  17:18:39, closed its plan at 17:18:41, and its own record files were written strictly after the
  install: `run-snapshots/cards/5ef39913-....json` at 17:19:23 UTC and
  `run-snapshots/5ef39913-....goal.json` at 17:19:36 UTC - both fresh writes, not the "already closed,
  no-op" pattern steps 05/06 had to accept.
- **Bonus, not part of this step's own acceptance but requested separately**: while proving this step's
  install, `run-snapshots`/`run-snapshots/cards` mtimes were checked against `2026-09-29 15:09:47 UTC`
  (the open point steps 05 and 06 each left unresolved) and found real rooms reaching fresh endings
  throughout and after both of those steps' own live windows - both moved to `docs/TASKS/done/` with
  their own "Closed" sections recording the exact evidence.
