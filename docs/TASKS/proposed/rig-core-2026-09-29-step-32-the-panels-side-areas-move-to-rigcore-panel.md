---
id: rig-core-2026-09-29-step-32-the-panels-side-areas-move-to-rigcore-panel
project: free-llm-studio
source: measurement
severity: moderate
depends_on:
- rig-core-2026-09-29-step-31-the-panel-imports-the-outcome-code-instead-of-copying-it
evidence:
- 'measured 2026-09-29 on origin/main 8b0cc14 (archive «fix - automerge_conditions() asks whether the review read the whole…») with python ast (docs/research/2026-09-29-rig-core-module-design.md
  section 2): dash 30 functions 716 lines, settings 20/657, providers 8/505, notices 12/231, mcp_demos 8/249, common
  22/283 - 100 functions, ~2,640 lines, touched by 16 of 48 commits since 2026-09-22; the only widely shared mutable
  global is _CACHE (6 areas) under _CACHE_LOCK.'
acceptance: The dash, settings, providers, notices, mcp_demos and host-git functions live in rigcore/panel/{dash,settings,providers,notices,mcp_demos,hostgit}.py,
  re-exported by review-server with the same forwarding shim as bridge.py, `rig/rigcore-move-check` passes against
  the parent for review-server, `rig/run-tests` tiers 1-3 are green with the parent's count, the install reports
  md5 parity, and `rig/panel-smoke` passes after the install.
generated_by: measurement
proposed_on: 2026-09-29
priority: P2
estimate_h: 5
triage: "2026-10-19: notices, mcp_demos, providers and settings are in rigcore/panel, and the dash_* group moved too (refactor/review-server-slim-1, merged 2026-10-18: panel/dash_rooms.py, dash_tables.py, throughput.py and others; review-server keeps only dash_routes). Open: the host git and cache group (git_in, git_ok_in, git, _CACHE, cached, cached_warm, cache_last_ok at host-scripts/review-server:77-185; no panel/hostgit.py; deferred in docs/research/2026-10-18-review-server-slim-map.md because cached, kind_of and branch_state collide with names in bridge.py) and rig/panel-smoke after the install (awaiting live proof)"
---

# Step 32: The panels side areas move to rigcore panel

Part of `rig-panel-2026-09-29-the-panel-server-carries-its-whole-front-end-as-python-strings`; design `docs/research/2026-09-29-rig-core-module-design.md`.

One area per commit is fine. `_CACHE` and `_CACHE_LOCK` go to `rigcore.panel.__init__`.

## Status 2026-09-30 (4 of 6 areas done, not closed)

Four areas moved, one commit each, `rig/rigcore-move --source devtools-stacks/host-scripts/review-server`:
notices (`3bca737` (archive: «refactor: rig-core step 32 - the panel's notice feed moves to…»)), mcp_demos (`d0ed4bb` (archive: «refactor: rig-core step 32 - the panel's MCP/demo client moves to…»)), providers (`d287420` (archive: «refactor: rig-core step 32 - the provider registry and key box move…»)), settings (`ecf7e33` (archive: «refactor: rig-core step 32 - settings, rig.conf, project policy and…»)/`cb98ff7` (archive: «refactor: rig-core step 32 - settings, rig.conf, project policy and…»)).
Each proven per the operator's own narrowed test policy for this session (a persistent Linux checkout,
109 `/root/rig-test-panel`, reset to the parent commit before each move): `rig/rigcore-move-check
<parent> --source review-server` OK, `rig/run-tests` tier 1 green at the parent's own count plus zero
(a pure move adds no tests) and tier 3 green, both re-verified after each area. review-server: 10098 ->
8515 lines across the four (net -1583).

Two real bugs in `rig/rigcore-move` itself were found and hand-fixed rather than worked around inside
a move - both filed as their own findings, both left unfixed in `_movelib.py` (not this session's
file, shared with the bridge-track agent):
- `rig-core-2026-09-30-move-tool-resolves-an-already-moved-name-against-the-wrong-source` - `cached`/
  `_CACHE` (notices, again in providers) silently resolved against `rigcore.common` (bridge.py's own,
  different implementation) instead of review-server's own.
- `rig-core-2026-09-30-move-tool-never-qualifies-a-tuple-unpacked-constant` - `PROJECT_PARALLEL_MIN`/
  `_MAX`/`_DEFAULT` (settings) were left completely bare, only caught by `rig/run-tests` (a real
  `NameError`), not by the tool's own dry run or `rigcore-move-check`.

Two deliberate deviations from this file's own acceptance line, both for measured reasons, matching
step 31's own precedent for `crlf_only_dirt`:
- `known_projects` (one of the design's own 5 confirmed-diverged bridge.py/review-server names,
  section 8) stayed in review-server rather than moving with settings - moving it broke
  `tests/test_rigcore_layers.py::test_every_name_defined_once_across_bridge_and_rigcore`, which has no
  notion of a legitimate independent duplicate (unlike `rigcore-move-check --source review-server`,
  which does).
- `_CACHE`/`_CACHE_LOCK` did NOT move to `rigcore.panel.__init__` as this file's own text names -
  `cached()`/`cached_warm()`/`cache_last_ok()` (the functions that actually read and write them) are
  part of the "common"/hostgit area, not yet moved; splitting the dict from the functions that own it
  before that step would be a half-move, not a pure one. Left together for the hostgit commit.

Live: installed together via `devtools-stacks/rig-core/install --ref cb98ff7 --source-tar -` (archive: «refactor: rig-core step 32 - settings, rig.conf, project policy and…») (the
rigcore package: notices/mcp_demos/providers/settings) followed by review-server's own temp+os.replace
install, one combined proof (operator-approved batching for this session) - live md5 now
`b7ad378d...`, matching this repo at `cb98ff7`; `rig/panel-smoke`: 0 findings; page snapshots (/,
/tasks, /dash, /providers, /settings) byte-identical to the pre-step-32 capture; `/api/dash/notices`,
`/api/dash/providers`, `/api/dash/settings` all answer 200.

**Not yet done: dash (30 fn/716 lines) and host-git/common (22 fn/283 lines).** Both are larger and
more widely called (common alone has 92 in-edges per this file's own evidence) than any of the four
areas moved so far, each of which turned up its own real bug under careful checking - left for a
following session rather than rushed. This file stays in `proposed/`, not `done/`.
