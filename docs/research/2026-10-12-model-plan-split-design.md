# model-plan: split into the `modelplan` package (design v2, 2026-10-12, revised after review)

Revised after `2026-10-12-model-plan-split-review.md`. Every review claim was re-checked against the code at
this commit; two are corrected in part (item 3: only plain assignments are silent; item 4: no helper change).

## Changes after review

| review item | what changed |
|---|---|
| 1 launcher + package atomic | accepted: from S2 `/usr/local/bin/model-plan` is a fixed 5-line stub; the entry (the shrinking monolith text) is staged inside the release as `modelplan/_entry.py`; one symlink swap moves both (2.2, 5) |
| 2 shim writes both, refuses unknown | accepted: copies `bridge.py:105-118`; `setattr` of an unknown name raises; AST test: top-level names unique across launcher + `modelplan/*` (S3) |
| 3 disarmed tests | accepted with a correction: only plain `module.X =` is silent; `monkeypatch.setattr(module, "X")` raises on a missing name. Every site listed with fix in 4.1; "34 unchanged" withdrawn |
| 4 `load_symbols_from_script` | accepted that it breaks; rejected "teach the helper": one user (`test_daily_cap_pauses_only_on_evidence.py:131`), rewritten to import the owner in S4 (4.1) |
| 5 scanners | accepted: both guard tests walk `modelplan/` in S2, before any move (S2) |
| 6 move tool | accepted: S2a parametrises `_movelib` by package (2.4); no second tool |
| 7 golden | accepted: `--adapt`, `--write` with stubs, `--score`, all side files, exit codes, `PYTHONHASHSEED=0`, coverage run replaces "S0 lists" (4.2) |
| 8 `state` | accepted: writer to reader table, `reset()` restores initial values, hidden state added, `Run` as the end state (2.3) |
| 9 shim exit | accepted: S13 ratchet then delete shim and re-exports |
| 10 batching | accepted: S4-S8 ship as releases R1 (S4-S5) and R2 (S6-S8); heavy proof only on S1, S9b, S10b (4.3) |
| 11 freeze | accepted: S3-S10b (4.4) |
| granularity | accepted: `pool+check` -> `preview`, `assemble+commit+adapt` -> `write`: 20 modules; the agent-lane printer moves into `preview` because it needs `ordering.stable_key` (`model-plan:6654`), so `report` stays L3 |
| optional | `pkginstall` in its own commit (S2a); `sys.path` extension keeps order; #7 behaviour change stated; #12 `model-widen` passes the policy; `Run` split by phase at S10a; conftest path-priority helper generalised (S3) |
| factual errors 1-9 | all fixed in place (1.2, 1.4, 2.1, 2.2, 3, 4) |
| rejected | only the helper change in item 4, and the wording "silent" for `monkeypatch.setattr` sites in item 3 |

## Status (2026-10-12)

| step | state |
|---|---|
| S0 golden, S1 in-file deletions, S2a/S2 tooling and skeleton | installed |
| S3 test shim, `settings`/`state`/`stores` | installed (release R1/R2) |
| S4-S5 release R1: `quota`, `evidence`, `rows`, `limits`, `scoring`, `local`, `report` | installed |
| S6-S8 release R2: `eligibility`, `lane_rules` (S6), `ordering` (S7), `marked`, `stability` (S8, prepared by S8a) | installed (`installed` = `db61a055` (archive: «docs: model-plan split status after release R2 (S6-S8)»), release `db61a055905b` on CT 104); `model-plan` 4934 -> 3192 lines; golden byte-identical at every commit; shim ratchet still 44; full suite 4688 passed, 36 skipped; live `--check` diff on CT 104 identical |
| S9-S10 release R3 (2026-10-12): S9a `writer`, `chain` (moves, `route_missing.said` -> `state.ROUTE_MISSING_SAID` prepared); S9b `chain_for` as four stages and `plan_lane` as `PASSES`; S10a `Run`, `preview`; S10b `write`, `cli` | built on `feat/model-plan-split-s9-s10` (on top of `installed` = `db61a055` (archive: «docs: model-plan split status after release R2 (S6-S8)»)), not installed; 11 commits (below); `model-plan` 3192 -> 230 lines (no def or class left in it; 157 lines of text, the rest comments the moves left behind: S11); 20 of 20 modules exist; golden byte-identical at every commit, not re-recorded; shim ratchet still 44; every move commit `rig/rigcore-move-check --package modelplan <previous>` OK; heavy proof of S9b and S10b below |
| S11-S14 | not started |

**Release R3 (S9 + S10), what was built and how it was proved.**

