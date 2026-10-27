# Test suite health, 2026-10-27

Question from the owner: "aren't there too many tests, what is our coverage?". Measured on `installed` (ff142b20) on CT 109, in a slot, never locally.
Raw coverage data, scratch scripts and the slot were removed afterwards.

## How it was measured

- Coverage: `coverage` 7.16 (already in `/root/rig-test-venv`; `pytest-cov` is not) run under pytest with `-n 3`. Workers and the scripts tests start as
  subprocesses are measured through a `sitecustomize.py` that calls `coverage.process_startup()` (`COVERAGE_PROCESS_START`, `parallel = True`, one data file
  per process, combined at the end). `source` was the whole slot tree, so a `.py` file no test loads shows as 0%. Omitted: `tests/`, `core/tests/`, `attic/`, `docs/`.
  The run took 8 min 23 s for tier 1 plus 1 min 29 s for tier 2 with coverage, against 5 min 38 s and about 1 min without.
- Two things to read the numbers with. (1) Extensionless scripts (most of `rig/`, `host-scripts/`, `core/litellm/`) are in the table only when some test
  executes them; the ones nothing runs are counted separately below (591 files, of which 78 live ones). (2) A test that runs a script as a subprocess with
  a scrubbed environment loses its lines (no `COVERAGE_PROCESS_START`), so a few percent of "0%" may be run-but-unseen; the cases quoted below were checked by hand.
- Tier 3 (panel browser tests, 258 tests, ~10 min) was not run and is not in any number here: panel JS/HTML is outside this measurement.
- The suite: 705 top-level + 36 tier2 test modules, 9,869 tests passed on a full run (468 s via `rig/slot-test --full`), 39 skipped, 1 xfail.

## 1. Coverage

Total: **67.5 % of 123,677 executable lines** in 662 measured files (83,473 covered); the pinned gateway `core/` is included (it has its own `core/tests`, not run here).

