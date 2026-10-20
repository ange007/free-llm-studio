---
id: rig-core-2026-09-29-step-00-a-package-the-bridge-and-the-host-can-both-import
project: free-llm
source: measurement
severity: important
depends_on: []
evidence:
- 'bridge.py at origin/main: 23,069 lines, 672 top-level defs; review-server 15,364 lines. Five agents patched bridge.py
  and four review-server on 2026-09-28/29; at 00:59 UTC 09-29 live bridge.py (e172cb4c) differed from origin/main
  by 268 diff lines and review-server (c607766d) by 28, so the per-file md5 parity rule blocked every agent at once.'
- '109 read-only 2026-09-29: host python 3.13.5, oh-telegram container python 3.12.14; the container mounts /canvas,
  /data, /hooks.json, /subagents, /usage.json, /app/bridge.py and nothing from /usr/local/lib; /usr/local/lib/free-llm
  holds infra_fault.py, rig_origin.py, room_keys.py (+8 .bak files).'
- 'Every host consumer already runs sys.path.insert(0, ''/usr/local/lib/free-llm''): review-server:3059, rig-autodispatch:94,
  room-outcome-audit:123, canvas-lane-follow:51, model-outcomes:95, rig-overseer:69, shared-checkout-write-watch:42.'
- goal-watch.py loads /app/bridge.py with SourceFileLoader without registering it in sys.modules and uses 55 bridge
  names through `b.`; goal-watch.py is not in rig/mcp/hosts.toml's deploy_parity map.
- tests/conftest.py re-executes bridge.py per test under a fresh name and stubs oh_get/oh_post/sk_call/tg/tags_mirror
  on it; test_hygiene.py has its own SourceFileLoader of bridge.py.
acceptance: devtools-stacks/rig-core/rigcore/ exists with __init__.py (LAYERS, HOST_SAFE) and _legacy.py and no
  moved code; bridge.py gains only the path shim, the `_legacy.bind(globals())` line and the forwarding-module class;
  the oh-telegram compose mounts /usr/local/lib/free-llm read-only with PYTHONPATH set; devtools-stacks/rig-core/install
  installs a release by atomic symlink swap, is a no-op on a second run and rolls back with --rollback; conftest
  purges rigcore* before every load_*, test_hygiene uses conftest.load_bridge, tests/test_rigcore_layers.py and
  tests/rigcore-legacy-ratchet.json exist; hosts.toml gains deploy_parity_tree for the package and an entry for
  goal-watch.py; the rig-change skill carries the parallel-work rules of the design's section 7 - proven by `rig/run-tests`
  tiers 1-3 green on Linux with the parent's test count plus the new tests, `install` then `install` again printing
  'already installed', `install --rollback` followed by a re-install both leaving `docker logs oh-telegram` free
  of Traceback, `docker exec oh-telegram python3 -c 'import rigcore'` succeeding, and one real room reaching its
  card after the install.
generated_by: measurement
proposed_on: 2026-09-29
---

# Step 00: A package the bridge and the host can both import

Part of `rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`; design `docs/research/2026-09-29-rig-core-module-design.md`.

Step 0 of the rig-core split (design: docs/research/2026-09-29-rig-core-module-design.md, sections 3.4, 4.1, 5 and 7). It moves no function. It
builds everything the later steps need, so the mechanism is proven on its own before any code depends
on it.

What changes:
- `devtools-stacks/rig-core/rigcore/__init__.py`: the LAYERS table and the HOST_SAFE set of section 3.2,
  and `__version__` read from `MANIFEST.json`.
- `rigcore/_legacy.py`: `bind(g)` stores bridge.py's globals dict. A module `__getattr__` reads from that
  dict and raises AttributeError before `bind`. Using `globals()` rather than `sys.modules[__name__]` is
  what makes goal-watch's unregistered load work.
- `bridge.py`, with only these additions:
  - append `/usr/local/lib/free-llm` to `sys.path` when it is not there already (append, so a test's
    repo path wins);
  - `from rigcore import _legacy; _legacy.bind(globals())`;
  - when `sys.modules.get(__name__)` is set, switch it to a `ModuleType` subclass whose `__setattr__`
    also sets the name on its owner module from `moves.json`. The file is empty today.
- `devtools-stacks/oh-telegram/compose.yaml`: `/usr/local/lib/free-llm:/usr/local/lib/free-llm:ro` and
  `PYTHONPATH=/usr/local/lib/free-llm`. The bridge.py single-file mount stays.
- `devtools-stacks/rig-core/install` (section 5.2): idempotent, with the per-module precheck,
  `compileall` on the host, an import check in the container, `goal-watch.timer` stopped during the
  swap, `--dry-run` and `--rollback`. `oh-provision` calls it before it starts the stack.
- `tests/conftest.py`:
  - put `devtools-stacks/rig-core` first on `sys.path`;
  - `_purge_rigcore()` before every `load_*`;
  - `load_rigcore_at(ref, tmp_path)` (`git archive` into tmp, then import from there);
  - `test_hygiene.py` loads through `conftest.load_bridge`.
