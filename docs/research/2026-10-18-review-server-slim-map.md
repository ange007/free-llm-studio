# review-server slim map (2026-10-18, slice 1)

`devtools-stacks/host-scripts/review-server` (the panel HTTP server on CT 109, `/usr/local/bin/review-server`) was 9,268 lines on
branch `installed` (3f512c28 (archive: «Merge branch 'feat/mcp-full-view' into ship/mcp»)). Measured with `ast` on CT 109: 410 top-level nodes (about 300 defs, the rest constants), 7,866 lines as
defs and constants, about 1,400 lines of comments, imports, blank runs and the `_legacy_panel` scaffold between them. Earlier slices had
already moved settings, providers, notices, MCP demos, models, inbox, now, projects, task page and file edits into `rigcore/panel/*`
(5,168 lines in 22 modules); this slice is the same tool (`rig/rigcore-move --source devtools-stacks/host-scripts/review-server`), the
same shim (`rigcore/_legacy_panel.py`), the same proof (`rig/rigcore-move-check <base> --source review-server`).

## What the file was made of

| part | lines (original numbering) | state |
|---|---|---|
| dead: no reader in review-server, rigcore, host scripts, tests | `BASE_CACHE`, `CHIPS` (4) | deleted. A reachability pass from the handler, the module-level statements and every name rigcore or another script reads found nothing else: nearly every unused-looking helper is read by a moved module through `_legacy_panel.<name>` |
| blank runs (3+ blank lines) left by earlier moves | about 500 | collapsed to two, AST-equal |
| git and cache helpers, branch state, room tree, canvas rows (77-600) | 520 | stays for now: `git`, `git_in`, `cached`, `cached_warm`, `_CACHE` are read by every moved module, and `cached`, `branch_state`, `kind_of` share names with bridge.py or `moves.json` (the tool refuses to move a name twice) |
| room/task rows, attempts, diff, drafts (1100-1800) | 700 | moved: `panel/taskrows.py` |
| room admission, evidence paths, task relations (600-1100) | 500 | moved: `panel/roomadmission.py`, `panel/taskrelations.py` |
| closing a task, verdicts (2677-3195) | 520 | moved: `panel/taskclose.py` |
| stopping rooms, out-of-steps watch (3196-3470) | 275 | moved: `panel/roomstops.py` |
| dashboard tables (3471-4250) | 780 | moved: `panel/dash_rooms.py`, `panel/dash_tables.py` |
| worker brief (4354-4513) | 160 | moved: `panel/brief.py` |
| worktrees and branches of a room (4516-5354) | 840 | moved: `panel/worktrees.py` |
| task writes, outcomes, close on verdict (5360-5880) | 520 | moved: `panel/taskwrite.py` |
| profile and worktree sweeps (5881-6100) | 220 | moved: `panel/roomsweeps.py` |
| room guard, dispatch checks (6100-6335) | 235 | moved: `panel/roomguard.py` |
| `dispatch_task`, lanes, room keys (6334-6945) | 610 | moved: `panel/dispatching.py` |
| rooms switch, room origin/lane/failure/pending, cause fields (2237-2680) | 440 | moved: `panel/rooms.py` |
| one task opened by a click (6948-7080) | 135 | moved: `panel/taskdetail.py` |
| throughput and health (7532-8038) | 510 | moved: `panel/throughput.py` |
| page-route wiring (8044-8352) | 310 | moved: `panel/pageactions.py` |
| attempt lane (2024-2092) | 70 | moved: `panel/attemptlane.py` |
| `Handler` (HTTP routing, auth, one `do_GET`/`do_POST` chain) | 800 | stays: this is the server |
| TLS, constants, token, `write_refused`, `note_action`, `dash_routes` | rest | stays |

## Done in this slice (`refactor/review-server-slim-1`)

review-server 9,268 -> 2,724 lines. 18 new modules, all under the 1,200-line soft limit (largest: `worktrees.py` 868, `dispatching.py`
652, `taskrows.py` 637). 275 names moved (`moves.json` 961 -> 1,236 entries). Total lines across review-server and `panel/` rose by about
400 (14,436 -> 14,863): every module carries a docstring, imports and an `__all__`, and reads review-server's own globals as `_legacy_panel.<name>`.
`_legacy_panel` reads are temporary: the globals leave review-server as the groups that own them move.

Hazards the move met, each pinned by a test in this commit set:

- **A module alias that is already review-server's.** The tool names a module's alias after its last path part; `rigcore.panel.admission`
  became `_admission`, the name review-server holds for `rigcore.admission`, and a function that used both called `task_hold_why` on the
  wrong module. Caught by tier 2 (a refused dispatch answered ok), not by pyflakes. The module is `roomadmission.py` now and
  `test_no_panel_module_binds_one_import_name_to_two_modules` checks every panel module.
- **A constant read while the module is being imported.** review-server star-imports its panel modules mid-file, before `STATE_DIR` exists;
  `INBOX_CLOSED_TOLD = os.path.join(_legacy_panel.STATE_DIR, ...)` raised on import and every test erred. The constant stays in
  review-server; `test_no_panel_module_reads_review_servers_globals_while_it_is_being_imported` forbids a module-level `_legacy_panel.` read.
- **A bare name the tool cannot resolve** (`re`, `os`, `time`, `_fs`, stdlib modules; `rigconf` and `envfile` are host libraries that only
  review-server imports): left as written with "verify by hand". The imports were added by hand (copied from review-server's own) and review-server
  globals to `_legacy_panel.<name>`; `test_no_panel_module_reads_a_global_it_never_binds` (`symtable`) fails on what is left.
- **The patch seam.** `monkeypatch.setattr(rs, name, stub)` reaches the module a name moved to through `moves.json`; a test that purges
  and re-imports rigcore (`_mod()`) left the module `sys.modules` holds not the one other moved functions call through. The forwarding
  `__setattr__` now writes to the module the old function carried (`__globals__`) as well.
- **Tests that read review-server's text** (a grep for one line, or for the order of two calls): `conftest.read_source()` returns review-server plus
  every `panel/*.py`; the few that pinned a call shape now pin the moved shape (`_roomstops._room_of_tree(path)`).
- **Tests that exec one def out of review-server** (`conftest.load_symbols_from_script`): a missing name is sliced out of the module
  `moves.json` names, with `_legacy_panel.<x>` resolving to the test's namespace.

## Behaviour proof

- `rig/rigcore-move-check 3f512c28 --source review-server` (archive: «Merge branch 'feat/mcp-full-view' into ship/mcp») (base = `installed` before the slice): every top-level name of the original exists
  exactly once, AST-equal once `_<alias>.name` is read back as `name`; the only two findings are the two deleted dead constants.
- `tests/test_review_server_names_stay_resolvable.py` + `tests/review-server-global-names.json`: 546 module globals of the loaded
  review-server keep their name and kind (548 before the slice; `BASE_CACHE` and `CHIPS` are gone). Measured before and after with the same script.
- `Handler` (routing table, token check, handover, `/api/*` chain) is untouched except the patch-seam `__setattr__`; every route calls the same
  function it called before, now resolved through the star re-export. The tier-2 panel suites (`tests/tier2/`, 25 files, 129 tests) drive
  the routes over HTTP.

## Proposed next slices

1. **`Handler.do_POST` as a route table** (about 540 lines, 20 routes): one function per route in `panel/routes_*.py` taking
   `(data, caller)` and returning `(body, status)`, the handler keeping auth, body parsing, `note_action` and `_json`. The `/api/dash/room`
   branch alone is 300 lines of admission, lane and canvas calls. Hand work, not a tool move: write the shape test first (every route's
   status for a refused write, a bad body and a good one).
2. **`do_GET` the same way** (about 220 lines): pages are one `page_body(page(name))` repeated seven times; a `{path: page}` table.
3. **Git and cache base** (`git`, `git_in`, `cached`, `cached_warm`, `branch_state`, `room_tree`, `canvas_rows`, `raw_rows`; 520 lines):
   needs the `cached`/`kind_of`/`branch_state` name collisions with bridge.py settled first (the move tool will not move a name twice).
4. **Settings constants** (`SETTINGS_ELSEWHERE`, `RIG_CONF_KEYS`, `NOTICE_*`, `DEMO_*`, `SERVERKIT_MCP`, ...: about 100 lines) into the modules that
   read them, once their readers stop reading them at import time.
5. **Retire `_legacy_panel`**: every `_legacy_panel.` read is a name still defined in review-server; after 1-4 what is left is the token,
   `note_action` and the page cache, which become `rigcore/panel/server.py` services.
6. `rig/rigcore-move` joins defs without blank lines and picks `_<last part>` aliases without checking the source file's own; fix both in
   `_movelib` (the alias clash above is the second time this class of bug has cost a tier-2 run).