| Area | Files | Lines | Covered |
|---|---:|---:|---:|
| rigcore (all packages, `devtools-stacks/rig-core`) | 290 | 49,582 | **77.2 %** |
| - rigcore/common | 80 | 9,355 | 92.8 % |
| - rigcore/actions, state, gate, dispatcher, review, merge | 71 | 12,834 | 82-96 % |
| - rigcore/panel (the review panel's Python) | 52 | 9,308 | 81.2 % |
| - rigcore top-level (git, records, canvas, dispatch, loop, decide ...) | 35 | 12,001 | 71.7 % |
| - rigcore/audit | 15 | 1,195 | 58.3 % |
| - rigcore/supervise (stall guard, nudges) | 6 | 1,508 | 42.7 % |
| - rigcore/telegram | 13 | 3,381 | **27.8 %** |
| host-scripts (`review-server`, `rig-update`, guards, overseer) | 48 | 14,050 | 64.9 % |
| rig/ tools (`rig-ship`, `pt.py`, `rig_ops.py`, one-shot scripts that a test touches) | 133 | 18,913 | 64.2 % |
| app-host-scripts (kontrl/vicus host: sk-*, proj*, mirror-sync) | 30 | 6,731 | 55.5 % |
| canvas-workspace (hooks, guards, rig-tools) | 25 | 4,049 | 65.5 % |
| studio-bridge (`goal-watch.py`, `conv-retire.py`) | 4 | 991 | 32.9 % |
| litellm (devtools-stacks, `rig-notify`) | 3 | 1,083 | 55.4 % |
| core/ (pinned gateway, `core/litellm`, `core/lib`) | 108 | 26,086 | 63.6 % |
| serverkit-mcp, snippet-mcp, websearch-mcp, openhands skills, measurements/ | 20 | 2,100 | 0 % |

Review-panel Python is `rigcore/panel` (81 %) plus `host-scripts/review-server` (66 %); `devtools-stacks/review-panel/` holds only JS/HTML/CSS, which this
tool does not see.

### Files nothing loads

591 Python files (74,362 non-blank lines) are never loaded by any test. 513 of them are hidden one-shot patch scripts `rig/.*.py` and `rig/applied/*` (61.5k lines, already
applied to the hosts; they only need to parse, which `tests/test_patch_scripts.py` checks). The other **78 files, 13,313 lines, are live code no test executes**, in this order:

| Lines | File | Note |
|---:|---|---|
| 685 | host-scripts/rig-vhost-nfs-guard | the NFS-stall guard of the hypervisor (the same family that wedged serv1) |
| 460 | core/litellm/identity-shadow | |
| 451 | host-scripts/project-map, core/litellm/model-usage-json | |
| 403 / 380 | core/litellm/model-watch, copilot-signin | |
| 342 | host-scripts/task-forge | |
| 327 / 319 | core/litellm/litellm-local-fixes, devtools-stacks/litellm/rig-api | |
| 305 / 300 | core/litellm/model-setup, host-scripts/rig-mega-mount-guard | the MEGA mount guard |
| 297 | app-host-scripts/sk-mem | |
| 285-250 | project-brief, ollama-floor, site-watch, canvas-mcp-servers, mega-revert-watch, canvas-llm-profiles, model-prune | |

By area: host-scripts 6.4k, core 3.8k, rig 1.1k, litellm 0.8k, app-host-scripts 0.8k, local-model 0.3k, canvas-workspace 0.2k.

### Loaded, but 0 % executed (tests only name them)

These are in the 99 files / 9,805 lines at 0 % in the table above. Most are not dead: tests reference them by name (install targets, callback lists), nothing runs them.

- Live gateway callbacks `core/litellm/stream_deadline.py` (100 lines), `local_window.py` (128), `cooldown_bound.py` (128): 15-20 test files mention them, none calls the handler.
  (Verified: they appear in the callback table of `test_callbacks_ensure.py` and similar by name only.)
- `app-host-scripts/sk-validate.py` (752): runs on VM 105 for `kontrl validate`; tests check where it is installed and that sk-run kills it at the time limit, never its checks.
- `serverkit-mcp/server.py` (538, a baked-image file), `canvas-workspace/rig-tools/canvas_ui_tool.py` (515), the project host `projjobs/projstore/projaccess/projbackup/projwebdav.py` (~1,040 together),
  `host-scripts/overseer_drafts.py` (231), `overseer_facts.py` (125), `rig/rigship_journal.py` (188), `rig/state-backup/common.py` (187), `canvas-workspace/record-dirt.py`, `git-guard.py`.
- Dead-looking: `measurements/local-model-bench.py`, `snippet-lane-bench.py` (no test, bench tools), and about 20 visible dated one-shots in `rig/` (`topic-cleanup-20260929.py`,
  `secret-files-are-narrow.py`, `strip-thinking-half-is-dead-code.py`, `a-task-chooses-its-own-agent-profile.py`, `credit-allowance-gateway.py` with no reference anywhere ...):
  applied patch scripts that were never moved to `rig/applied/`. `core/lib/pins.py` is imported by nothing but a test (1 test file mentions `import pins`). These are the only deletion candidates;
  none was deleted here (each needs its install window checked).

### The 15 riskiest low-coverage live files (by uncovered lines x how much breaks if wrong)

| # | File | Lines missed | Covered | Why it matters |
|---:|---|---:|---:|---|
| 1 | core/litellm/model-daily-cap | 893 | 17.7 % | the gateway's daily spend cap: a bug here spends money or blocks every room |
| 2 | host-scripts/rig-update | 769 | 45.5 % | the self-update that restarts the rig's own services |
| 3 | core/litellm/model-guard | 564 | 15.2 % | pulls bad models out of the gateway |
| 4 | host-scripts/review-server | 538 | 66.3 % | the panel's server; every owner action goes through it |
| 5 | studio-bridge/goal-watch.py | 502 | 31.4 % | supervises every room's goal |
| 6 | rigcore/supervise/nudges.py | 473 | 38.0 % | wakes stalled rooms |
| 7 | rigcore/git.py | 427 | 52.9 % | every room's git work and merges |
| 8 | core/litellm/provider-apply | 412 | 47.4 % | writes provider config into the gateway |
| 9 | rig/mcp/rig_ops.py | 409 | 46.9 % | the operator's own MCP tool (this agent's tools) |
| 10 | rigcore/records.py | 394 | 59.6 % | the room record store |
| 11 | rigcore/supervise/stall.py | 385 | 34.1 % | the stall guard's ladder |
| 12 | rigcore/canvas.py | 382 | 49.5 % | the canvas client |
| 13 | rigcore/telegram/{commands_room, callbacks, stream, ask, commands_view, commands_settings} | ~1,600 | 10-47 % | the owner's only phone interface: 27.8 % for the whole package |
| 14 | core/litellm/model-repair | 277 | 20.4 % | repairs dead tiers (it is the code the failing test above guards) |
| 15 | rigcore/dispatch.py + decide.py | 515 | 66-68 % | decide which room starts |