- `tests/test_rigcore_layers.py`:
  - imports only downward, and only as modules (`from rigcore import x as _x`);
  - HOST_SAFE modules never reference `_legacy`;
  - size limits, with the allow-list of section 7;
  - every name defined once across bridge.py and rigcore;
  - the `_legacy` reference count not above `tests/rigcore-legacy-ratchet.json`.
- `rig/mcp/hosts.toml`: `deploy_parity_tree` for the package, and a `goal-watch.py` entry
  (repo `devtools-stacks/oh-telegram/goal-watch.py`, live `/opt/stacks/oh-telegram/data/tools/goal-watch.py`).
  `rig_ops.deploy_parity` learns to compare trees.
- The `rig-change` skill gets the section 7 rules. The `rig-architecture` skill gets the new source-to-live
  line.

Out of scope: moving any function; renaming the container (step 20); the finding about three install
locations (`rig-host-2026-09-29-the-shared-python-modules-install-to-three-different-places`), which is
fixed on its own.

Wait for the in-flight room-behaviour work that the umbrella task names (escalation, split planner,
auto-merge rule, write hook) to land first.

## Status 2026-09-29 (session evidence, not yet moved to done)

Landed as `d4d78fae293d` (archive: «refactor: rig-core step 00 - a package the bridge and the host can…») and `ae074db74439` (archive: «fix: rig-core install backed up bridge.py under the wrong release's…») (the second fixes a bug the first's own live rehearsal
found in `--rollback`, see its own commit body). Installed live on 109 and re-verified at
`ae074db74439`. Every acceptance item is proven except the last:

- `rig/run-tests` tiers 1-3 on Linux (bundle to 109 `/tmp`, `uv run --with pytest --with
  pytest-playwright --with pyyaml --with requests -- python -m pytest tests -q`): 1287 passed, 6
  skipped, 1 failed - the failure (`tests/test_task_branches.py::test_release_worktree_recovers_a_
  link_that_does_not_point_back`) reproduces identically on the parent commit (8309bab (archive: «docs: move rig-repo-2026-09-29-patch-scripts-carry-whole-copies-of-the…»)) with none of
  this step's changes, confirmed by running the same bundle against a worktree of that commit; it is
  a pre-existing `conftest` module-name collision under pytest's own cache, unrelated to rig-core.
  Parent: 1272 passed/6 skipped/1 failed (1279 collected). This step: +15 collected, all 15 passing
  (7 in `test_rigcore_layers.py`, 8 in `test_rigcore_install.py` - 6 of the 8 need real symlinks and
  `skipif` on Windows, per the rig-change skill's rule, never a silent pass).
- Live parity (109, `ssh root@192.168.1.152 "pct exec 109 -- ..."`): bridge.py, compose.yaml,
  review-server and both rigcore package files all md5-equal `origin/main` after the install.
- `install` -> `install` again: "already installed", no restart. `install --rollback` -> re-`install`:
  symlink and bridge.py both verified to land back where expected each time, `docker logs` free of
  Traceback throughout.
- `docker exec oh-telegram python3 -c 'import rigcore'`: succeeds, prints the release's own version.
- `automerge_conditions()` for `479478ed-9869-4c00-b306-4108c3e54ebe`: byte-identical JSON captured
  before any change, after the first install, and after the final install.
- `rig/panel-smoke` against the live panel: 0 findings.
- `goal-watch.service`: one full pass (02:40:05-02:46:29 UTC) completed clean under the new code,
  working the real fleet (`повернуто цілей: 0`, no Traceback) - triggered early by `Persistent=true`
  catching up this session's own repeated `systemctl stop/start goal-watch.timer` cycles during the
  rehearsal; read that as a caution for repeatedly cycling the timer during a real deploy, not a bug.
- **Not yet observed: a room reaching a *fresh* card write after the install.** Goal records were
  updated live (e.g. `3e0b594c-....goal.json` at 03:04 UTC, after the final install), and several
  rooms reached `план закритий` during the clean pass above, but no file under
  `run-snapshots/cards/` changed mtime across the whole session - every room goal-watch touched was
  already closed, or is still short of its own ending. Per the design's own section 4.3 point 5, this
  step is "installed, not proven live" on that one point and stays open rather than being moved to
  `docs/TASKS/done/` on that basis alone - re-check `run-snapshots/cards/*.json` mtimes against a
  fresh install timestamp once a room naturally ends, and move the file then.

## Closed 2026-09-29

The last open point is now observed. The final install (`ae074db74439` (archive: «fix: rig-core install backed up bridge.py under the wrong release's…»)) swapped the symlink at
2026-09-29 03:01 UTC (`ls -la /usr/local/lib/free-llm/.rigcore-releases/` on 109). Checked
`run-snapshots/cards/*.json` mtimes against that timestamp: 17 cards changed mtime strictly after
03:01 UTC in the following ~5 hours, most recently `dff94626-35a1-4d2a-9811-c0344d58d988.json` at
06:44 UTC. One of them, `16e641ba-10ae-425c-a12a-dcc4e81fbfea.json` (14,204 bytes, written 05:44 UTC),
is one of the two rooms the design's step-by-step proof names for the `automerge_conditions()`
before/after check, so the same room both reached a fresh card write under the installed code and
supplies a live before/after subject for the following steps. Every acceptance item is now proven;
this file moves to `docs/TASKS/done/`.