| commit | step | what |
|---|---|---|
| `a54bb78b` (archive: «model-plan split S9a prep: route_missing's said-set is a run…») | S9a prep | `route_missing.said` is `state.ROUTE_MISSING_SAID` (in `SINGLETONS`, `FLOWS`; the state-map tool watches it) |
| `90a2d7b9` (archive: «model-plan split S9a: writer (level 8) moves into modelplan») | S9a | `writer` (level 8, 20 names) |
| `4a0685cb` (archive: «model-plan split S9a: chain (level 8) moves into modelplan») | S9a | `chain` (level 8, 4 names) |
| `9e4121ab` (archive: «model-plan split S9b: chain_for is four stages and plan_lane is a…») | S9b | `chain_for` -> `candidates`, `select`, `tail`, `finish`; `plan_lane` -> `PASSES` (7 passes) and `_book`; `tests/test_chain_stages.py` |
| `1b096c97` (archive: «model-plan split S10a prep: main() is phase functions over a Run; the…») | S10a prep | `main()` -> `dry_run`, `gather`, `build_pool`, `prepare_plan`, `plan_lanes`, `plan_marked`, `lane_report`, `check` over a `state.Run` (`Inputs`, `Pool`, `Plan`, later `Draft`) |
| `09eafe77` (archive: «model-plan split S10a: preview (level 9) moves into modelplan») | S10a | `preview` (level 9, 8 names) |
| `d0613815` (archive: «model-plan split S10b prep: the write part of main() is assemble and…») | S10b prep | the write part of `main()` -> `assemble`, `commit`; `DESCRIPTION` constant |
| `9be0f9df` (archive: «model-plan split S10b: write (level 9) moves into modelplan») | S10b | `write` (level 9, 9 names: `assemble`, `commit`, `adapt_main`, the callback table, the plan-membership document) |
| `a965577e` (archive: «model-plan split S10b: cli (level 10) moves into modelplan») | S10b | `cli` (level 10: `main`, `DESCRIPTION`) |
| `dfc4e980` (archive: «tests: the contract of a planner run by phase (S10)») | tests | `tests/test_run_phases.py` |
| `3c93c002` (archive: «model-plan: the runs of blank lines the moves left are squeezed to…») | tidy | runs of blank lines squeezed (AST identical) |

Deviations from the design table, each carried by `tests/golden/modules.py` and `modelplan/__init__.py`: (1) `pool.build(args)` is `preview.build_pool(run)` and
`chain.plan_all(run)` is `preview.plan_lanes(run)`: the lane loop prints a report row per lane (it needs `ordering.stable_key`, `lead_reasons`), so it
is a read-only phase, and `chain` stays the rules of one lane; (2) `Run` is built in `cli.main`, not by `build`, and has four groups: the fourth,
`Draft` (`cfg`, `before`, `lock`), is the write phase's: `lock` is a field because a lock object that went out of scope with `assemble` would release the
plan lock before `commit`; (3) a phase returns None to go on or an exit code to stop (the early `return N` of the old `main` is unchanged text);
(4) `assemble` ends where the pruning ends (design 2.2: "6771-7064") and `commit` starts at the refusal guards; (5) `MAIN_PARTS` in
`tests/golden/modules.py` is gone: `main` is one small named function. `main`'s `argparse` description was `__doc__.splitlines()[0]`, a text that
would change with the module; it is the constant `DESCRIPTION`. Seen and left as it was: the benchmark filter in `chain.candidates` prints what it
rejects but `by_provider` is built before it, so it has never changed a chain.

Proof. (1) golden (covers `--apply --no-verify`, `--apply --write` with stubbed verification, `--adapt`): byte-identical at every commit. (2) differential of
S9b (scratch harness, not committed): the planner of `4a0685cb` (archive: «model-plan split S9a: chain (level 8) moves into modelplan») against the S9b one over 16 perturbed copies of the golden fixture x 5 command lines: 80
runs, 65 different outputs, 0 mismatches of exit code, stdout, stderr or any written file; 468 of 509 executable lines of `chain.py` reached. Of
S9a to the last commit (planner of `4a0685cb` against the last one; the fixture perturbed in the catalogue, bench-big, probe verdicts, usage, the config's
rows, the key names in `.env` and seven policy numbers) over 12 seeds x 9 command lines (`--check`, `--lanes code --check`, `--apply --no-verify`,
`--apply --verify`, `--apply --write --no-verify`, `--apply --write`, `--dry-run`, `--adapt`, `--urgent`): 108 runs, 92 different outputs, 0 mismatches.
(3) live on CT 104, read-only: `rig/model-plan-live-diff --ref <last commit>` (`--check`): exit codes 0/0, stdout 376 lines IDENTICAL, stderr identical, the
input stores unchanged between the runs; and each of the installed planner (release `db61a055905b` (archive: «docs: model-plan split status after release R2 (S6-S8)»)) and the candidate run through
`tests/golden/run_plan.py` against its own COPY of `/etc/litellm` (11457 files; the runner maps every `/etc/litellm` path to the copy and refuses a
write outside it; one clock, frozen at the present instant, for both): `--check`, `--lanes code --check`, `--dry-run`, `--adapt`, `--apply --no-verify`
(`config.yaml.proposed` md5 `9bd35207c0a42d0e2a7f3a6cba8a8425`, 39097 bytes, from both) and `--apply --write --no-verify` (config, `.bak-plan`,
`.proposed`, `answer-seen.json`, `plan-membership.json` identical; the reload only logged by the runner's stub): every stdout, stderr, exit code and the md5
of the whole copied tree identical; the md5 list of the 11457 live files taken before and after: unchanged. Nothing was written to `/etc/litellm`, no
`--write` reached the gateway, no restart or reload. (4) full suite on 109: 4704 passed, 36 skipped, 0 failed (the full suite on 109 without tier2/tier3, on the commit before this note).

Install (not done): ship `devtools-stacks/litellm` of the last commit to a scratch directory on CT 104 and run `modelplan-install --ref <last commit>
--source-dir <scratch>` there (the launcher is already the fixed stub); `--rollback` removes the release. The freeze of 4.4 ends when this release is
installed. Not in this release: S11 (`_entry.py` as `cli`, `model-widen` importing the package, the comments the moves left in `model-plan`), S12, S13, S14.

**Planner-edit freeze (4.4), in force from S3 until S10b is installed.** No commit other than the split's own may touch
`devtools-stacks/litellm/model-plan` or `devtools-stacks/litellm/modelplan/`: a concurrent edit conflicts with a move commit, which is the
problem the split solves. A planner fix that cannot wait is made as an edit of the OWNER module on top of the newest release (or of the launcher
for a name that has not moved yet) and passed through `rig/rigcore-move-check --package modelplan <base>` so the moves stay provable. A task
file that needs a planner change waits in `docs/TASKS/proposed/` with the line "after S10b" until then. Lanes and tunables are policy
(`providers.yaml`), not planner text, and are not frozen.

**What the moves changed in the table of 2.1 (the first moves found these; `tests/golden/modules.py` and `modelplan/__init__.py` carry the new
placement).** Each is a name whose design placement pointed up a level, or a rule the design stated that a pure move cannot keep:

| name | design | now | why |
|---|---|---|---|
| `answer_seen_path`, `plan_membership_path` | `report` | `settings` | the design's own 2.1 note says paths go to `settings`; `answer_evidence` (level 2) reads the first |
| `learned_row`, `_find_row` | `local` | `evidence` | `link_evidence` and `audition_refused` (level 2) read them |
| `_counts_requests_now` | `lane_rules` | `quota` | its one reader is `scarce_baskets` (level 2) |
| `request_tokens_for`, `unscoped_deny_spread` | `eligibility` | `limits` | `local_window_fits` (`local`, level 3) and `catalogue_notes` (`report`, level 3) read them |
| `why_none`, `plan_membership`, `write_plan_membership` | `report` | `write` | `why_none` reads `absent_providers` (`eligibility`, level 4): a level-3 `report` could not hold it; the document is written by the write phase only |
| `callback_rows`, `hook_callbacks` | `rows` | `write` | the table names the last-chance and lead gates, which exist only when `marked` (level 7) loads them; S8 makes them accessors and the table follows |
| `_ENV_NAMES` | `state` | `stores` | `env_names` rebinds it with `global`; the move tool (and sense) moves a rebound global with its writer |
| `_route_of` | `stability` | `ordering` | `lead_reasons` (`ordering`, level 6) reads it; it is a two-line route key |
| `lane_pool` | `chain` | `eligibility` | `hold_members` (`stability`, level 7) reads it and `chain_for`/`plan_lane` (level 8) read it from below; it is a rule about which rows a lane may draw on |
| `LAST_CHANCE`, `LEAD` | module constants loaded at import | accessors `marked.last_chance()`, `marked.lead()` | S8a (own commit, before the move, so the move stays AST-equal): the first call loads, the answer is kept in `state.MARKED_MODULES` (None stays None, said once); the four tests that read or patched the constants use the accessors |
| `HERE`, the `sys.path` line | `settings` | stays in the entry | `__file__` of the file that runs; `modelplan.settings` cannot be imported before the directories are on the path, so the entry writes `/etc/litellm` and `/usr/local/lib/free-llm` out as well (`tests/test_model_plan_shim.py` holds them equal to `settings.LITELLM_DIR`/`LIB_DIR`) |

Rules the design stated that were kept as written: levels, module-not-name imports, the tool and its check (every move is
`rig/rigcore-move-check --package modelplan <previous commit>` OK). Rules that were adapted: (1) the import-time reads of 1.2 that a constant
could not carry became accessors in the prep edits of S3 (`local_window()`; the three `*_FILE` variables are read by `gateway_store.store_path`
when asked, whose table already names them; `installed()` finds the checkout through `provider_map.__file__`, not `HERE`); the paths that are
`gateway_store.store_path(...)` stay constants in `settings` and `tests/test_modelplan_import_safe.py` accepts that call and
`lane_roles.lanes_where` (path arithmetic and a table lookup, no file opened); (2) the optional siblings (`plan_limits`, `quota_state`, ...) are
imported by each module that uses them, in the `try/except ImportError` form the planner had, not once in `settings`: reading them as
`_settings.plan_limits` would edit moved text, which the tool's check forbids, and the shim writes a patch of such a name into every package
module that holds it; (3) `route_missing.said` stays with `route_missing` until S9.

Design only; no code is changed by this document. Measured on the installed line, commit `c446f860` (archive: «Close the app-host disk task in code; strip a trailing space that…»)
(`devtools-stacks/litellm/model-plan`, md5 `7e40608d...`, identical to `/usr/local/bin/model-plan` on CT 104).
The file is 7216 lines, 402 KB, 248 top-level defs, 119 module constants. The analysis scripts parsed it with
`ast` (call/reference graph per top-level def, then a proposed module assignment checked for cycles); the
numbers below come from that, not from reading alone. Conventions follow
`docs/research/2026-09-29-rig-core-module-design.md` (levels, import safety, one installer, md5 parity).

## 0. Why

- `main()` is 1115 lines (15% of the file) and `chain_for` 492. The next two are 152 and 149. Nothing else
  is large; the file is long because it holds 20 separate concerns, not because any one is deep.
- Every gateway change since 2026-09-28 (S1/S2/S3 stable lanes, widen, room-lane floor, quota pauses) edited this one
  file, so two agents cannot work on the planner at once and the whole 402 KB is one md5 to keep in parity.
- The planner keeps the same rules in 8 places (section 3) and each copy has drifted at least once.
- 78 tests mention it; 33 test files (plus `conftest.py`) load it through `conftest.load_model_plan` and patch its module constants. That
  coupling decides how the split must be staged (section 4, S3).

## 1. Map of model-plan today

### 1.1 Sections (line ranges, def lines)

| lines | size | what it is |
|---|---|---|
| 1-72 | 72 | docstring, imports, `POLICY`/`CONFIG`, the sys.path loop, 5 optional modules (`free_tier`, `plan_limits`, `capability_carry`, `quota_state`, `copilot_quota`) imported in try/except |
| 74-262 | 190 | provider key/prefix wrappers, serving headers, patience, `load_yaml`, `load_policy`, `step_tokens`, `load_usage`, `load_module`, `load_prober` |
| 264-1075 | 810 | scoring and measurements: weights, reliability (310-510), latency/p95 (512-606), cost/rating (607-692), bench-big and tool evidence (693-860), `measures`/`normalize_pool` (861-970), health (972-1017), `score` (1018-1075) |
| 1077-1143 | 67 | default lanes (`condense`), wrong modality, FIM-only |
| 1145-1349 | 205 | permanent provider failures, `quota_gate_module`, `quota_pauses`, `latency_plan_module`, `adapt_main` (`--adapt`), `paused_now` |
| 1350-1627 | 278 | local runtime endpoint and window rows; six `*_hooked` callback functions |
| 1628-1952 | 325 | last-chance queue and lead lane: module loaders, baskets, tiers, `plan_last_chance`, `plan_lead`, `no_free_head` |
| 1953-2310 | 358 | learned limits, quota rows, scarce/paced baskets, free tier, `verify_answer` (live call), `notify_warn` |
| 2312-2529 | 218 | stored probe verdicts (`StoredProbes`), `denied`, catalogue notes, request caps |
| 2530-2945 | 416 | `.env` key names, `eligible` (149), `why_not_in_lane`, `absent_providers`, plan-membership report, strict floor |
| 2946-3296 | 351 | rating backfill from the index (`near_index_key`), room-lane day/headroom, lane rules and floors, condense window |
| 3297-3405 | 109 | answer evidence, `answer-seen.json` writer |
| 3406-4150 | 745 | head and chain ordering: `head_order`, `quality_order`, `smart_first`, `spread_providers`, `one_head_per_provider` (144), live-position memory |
| 4152-4645 | 494 | `chain_for` |
| 4646-4959 | 314 | per-minute limits, request caps, `share_account_rates` (152) |
| 4960-5603 | 644 | stepped-off subscriptions, `twin_first`, basket maps, `paid_to_the_tail`, `pinned_head`, `as_entry`, `add_standbys`, `alias_stale_links` |
| 5604-6097 | 494 | widening, tie settling, `hold_head`/`hold_members`, `--urgent`, `plan_lane` (the pass pipeline) |
| 6098-7216 | 1119 | `main()` |

`main()` by phase: args and `--dry-run` 6098-6200; enabled set (pauses, failing, lead, last-chance, quota, scarce)
6200-6288; building `models` (the free/paid/capacity loop) 6289-6460; prober and scorer 6461-6483; lane loop with
printing 6484-6572; lead and last-chance lanes 6573-6621; absent-provider and agent-lane report 6616-6662;
`--check` 6663-6732; lock and chain assembly 6733-6876; pruning (deny, pause, step-off, standbys, rates, hooks) 6877-7064;
refusal guards 7065-7165; write, plan-membership, reload 7166-7216. About 25 locals flow between the phases
(`enabled`, `on_pause`, `broken_providers`, `lc_names`, `lead_names`, `scarce`, `quota_spent`, `models`, `lc_models`,
`lead_pool`, `scarce_pool`, `pooled`, `plan`, `leads`, `prober`, `store`, `ordered_tiers`, `have`, `paid_providers`, ...).
That is why a split of `main()` needs a `Run` object (section 2).

### 1.2 Global state

23 module-level mutable objects (only some cleared by `main()`: nine are never cleared, `BOOKED`, `HEAD_COUNT`, `NO_HEADROOM`,
`LANE_SUMMARY`, `WIDEN_NOTES`, `POLICY_CACHE` (`model-plan:4654`), `_PREVIOUS`, `_JSON_CACHE`, `_USAGE_CACHE`; many are written outside `main`:
`plan_lane`, `hold_head`, `one_head_per_provider`, `resolve_lane_rules`, `request_caps_on_deployments`, `widen_report`): `POLICY_CACHE` (read by 8 defs, filled
only by `main`), `BOOKED`, `HEAD_COUNT`, `NO_HEADROOM`, `EVIDENCE`, `DERIVED_FLOOR`, `FLOORS`, `LEARNED`,
`QUOTA_ROWS`, `QUOTA_KINDS`, `PROBE_REGIME`, `TOOLS_OPTIONAL_TIERS` (10 readers), `URGENT`, `WIDEN_NOTES`,
`LANE_SUMMARY`, `ADAPT_SLOW`, `NO_FREE_LANES`, `REQUEST_CAPPED`, `STEPPED_OFF_WRITE`, `_PREVIOUS`, `_USAGE_CACHE`,
`_JSON_CACHE`, `_ENV_NAMES` (the one `global` rebinding, line 2548). Plus import-time work: `LAST_CHANCE = _load_last_chance()` and `LEAD = _load_lead_lane()` (they exec a file; they print on failure),
`LOCAL_NUM_CTX, LOCAL_OUTPUT_RESERVE = _local_window()` (1433, reads the provider registry), the env reads `POLICY` (34), `SLOW_ROUTES_FILE`
(553), `PLAN_MEMBERSHIP_FILE` (2833), `ANSWER_SEEN_FILE` (3377), and the function attribute `route_missing.said = set()` (5454).
`TOOLS_OPTIONAL_TIERS` starts non-empty (1077, from `lane_roles`).
Path constants (`CATALOG`, `USAGE`, `RELIABILITY`, `TOKENS`, `HEALTH_FILE`, `PROVIDER_STATE_FILE`, `BIG_BENCH`,
`PROBE_STORE_FILE`, `ENV_FILE`, `STEPPED_OFF`, `QUALITY_INDEX`, `OUTCOMES_FILE`, `ROOM_WINDOW_FILE`, ...) are
module attributes that `conftest.load_model_plan` overwrites for every test.

### 1.3 Side effects

- Files written: `config.yaml` (via `gateway_store.write_config`, `--apply --write`, backup `.bak-plan`);
  `config.yaml.proposed` (every `--apply`); `stepped-off.json`; `answer-seen.json`; the plan-membership file;
  `model-limits.json` (`plan_limits.update` inside `local_unserved`, `persist=not args.check`, so a bare `--apply`
  preview already writes it); `quota_state` kinds and the capability-carry store (`capability_carry.committer`).
  `--adapt` writes `config.yaml` (timeouts and slow flags, no restart).
- Gateway restarts: only `gateway_store.reload_gateway("model-plan")` at the end of `--write`; `litellm-reload`
  hashes the file, so a write that changes nothing restarts nothing.
- Locks: `/run/model-plan.lock` via `gateway_store.hold_the_lock` (`--adapt` and `--write`).
- Network and live calls: only with `--verify` / `--apply` without `--no-verify`: the prober (`model-probe`),
  `capability_carry.ask_live`, `verify_answer` (`copilot_quota` verdict call), `--score` (`model-score`).
- Notices: `rig-notify` by `subprocess` in 3 places (`notify_warn`, two inline copies in the refusal guards).
- `subprocess diff -u` for the `.proposed` preview.

### 1.4 Entry points and consumers on 104

| caller | how |
|---|---|
| `quota-replan.timer` every 5 min | `model-plan --adapt` (exit 10 = a slow mark moved, then it re-plans those lanes) and `--apply --write --lanes ...` |
| `gateway_store.request_plan` | the one door: `model-repair`, `quota-watch`, `model-daily-cap`, `model-guard`, `model-refusals`, `model-autoroute`, `litellm-unpin`, `last-chance-scrub`, `quota-replan` |
| `model-refresh`, `model-autoroute`, `provider-apply` | `--verify`, `--apply`, `--apply` |
| `chain-audit`, `rig-health` | `model-plan --dry-run <config>` (paid-tail and last-chance offences) |
| `model-widen` | loads the file as a module (`SourceFileLoader("planner", "/usr/local/bin/model-plan")`) and calls `scarce_names`, `rating_of`; the S2 stub has no such names, so `model-widen` is switched first (S2) |
| `provider-audit` | reads the source text for `KEY_ENV = {` (the name no longer exists, so it returns `{}`: dead) |
| tests | 33 test files + `conftest.py` use `load_model_plan`; `test_condense_lane` and `test_lane_roles` grep its source; the historical `*_install` tests pin files by commit and are not affected |

CLI flags: `--check`, `--apply`, `--write`, `--adapt`, `--lanes/--tier`, `--urgent LANE=ROUTE`, `--verify`,
`--no-verify`, `--probe-timeout`, `--reprobe`, `--score`, `--score-top`, `--dry-run CONFIG`. Exit codes: 0, 1 (refusal / no head),
2 (unreadable config), 10 (`--adapt`).

## 2. The package

### 2.1 Modules, levels, who may import whom

`devtools-stacks/litellm/modelplan/` (package name `modelplan`). A module may import only a module on a strictly lower
level; same level may not import each other. `modelplan/__init__.py` holds the `LAYERS` table and
`tests/test_modelplan_layers.py` enforces it with an AST walk of every import (the `rigcore` test, reused).
Sibling modules that already exist (`provider_map`, `gateway_store`, `lane_policy`, `lane_roles`, `plan_gate`,
`quota_state`, `plan_limits`, `latency_plan`, `last_chance`, `lead_lane`, `capability_carry`, `free_tier`) stay where they are
and count as level -1: any `modelplan` module may import them, they may never import `modelplan`.

| lvl | module | holds | ~lines |
|---|---|---|---|
| 0 | `settings` | path constants (all derived from one `gateway_store.CONFIG` directory), tunables (`RELIABILITY_*`, `WIDEN_*`, ...), optional-module imports | 130 |
| 0 | `state` | the 23 run singletons of 1.2 and the `Run` object (below); `reset()` | 120 |
| 1 | `stores` | `load_yaml`, `load_policy`, `load_json_cached`, `load_usage`, `step_tokens`, `load_module` (the one loader), `env_names`, `notify_warn`, `key_env`, `prefix_word` | 130 |
| 2 | `quota` | failing providers, quota pauses, `paused_now`, quota rows, scarce/paced/spent, `purse_capacity`, free tier, `verify_answer` | 360 |
| 2 | `evidence` | reliability, latency/p95, bench-big, tool evidence, health, stored probes, answer/outcome evidence, link evidence | 560 |
| 2 | `rows` | serving headers, callback hooks (one `ensure_callback`), keyless-deployment refusal, `local_context_fallbacks` | 290 |
| 2 | `limits` | `per_minute_limits`, `rpm_levels`, request caps, `share_account_rates`, basket maps (`basket_of_entry`, `baskets_of_entry`, `chain_rank`, `capacity_for`), `route_key`, `deny_names` | 430 |
| 3 | `scoring` | weights, `role`/`is_loop`/`needs_tools`, `measures`, `normalize_pool`, `score`, `rating_of`, rating backfill | 400 |
| 3 | `local` | local endpoints, window rows, `local_unserved`, learned-limit rows | 150 |
| 3 | `report` | plan-membership and answer-seen writers and printers (no `ordering` use; the agent-lane printer is in `preview`) | 200 |
| 4 | `eligibility` | `eligible`, `denied`, `capability_barred`, `unfit_reason`, modality, request-size predicates, `why_not_in_lane`, `absent_providers` | 480 |
| 5 | `lane_rules` | `resolve_lane_rules`, room window, floors, condense window, `provider_headroom`, `below_room_floor` | 230 |
| 6 | `ordering` | head/chain ordering, `smart_first`, `one_head_per_provider`, live-position memory | 700 |
| 7 | `marked` | last-chance and lead lanes: baskets, tiers, planners, `no_free_head`, violations | 300 |
| 7 | `stability` | `widen_lane`, `settle_ties`, `hold_head`, `hold_members`, urgent order | 340 |
| 8 | `chain` | `chain_for` as four stage functions, `plan_lane` as a pass list | 600 |
| 8 | `writer` | step-off, twin, pin, `as_entry`, standbys, alias repair, `paid_to_the_tail` | 540 |
| 9 | `preview` | read-only phases of `main()`: `pool.build`, check, `--dry-run`, the agent-lane printer (`stable_key` from `ordering`) | 600 |
| 9 | `write` | write phases: assemble, commit, `adapt_main` | 530 |
| 10 | `cli` | argument parsing and dispatch only | 80 |

20 modules; the sum is about 7170 lines, so the split removes nothing by itself; the removals are in section 3. No module is over
700 lines (today: 7216). The largest remaining function is `chain_for` split into `candidates`, `select`, `tail`, `finish`
(about 120 lines each).

Measured on the proposed assignment: 494 call/reference edges cross a module boundary. 12 of them pointed up
in the first draft (by name; 3 more flow upward through `state`, see 2.3); each was removed by one of three moves: (1) the 23 singletons go to `state` (this alone
broke a seven-module cycle `scoring`/`evidence`/`quota`/`eligibility`/`lane_rules`/`limits`/`report`: `role()` and
`measures()` read `POLICY_CACHE`/`BOOKED`, `eligible()` reads `EVIDENCE`/`DERIVED_FLOOR`, `provider_headroom` reads
`HEAD_COUNT`); (2) pure helpers sink (`load_json_cached` to `stores`, `deny_names`, `route_key`, basket maps to
`limits`, `purse_capacity` to `quota`, `local_unserved` to `local`, `capability_barred`/`unfit_reason` to `eligibility`);
(3) path helpers (`answer_seen_path`, `plan_membership_path`) go to `settings`. The final graph is acyclic.

Rules inside the package (the rigcore rules, with the two this file needs):
- Import modules, never names: `from modelplan import quota as _quota`; `_quota.spent_quotas()`. A test that patches the
  owner module reaches every caller.
- Read a `settings` path through the module at call time (`_settings.CATALOG`), never bind it with `from`. An AST test
  fails on `from modelplan.settings import`.
- Import is safe: no network, no thread, no write, no exec of another file, no env or registry read. The import-time work of 1.2
  becomes lazy accessors (`marked.last_chance()`, `marked.lead()`, `settings.local_window()`, `settings.plan_membership_file()`, ...), cached in `state`.
- Optional modules (`free_tier`, `plan_limits`, ...) are imported once in `settings` and read as `_settings.plan_limits`
  (None when absent), as today.

`Run` (in `state`, a plain dataclass built by `pool.build(args)` and passed down) carries `args`, `pol`, `tiers`, `enabled`, `on_pause`,
`broken`, `lc_names`, `lead_names`, `scarce`, `quota_spent`, `models`, `lc_models`, `lead_pool`, `scarce_pool`, `pooled`, `plan`,
`leads`, `prober`, `store`, `ordered_tiers`, `have`, `paid_providers`. At S10a it is split by phase (`Inputs`, `Pool`, `Plan`), not a 23-field god object.
Phases: `preview.build(args) -> Run` (6200-6483), `chain.plan_all(run)`, `preview.check(run)` (and `--dry-run`), `write.assemble(run) -> cfg`
(6771-7064), `write.commit(run, cfg)` (7065-7216). `preview` and `write` do not import each other; `cli` calls them in order.

### 2.3 `state`: what moves, and the upward flows it hides

Moving the singletons to `state` breaks the import cycle, not the dependency: data still flows up through it and the layering test cannot see it.
Verified upward flows: `eligible` (L4) reads `EVIDENCE`/`DERIVED_FLOOR`, written by `resolve_lane_rules` (L5, `model-plan:3249-3251` clears them);
`measures` (L3) reads `BOOKED`, written by `plan_lane` (L8); `provider_headroom` (L5) reads `HEAD_COUNT`, written by `one_head_per_provider` and
`hold_head` (L6/L7). `state.py` carries a writer to reader table for all 23 (generated in S0 by `rig/modelplan-state-map`, an AST script, and
checked by a test that the table matches the code). Rules: `reset()` restores the *initial* values (`TOOLS_OPTIONAL_TIERS` is non-empty at import), not
empty ones; `route_missing.said` becomes `state.ROUTE_MISSING_SAID`. End state, not migration: after S13 each upward-flow singleton becomes a `Run` field
passed explicitly (S14, one commit per singleton, each proven by the golden); until then `state` is the declared, tested exception.

### 2.4 The move tool

`rig/rigcore-move --source` accepts another source file but `_movelib.py` hard-codes the destination: `RIGCORE_ROOT` (`_movelib.py:32`),
`module_dotted_path` refuses a `--to` outside `rig-core/rigcore/` (321-331), `import_line_for` emits `from rigcore import` / `import rigcore.` (341-357),
`MOVES_JSON_PATH` (35) and the re-export marker `RE_EXPORT_BEGIN` (37) name rigcore (42 occurrences of "rigcore" in the file).
Decision: use the tool, generalised in S2a (own step): a `Package(name, root, moves_path, marker)` value passed to `plan_move`/`apply_move`,
`rig/rigcore-move --package modelplan --package-root devtools-stacks/litellm/modelplan`; the rigcore defaults are unchanged, and
`tests/test_rigcore_move_tool.py` plus one re-run of `rigcore-move-check` on a past rigcore move prove it. Not chosen: a second tool (a copy of 923 lines
whose AST-equality check would drift from the first). The launcher keeps the tool's re-export block between markers until S13 deletes it.

### 2.2 Where it installs on 104: `/usr/local/lib/free-llm/modelplan/` (one place)

Decision: the package installs to `/usr/local/lib/free-llm/modelplan`, a relative symlink to
`.modelplan-releases/<sha12>/modelplan` with a `MANIFEST.json` beside it (the rigcore layout). `/usr/local/bin/model-plan` stays as a path
(14 callers name it) and from S2 on is a **fixed stub of about 5 lines that never changes again**: put `/usr/local/lib/free-llm` on `sys.path`,
`from modelplan import _entry; sys.exit(_entry.main())`. The entry is the repo file `devtools-stacks/litellm/model-plan` (the shrinking
monolith: S3-S10 move code out of it, S11 turns it into `cli`), which `modelplan-install` copies into the release as `modelplan/_entry.py` (one md5 in
the MANIFEST). Code and entry therefore sit in one release directory: one symlink swap installs them together, one `--rollback` removes them together,
and no order of operations can produce launcher n with release n-1. Tests keep loading the repo path.

Why not `/etc/litellm/modelplan/` beside the 28 existing modules there:
1. `/etc/litellm` is the config directory, a git repo of snapshots (`.git`, 83 tracked `.py`), full of `.bak-*` per file; a 23-file
   package there gets one backup per file per change and non-atomic updates. A package install must swap atomically: a
   `quota-replan` tick every 5 minutes starts a planner while files are being written.
2. `/usr/local/lib/free-llm` is already the place on 104 for `tool_probe`, `rating_match`, `budget_gate`, `prune_guard`
   (checked read-only, 2026-10-12), and already on the path: `gateway_store.py:49` does `sys.path.append("/usr/local/lib/free-llm")`,
   and `capability_carry`/`model-probe` have the loop `(script dir, /usr/local/lib/free-llm, /etc/litellm)`. It is also the place the open task
   `rig-host-2026-09-29-the-shared-python-modules-install-to-three-different-places` chooses for 109, and the rigcore decision
   (design 3.4). One convention for both hosts.
3. No name collisions: none of the 4 files there exists in `/etc/litellm`.

The `sys.path` loop at the top of the entry changes from "first directory holding `provider_map.py`" to "every existing directory of (script dir,
`/etc/litellm`, `/usr/local/lib/free-llm`), prepended as one slice `sys.path[0:0] = dirs` so the order is kept (an `insert(0)` loop would reverse it)".
On 104 resolution of existing names is unchanged (`/etc/litellm` first); `modelplan` is found in the third.

Not decided here: `lane_policy`, `plan_gate`, `lane_roles` and the other 25 gateway modules stay in `/etc/litellm` (the proxy imports several as
callbacks); the open task fixes 109, and this design only adds a package to the second place. Moving the pure planner-side modules into the package tree is S12.

Installer: the generic half of `devtools-stacks/rig-core/install` (md5, `manifest_of`, `precheck`, stage, atomic symlink
swap, keep 5, rollback: about 200 of its 508 lines) is factored into `devtools-stacks/rig-core/pkginstall.py`; `rig-core/install`
keeps the container and bridge parts and imports it, shipped in its own commit (S2a) green on `test_rigcore_install*` plus one `rig-core/install --dry-run` on 109; `devtools-stacks/litellm/modelplan-install` (about 40 lines) is the second thin
caller for 104, and also copies the entry file. One mechanism, two callers, one md5 table. No restart is needed: no daemon holds the planner, each run
imports the package at start. Parity: `rig/mcp/hosts.toml` gets `[[deploy_parity_tree]] repo_dir =
"devtools-stacks/litellm/modelplan"`, `host = "gateway"`, `live_dir = "/usr/local/lib/free-llm/modelplan"`, and the `model-plan`
stub stays a `[[deploy_parity]]` row.

The core port: `model-plan` is in the core with an allow-listed difference (`tests/core-parity-allowlist.json`), and
`test_core_parity.py` compares top-level files only (`os.path.isfile`). A subdirectory is invisible to it, so S2 extends the test to
walk `modelplan/` and the core gets the package with the same de-personalisation (`rig-notify` -> `FREE_LLM_NOTIFY`). The conftest helper
`_reassert_rigcore_path_priority` (conftest.py:304) is generalised to a list of packages in S3 rather than copied, since `/usr/local/lib/free-llm` also holds rigcore on 109.

## 3. Duplicates to delete while moving

Each pair is "the copy in model-plan" against "the copy or owner elsewhere"; the move deletes the model-plan side.

| # | model-plan | elsewhere (owner) | what |
|---|---|---|---|
| 1 | `local_base` (1353), `LOCAL_ENV_FILE` | `model-catalog:ollama_base` (69), `model-bootstrap:ollama_base` (151) | the same "where does a local runtime answer" function, three copies kept identical by a comment. Owner: one function in `provider_map` (it already has `entry_of_params`, `local_entry_of`) |
| 2 | `local_base.from_file`, `env_names` (2534), `ENV_FILE` | `host-scripts/envfile.py:parse/read` ("the one reader and writer of `.env`", installed to `/etc/litellm`), `provider-audit:env_names` (125) | three `.env` parsers; `env_names` is also the one place with a `global` rebind |
| 3 | `load_module` (227), `load_prober` (244), `quota_gate_module` (1185), `latency_plan_module` (1236), `_load_last_chance` (1629), `_load_lead_lane` (1787) | `model-widen:206`, `quota-replan:79,167`, `model-advise:load_module` | six hand-written importlib loaders in this file, four more outside. One `stores.load_module(name, paths)` |
| 4 | `local_window_hooked`, `stream_deadline_hooked`, `chain_deadline_hooked`, `quota_gate_hooked`, `last_chance_hooked`, `lead_hooked` (1494-1835) | `model-bootstrap:419-437` (callbacks wiring) | six bodies that differ only in a module path and a handler name (`lane_wait_hooked` adds a replace-`rpm_gate` rule). One `rows.ensure_callback(cfg, module_path, handler, replace=None, first=False)` driven by a table; about 110 lines removed |
| 5 | `PLAN_LOCK` (5511), `CONFIG` (35), `POLICY` (34) | `gateway_store.PLAN_LOCK` (63), `CONFIG` (61), `POLICY` (62) | constants defined twice; the store's honour `LITELLM_CONFIG`/`LITELLM_PLAN_LOCK`; model-plan's `CONFIG` (35) and `PLAN_LOCK` (5511) do not (its `POLICY` does honour `LITELLM_POLICY`, 34), so a scratch run cannot redirect the planner. Delete; read the store's |
| 6 | `ADAPT_REPLAN` (1254), `ADAPT_LANES_LINE` (1311) | `quota-replan:63,65` | the exit-code and stdout contract between `--adapt` and its caller, written twice. Owner: `latency_plan` (both already import it) |
| 7 | `re.sub(r"-fb\d+$","",...)` at 1319, 2887, 3746, 4895 and `.split("-fb")[0]` at 6922; `fb_pattern` (6753) | `plan_gate.lane_of` (46), `gateway_store.lane_chain`/`link_names` regexes (169, 204), `last_chance.base_lane` (63), `lead_lane.base_lane` (51) | "which lane is this row" exists in 4 modules and 5 inline spots. Owner: `plan_gate.lane_of`; call it. Not purely mechanical: `split("-fb")[0]` (6922) differs from `-fb\d+$` for a name containing `-fb` that is not a link suffix; a stated behaviour change with its own test |
| 8 | `near_index_key`, `id_stem`, `key_stem`, `_NOISE_TAIL`, `_SIZE_TAIL`, `INDEX_VENDORS` (2946-3028) | `rating_match.py:canon/flat/Matcher` (used by `model-catalog`) | two normalisers that map a model id onto a rating-index key; `backfill_ratings` exists because the catalogue's matcher missed rows. Owner: `rating_match`; `backfill_ratings` becomes a call to it |
| 9 | `BILLING_WORDS` (3622), `PERMANENT_PROVIDER` (1148), `PERMANENT_PROBE` (2317) | `quota_gate.BALANCE_RE` (99), `SPENT_QUOTA_RE` (350), `quota_gate.is_permanent` | three "this refusal is money, not a busy minute" tables in this file and two more in the gate; the same 402 is classified by three rules. Owner: `quota_gate` (reads only) |
| 10 | `flat_rate_baskets`/`registry_quota` (2032-2046) | `quota-watch:870`, `model-catalog:341,498` | `adapter.quota.billing in (flat, prepaid)` evaluated in 3 scripts. Owner: `quota_state` |
| 11 | `load_policy` (178: `lane_policy.normalise(load_yaml(POLICY))`) | `model-catalog:543`, `policy-drift:45` (same call), `chain-audit:74` (reads the policy without `normalise`) | the policy reader. Owner: `lane_policy.load(path)`; chain-audit gets the `lanes:` view it lacks today |
| 12 | `role`, `is_loop`, `needs_tools`, `paid_tail` (287-305), `lane_tier` (3069) | `lane_roles.role_of`/`lanes_where`, `lane_policy.lanes_of` | thin wrappers over `lane_roles` plus a `POLICY_CACHE` fallback; `POLICY_CACHE` moves to `state` in S3 and is removed at S10a (callers pass `pol`; `rating_of`/`role` gain a parameter, so `model-widen`, which calls `rating_of` without `main()`, passes the policy itself in S11) |
| 13 | `_opencode_session` (87), `SERVING_HEADERS` | `model-catalog:160` (`_opencode_session`) | the same 4-line reader of `/etc/litellm/opencode-session` |
| 14 | `StoredProbes.probe_cached` freshness rule (`max_age = 86400`, 2362) | `model-probe` (`probe_cached`, the rule it "copies") | a re-implementation of the prober's cache rule so a preview reads what a write stored; owner: the prober exports `fresh(row)` |
| 15 | `notify_warn` (2253) and two inline `subprocess.run(["/usr/local/bin/rig-notify", ...])` (7079, 7113) | `rig-notify` callers in 13 other scripts (`model-guard`, `model-health`, `litellm-unpin`, ...) | one in-file helper after the move; the cross-script `notify` helper is the separate cleanup S12 |

Items 1-8 are mechanical or small; 9-11, 14 touch other scripts and are S12 (each its own shippable commit). Items 3, 4, 5, 6, 7, 12 and 15's in-file part are done inside
the file before any move (S1), because they shrink what has to move (about 280 lines) and need no new import path.

## 4. Migration

### 4.1 Tests that assign or slice names this plan deletes or moves

`monkeypatch.setattr(module, "X")` raises when `X` is gone; a plain `module.X = ...` does not, so those sites silently stop redirecting.
Each is fixed in the commit that deletes the name; `gateway_store` is shared in `sys.modules`, so its constants are patched with `monkeypatch` only.

| step | site | fix |
|---|---|---|
| S1 | `conftest.py:580` (`POLICY`), `:588` (`CONFIG`) | `load_model_plan` sets `LITELLM_POLICY`/`LITELLM_CONFIG` for the load (the store reads them) |
| S1 | `test_last_chance.py:260`, `test_latency_plan.py:335` (`PLAN_LOCK =`) | `monkeypatch.setattr(gateway_store, "PLAN_LOCK", ...)` |
| S1 | `test_402_owner_step.py:77`, `test_quota_replan.py:242,276` (`quota_gate_module =`); `test_latency_plan.py:339,341` (`latency_plan_module`) | one conftest helper `fake_modules({"quota_gate": gate})` patching the single `load_module`; no per-module accessor survives |
| S1 | `test_latency_plan.py:424,434` (`LANE_WAIT_MODULE`) | stays a name until duplicate 4 is written; then patched on `rows` (S4) |
| S1 | `test_daily_cap_pauses_only_on_evidence.py:131` (`extra_globals={"quota_gate_module": ...}`) | rewritten with the S4 item below |
| S4 | same file: `conftest.load_symbols_from_script(PLAN, ["quota_pauses"], ...)` slices defs from the launcher text and raises once `quota_pauses` moves | rewritten to import `modelplan.quota` and patch `load_module`. The helper is not extended: this is its only call on `model-plan` (the other, `test_obs_cap_and_ai_command_install.py:64`, uses another script), and a def sliced out of `quota.py` would lack its sibling-module aliases |
| S8 | `test_last_chance.py:454` (`LAST_CHANCE`) | patch the `marked.last_chance` accessor / `state` cache |
| S3 | `test_condense_lane`, `test_lane_roles` grep the file | `conftest.model_plan_source()` = launcher + `modelplan/*.py` text |

### 4.2 Standard proof

1. **Golden** (S0): `tests/test_model_plan_golden.py` drives `tests/golden/run_plan.py` as a subprocess with `PYTHONHASHSEED=0` (set at interpreter start),
   a frozen clock, constants redirected to a tmp root holding a fixture copy of 104's stores, and stubs for `reload_gateway`, the prober
   (recorded verdicts), `capability_carry.ask_live`, `verify_answer` and the scorer. Cases: `--check`, `--apply --no-verify`, `--lanes code --check`, `--urgent`,
   `--dry-run`, `--adapt` (config write, exit 10 and 0), `--apply --write --no-verify`, `--apply --write` with verification on (`--write` forces
   `args.verify`, `model-plan:6175`, so the timer path reaches `ask_live` 6399 and `verify_answer`), `--score`. It compares stdout, the exit code and every file
   under the tmp root (`config.yaml`, `.proposed`, `model-limits.json`, `stepped-off.json`, `answer-seen.json`, plan membership, quota kinds, capability-carry
   store) with the output recorded from `c446f860` (archive: «Close the app-host disk task in code; strip a trailing space that…»). S0 also runs the golden once under `coverage` and commits the unreached lines per future module
   (`tests/golden/unreached.json`); a module's unreached branches get a unit test before its move step.
2. **Full suite on 109** (`rig-test-env`): 4493 passed at the start; a step adds only its own tests. Never run locally.
3. **Live diff on 104** (`rig/model-plan-live-diff`, `PYTHONHASHSEED=0`): `--check` before/after, and for steps touching the write path `--apply --no-verify` with equal
   `md5sum config.yaml.proposed`. Input stores are `md5sum`'d before, between and after; a differing store means repeat. From S1 it can run on a frozen copy
   (`LITELLM_CONFIG=/tmp/frozen/config.yaml`).
4. **Heavy proof** (frozen-copy `--apply --write` whose config equals the live one, then a live `--adapt` tick) only on **S1, S9b, S10b**, the steps that edit
   behaviour-bearing text. Pure AST-checked moves get 1-2 and one light live `--check` diff per release.
5. Parity: `rig-ops deploy_parity` reports stub and tree equal to the commit.

### 4.3 Steps (one commit each; releases batched)

| step | change | shippable alone because | new tests / tooling |
|---|---|---|---|
| S0 | golden harness (4.2), `rig/model-plan-live-diff`, `rig/modelplan-state-map`, coverage list | no model-plan change | `test_model_plan_golden.py`, fixture, frozen clock |
| S1 | in-file deletions: duplicates 3, 4, 5, 6, 7, in-file 15; `CONFIG`/`POLICY`/lock from `gateway_store`; one `LITELLM_DIR` (17 literals); the test fixes of 4.1. Heavy proof. About -280 lines | one file, patch script, as today | `test_callbacks_ensure.py`, `test_adapt_contract.py`, test for the `-fb` change |
| S2a | `pkginstall.py` out of `rig-core/install`; `_movelib` parametrised by package (2.4) | tooling only; 104 untouched | `test_rigcore_move_tool`, `test_rigcore_install*` unchanged and green |
| S2 | skeleton: `modelplan/__init__.py` (`LAYERS`), `modelplan-install`, the fixed stub and `_entry.py` (the S1 file), hosts.toml tree row, **core-parity walk and both guard tests walk `modelplan/`**: `test_one_door_for_json_stores._python_files` (`os.listdir`, `isfile`) and `test_provider_names_are_not_in_code.FILES` (explicit list naming `"model-plan"`, allowlist keyed `("model-plan", "google")`) get a `modelplan/` glob before anything moves. `model-widen` switched to `from modelplan import _entry`. No moved code | mechanism proven on 104 with the S1 text in `_entry`: stage, swap symlink, then replace the stub once | `test_modelplan_layers.py` (AST layering, no `from modelplan.settings import`, no import-time I/O), `test_modelplan_install.py` (scratch root: stage, swap, rollback), `test_modelplan_import_safe.py` |
| S3 | `settings`, `state`, `stores` out; **test shim** and `model_plan_source()` | first step changing the tests' view | `test_model_plan_shim.py`, `test_names_unique.py` |
| S4-S5 | **release R1**: L2 `quota`, `evidence`, `rows`, `limits`; L3 `scoring`, `local`, `report`. Moves with the tool; `rigcore-move-check` per commit | AST-equal moves | none beyond layering |
| S6-S8 | **release R2**: L4 `eligibility`, L5 `lane_rules`, L6 `ordering`, L7 `marked`, `stability` (S8 also makes `LAST_CHANCE`/`LEAD` lazy accessors, the only edit of moved text) | same | `test_marked_lazy_load.py` |
| S9 | L8 `writer`, `chain` (moves) | moves; golden covers `--apply` | none |
| S9b | `chain_for` into `candidates`/`select`/`tail`/`finish`; `plan_lane` as a pass list. Heavy proof | edit guarded by golden | `test_chain_stages.py` |
| S10a | `Run` (split by phase), `preview`, `cli` (read-only) | read-only paths | `test_run_phases.py` |
| S10b | `write` (assemble, commit, `adapt`); the write path. Heavy proof, not inside the hour a model change is queued | riskiest step | live `--apply --write` + `--adapt` |
| S11 | `_entry.py` becomes `cli`; `model-widen` imports `modelplan.quota`/`scoring`; `provider-audit`'s dead scrape removed; core port | consumers can use the package | none |
| S12 | cross-script duplicates 1, 2, 8, 9, 10, 11, 13, 14, shared notify helper; moving `lane_policy` etc. | each independent | one parity test per owner function |
| S13 | **shim exit**: rewrite the ~30 names tests patch on the planner (`quota_rows`, `eligible`, `notify_warn`, `reliability_record`, ...) to patch the owner module; `tests/modelplan-shim-ratchet.json` counts the remaining patch sites and the test fails if the count rises (and asks for the file to be lowered when it falls); at zero delete the shim, the `moves.json` re-exports and the launcher block | a replacement deletes what it replaces | the ratchet test |
| S14 | upward-flow singletons become `Run` fields (2.3) | one commit each | golden |

**Test shim (S3).** `load_model_plan` pops every `modelplan*` from `sys.modules`, re-imports fresh and returns a forwarding module
(as `bridge.py:105-118` does): `setattr` writes the launcher global *and* the owner module (found from `modelplan/moves.json`), because launcher-resident
code calls moved names by their re-exported binding; `setattr` of a name present in neither raises; `getattr` finds launcher or package. `test_names_unique.py`
(AST) fails if a top-level name appears twice across the launcher and `modelplan/*`, so "the owner" is defined. `state.reset()` is a second fence.

### 4.4 Freeze

From S3 until S10b is installed, no other commit may touch `model-plan` or `modelplan/` (it conflicts with a move). An urgent planner fix is made
as an edit of the owner module on top of the latest release and passed through `rigcore-move-check`. Installs are releases (`git archive <sha> devtools-stacks/litellm`
to CT 104, then `modelplan-install --ref <sha>`); the S1 install is the usual whole-file patch script.

## 5. Risks and rollback

| risk | containment |
|---|---|
| a planner running while the release swaps (`quota-replan` every 5 min) | each run imports at start; 5 releases kept; `mv -T` swap; the stub is fixed, so entry and package move together and no mixed state exists |
| first install of the stub (S2) | stage the release with the S1 text as `_entry`, swap, then replace the stub atomically; the S1 backup restores the old monolith |
| reload at the end of `--write` | unchanged: `litellm-reload` guards and hashes the file; every step proves an equal config first |
| test isolation (state lives in a cached package) | shim re-imports fresh; `state.reset()`; a test loads twice and asserts initial singletons |
| patches of moved or deleted names | shim writes both places and refuses unknown names; 4.1 lists the sites; S13 ratchet |
| `--check` stops at 6732 | golden covers `--apply`, `--write`, `--adapt`; S9b/S10b heavy proof |
| a preview writes `model-limits.json` and may probe live | proofs use `--check`/`--no-verify` or the frozen copy; follow-up filed (preview must not persist) |
| core drift, scrape consumers | S2 extends parity and both guard tests to `modelplan/`; `model_plan_source()` for tests; dead scrape deleted in S11 |

Rollback. S0: delete the files. S1: restore the `.bak-<slug>` of the monolith. S2: restore the old monolith backup (stub back to the old file). S3-S11: one
operation, `modelplan-install --rollback` (re-points the symlink; entry and package are in the same release, so nothing else moves); the stub is never rolled back. S12:
per script backup. After each rollback the previous step's live diff is re-run and recorded.

Not seen by the proofs: branches no golden case reaches. The coverage list of S0 names them per future module and each gets a unit test before its code moves.