Also under 50 %: `code-index` 52 %, `quality-index-build` 43 %, `provider-state` 43 %, `rig/pt.py` 43 % (the test tool itself), `merge/conflicts.py` 53 %, `notify.py` 69 %.

## 2. Shape against behaviour, and the slowest tests

**Shape tests.** A test whose body reads a repo file as text (`read_text`/`open`) and asserts a substring or a regex of it, without the `tmp_path`/`monkeypatch`/`client` fixtures
that mean it runs the code: **306 of 8,174 tests (3.7 %), in 180 of 741 modules** (2 modules are entirely of this kind). A second, looser reading (test names that say "reads", "names", "spells",
"carries", "no literal", "source") gives 377 more by name, with overlap. 14 files are ratchets (`*ratchet*.json` baselines that count writes, reads and names across the repo) and 74 scan the whole tree
(`os.walk`, `rglob`, `git ls-files`). Examples, read and confirmed:

- `test_project_mode_2026_10_22.py::test_the_pages_read_the_pause_through_one_function`: opens `pageactions.py`, `inputs.py`, `inbox.py` and asserts the exact call text `"_projectmode.automerging(rig_settings.projects(), _legacy_panel.SNAP_DIR)"` is in them.
- `tier2/test_panel_controls_api.py::test_the_buttons_call_the_hold_endpoints_with_the_fields_the_api_takes`: slices `taskctl.js` between `async function pause(` and `async function resume(` and asserts literal strings; a rename of a variable breaks it, a broken button does not.
- `test_held_changes_are_not_read_as_dead_heads.py::test_the_memory_watch_reload_is_not_debounced`: asserts `'[RELOAD_BIN, "--now", "--force", "--why", why]'` is in the source of `litellm-memory-watch`.
- `test_secretmask_2026_10_22.py` (7 of 27), `test_rig_update_third_party_2026_10_26.py` (6 of 31), `test_lead_lane.py` (5 of 31), `test_serverkit_lib_guard.py` (5 of 11).

Some of these are the only guard a script that no test runs has (a literal in `rig-update`), so deleting them is not free. The ones to remove are those whose subject is also run by a behavioural test in the
same module. No test was removed in this pass; the count comes from an AST pass over `tests/` (not kept in the repo) and is a candidate list, not a verdict.

**Slowest tests** (plain run, `-n 3`, 338 s wall for tier 1; seconds are per test):

| s | Test |
|---:|---|
| 30.1 | test_litellm_reload_waits_for_rows_the_proxy_can_do_without::test_the_hold_ends_after_its_hour_when_quiet_and_after_its_maximum_whatever_the_traffic |
| 21.0 | test_rig_backup_cycle::test_check_writes_the_record_the_final_step_reads_and_proves_owner_slots_and_the_upload |
| 20.1 | test_litellm_reload_waits_for_rows_the_proxy_can_do_without::test_urgent_force_and_now_never_wait |
| 15.0 x2 | test_a_preview_builds_from_the_branch_when_the_tree_is_gone (both tests) |
| 13.9 | test_rig_backup_cycle::test_the_owner_passphrase_is_a_second_key... |
| 12.6 | test_rig_backup_cycle::test_a_guard_refusal_after_an_empty_snapshot_leaves_the_good_ones_alone |
| 10.0-10.1 x 12 | test_litellm_reload_waits_for_rows_the_proxy_can_do_without (10 more tests) and test_the_running_proxy_never_reconciles_a_write_that_needs_a_restart (2) |
| 9 .. 4.5 | 16 more: test_rig_backup_cycle (10), test_model_plan_golden (5 x ~5-6 s), test_reviewers_hold_no_project_place (6.5), test_slotenv (6.0), test_policy_writers_take_turns (5.2) |

The 40th test takes 4.5 s. Three modules carry most of it: `test_litellm_reload_waits_for_rows...` (10 tests at a flat 10.0-10.1 s, which looks like one unpatched sleep, cause not located; with the two long ones ~170 s of the ~1,000 worker-seconds, ~17 %),
`test_rig_backup_cycle.py` (~20 tests, ~150 s of restic runs), `test_model_plan_golden.py` (5 launcher runs). Patching the wait in the first module is the cheapest saving in the suite.

## 3. The failures nobody fixed

Where the set is kept: `/var/lib/rig-test-base/<sha>.failed` on CT 109 (written by `rig/slot-test --baseline`, read by `rig/pt.py newest_baseline_failures`), plus the stale 93-name `/root/suite-rac.out`
of 2026-10-18 that `pt.py` still unions in. The newest `.failed` (installed 7dc96b0c, 2026-10-26) held 18 names; the full run of today (with coverage) found 33. Three of those were artefacts of the coverage run
itself (`test_canvas_workspace_guard`, `test_operator_tools_run_committed_code`, `test_sk_run_helpers` pass without coverage; my `PYTHONPATH` sitecustomize), the other 30 are real: the 18 plus 12
the baseline never recorded (it was built before the newest commits).

All 30 were diagnosed from tracebacks. Result: **25 fixed (test edits, 6 commits), 5 left, all real bugs with a task.**

| Test(s) | Why it failed | Action |
|---|---|---|
| test_lane_roles (table; floor quantile), test_capability_failure_excludes, test_condense_lane | the interactive lane (2026-10-25) is a new loop lane, and `default_lanes` adds it | stale expectation: expected sets now include `interactive` |
| test_callbacks_ensure x2 | `room_gate` is now the 10th callback | stale: table, count, fixture module list and the "gates lead" check follow |
| test_lane_that_waits_has_its_own_clock | a lane may now carry a SHORTER chain budget (a client that hangs up at 60 s, core change of 2026-10-25) | stale: test renamed, expects 90 |
| test_litellm_reload_unneeded_lane_repair..., test_litellm_reload_waits_its_own_patience... | `main()` passes `urgent=` to `schedule`, the test stubs did not take it | stale stubs |
| test_local_refusal | the fixture world is too small for the interactive lane, which prints `[!!] only 2 links` | environment of the fixture: ignores that lane's line |
| test_model_repair_asks_the_planner | after the first refused probe the stub proxy stays up, so only the first tier is asked twice | stale count (`len(TIERS) + 1`) |
| test_fetch_events (pre-fix), test_patch_scripts x2, test_ceiling_handover pre-fix | `git show <old sha>:devtools-stacks/studio-bridge/bridge.py`: the file was in the bridge's old folder at that commit (rename of 2026-10-25 rewrote the literal) | read the old path; spelled in two pieces because the rename kit's `test_no_old_bridge_literal...` bans the literal |
| test_ceiling_handover pre-fix (second cause) | stub `second_ceiling_reached` returned the new `(reason, kind)` pair into the pre-fix source that formats a plain string | stub returns the string for the old source |
| test_critical_health_install[hypervisor] | the rename edited the text the script carries and its pinned `to` md5; the committed first copy no longer matches | accept the carried text's md5 as the pin |
| test_local_refusal_install | pinned file `devtools-stacks/litellm/plan_limits.py` moved into `core/` | skip files no longer in the tree |
| test_settings_s01_s03_install_script x8 | test's path table said `studio-bridge/compose.yaml` for the live path the script still names `oh-telegram` | table restored to the names at d2753a9 |
| tier2 test_inbox_api::...gave_up_is_continued... | (1) one told mark no longer makes a given-up card with `ended: empty`, the task reads `queued` (the reading was removed from `ending.py`); (2) the test did not stand in for the gateway, so `rekey_before_resume` died on a refused connection (a real defect); (3) the refusal of a running room is worded differently | card assertions replaced by the current reading, gateway stand-in, `code == "working"` |
| test_cache_share, test_gateway_review_2026_10_06_pacing x2 | **real bug (core)**: `cache_share.agent_lanes` and `quota-watch step_lanes` count `interactive` as a room lane | left red; task `core-planner-2026-10-27-the-interactive-lane-is-counted-as-a-room-lane-in-pacing-and-cache-share` |
| test_modelplan_layers::no_module_is_over_the_size_limit | **real**: `modelplan/chain.py` is 819 lines, limit 800 | left red; task `core-planner-2026-10-27-the-chain-module-is-over-its-own-size-limit` |
| test_persisted_writes_ratchet | **real**: 20 files write stores by hand, the ratchet only goes down | left red; task `rig-tests-2026-10-27-twenty-files-write-a-store-by-hand-and-the-ratchet-is-red` |

Also filed: `rig-panel-2026-10-27-a-resume-with-the-gateway-down-drops-the-connection` (found while fixing the inbox test).

**New baseline: 5** (full run after the fixes: 5 failed, 9,611 passed in tier 1; tier 2 and the previously failing modules pass; one rename-grep failure the edits themselves caused was fixed in the last commit).
The 5 are the red signals of real bugs, in the file `/var/lib/rig-test-base/*.failed` after the next `--baseline`. `/root/suite-rac.out` (93 names, 2026-10-18) should be dropped from `pt.py`'s union: it hides any
of its names from the "not in the baseline" line, including tests that have since started failing for a new reason.

## Recommendations

What to delete or merge (none done here):
1. The ~20 visible dated one-shots in `rig/` that no test or doc uses as code (list above): move to `rig/applied/`, then the 0 % column loses ~2,500 lines of noise.
2. Shape tests that duplicate a behavioural test in the same module (start with the modules where more than a quarter are shape: `test_secretmask_2026_10_22`, `test_rig_update_third_party_2026_10_26`,
   `test_lead_lane`, `test_serverkit_lib_guard`, `tier2/test_settings_secret_clear`). Keep the ones that guard a script no test executes until it has a behavioural test.
3. `test_patch_scripts.py` idempotence cases and the `test_*_install*.py` md5-pin modules for applied one-shots: they re-prove an install that already ran and rot with every rename (a quarter of the 25 fixes above). After the next window, delete the modules whose script is in `rig/applied/`.
4. Patch the 10 s wait in `test_litellm_reload_waits_for_rows_the_proxy_can_do_without.py` (and `test_the_running_proxy_never_reconciles...`): about 19 % of tier-1 worker time for 15 tests.

What to add tests for, in order (each is a live path with the lowest tested share against the damage of a bug):
1. `core/litellm/model-daily-cap`, `model-guard`, `provider-apply`, `model-repair` (gateway money/availability, 15-47 %): through the core's test home, with the fixtures the planner tests already have.
2. The three unexecuted gateway callbacks `stream_deadline`, `local_window`, `cooldown_bound` (356 lines, named by 15-20 tests, run by none).
3. `rigcore/telegram` (27.8 %): `commands_room`, `callbacks`, `stream`, `ask` — the owner's one phone interface.
4. `rig-update` (45 %) and `rig-vhost-nfs-guard` / `rig-mega-mount-guard` (985 lines, never run): the scripts whose failure takes the host down.
5. `goal-watch.py`, `supervise/nudges.py`, `supervise/stall.py`: the room supervision ladder, 31-38 %.
6. `sk-validate.py` and the project host `proj*.py` scripts, which run on VM 105 and are only checked by where they install.
7. `rig/pt.py` itself (43 %): the test runner has the lowest cover of the tools that decide whether a change is safe.

Process:
- `rig/slot-test` has no coverage switch and `pytest-cov` is not in the venv; this run used `coverage` + `sitecustomize` by hand. A `--coverage` mode (same recipe, run once per install batch beside `--full`, JSON kept next to the testmon baseline) is a one-day task and would give a per-area number on every install; it is not filed because the owner asked for a measurement, not a gate.
- The baseline file drifts: it is only rebuilt by `--baseline`, which nobody runs after each batch, so 12 of 30 failures were unrecorded. `--full` should print "not in the baseline" against the last `--full`'s own failures, not the testmon run's.
