# Operator handbook

Agent temporary tasks use the panel's existing project creation door with `temporary: true` and an `agent-*` name. The explicit registration in `AGENT_WORK_DIR` (default: `agent-work` under the goal-record directory) owns cleanup; a matching name alone never authorizes deletion. The panel background worker checks once per `rooms.agent_project_poll_seconds` (default 60). After all project rooms end, it saves each result outside the project and waits `rooms.agent_project_cleanup_minutes` (default 45, adjustable 30–60); new/active rooms reset that countdown. A project hold serializes cleanup with starts/resumes; the panel owns conversation deletion and key revocation. Any failed snapshot, unknown worktree or failed delete keeps the project and records the reason.

`room_result` reads the outcome and last agent message; `room_download` saves the actual files, all messages and git bundles locally with checksum verification. These saved results remain available by full room ID after cleanup. `room_message` sends corrections through the existing Canvas message API, reporting acceptance separately from execution. Capture must precede normal room GC: no cleanup succeeds without a saved result.

Before proposing/starting a task, `task_upload(project, files)` transfers explicitly selected local MCP-host files into a registered temporary project. Each entry supplies an absolute `source` and a new relative destination `path`. The server verifies SHA-256, refuses overwrites, symlinks, lifecycle/rules paths and any project with room history, then commits the exact input bytes as a baseline. Upload is limited to 100 files and 16 MiB decoded per call (server setting `rooms.agent_upload_max_mb`, default 16, may lower that limit). It does not copy a whole checkout automatically. Registered ordinary projects use their normal Git workflow; use a temporary project for selected uncommitted local inputs. Never upload credentials or sensitive data to model tasks.

Saved results are pruned only after their room is gone and `rooms.backup_keep_days` (default 30 days) has elapsed. `rooms.agent_result_max_mb` bounds export size (default 256); a result that cannot be exported keeps its temporary project. The panel's message action applies the same stopped/governor, admission and rekey gates as resume, and reserves an admission grant on acceptance. Creation, resume and deletion share a lock across host/container views of the same goal store; a persisted deletion mark refuses late starts.

Standing rules for whoever operates the free-llm rig (a person, Claude, or any other agent). They were
collected on 2026-10-14 from the operator's private notes, so that they live in the repo and not on one
machine. Each rule has: the rule, why, how to apply.

Marking: a fact checked against this repo on 2026-10-14 is stated plainly. A fact about a live host that the
repo cannot show is marked "unverified (from memory, <date>)". Hosts drift; check live state before acting on
any of those.

Where things are:

- `docs/TASKS/` holds task files (`done/`, `proposed/`, `rejected/`, `BACKLOG.md`); `docs/research/` holds analyses.
- `docs/SESSION-2026-09-10-rig.md` is the first committed session record; `log.md` is the narrative diary.
- `docs/contract.md` is the core/rig seam. `.claude/skills/rig-*` are the working procedures (architecture,
  change, triage, proposals, room analysis).
- `shared-map.md` is the generated map of which project uses which shared package.
- Section 8 is the register of everything running in shadow, and the date each is decided: read it before switching any mode.

---

## 1. Owner's standing rules

### Ask before the risky thing, never before filing
- Rule: ask the owner before a destructive or costly action (restarting VM 105, deleting data, spending money).
  Never ask whether to file a task: file it.
- Why: the owner wants a rig that moves on its own; chat is not a backlog, and a restart of the app host can
  wedge the hypervisor (section 6).
- Apply: report what you found and what you already started; ask only about the destructive or costly step.

### Everything installs through the repo's scripts (2026-10-25)
- Rule: every service and setting the rig needs (rclone rcd, the SFTP account, WebDAV, toolchain pack images, MEGAcmd pairs, NFS exports
  and mounts, settings) is installed and configured by this repo's scripts (rig-ship, rig-update, install), as everything before it. A user
  never runs console commands or edits a server by hand; the panel drives what the user chooses.
- Why: the owner, reading the project-sync design: "всі ці rclone і інші налаштування в нас мають встановлюватись через скрипти ...
  Це не має робити користувач вручну". A fresh install must get the same rig with no manual host step.
- Apply: every design and brief names the script that installs each piece and how a fresh install gets it; a manual host step in a
  design is a defect. An operator's hand step on a host is captured in a script or data change the same day.
- rig.conf -> stack .env is kept by every ship (2026-10-25): a container reads rig.conf only through its stack's `.env`, so rig-ship runs
  `rig-stack-env --apply` on CT 109 from the kit checkout after every ship; a derived (`fill`) value that differs from rig.conf is rewritten
  (`updated <old> -> <new>`), a minted key and a declared value never are. A changed studio-bridge `.env` is recreated (`docker compose up -d`);
  agent-canvas is never recreated under live rooms: the ship says it owes `up -d --force-recreate` in /opt/stacks/agent-canvas between rooms.
  Why: a root rename in rig.conf left the bridge on the old root and every merge was refused for hours.

### Questions through the tool (2026-10-24)
- Rule: every question to the owner goes through the question tool, with reasoning per option and the recommended one first; a
  non-blocking one is asked while work goes on, a blocking one only at the end of the turn, after everything else is done.

### No local runner (2026-10-19)
- Rule: No local runner: tasks are worked by the rig's rooms; the owner runs an exceptional task in another agent by hand (owner, 2026-10-19).
- Why: a scheduled runner on the owner's machine duplicated what the server rooms do and needed its own trust model.
- Apply: do not add a scheduler, a runner script or a `/rig-tasks` command; a task file is written for a room.

### Secrets: never in clear text on MEGA, never printed
- Rule: no key, token, password or chat id in a synced tree, a commit, a task file, a log or a chat reply.
  Say names, lengths and presence only.
- Why: MEGA keeps version history and syncs everything except what `.megaignore` fences, so a key written once
  stays in the account. Keys already leaked once this way (2026-08/09).
- Apply: secrets live in 0600 `.env` files or `/root/keys.md` on CT 109 (not synced). `rig/publish-audit.py`
  scans staged files before a commit. `.megaignore` fences `id_sk`, and `stacks-backup` refuses key material.
  Provider key shapes worth grepping for: `sk-`, `sk-or-v1-`, `AIza`, `nvapi-`, `gsk_`, `csk-`, `hf_`, `xai-`, `pplx-`.
- The panel's own doors (2026-10-19, `rig-panel-2026-10-04-settings-s11`): a bot token is accepted only on the TLS listener
  (:8100); on :8099 `/api/dash/messenger` answers 400 and writes nothing, and the settings page shows the https address instead of
  the box. Provider keys travel RSA-encrypted from the browser; a plaintext `secret` is refused. A secret reaches disk only through
  `envfile` (0600, `.bak-panel` 0600). No answer, log line or notice says one back: names, lengths, presence and `md5` start only
  (`rigcore.panel.settings.secret_tag`, `provider_label`), and every JSON answer and `actions.log` line passes
  `rigcore.common.scrub.mask_known` (held secrets and every key shape of `rigcore.common.secretmask`: see "One table of key shapes" below). A new door that takes a secret adds a case to
  `tests/tier2/test_settings_secret_clear.py` that posts a made-up value and searches answers, pages and the whole state tree.

### No key rotation
- Rule: do not raise key rotation as owed, including for secrets that ended up in transcripts.
- Why: owner decision 2026-09-27: this is a local project on a local server.
- Apply: the "never put a key on MEGA, never print one" rule still stands; only rotation is dropped.

### ServerKit :8933 stays without auth
- Rule: do not add authentication to the ServerKit endpoint on :8933 and do not over-engineer its access.
- Why: owner decision 2026-09-27: local server; what matters is that the user and the MCP keep easy access.
- Apply: treat a missing-auth finding on it as accepted.

### Universal logic only: no provider or model names in code
- Rule: rig and gateway behaviour is generic. Never write `if provider == ...`, a hand-ordered lane, or a
  hand-kept name list (`agent_unfit`, `exclude_providers`, `admit`, `midchain_unsafe`, per-provider capacity).
- Why: providers and models change weekly; each name branch is a place where a newcomer silently gets no
  protection, and a fresh install with no agent beside it must configure itself from data (owner, 2026-10-04/06/07).
- Apply: derive from what the provider answers (status, body, `Retry-After`, `retryDelay`, quota metrics,
  measured latency, quality ratings, task outcomes). Where a provider truly differs, make it a documented setting
  with a default, kept in one place (`providers.yaml` / the settings registry) and visible in the panel. Briefs say
  "derive it, do not pin it". In review, treat every provider or model name in a conditional as a finding. Owner
  overrides set through the panel are allowed; they are recorded with who, when and why and applied on top of the
  automatic result. Agents and tools never write one. Never hand-edit the live `providers.yaml` to repair the planner.

### One owner per decision; a change first finds every rule that decides the same thing (2026-10-22)
- Rule: every decision (which lane, WHEN the next attempt happens, which room holds a task, is it merged, is it green for
  this head, is it done, is it paid, what is a secret, which branch is the base, what is "a day") has ONE owner module.
  A change that adds or replaces a mechanism starts by grepping for every other rule deciding the same question, lists
  them, and folds each into the owner or states why it stays. Reviews check that list.
- Why: owner, 2026-10-22, when the dispatcher's 24 h same-task cool-off outlived the ladder: «Знов різні місця
  імплементації правил». An audit then found 19 decisions with no single owner
  (`docs/research/2026-10-22-decisions-without-one-owner-audit.md`) and 168 timing rules, 62 superseded or duplicate
  (`docs/research/2026-10-22-every-rule-that-decides-when-work-happens.md`).
- Apply: every agent brief that touches a decision has that first step; human-language words are never logic (codes in
  one place, words only in i18n).

### Raw HTTP to the canvas goes through `rigcore.canvas.request`
- Rule: a call to the canvas that reads its own status or catches its own errors uses `canvas.request(method, endpoint, timeout=...)` (the base URL from `backend.api_base()`,
  `oh_headers()` added, the `requests.Response` returned, nothing raised); a caller that used urllib's raising behaviour wraps it in `canvas.status_or_raise`.
  `oh_get`/`oh_post`/`oh_patch` stay for the calls that want the JSON or an exception. `tests/test_no_raw_canvas_http.py` counts a `requests.<verb>(` / `urllib.request`
  call built from the canvas address in `rigcore/` and `studio-bridge/*.py` against `tests/raw-canvas-http-ratchet.json` (only falls); `host-scripts/` keep their own stdlib clients.

### The last questions with two answers have one owner each (audit 2026-11-11)
- Rule: each of these is answered in ONE place, and a ratchet in `tests/test_one_place_rules_2026_11_11.py` fails a copy:
  - **Which lanes play which role** (the sideways peers of a room, the review pool and rotation, the panel's main lanes, the client lanes, the strong plan's
    lanes, the Telegram menu, and the single lanes `strong`, `plan-paid`, `last-chance`, `lead`, `review-static`, `code`, `reasoning` by role):
    `rigcore.common.laneroles` - `lanes(role)` reads the core's published `guard.json` `lane_roles.pools` (`POOL_OF`: peer -> `work`, review_pool ->
    `review`, review_rotation -> `static_review`, client -> `client`, panel_main -> `loop` + `client`), else its `FALLBACK` list; `pool_head(name)` the
    head of a one-lane pool (escalation, start, resolver, presiding, paid_rung, last_resort), whose fallbacks are the constants the ladder imports.
    `room_plan` and the Telegram `menu` have no core pool and stay rig choices there. Every fallback is held equal to the pinned core's
    `lane_roles.POOLS`. No other rigcore module writes a list of lane names (old names such as `PEER_LANES`, `REVIEW_POOL`, `MAIN_TIERS`,
    `CLIENT_LANES` are aliases of the fallbacks).
  - **Which deployments a lane reaches**: the running gateway (`gateway.lane_deployments` / `gateway.model_info`, a 30-60 s cache), the same reading as
    `ladder.lane_is_free`; the dispatcher (`laneread.lane_entries`) and the panel (`stores.gateway_deployments`: lane heads, deployments, client names)
    read the MEGA-mirrored `config.yaml` only when the gateway does not answer, and say so. The fallback ORDER (`router_settings.fallbacks`) is still read
    from the mirror (the gateway does not list it). A link's service is `provider_map`'s answer or `?`, never the first word of its route.
  - **Does a call on this row cost**: a `gateway.litellm_tiers` row's flag is `costs` (price class not `free`); the core's `paid_row` (a paid account and
    not free) is another question, and the rig no longer calls its flag `paid`.
  - **Which branch is the base**: `rigcore.common.basebranch` for the changelog (`changelog_branch`: the base, HEAD only for a tree on no branch), the
    splitter's `working_branch`, the room preflight and `rig_origin.py`'s local side.
  - **Is a project a library**: `projectkind.in_library_tree` / `LIBRARY_ROOTS` (the tuple lives in `packspec`, the one file the app host loads too; proj-test reads
    `packspec.LIBRARY_ROOTS`).
  - **Which tests a project runs**: the toolchain packs - `packspec.php_runners` (artisan, phpunit), `packspec.package` (package.json), `packspec.runners_of`
    (the built-in runners its packs name), `packspec.test_runner`; the scout and `common.measure` ask these, never the marker files themselves.
  - **A clock the panel shares with the core** (`provider_state.LIMIT_AGE_D` = core `lane_policy.LEARNED_DAYS`) is held equal by the same test until the
    core publishes it.
- Panel wording: the money-ceiling hint shows the core's `providers-state.json` `providers.<id>.money_ceiling.reset_label` (`allowances[].day_label`
  while that is not carried), not 00:00 UTC; the `lead` place is the written one (usage.json `lead.queue[].place`), the policy's number only while
  nothing is written; the dashboard's
  services table labels `free` / `paid` as the ACCOUNT's (`free_providers`), never a model's price class.
- Why: owner, 2026-11-11: close every "decided in more than one place" item of the audit, one batch.

### A library merge is proven on its consumers; unknown holds (`consumer_checks`, 2026-10-26)
- Rule: a branch that changes a library (`libs/*`, `components/*`) merges only when the consumers named by the generated shared map
  (`shared-map.json`, never a list in code) pass their unit and type suites (a composer edge: the app's `tests`) WITH THE LIBRARY AT THE
  BRANCH - `sk-run suite <app> <suite> --lib=<tree>:<library>` mounts the landing tree over the canonical library and proves it
  (`CONSUMER_PROBE:ok`). A red consumer (a failure the canonical library does not have), an unprovable mount, no map, no suite and "not measured
  on this head" all hold with the gate code `consumer`; docs/test-only diffs, stage-0 rooms and a library nobody consumes are exempt.
  Setting `consumer_checks`: `off` (default, nothing), `shadow` (measures, records `consumer_checks` on the goal record, holds nothing), `on`.
- Apply: the owner is `rigcore.gate.consumers` (measure from `gate.tests.gate_run`, read by `merge_gate`); a new edge kind is a change to
  `shared-map-gen`, not a special case. Needs the serverkit image rebuilt (`/consumer-suite`) and the app-host scripts shipped before `shadow`.
- Rule (2026-11-04, rules 2): a consumer suite that is red with NO readable failing test id (a script that stopped before any test) is `unverified`
  with the reason, red only with readable ids the canonical library lacks; the mounted library tree gets the canonical `node_modules`, or the
  library's `nodedeps_<name>` volume when the checkout keeps none (`sk-run-verbs.sh lib_overlay_setup`); a laravel skeleton with no `artisan`
  (template-project) is kind `template` in `shared-map-gen`: listed, never checked; a map that cannot be read is asked for twice and then
  `unverified` ("could not be read"), never "the map does not know the library"; each consumer suite keeps `head` and `base` `{state, exit}` in the record.
  Live steps: ship the app-host scripts, run `shared-map-gen` once, restart the bridge; then a week of shadow.

### A room's tree resolves workspace packages to its own sources (2026-11-04)
- Rule: a room tree's `node_modules` is one relative link to the canonical one, EXCEPT for a project whose canonical `node_modules` holds links to
  its own workspace packages (`@scope/core -> ../../packages/core`): there the tree gets a real `node_modules` (marked `.rig-links`) of relative
  links, in which each such entry names the tree's package, so validate and the tests see the room's change, never the canonical build output.
  A room's own real install (no marker) is never replaced. Owner: `sk-worktree link_deps` (`link_deps_overlay`), read by `sk-run-tools.sh tool_mounts`.
  Live step: `sk-worktree repair` (the hourly gc does it too) after the app-host scripts are shipped. Not done: rebuilding the canonical build
  output after a merge into a library package (needs a serverkit build route).

### A library's own gate proves it compiles (2026-11-03)
- Rule: besides `unit`, a library's (`records.is_library_project`: `components/*`, `libs/*`, the consumer check's own definition) gate runs its
  `typecheck` (a `typecheck` / `type-check` script), or `build` when it has only that; a red one holds the merge with its own line
  (`library: typecheck red - ...`). Not run: a stage 0 (`check_expect: runs`), a docs/test-only diff (`consumers.diff_exempt`), a red unit run; an
  application keeps its plan (`run_tests`), a standalone project its packs' gate suites. A typecheck red with the same errors on the canonical base is
  forgiven (`gate.builds.forgiven_by_base`); `build` writes into its tree, so it is never run on the base. Why typecheck and not both: measured on
  efi 2026-11-03 unit 495 s, typecheck 46 s, build 147 s and `build` takes the app host's exclusive heavy lock; the break that held 47 vbb tasks
  was a TS2305. Also: a changed spec that declares `FOLLOW_UPS = [...]` naming a file no task of the project names (`docs/TASKS/*.md`, `proposed/`,
  the room's own task excluded) puts it on the merge card (`test_follow_ups`, `gate.followups`); it holds nothing.
- Apply: the owner is `rigcore.gate.builds` (called from `gate.tests._component_gate_run`); another suite for libraries is a row in
  `builds.library_suite`, not a branch for one project. The workspace path (a library with several packages) is not covered yet.

### One table for "when": a clock lives in `common/waits.py`, a count in `common/budgets.py` (2026-10-23)
- Rule: a time may stand between a task and its next attempt for five reasons only: `lane_back`, `measurement`, `look`, `owner_veto`, `spacing`. Each such clock is an entry of
  `rigcore/common/waits.py` (name, kind, value, reason); every count that bounds how often the rig tries (rooms per task, rejected and failed rooms, heirs, fix rounds, "N tries, then a
  person", resumes) is an entry of `rigcore/common/budgets.py`. Everything else that decides what happens next is a CAUSE (`common/cause.py`, `common/ladder.py`) or a STATE (a park, a hold,
  a place), never a clock. A module that needs the value keeps its own name only as an alias (`cause.LOOK_GRACE_S = _waits.LOOK_GRACE_S`) or reads the entry as the default of an
  environment override; it never writes the number again. A change that adds or moves a cause of "what next" names, in its task file, the clocks it retires or says "none".
- Check: `tests/test_waits_registry_2026_10_23.py` (a) answers, for every end a room can have and every action `decide_end` can produce, what the dispatcher's hold logic says: "" or one
  named hold code, and a week later no clocked hold is left; (b) lists every time constant (`*_H`, `*_S`, `*_MIN`, `*_SECONDS`, `*_HOURS`, `*_MINUTES`, and since 2026-11-11 `*_D`, `*_DAYS`, `*_MS`,
  `*_TTL`, `*_AGE`) of `rigcore/`, `host-scripts/` and `app-host-scripts/` with the
  inventory row it belongs to (`docs/research/2026-10-22-every-rule-that-decides-when-work-happens.md`) and a verdict keep / fold / delete: a new constant that is not there fails, and so does an
  entry whose constant is gone; (c) pins the number each moved reader had before the move. Adding a clock: put it in `waits.py` with its kind and reason (the test checks `TABLE`).
- Why: owner, 2026-10-22, on the 24 h cool-off that outlived the ladder: a "when" rule was a constant plus a branch in whichever module used it, so every new owner of "what next" added its own
  and the old ones stayed. Done 2026-10-23 (steps 1, 3, 5 of section 9.4, no behaviour change): the guard, MIN_GAP_MIN, the daily cap of automatic merges (`AUTOMERGE_DAILY_CAP`, 0), `DONE_QUIET`,
  `SECOND_CEILING_HOURS` and the copies in `rig-stale-holds` and the panel's held-room limits are gone; the nine measurement-retry clocks read five entries (600 s x5, 900, 300, 1800, 3600).
  Left for the next steps: the dispatcher's cool-off (D01-D05), the pre-ladder retry rules (F03-F06, F21), the state model's duplicate close graces (H12-H18), `WATCH_DEBOUNCE` stays (it is a spacing
  clock with tests), `review-unsettle`, `review_rejudged_head` and the out-of-steps card wait for their conditions.

### Polling budget: what may be asked per room per refresh (2026-11-02)
- Rule: a refresh of a list over all rooms (panel `dash_rooms`, the bridge's room walk, goal-watch) asks per room, at most: nothing for a room that is not live and whose `updated_at`, status and
  key are what they were at the last answer (`dash_rooms._asked`); one canvas `events/count` and one gateway `user/daily/activity` per `LIVE_TTL_S` (60 s) for a live room. A plan's open items are counted
  once per `PLAN_COUNT_TTL_S` with the plan's path remembered (`records.open_plan_items`); a key alias's spend rows are read once per `SPEND_ROWS_TTL_S` (`independence.fetch_spend_rows`);
  `/api/tasks` is served up to `TASKS_TTL_S` old (`taskrows.tasks_cached`; `?fresh=1` for the one reader that must not take that); a conversation the canvas answers 404 for is no longer watched
  (`records.drop_room_entries`). The answer is kept in the process that asks, bounded, and a failed answer is never kept. A new per-room request in a list refresh names its budget here.
- Canvas shell calls (each is a docker exec, two files in `bash_events` and agent-server CPU): a reader that runs as a FRESH PROCESS (goal-watch is one per room per pass) keeps its answer in the state
  folder through `rigcore.common.diskcache.cached(name, ttl, fn, fresh=)`, never in a module dict (a dict never hits there). Kept so: a branch head `BRANCH_HEAD_TTL_S` (5 s, the shortest pass; `git.branch_head`,
  `fresh=True` right after the rig's own commit), a project's `.freellm/hygiene` `HYGIENE_FILE_TTL_S` (30 s), a plan's count `PLAN_COUNT_TTL_S` and its path `PLAN_PATH_TTL_S`. A TTL never exceeds the pass
  interval of the reader that needs the answer to be current. One pass asks one shell call per project for all its rows (`merge.passfacts`: heads of every branch in one `for-each-ref`). Also kept so: a branch's commit count over the base `BRANCH_LOAD_TTL_S` (90 s; `git.branch_load`, `fresh=True` for what deletes or decides; one miss reads every `task/*` branch of the project in ONE call and keeps them all,
  because the pollers read a branch once per ~190 s cycle, not in bursts: a per-branch TTL alone saved 3%),
  a task file `TASK_FILE_STATE_TTL_S` (15 s; `admission.task_file_state`). Still open (2026-11-02 sample, per minute): `MERGED:` probes ~4, tree probes (`tree_missing`, ensure tree) ~7,
  the pass's own `TASKFILE:` call ~5 (already one per project).
- Idle gate scheduling (2026-11-13): `goal-watch --list` leaves a room out while its `settled_head` and `settled_sig` still match, until a webhook marks it due or the six-hour safety recheck expires. A measured red test/check on an unchanged head is settled after its notice is sent, so the full test/validate/lint pipeline does not repeat; a new room event or changed gate-result signature wakes it immediately. An out-of-band branch move or gate-result change without a webhook may therefore wait up to six hours. Terminal events and a new running event on a settled room mark it due. The auto-merge loop sleeps 300 s between passes instead of 60 s, reducing idle branch probes; actual pass starts are five minutes plus each pass's runtime apart. Live CT109 sample: 15 project probes per ~68 s pass, no automatic merge acted.
- Why: measured 2026-11-02 (`docs/research/2026-11-02-cpu-burners.md`): 1281 gateway activity calls in 3 min, `/api/tasks` at 3.4-3.7 s CPU a call, ~1.3 shell calls a second from goal-watch; then 2.4 shell calls a
  second in a 20 min sample of `bash_events` (3000 commands): branch heads 47/min, base-branch scripts 33, plan count+find 16, hygiene reads 9, tree probes 7.

### Tests only on CT 109 / VM 105 slots, never locally
- Rule: never run pytest, node, vitest, Playwright, builds or any script (even sandboxed) on the local machine,
  WSL or Windows. Run them on the hosts.
- Why: on 2026-09-30 agents running tests in local WSL grew a python process to about 14 GB and killed WSL and the
  Claude session three times; every running agent was lost mid-step.
- Apply: rig tests: `rig/slot-test <slot> <test files>` (below), which runs `/root/pt.py` on CT 109; nothing else on CT 109 runs
  pytest (`rig-test-env run` has its own seats and cap). Project tests:
  `/usr/local/bin/proj-test --slot <task> <project> <suite>` on VM 105. Use full paths (`pct exec sh -c` has no
  `/usr/local/bin` in PATH). Agents themselves are not capped (4-5 run fine); test runs are: at most 2 narrow runs or one full run at once on CT 109, enforced by the seats of pt.py, the rest queue, and all of them inside the memory cap of "Test memory cap" below. A full suite is ~4 min alone and ~2.5 GB, and a full run holds the narrow seats too; the agent-brief rule is under "Test runs for agents" below. Every brief says "never run ANY python/node/script
  locally" and ends with "remove your slot when done" (88 leftover slots once filled CT 109's disk). `rig-test-env
  run` enforces a host-wide semaphore (default 2), a memory cap and a timeout. After a session crash, check live
  md5 parity before resuming anyone. Check `du -sh /var/lib/rig-slots` after agent batches (unverified, from
  memory, 2026-10-07: the slot GC inside `rig-worktree-gc` was being built then).
- Which runner runs `proj-test <project> <suite>` is the project's toolchain packs' (toolchain packs s6, 2026-10-25): node22's suites
  (`unit`, `typecheck`, `build`, `lint`, `script --arg <name>`, `deps`, `e2e-desktop`, `e2e-mobile`) run in a slot through `packnode.py`
  (builtin:node), php83's (`tests`, `phpunit`, `deps`, `lint`) are handed to `sk-run`, a declarative pack's run through `packrun.py`; kontrl and
  vicus resolve to both node22 and php83. Every node container gets the canonical neighbours, as the live app containers have them:
  `/components` and `/libs` (read-write, like sk-run's tool containers: a package's `pretest` builds its neighbour in place) and each
  component's `nodedeps_<name>` volume read-only over its `node_modules` (`packnode.neighbour_mounts`; the volume name rule is `dep_volume`
  of `sk-run-tools.sh`, `nodedeps.volume_name` for python). The slot sits at the project's own path, as in sk-run's containers: a library
  at `/components/<name>` or `/libs/<name>`, an application at `/app` (D6: `..` is the same folder in both runners, and a node_modules one
  runner installed carries links the other resolves; the `/work` path and the sibling mounts at `/<name>` are gone). Measured on VM 105
  2026-10-23: `proj-test kontrl typecheck` PASS (3 false errors before), `proj-test kontrl unit` PASS (608 tests; "no ../components" before).
- The node runner's two front-ends are one runner (D1-D7, s6): every node container has `NODE_OPTIONS=--max-old-space-size=1024` and `CI=1`
  (a php container neither: D8); a suite is `npm run <script>` without `--if-present`, so a project without the script says npm's
  "Missing script" (no suite, unmeasured) instead of a green nothing; the e2e suites run the project's own `test:e2e` script (or
  `playwright test --config`) with the projects `pwselect.py` picks - the desktop ones for e2e-desktop, the mobile ones for e2e-mobile
  (slots only) - under sk-run's caps (3 GB = swap, 3 cpus, `--workers=2`, /dev/shm 512 MB) on docker's own bridge network (no host network,
  no port lease, no project's file names in the runner); `--spec`/`--grep` stay proj-test's; a component's `npm` script in sk-run takes the
  shared heavy lock (`-s`; a build `-x`). Every container of a slot run is named `rigsuite-<pack>-<suite>-<pid>` and removed on exit, a
  signal or the 1800 s timeout. The whole log is `/var/lib/rig-packs/logs/<project>__<slot>.log` (no more `dist/proj-test-last.log`).
- A neighbour's `nodedeps_<name>` volume is checked against that package's `package-lock.json` before either runner mounts it (`nodedeps.py`, installed
  as `/usr/local/lib/nodedeps.py` on VM 105; sk-run's `tool_mounts` runs it, proj-test imports it): the volume's `.sk-lock-sha` record is the lock's sha256, or the
  volume is rebuilt by `npm ci --ignore-scripts` in the call's node image (into a scratch volume, then copied over, so a failed install changes nothing), and a
  `NOTE` says so. A volume with no record is rebuilt once. A failed rebuild is not retried for an hour (marks in `/var/lib/rig-nodedeps`) and never stops the call; retry
  by hand: `python3 /usr/local/lib/nodedeps.py refresh components <pkg> --image <rig-node22 tag> --projects <Domains dir>`. Why: `nodedeps_vue-edit-form-inputs` (2026-09-06) lacked
  `@vitejs/plugin-vue2`, and vue-block-builder was held as "base broken" for a day.
- A suite result names what it tested: `sk-run tests|phpunit|unit|e2e` prints the commit and, when the tree has uncommitted paths
  (modified, deleted, new, untracked; ignored files do not count), `NOTE: tested a dirty tree` with the paths up top and again right
  before `---EXIT:`. The canonical tree is run as it stands, another session's edits included: read the note before blaming a commit.
  A clean run of a commit is a room's tree (`--in=<key>`) or a `proj-test` slot, which is always the branch tip.

### Test runs for agents: rig/slot-test (2026-10-19)
- Rule (put it in every agent brief): **an agent runs only the test files that load what it changed (`rig/slot-test <slot>
  <test files>`); `--affected` once per install batch by the operator, the full suite only when a batch touches shared layers**
  (owner, 2026-11-04: test only what is needed; two orphaned `--affected` runs of dead agents ran 30+ min on battery).
  Never run pytest locally; `rig/slot-test` is the only way an agent runs rig tests (the operator's one exception, a capped run when the
  seats are busy: `rig/local-test`, below). CT 109 has 8 cores since 2026-11-04 (was 4):
  up to 3 agents' narrow runs at once.
- Why: a narrow run of 89 tests took 561 s end to end (pytest 2.2 s): `git archive` over the UNC share, a 41 MB tar by scp and
  `pct push`, a fresh tree per run, `uv run --with` building an environment per run. And every agent ran the whole suite
  "once at the end" (~2.5-4 GB each, one seat), even when the change was covered by a handful of tests.
- How it works: `rig/slot-test` runs from any shell (Git Bash, WSL), tests the working tree as it stands (a snapshot commit that
  is never on your branch: uncommitted edits and new files are in), asks CT 109 what it holds and ships only the missing
  commits as a git bundle (a few KB) into the one shared repository `/srv/rig-test.git`. A slot is a `git worktree` of it
  (`/var/lib/rig-slots/<slot>`, reused by name, removed by an hourly GC after 24 h idle); the one virtualenv is
  `/root/rig-test-venv` (pytest 9.1.1, pytest-xdist 3.8.0, pytest-testmon 2.2.0, playwright 1.63.0 pinned, distro site-packages visible). Temp files
  go to `/var/lib/rig-test-tmp/<slot>` (disk, outside the worktree), not tmpfs `/tmp`, whose pages the test cap counts (1.3 GB of
  old pytest dirs sat there). The host half is `rig/pt.py` as `/root/pt.py`; install or update it with `rig/pt-install.sh`
  (idempotent). `RIG_TIMING=1` prints where the client's seconds go.
  - narrow (`<slot> tests/test_a.py ...` or any pytest args): two seats, `-n 2`, 10 min, short tracebacks. Do not mix
    `tests/tier2/` and top-level files in one call (both conftests are imported as `conftest`; the last one wins).
  - `--tier3 [tests/tier3/test_x.py ...]` (2026-10-19, `rig-tests-2026-10-19-the-panel-browser-tests-run-nowhere`): the panel's browser
    tests, headless Chromium through Playwright 1.63.0 in `/root/rig-test-venv` (pinned in `rig/pt-install.sh`; it matches the
    Chromium build 1243 already cached in `/root/.cache/ms-playwright`, so nothing is downloaded; a new Playwright version wants its
    own build: change the pin and `playwright install chromium` together). One narrow seat, ONE worker (`-n 1`: one Chromium, inside
    the test cap), 25 min at most, short tracebacks; no file = all of `tests/tier3`. Whole tier 3, measured: 258 passed, 1 skipped in
    624 s (~2.4 s a test), so it is NOT part of `--full`, `--affected` or `--baseline` (testmon never selects it): a change to
    `devtools-stacks/review-panel/` or `rigcore/panel/` is proven with `--tier3` on the files for its pages, and `--full` ends its
    summary with "tier 3 ... NOT RUN" so a green full suite is never read as "the pages are fine". Run the whole of it before a panel ship.
  - `--panel-smoke [url]` (operator, **the post-ship step of every panel change**): this tree's `rig/panel-smoke` run on CT 109 by the
    venv's Python against the LIVE panel, `https://127.0.0.1:8100` (the TLS listener; `RIG_PANEL_URL` or the argument changes it).
    Read-only by construction: it opens ten pages (home, inbox, projects, dash x3 tabs, proposed, providers, settings, sync) at desk and phone width, toggles groups and filter chips, presses no action
    button, and aborts and reports any request that is not GET/HEAD/OPTIONS. The panel's write token sits in the page and is
    never read or printed (findings mask long token-like strings). It checks no console error, no raw i18n key, no overflow, no `NaN`,
    no future date except a reset/pause/"until" date, and the layout lint (below). ~40 s; prints "N finding(s)" and exits 1 when there are any. It uses a
    narrow seat, so it may wait behind running tests. Never run `rig/panel-smoke` itself on the operator machine (no Playwright there).
  - `--full --coverage` (operator, with every install batch, 2026-10-27): the same whole-suite run measured by the venv's `coverage`
    (pytest-cov is not installed; `-n 3` as `--full`; a `sitecustomize` outside the tree starts coverage in every Python process, so
    xdist workers and scripts the tests run as subprocesses are counted). It prints the total line coverage, per area (rigcore,
    host-scripts, app-host-scripts, canvas-workspace, studio-bridge, litellm, rig/ tools, core/), the delta against the newest
    `/var/lib/rig-test-base/<sha>.coverage.json` (the last five are kept; a run that did not finish is not recorded) and the files
    whose coverage fell by half a point or more. Not measured: the tests, hidden one-shot `rig/.*.py`, `rig/applied`, `attic`. Only with
    `--full` (a partial run would show what it did not select as uncovered). Normal runs are untouched; the measured one takes ~1.6x
    the time. A test that fails only here is usually a coverage artefact (the sitecustomize rides on PYTHONPATH): rerun it narrow.
    All data files are deleted afterwards.
  - `--affected`: test impact selection against the installed commit. The baseline is a full testmon run of `installed`
    (`/var/lib/rig-test-base/<sha>.testmondata`, newest three kept); the run diffs your tree against the nearest baseline, reads
    from the database which test modules have a test that depends on a changed file, and runs those with testmon's own
    block-level narrowing. A changed file the database never saw (JSON ratchets, i18n catalogues, scripts a test runs as a
    subprocess, new files) is "invisible": every test module that names its path or file name runs whole. It prints which
    files are invisible and how many modules each rule picked. Same seats as narrow. It is a selection, not a proof of the
    whole suite: it does not see a failure that exists only through another test's leftover state (a `sys.modules` drop, a
    module-level cache) unless that other test is selected too. Measured (2026-10-19, trees = installed with one fix's source
    reverted, of 7202 tests): fix/heir-own-ladder 6 files -> 243 of 564 modules, 2079 tests, both pre-existing tests the real
    branch had to repair were among the failures; fix/automerge-never-acts 5 files (3 invisible: moves.json and the i18n
    catalogues) -> 209 modules, 1695 tests; fix/reviewer-submits 16 files -> 270 modules, 2364 tests. A change to one data file
    (a ratchet JSON) selects 1 module and runs in 1 s. A fix to a widely imported module costs about a third of the suite, not a
    handful of tests: the saving there is the two thirds that stay out, not a 30 s run.
  - `--full` (operator): the whole suite, the single full seat (`/run/suite-seat-1.lock`), `-n 3`,
    25 min at most; it also holds both narrow seats, so narrow runs wait while it runs. It is one pytest process per directory
    (tier2 apart: its conftest would shadow the top one) with every module in the same run, so a failure that needs two modules far
    apart in one worker is seen. Measured 2026-10-19 on 7204 tests: 278 s, workers peaked at 273-415 MB, the whole test cap at 2.4 GB.
    Before the leaks below were closed it was workers of 1-2.2 GB, ~4.2 GB, a stall at the 4.8 GB cap until the timeout (three in a
    row), hence chunks of 150 modules (6.5 min), which hide a failure that needs modules of two chunks in one worker. The whole run
    passes `--worker-rss-limit-mb=1000` and the summary carries `worker peak RSS: gw0 .. MB`, marked OVER when a worker passed it; a
    whole run that is killed or does not end in 60% of the time falls back to chunks of 150 modules (`RIG_TEST_CHUNKED=1` asks for the
    chunks outright). Needs `rig/pt.py` of 2026-10-19 or later installed on CT 109 as `/root/pt.py` (`rig-ship`); the old one chunks.
  - One door (2026-10-19): `/root/suite.sh`, `/root/pt-legacy.sh` (the tar protocol behind the old `pt.sh`) and every other
    `/root/*.sh` that ran `uv run ... -m pytest` are retired by `rig/pt-install.sh` (originals moved to
    `/root/retired-test-scripts-<date>/`, the two named ones left as stubs that print the way to `rig/slot-test` and exit 2). A
    full run of the suite is `rig/slot-test <slot> --full`, the operator's; `/root/suite.sh <slot>` no longer exists.
  - Before a run starts, pt.py waits up to 90 s for the memory cap of its own cgroup (next section) and prints a WARNING, then
    goes on, when it is still off.
  - `--baseline [commit]` (operator): rebuilds the testmon baseline of `installed` (or of a commit CT 109 holds), in chunks of
    ~100 test modules (one process over all 7.2k tests grows to 1.5-1.8 GB per worker and does not fit the 4.8 GB cap), ~8 min on
    a calm host. Since 2026-11-20 (owner) the baseline is refreshed EVERY NIGHT by `rig-nightly-tests` (it runs this very mode on the commit it
    tests, see "The nightly full test run"), so `--affected` is at most a night behind and no one has to run it after a `rig-ship` batch;
    until the night passes `--affected` selects against the older baseline (still correct, only larger). The daytime follow
    (`rig-baseline-follow`, which rig-ship started after every 4th ship or 12 h, with the load that went with it) is OFF: setting
    `tests.baseline_follow`, default off; on, it works as before. A baseline by hand is still `rig/slot-test <slot> --baseline`.
  - Every run prints the summary, the failures that are not in `/root/suite-rac.out` (stale, 2026-10-18) nor in the newest
    baseline run's own failures, and (narrow, `--affected`) short tracebacks.
  - The sentence for every agent brief (copy it): "Run tests only with `rig/slot-test <slot> <test files>` (finish with
    `rig/slot-test <slot> --affected`); never `uv run pytest`, `pytest`, `python -m pytest` or any script that starts them,
    locally or on a host; the full suite is the operator's."

### The nightly full test run (`rig-nightly-tests` on CT 109, owner, 2026-11-20)
- What: every night each project the rig manages whose base branch moved since its last full run gets its WHOLE test suite run; a test that passed
  before and fails now becomes a queued task. Nothing is a new mechanism: the rig's own runners, the panel's add-task door (the body
  `rig_ops.task_propose` sends: strict, `generated_by: agent`, priority high) and `rig-notify`.
- When: `rig-nightly-tests.timer` ticks every 10 minutes and acts only inside the window `nightly.start` (03:40) .. `nightly.cutoff` (07:00), once
  a night; outside it, or with `nightly.enabled` off, a tick says nothing. After the cutoff no further project is launched (a run already going
  ends); the projects not reached are first in line the next night (oldest last attempt first).
- Per project, only when needed: the base tip has commits over the commit of the project's last completed full run (a `<sha>.failed` a
  `--baseline` stored counts as one) and no run on that exact commit finished today; else "nothing new". One project at a time, only on a calm
  host: no `rig-layout quiesce` hold, nothing held by the load governor (its PSI includes the rooms' load), no baseline rebuild or other full run on
  the seat; it waits and asks again every 5 minutes until the cutoff. `nightly.project_cap_min` (28 at most: serverkit's own run stops there) bounds a
  project; a run that does not finish is "not measured" (the last completed run's failures stay), never green, and is not retried on the same commit
  for 3 days.
- The rig's own repository: `/root/pt.py --baseline <commit>` (the whole suite in chunks with testmon) on the tip of origin/future AS CT 109 HOLDS IT (the
  future `rig-nightly-carry` delivered before the window - see "The carry" below - else the one a ship carried; `installed` when that is ahead), fetched into `/srv/rig-test.git` like `rig-baseline-follow` does.
  That run IS the testmon baseline of the commit (`<sha>.testmondata`, `<sha>.failed`, the newest three kept), so the night keeps `--affected` correct.
  The failing tests are run narrow once more on that commit: a test that passes the second time is a flake (named in the notice, no task), and the
  second run's short tracebacks go into the task. Commits pushed to future but not yet shipped reach CT 109 through the carry, so a night tests the real future tip.
- Every other project: its whole suite is what the project's own declaration and files say (`packspec.whole_suite`: the pack its `.freellm/toolchain`
  or its files resolve to; a php pack offers `tests` (the artisan suite of an app with an `artisan` file) and `phpunit` (phpunit named in composer.json or a
  phpunit.xml, no artisan) and the FILES pick - never the directory or the project's name), and only when sk-run offers that suite for the project (serverkit's
  `list_suites`). It runs in a CLEAN detached worktree of the project's base tip (`<projects root>/.worktrees/nightly-<project>`, made in the project's own repo,
  removed afterwards also on failure), through serverkit's `run_suite` with that tree key, dependencies first: uncommitted work in the canonical tree is
  neither tested nor in the way. A project with no declared whole suite is named in the notice ONCE as "not declared" (add a `.freellm/toolchain` line, or for a
  php library phpunit in composer.json); the nightly never writes into a project. Browser suites are not part of it unless the pack's whole suite is one.
  A rule of the repo keeps it so: `tests/test_no_owner_project_names_in_rig_code_2026_11_20.py` fails when rig code names a project of the owner or a
  `libs/`/`components/` prefix beyond the baseline (`tests/owner-project-names-ratchet.json`, which only shrinks).
- The rig's own tasks: the panel's door refuses the detached tree, so the nightly keeps them (`rig-nightly-tests unfiled`) and `rig/nightly-file-unfiled`
  (operator side) files each as a proposal on origin/future the way the proposal tools write one (a commit in a temp worktree, pushed; recorded with its own
  rig-ship when future holds nothing unshipped) and clears them on CT 109. The carry below does the same by itself on the app host (no recording ship: the
  proposals go live with the next ship); the operator tool stays for a by-hand run.
- Tip: for the rig's own repo the nightly picks, in this order: the carried future (`refs/carry/future` of the kit checkout, written by the carry) when
  `installed` is not ahead of it; else origin/future as the kit checkout holds it (it first tries `git fetch origin future`, which CT 109 cannot do on this rig); else
  `installed`. Projects' base tips are their own local base branches.
- The carry (`rig-nightly-carry` on the APP HOST, VM 105; `rig-nightly-carry.timer` runs it at 03:20 and 07:30 Europe/Kyiv, i.e. just before the window opens
  and once after it closes; change the times with `systemctl edit rig-nightly-carry.timer`): the git server (/srv/git) is on that host and CT 109 cannot reach it, so the
  host goes to CT 109, not the other way round. One run does two things, in this order, and is idempotent:
  `file` - reads `unfiled` from CT 109, writes each entry as `docs/TASKS/proposed/<id>.md` (the functions of `rig/nightly-file-unfiled`, loaded from its own clone of future) in
  ONE commit, pushes it to the local repository (the server hook applies: fast-forward only, no merge commit; a push refused because future moved is retried once from a
  fresh clone) and only then clears the filed entries on CT 109 - by digest, so an entry that arrived meanwhile stays; an entry that is already a proposal is cleared
  without a commit; `bundle` - asks CT 109 which refs it holds, cuts `git bundle create - refs/heads/future refs/heads/installed --not <what CT 109 has>` from the server
  repository (the bundle rig-ship pipes into CT 109, the same way) and sends it; CT 109 stores it as `refs/carry/future` / `refs/carry/installed` in the kit checkout.
  Nothing is sent when CT 109 already holds the server's future. By hand: `rig-nightly-carry --now [--dry-run] [--only file|bundle]` (logs: `journalctl -u rig-nightly-carry`).
  The door: the app host holds ONE ssh key (`/root/.ssh/rig-carry`, no passphrase, used by nothing else) and CT 109's `authorized_keys` carries its public half as
  `restrict,from="<app host ip>",command="/usr/local/bin/rig-nightly-tests carry-recv" ssh-ed25519 ... rig-carry@app-host`. That forced command answers four verbs
  (`tips`, `bundle`, `unfiled`, `clear <sha256>...`) and refuses everything else, so the key gives the app host no shell on CT 109, and CT 109 still has NO access to the
  server. To revoke: delete that line on CT 109. Settings in /etc/rig.conf of the app host: `CARRY_TARGET` (`root@<CT 109 address>`, required), `CARRY_KEY`, `CARRY_REPO`.
  Installed the usual way (it is in the app host's rig-ship table); the key line is the one manual step, once.
- Compared with the previous completed run: NEW failures -> one task per failing test FILE (title `a test that passed before fails: <test id>`; body with the
  ids, a short traceback and `git log --oneline <previous run>..<tip>`; project = that project) - an open task that already names the test id gets a
  note (an evidence line) instead; KNOWN (failing in both runs) -> nothing, no daily spam; FIXED -> a note on its open task. More than
  `nightly.max_new_before_single_task` (10) new failures in a project is one task "the nightly run broke: N new failures" (look at the environment) and
  an urgent notice. A project's first run only records its failures.
- One notice a night (`rig-notify`, category infra): counts per project, the task ids, what waits for tomorrow.
- State and checks: `/var/lib/rig/nightly-tests.json` (per project the last completed run: commit, passed/failed, failing ids; the last 60 runs with
  new/known/fixed/flaky/tasks/notes); `rig-nightly-tests status` prints the last night; `rig-nightly-tests run --now [--project P] [--dry-run]`
  runs outside the window (`--dry-run` files nothing and starts no suite). Settings (operator card): `nightly.enabled`, `.start`, `.cutoff`,
  `.project_cap_min`, `.max_new_before_single_task`, `.excluded` (project names, comma separated).
- The unit is new, so a ship never enables it: `systemctl enable --now rig-nightly-tests.timer` on CT 109 once.

### Local test runs: rig/local-test (2026-11-11)
- Rule: **tests run on CT 109 (`rig/slot-test`). Only when both CT 109 seats stay busy with the rooms may the operator run RIG python tests on the
  laptop, and only through `rig/local-test <slot> <test files | --affected | --full>` inside WSL; never a bare `pytest`, `uv run pytest` or
  `python -m pytest`. One local run at a time (a lock). Browser, node, e2e, tier 3, `--baseline`, `--coverage` and `--panel-smoke` are
  server only and `rig/local-test` refuses them.** Owner, 2026-11-11: tests may run on the laptop when the server queue is busy, "the main
  thing - watch them so they don't hang".
- Why the caps: uncapped local pytest/Playwright grew python to ~14 GB and killed WSL and the session three times (2026-09-30); a pie-js mobile
  e2e (a 55 MP canvas) killed WSL too.
- Caps (all in the tool, none optional): one systemd user scope `MemoryMax=4G MemorySwapMax=0 CPUQuota=800% TasksMax=512`, `nice 10`,
  `ionice -c3`; pytest `-n 1` (narrow; `--workers 2` allowed) or `-n 2` (`--affected`, `--full`), never more; pytest-timeout 300 s per test; one
  overall deadline (narrow 15 min, `--affected` 30, `--full` 45). A watchdog stops ONLY this run's scope (`systemctl --user stop`, never a kill by
  image name) when the run prints nothing for 5 min or the scope's memory (memory.current without file cache) passes 3.5 GB, and says why. The
  output is pt.py's own report (summary, failures not in the baseline, short tracebacks) plus wall time, peak memory and `free -m` before/after.
- How: a snapshot of the working tree in a detached worktree under `~/.cache/rig-local-test/slots` (removed after the run; nothing is written into
  the MEGA tree), the venv `~/.cache/rig-local-test/venv` (uv, Python 3.13, `rig/local-test-requirements.txt` = CT 109's pins + the distro's
  requests/yaml + pytest-timeout; rebuilt when that file changes), `rig/pt.py` reused as a library so selection and reporting match the server.
  `--affected` fetches CT 109's newest testmon baselines over the ssh route (`/var/lib/rig-test-base`) and is refused when that route is down.
  Like `rig/slot-test` it runs only committed code (`rig/guard-committed`). Needs the systemd user manager: `wsl -u root -- loginctl enable-linger
  <user>` once (done 2026-11-11); without it the tool refuses rather than run uncapped.
- Parity (2026-11-11), so the same files give the same result as on CT 109: the tests run as user-namespace root (`unshare -Ur`: permission tests
  that expect root behave as there); the host modules CT 109 keeps in `/usr/local/lib` behind `rig-lib.pth` (filestore, envfile, rigconf,
  secretmask, slotenv) are copied from the snapshot into `~/.cache/rig-local-test/hostlib`, which a `.pth` in the local venv puts on `sys.path`
  (a `python -I` subprocess finds them); the snapshot is checked out with LF (WSL's global `core.autocrlf=true` made CRLF); git inside the tests
  reads a config like the CT's (`safe.directory=*`, no identity, no autocrlf) and `HOME` is a scratch dir. A difference that remains is
  environment, not the change: confirm a red local result on CT 109 before acting on it.
- Glue: `rig/slot-test <slot> <args> --local-if-busy` (default off) waits for a CT 109 seat up to `RIG_LOCAL_WAIT` s (default 600), then runs
  `rig/local-test` instead; it prints which one it chose. Not in WSL, or a server-only run: it queues on CT 109 as before.
- Operator tool: nothing of it is shipped to a host.

### Test memory cap (`rig-test-cap`, 2026-10-19)
- Rule: the cgroup every `pct exec` process of CT 109 lands in (`/sys/fs/cgroup/lxc/109/ns/.lxc` on serv1; the CT sees it as
  `/sys/fs/cgroup/.lxc`) carries `memory.high` 4.5G, `memory.max` 5G, `memory.swap.max` 512M. Every pytest worker of
  `rig/slot-test` lives there, so a run that grows is throttled at 4.5G and OOM-killed at 5G INSIDE that cgroup; the bridge, the
  canvas, review-server and the rooms live in `ns/system.slice` and are not charged.
- Why: 2026-10-19 00:11 UTC two full suites and several narrow runs took CT 109 to 11.9 of 12 GB plus swap, memory pressure
  66%, 63 processes in D state, load 138, and six agents looked stalled for over an hour (the 2026-10-07 shape). Killing eight
  pytest processes cleared it in 20 s. The cap set by hand the same day was lost when CT 109 restarted: the cgroup is gone while
  the CT is stopped and comes back, uncapped, only with the first `pct exec` (the CT's own limits, 12G and 2G swap, are a different
  cgroup and unchanged).
- Apply: `rig-test-cap` (python, serv1, `devtools-stacks/host-scripts/`) with `rig-test-cap.timer` (1 min; first run 2 min after
  boot). `check` reads RIG_TEST_CAP_HIGH / RIG_TEST_CAP_MAX / RIG_TEST_CAP_SWAP from the environment, then `/etc/rig.conf` on serv1
  (bytes or K/M/G/T, `max`; the fallbacks are the values above; `RIG_TEST_CAP=off` stops it; high above max is refused), finds
  the cgroup (it makes it with `pct exec <ct> -- true` when the CT runs and the dir is missing; a stopped CT is "nothing to cap"),
  writes what differs (high, swap, max, in that order), proves it by reading back, and sends ONE notice through the notifier
  (the gateway's `rig-notify`, then serv1's own) saying whether the cap was missing (CT restart) or changed (what it was). A run
  that finds it in place does nothing. A write that fails exits 1, so `OnFailure=rig-notify@` tells once per incident. It never
  starts, stops or restarts a guest. `rig-test-cap status` prints wanted against actual; `rig-test-cap check --dry-run` shows
  what it would do. Tests: `tests/test_rig_test_cap.py`.
- Enable (operator, once; rig-ship delivers the files and never enables): `rig/rig-ship <sha> --yes`, then on serv1
  `systemctl daemon-reload && systemctl enable --now rig-test-cap.timer`, then `rig-test-cap status` (all `ok`). Change the cap by
  editing the keys in serv1's `/etc/rig.conf`; the next minute applies it (`rig/pt-install.sh` carries pt.py's wait and the retire
  step to CT 109, run it when no test is running).
  - The suite's own health (tests/suitehealth.py, tests/conftest.py), for a run that grows or a test that fails only after others:
    `--mem-report=/tmp/m.tsv [--mem-gc] [--mem-trace] [--mem-orphans]` (with `-n 0` on a slice of modules) writes RSS after every
    module and what it keeps; `--module-order=reverse` or `shuffle:<seed>` runs the modules in another order; both go after the slot
    name like any pytest argument. Standing rules for a test or a fixture: (1) nothing a test loads may outlive it: a module that
    registers an `atexit` callback keeps its whole namespace (the rigcore package, ~10 MB per bridge load) out of the garbage
    collector's sight, so conftest unregisters the callbacks of every module it drops (`_forget_atexit`); (2) the suite is written
    against a checkout with no `/usr/local/lib/free-llm`, `/usr/local/lib` or `/etc/litellm`: CT 109 has installed copies there, and a
    script a test execs puts them at the front of `sys.path`, so a later bare `import provider_map` or `slotenv` answered the host's
    copy and a planner test passed or failed by the module that ran before it (17 tests under `-n 3`, 2026-10-19). conftest imports
    the checkout's `provider_map` and `gateway_store` once, takes those directories off `sys.path` after every load and puts
    `sys.path` back after every test; (3) a test module imports nothing heavy and loads no script at collection: every worker pays
    for it (`tests/test_the_suite_stays_small_to_collect.py` bounds what collecting costs, now ~150 MB).

### Subagents on Haiku or Sonnet by default
- Rule: Haiku for mechanical work, Sonnet for implementation with a precise brief, Opus only for hard judgement
  (architecture, ambiguous root cause, final verification of risky changes); say why when choosing Opus.
- Why: cost. A precise brief on a lighter model beats an expensive model working it out.
- Apply: always verify a subagent's claims yourself (section 4 has a case where one reported the wrong branch).

### A review agent fixes what it finds
- Rule (owner, 2026-11-08): an agent sent to review a project (UI/UX, code quality) fixes every finding itself, in any package of
  that project, core included, before it reports; only a choice that needs the owner comes back, as a question. Design calls are
  not owner questions.
- Why: the pie-js UI review of 2026-11-08 was briefed with core off limits and "list what you find"; it left ~12 findings that
  then had to be filed as tasks for rooms that start without its context.
- Apply: every review brief says "fix what you find, don't list it" and fences off only what another worker is changing at the
  same time; a follow-up goes to the same agent (resume it), not to a fresh one or a room.

### Price and plan facts
- Rule: an unpriced model is not a free model; a plan named "Free" is not proof of free use.
- Why: a zero default once made eleven models look free and let them claim the shared purse; one "Free" plan was
  pay-as-you-go.
- Apply: `model-catalog` keeps `GO_PRICES` (OpenCode Go plan, source and check date next to it). Unknown prices get
  the median plus a `purse_unknown` flag. Before calling an account free, read the plan page, make a real zero-cost
  call, or find a stated price of 0. Meter credit-based providers in USD, not in an invented request quota.
  Other price sources: OpenCode Zen docs (a different lane), OpenRouter `/api/v1/models` and `/api/v1/key`,
  DeepSeek pricing page, `llm-stats <hours>` on LXC 104 for our own volume.

### An account's name says what the account is
- Rule: a registry `allowance` (the basket every store and the policy key an account by) names the account, never a band of it. No
  `-free` suffix: one OpenRouter account has a free daily band and paid credit, and is `openrouter`. `allowance` differs from `id` only
  where the two names tell two true things (`tests/test_allowance_rename.py` `DIFFERS` lists them with the reason). A renamed account keeps
  its old name under the entry's `aliases` (data, never code); an alias is read as the account, never written.
- Why: owner, 2026-10-18, "if we share free-llm with other people, everything must be correct": the basket `openrouter-free` outlived the
  time only free models were used, and a code rule (`basket.endswith("-free")`) grew around it. The free band is a registry quota meter
  (`free_only`), the price class is each model's own.
- Apply: rename = change `allowance`, put the old one in `aliases`, deploy, then `allowance-rename` (dry run by default, `--apply` writes;
  under the plan lock, a backup `<file>.bak-allowance-rename` of each file, idempotent) on the gateway, once per host that keeps stores (the
  panel mirror: `--dir`). Deploy order: code and registry first (the alias keeps old data readable), `allowance-rename --apply`, then a
  planner run (`model-plan --check` before and after shows the lanes). Drop the alias when no host holds the old name.

### A monthly subscription purse serves few-call high-value work
- Rule: a paid monthly purse (for example opencode-go) is for strong one-shot work (lead, plan, arbiter, splits,
  scouting) and the last resort, paced over the month; not for room step lanes (`code`, bulk review/reasoning).
- Why: the planner once put it in most links, spent the month's window in four days, and the lanes looked full
  with 1-2 live links (owner, 2026-10-07).
- Apply: encode it as a generic rule from data (purse kind, window, lane call volume). Daily share is what is left
  of the window divided by the days left; overspend is taken from later days. Metered providers go to
  `last-chance` only. A weaker live lane member stays at least 24 h; a challenger needs a margin of at least
  5 points. The `code` lane takes the fastest (p95) model within 5 points of the best quality.

### A money limit the panel shows is a limit the gateway enforces (`paid_daily_usd`, 2026-10-19)
- Rule: the /providers `usd_day` box is the owner's daily money ceiling for ONE account, and the gateway holds it. `provider-apply`
  writes `paid_daily_usd: {basket: usd}` (range 0.01 to 100; an emptied box sends `null` and removes it); `quota-watch` (every 5 min)
  adds the window `daily money ceiling` to that basket's quota-state row (the list price of the account's calls today, UTC, from
  `LiteLLM_SpendLogs`, against the ceiling); the quota gate holds a spent account out of every lane until 00:00 UTC, like any spent
  allowance, and the owner gets one `money-ceiling` notice a day. The box is empty until the owner sets a ceiling: the figure a provider
  publishes is only a hint under it, never enforced.
- Why: the box was written for a `paid` switch the panel stopped sending, nothing read the block, and the live policy held no such
  line (measured 2026-10-19). The only money limit that held was the key `rung-last-chance`'s `max_budget` of 1.00 USD a day.
- Apply: that key stays as the outer fuse of the last-chance lane (`last-chance-key --usd-day N` changes it; it is not the owner's per-
  account ceiling). Known limits: the hold is the whole account (free models too) and is checked every 5 minutes, so one interval of
  spend can pass it; with the spend log unreadable the last reading of today is kept, with none nothing is held and `quota-watch` says so.
  Check: `quota-watch --print` shows the window; the journal line `quota_gate: <account> is out of the candidate lists until ...` follows.

### A provider can hold several accounts, each a whole credential set (panel + core, 2026-11-05)
- Rule: an extra account is EVERY setting of the provider with `_n` (2..9) after it - its key, its account id or login, and the base its
  id builds (`CLOUDFLARE_API_KEY_2`, `CLOUDFLARE_ACCOUNT_ID_2`, `CLOUDFLARE_API_BASE_2`) - never a second key that borrows the first
  account's other settings. Every provider card has "add another account" boxes, one per setting the card asks for (secrets encrypted
  like the first account's, plain ones as typed), sent together as `add_account` in an `apply` request; the gateway picks the slot and
  refuses an account short of a setting. With 2+ accounts there is a `remove_key` button per account (`{"action_kind": "remove_key",
  "slot": n}`, the later accounts move down whole); `keys` in providers-state.json names each account's key and settings and which one
  the provider refused, never a value. An account counts (rows, planner, state) only when every setting of it is set.
- Why: owner, 2026-11-05 - some providers need a login or an account id beside the key; a second Cloudflare key used to go to the first
  account's URL (its account id is part of the address). Core `feat/credential-sets` (`key_slots.credential_set`, `key_twins`, `provider-apply`).

### A free model with no public rating is measured on our own tests
- Rule: free and stealth models with no public rating (they live about two days) are measured within hours by
  `measured_rating.py` (hourly `measured-rating.timer`, own `/models` GET per free provider): tool gate, model-score's
  7 checks, 12 review items made by mutating synthetic code (`rating-set/`). Pass (>= 80% review, >= 5/7 checks, tools
  measured) = a late audition link on `lead` (second link, clears `min_quality`), `review` and `plan`; never the head.
- Shadow first: policy `measured_rating_shadow` (default true) measures and logs, the planner ignores the store and
  no plan is requested. Set it `false` in providers.yaml to go live. Caps: 3 models a run, 40 calls a model, 10% of
  the provider's stated daily free allowance a day (a provider that states none is not measured).
- A model a subscription account includes (catalogue `included`, registry class `subscription`; no public rating) is measured too,
  from its own budget: policy `measured_rating_included_daily` (default 30 purse calls a day per account, counted apart from the
  free calls in the store's `spend` as `<account>|included`), and only while the account's quota windows are not spent or paced
  out (the quota gate's verdict; `--force` does not lift it). A pass auditions only on `lead` (second link), `review`, `plan`
  (never a room's `code`/`strong` loop) and follows the account's pace in the planner: a paced-out account's models are out of the
  pool, audition links included.
- By hand: `python3 /etc/litellm/measured_rating.py --dry-run`, `--only PROVIDER:MODEL [--force]`, `--list`.
- Never put a private project's diff in the set: the items go to endpoints that may train on prompts.

### A model's rating is found by name through ONE matcher, and a spelling is data (core `rating_match`, 2026-10-22)
- Rule: every reader that asks "which published rating does this id answer to" - `model-catalog` (listed baskets through `enrich`, baskets carried over from the last
  catalogue through `rating_match.rerate`), `provider-discover`, `measured_rating.qualifies`, `quality-index-build` - goes through `rating_match.Matcher`; the planner's
  `near_index_key` is only the second look at a row the catalogue left unrated. The words a rule uses are the registry's `model_words` (`weights_tail`, `inline_noise`,
  `mode_tail`, `rating_variant`...), `rating_match` keeps a copy and the core's `core/tests/identity-corpus.py` holds the two equal: a new spelling is one more word there, one
  case in `core/tests/rating-match.py` for it and one for the pair it must not merge with. No model or provider name is in the code.
- Never merged: a size (`x-8b`, `x-70b`), a version (`x-2.5` is not `x-25`; `3.5` and `3-5` are one version), a variant word (`flash`, `flash-lite`), an unsized id beside two
  sized keys. A mode no source rates by itself (`x-thinking`, `x-reasoning`, cut one at a time from the right, the nearest rated name first; `fast` is no mode, it often names a smaller model) and a moving alias with no version (`x-flash-latest`, read as the newest release of the line)
  are FAMILY matches, 0.85 of the figure (an unsized alias never takes a sized key), and only for a catalogue id: a rating source's own names are joined with `tiers=False`, so LMArena's `grok-4-fast` stays its own row.
  An index entry that rates nothing (EvalPlus raw pass rate) is never a match. A BenchLM row that has no score gets one last, from at least two fitted raw benchmarks (`evidence:
  raw-benchmarks`, 0.85), and never over an AA or LMArena row of the same name.
- Read it: `QUALITY=/etc/litellm/quality-index.json python3 /usr/local/lib/free-llm/rating_match.py <id>...` prints the kind, the key and how: `id=` the name, `id:tail=` a serving
  tail cut (`-instruct-fp8-fast`, `-batch`), `id:inline=` an `instruct` inside the name, `id:extends=` the key is the id plus a precision tag or the flagship size, `id:words=` the same
  words in another order, `id:mode:...~` a mode, `id:latest:...~ (moving alias)`. The panel's `matched_by` chip reads the same text.
- Measured, LXC 104, 2026-10-22 (the installed matcher against the branch, the same catalogue copy re-rated by both): rated rows 1414 -> 1532 of 2536, none lost; 9 rows move by more
  than a point (the five `mistral-medium-3.5` ids 54.6 -> 58.9: AA's row now joins BenchLM's; `claude-sonnet-4` of the included account 37.8 -> 57.5), 563 by under half a point (the AA and
  LMArena lines are refitted over one or two more models). 576 of the 1414 rows the live catalogue held for the discovered baskets (zenmux, cline_pass, huggingface, opencode-zen,
  deepinfra, novita...) differed by a point or more from what that day's index gives: they were rated when filed and never again; the core branch `feat/rating-match-audit` (not installed, not pinned yet) makes `model-catalog` rate them again on every run.
  Still unrated after it: 222 ids of the free and included accounts, 88 of them not chat models (embeddings, speech, image, rerank, safety), most of the rest in no source at all
  (private and stealth ids, old NIM catalogue, Cohere's translate/vision/tiny-aya, Mistral's labs and vibe ids): `docs/TASKS/proposed/free-llm-core-2026-10-22-*`.

### Telegram rings only for what needs the owner (owner, 2026-10-20)
- Rule: a Telegram message makes a sound only for (1) a card that asks the owner for a decision (the panel's inbox kinds: the merge
  question, the review's changes/verdict card, a conflict resolution, a room's permission or question) and (2) a real failure
  nobody else can mend (a secret in a branch, a paid allowance nearly gone, a notice another host marks `critical`/`urgent`).
  How a room is getting on - `card_note`, `say_conv`, a card that asks nothing (the auto-merge announcement), a finished or fallen
  room, the nudges, the orphan announcements - goes to the room's topic WITHOUT a sound (`disable_notification`) and stays on the panel.
  An empty message ("0 remarks", nothing in it) is not sent at all; the panel's notice row says `dropped`. A repeat of the same
  words in the same topic is not sent again: the first message is edited to say `× N`, and the row says `merged`.
  One short silent summary a day, 08:30 Kyiv: what waits for the owner, what merged, what failed.
- Why: measured on the bridge log (2026-10-18 12:43 - 10-19 22:17, 1.4 days): 422 Telegram sends, every one with a sound -
  card_note 199, send_card 101, say_conv 97, announce_orphans 12, nudge_budget 6, report_finished 3; 157 card_note, 79 send_card and
  47 say_conv were repeats of a message already sent, 4 said "0 remarks". The owner reads the panel; the phone must ring for him.
- Apply: ONE table, `rigcore.common.noticerules.RULES` (key -> `ring` sound|silent, `drop_empty`, `merge_s`, `merge_by`), read by
  `notify.notice_gate`. The key is the function that speaks (`say_conv`, `announce_orphans`...) or the finer name its call site
  gives it with `notify.notice_as(key)`: `send_card:<kind>` (cards.send_card) and `say_conflict_card`. **A key that is not in the
  table is silent**: a new kind rings only when somebody adds it to the table with `ring: sound`, i.e. says it needs the owner -
  no `if` at a call site, no provider or kind name in code. A message with buttons or one that rings is never dropped as empty. Quiet
  hours still hold a message that would ring (the held-notices queue and its one digest are unchanged); a silent one goes to its
  topic at once, because it wakes nobody. A host notice spooled to the bridge (`rig-notify --room/--task`) rings only at severity
  `critical`/`urgent`. `rig-notify --silent` delivers without a sound (a critical notice ignores it); the morning summary is
  `rig-health-daily --morning` (the day's record plus `/api/inbox`; `rig-health-morning.timer`, `08:30 Europe/Kyiv`), not a second digest.
  The panel's notices file carries `ring: sound|silent` on every row the gate passed: count after a day with
  `jq 'select(.ring) | .ring' notices-bridge.jsonl | sort | uniq -c`. Tests: `tests/test_telegram_rings_only_for_what_needs_the_owner.py`.
- Limits: `notices-bridge.jsonl` is trimmed at 512 KB (about 1.4 days at the old volume): a 7-day count needs the rows kept elsewhere.
  `rig-notify` sends from the other hosts (104, 105, serv1) still ring at every severity, except its `--silent` callers.

### The owner's time zone is a zone name, and one module reads it (`rigcore.common.clock`, `RIG_TZ`, 2026-10-22)

- Standing rule: every time the rig shows the owner and every "day" it counts for him goes through `rigcore.common.clock`
  (`hm`, `display`, `owner_day`, `day_bounds`, `zone_name`). No fixed offset (`DISPLAY_OFFSET_HOURS` is gone), no `Europe/Kyiv` literal in
  code, no bare `time.strftime("%Y-%m-%d")` for a day the owner reads: Kyiv's offset moves (2026-10-25 04:00 EEST -> 03:00 EET, the
  day is 25 h long) and a container is UTC while the gateway is Kyiv.
- The zone is data: `RIG_TZ` (environment, then `/etc/rig.conf`; this rig: `Europe/Kyiv`), then the legacy `DISPLAY_TZ`, then the
  machine's own zone, then UTC. The bridge container has no rig.conf: `rig-stack-env` fills `RIG_TZ` into the stack's `.env`
  (rig.conf, else the host's own zone) and the compose file passes it on - after editing rig.conf run `rig-stack-env --apply` and
  recreate `studio-bridge`. The Dockerfile adds the `tzdata` pip package, so an image with no tz tables still answers.
- The panel is told the name in the document (`panel_defaults()["tz"]`); `panel.js` formats with `Intl.DateTimeFormat({timeZone: TZ})`
  (`fmtAt`, `ownerDay`), never in the browser's zone. A new page uses those, not `toLocale*String` / `getHours` / `toISOString().slice`.
- What is NOT the owner's day: a provider's allowance is the gateway core's `day_window` (the provider's own zone); `... UTC` labels
  that say so are deliberate. Tests: `tests/test_one_clock_for_the_owners_time_2026_10_22.py`, `tests/tier3/test_panel_owner_zone_2026_10_22.py`.

### Panel styles read the tokens in panel.css; a page sets only `--w` (2026-10-22)

- Standing rule: a panel page or stylesheet takes its spacing (`--s-1..--s-7`, 4/8/12/16/24/32/48 px), type (`--fs-xs..--fs-2xl`, 12/13/15/17/20/24 px),
  radius (`--r-sm`, `--r-md`, `--r-pill`), control height (`--ctl-h`), surfaces (`--bg --panel --raise --sunk --sel`), borders (`--line` for a decorative
  divider, `--border-ctl` for a control: 3:1) and colours from `devtools-stacks/review-panel/panel.css`. A page sets only `--w` (`var(--w-narrow)`,
  `var(--w-wide)`; the default is `--w-page`): `main` has ONE rule in panel.css (centred, `max-width:var(--w,...)`, the `--gutter`), and the top bar's
  content is aligned to the same column. No page sets `main`'s max-width or padding, a font size outside the scale, a margin/padding/gap in px outside the
  scale (0 and a 1-2px hairline stay), a hex colour in an inline `style=`, or an opacity to dim text (`--dim`; a dashed edge says "off").
- The vocabulary: `.page-head` (h1 + `.sub`, actions on the right) opens every page; one "selected" look for a pressed button, a chip, a tab and a segment
  (`--sel` fill, `--accent` edge); a `button.btn:disabled` is dashed, never faded; a notice is `.notice`, a count badge `.cnt`.
- Why: before 2026-10-22 each page set its own width (880/980/1000/1180/1560), 15 font sizes, 25 spacing values and 11 radii; content sat left on a 1440 screen
  and card edges were 1.1:1 against the page (`docs/research/2026-10-22-panel-design-review.md`).
- Apply: change a token in panel.css, not a literal in a page. Test: `tests/test_panel_tokens_2026_10_22.py` (plain text checks, no browser) fails on each of the
  above and on a token pair under 4.5:1 (text) or 3:1 (control border).
- Inside a card (2026-10-22, second pass): `.pcard`, `.prov`, `.card` pad `var(--s-3) var(--s-4)`; any two sibling blocks in main, a section, a card or a fold are `--s-3` apart
  (the zero-specificity flow rule in panel.css, folds after a card group included); a card's sections are told apart (header strip and actions under a 1px `--line`);
  a fold or a disclosure bar INSIDE a card is `--raise` on `--panel` (>= 1.12:1), inset by its parent's padding, never the same surface edge to edge; a summary row is
  `--ctl-h` (36px; 44px only under `pointer:coarse` or <= 720px); a table is a list of cards at <= 720px (`table.rt{...}`: a bare `.rt` loses to it); a box that scrolls
  sideways carries `.scrollx` (an edge shadow).
- The layout lint, `rig/panel-layout-lint.js` (one function; `rig/panel-smoke` runs it on the live panel at 1440 and 390, light and dark, every `<details>` open, on every page it
  visits; `tests/tier3/test_panel_layout_lint_2026_10_22.py` runs it on fixtures): (1) a box past its holder (the viewport, an overflow:hidden parent) or a scroll box with no
  edge shadow, (2) two stacked card-like blocks under 8px apart, (3) a card on its parent's own surface with its border on the parent's padding edge. A finding names the
  selectors; fix the CSS, not the lint.

---

## 2. Hosts and access routes

All addresses are the owner's LAN (checked in `.claude/skills/rig-change/SKILL.md` where noted).

| Host | What it is |
|---|---|
| `serv1` (192.168.1.152) | Proxmox hypervisor. Trusts both the Windows key and the WSL key. |
| CT 109 | Devtools container: canvas, Telegram bridge, review panel, rigcore, ServerKit MCP stacks, `rig-test-env`. |
| LXC 104 | LiteLLM gateway and model tooling (`llm-stats`, model-plan scripts). |
| LXC 110 | `llm-local`, a local model, rarely called. |
| VM 105 "docker" (192.168.1.247) | App host: kontrl and vicus (compose in `/opt/stacks/<app>`), `proj-test`, `sk-run`, bare git mirrors in `/srv/git`. |

Static facts (unverified, from memory, 2026-08-31 to 2026-10-12):

- VM 105's address is static (`/etc/netplan/60-static.yaml`) since 2026-08-26; before that a DHCP race once moved it
  to .248 and broke every NFS mount and both sites.
- Project source on 105 is `/opt/data/cloud/mega/Domains`, which CT 109 mounts over NFS as `/mnt/mega`.

### The app host does not answer: check `qm status 105` first
- Rule: when VM 105 does not answer, `ssh root@192.168.1.152 "qm status 105"` comes before any network diagnosis.
- Why: on 2026-08-31 a stopped VM read as a LAN outage and cost most of a session.
- Apply: `qm start 105` brings it back on the same address (about 90 s). If it answers ping but not ssh, read its
  address through the guest agent (`qm guest exec 105 -- /usr/bin/ip -4 -o addr show`). Ask the owner before any
  restart (section 6, memory overcommit).

### Routes that work
- Rule: use the route that is known to work, and do not read a failure as "no access".
- Apply:
  - From WSL: the rig skills' routes (`.claude/skills/rig-change/SKILL.md`).
  - From a worktree-isolated subagent (it cannot run `wsl`): Windows OpenSSH to the hypervisor, then
    `ssh root@192.168.1.152 "pct exec 109 -- <cmd>"` (also 104, 110), `docker exec` inside 109, and VM 105 through
    `qm guest exec 105 -- <cmd>`. Verified in the repo skill.
  - `ssh root@192.168.1.247` from the user's Windows machine works. The hypervisor's root key is not authorised
    there, and the ServerKit key is pinned to a forced command (`sk-run`) that rejects shell metacharacters
    (unverified, from memory, 2026-08-31).
  - `qm guest exec` works, but the guest agent dies under a heavy `find` over the project tree: revive with
    `systemctl restart qemu-guest-agent` over ssh.
  - A stale `known_hosts` entry blocks auth before it is tried: clear it with `ssh-keygen -R`.
  - ServerKit cannot raise kontrl or vicus (they are `php`, not `docker` type): on 105 run
    `cd /opt/stacks/<app> && docker compose up -d`.
  - Env vars do not survive `sk-run`: pass parameters, not `VAR=...` prefixes.
  - `sk-run` is a small gate plus helpers: `/usr/local/bin/sk-run` keeps the argument parsing, every refusal and the
    dispatch; the code that does the work is `sk-run-<part>.sh` in `/usr/local/lib` (sourced, functions only; map in
    `docs/research/2026-10-18-sk-run-slim-map.md`). A new helper file needs a row in rig-ship's `app-host-scripts` list;
    with one file missing the call is refused (`DENIED: sk-run-<part>.sh is not installed`), never half-run.
- Why: each of these failed silently at least once.

### Node commands run inside WSL
- Rule: run node/npm for `Domains/*` inside the WSL distribution on the native Linux path, never over the UNC share
  or `/mnt/d`.
- Why: `D:\Domains` is a symlink into WSL; `npm install` fails over it (EISDIR/EPERM) and `cd /mnt/d/Domains` gives
  an I/O error. (This is about the owner's workstation only; section 1 still forbids local test runs.)
- Apply: `wsl -d Ubuntu-24.04 -- bash -lc '...'` reports exit code 0 for a failing command: write the command to a
  file and run it as a file when the exit code matters. Git Bash cannot hold a UNC cwd (every `cd` silently
  resets): use `D:\Domains\...`.

### Operator tools run committed code (`rig/guard-committed`, 2026-10-19)
- Rule: `rig/rig-ship`, `rig/core-pin` and `rig/slot-test` hold the operator's root ssh routes. Each calls
  `rig/guard-committed` first and stops with exit 2 and one message when (1) its own file, or the guard, differs from its
  blob in HEAD of the checkout it lives in (edited, staged-only, untracked, or hidden with `assume-unchanged`: the check
  hashes the file, it does not ask `git diff`; rig-ship also names its helper module `rig/rigship_journal.py`, which the guard
  hashes the same way: `rig/guard-committed <tool> [--from-synced-tree] [<helper file>...]`; rig-ship then executes the helper's bytes from
  `git cat-file HEAD:` - the bytes the guard compared - not from the disk again, and its shebang is `python3 -I` while `python3 rig/rig-ship`
  re-executes itself isolated before importing anything, so a planted `json.py` next to the script is never imported), or (2) the checkout is MEGA-synced: anything under `~/Domains` (or under
  `$RIG_SYNCED_ROOT`, or with a `/Domains/` path component) except a linked worktree under `.claude/worktrees` (MEGA-ignored,
  `.megaignore`), so the main checkout `~/Domains/free-llm-studio` is refused.
- Why: the main checkout is synced with CT 109's `/mnt/mega/free-llm-studio`, where agents work, and the devtools container mounts
  the projects root; whoever could write that tree could change what runs with the operator's keys at the next ship. Git
  objects (`.git` is MEGA-ignored) are not reachable that way.
- Apply: ship from a worktree: `git worktree add .claude/worktrees/ship-<n> <sha>` (or a detached worktree outside
  `~/Domains`), commit there, run `rig/rig-ship <sha>` from it. `--from-synced-tree` (first argument of `slot-test`, anywhere
  for the other two) waives only test (2), for the operator; test (1) has no flag. `core-pin --rehearse` passes it on to
  `rig-ship`. The guard missing or unrunnable means the tool does not run. Tests: `tests/test_operator_tools_run_committed_code.py`.
- Limit, stated plainly: a check inside a file cannot stop someone who rewrites that file and deletes the check. It stops the
  accident, a half-synced edit and an unthinking tamper, and makes the safe route the easy one; the control that holds is
  where the tool runs (a worktree is not synced) - and, for an operator who wants the hard version, a launcher outside
  every synced tree that runs `git show <commit>:rig/rig-ship` (the object, not the file).

---

## 3. Lines and branches

### Branches: future, installed, main (owner, 2026-11-19)
- Rule: studio `main` ⊆ `installed` ⊆ `future`; core (`free-llm`) `main` ⊆ `future`. `future` is the development line:
  every change lands there (a branch from `origin/future`, landed with `git merge --squash <branch>` and one commit per change;
  `future` is linear, the hook refuses a push that brings a merge commit, owner 2026-11-20). `installed`
  is exactly what runs on 109, 104 and 105, moved only by `rig/rig-ship`, and only to a commit of `future` (or rig-ship's own
  rollback commit). `main` is the release/public line, moved only by `rig/release-main <sha> [--yes]` to a commit already in
  `installed`. The core has no `installed`: the deployed core is recorded by studio `core.pin` and `/etc/litellm/CORE_PIN`, and
  rig-ship refuses a pin not on the core's `origin/main`, so a core change is merged into core `future` and released to core
  `main` before it is pinned. Never push `installed` or `main` by hand.
- Why: `installed` used to be both the rig's base branch and the deployed line, and `main` followed it through rig-ship's
  record step; an unshipped change and a shipped one lived on one branch, and `main` (648acb8a) ended up 22 commits off the
  line with nothing to say so. One line per job, and an enforcement that cannot be skipped: the bare repositories'
  `pre-receive` hook (`rig/branch-guard`, no watchdog) refuses, in one line naming the rule and the fix, a rewind or a
  deletion of any of the three, a push to the studio's `future` that brings a merge commit (`rev-list --merges old..new`; a new
  `future` is judged against `installed`; the core's `future` is not), an `installed` not in `future`, and a `main` not in `installed` (core: not in `future`).
- Apply: develop in a worktree from `origin/future`; ship with `rig/rig-ship <sha of future>` (it fetches `origin/future`
  first and refuses anything else, dry runs included); release with `rig/release-main`. The main checkout stays detached at
  the deployed commit (synced to CT 109). So does the kit tree, the app host's canonical tree of this repository
  (`/opt/data/projects/free-llm-studio`, CT 109's `/mnt/mega/free-llm-studio`): the record step detaches it at the shipped commit and
  keeps its local `future` on origin/future (the bundle carries it; fast-forward only), so the base rule reads `future` from
  `.freellm/branch`, a detached tree is never "off its base", and the files stay what is installed. Rooms there: the dispatcher opens
  none in the rig's own repository (`own_repo`); a room a person starts is squash-merged onto that local `future`, which CT 109 cannot
  push. The next ship says so (`FUTURE-AHEAD: ... N commit(s) origin/future lacks`) and leaves it; publish it from the app host with
  `git -C /opt/data/projects/free-llm-studio push origin future` (the hook takes it as a fast-forward only), then fetch it here. The user-facing version, with each refusal and its fix and what to do when
  `installed` is committed to by accident, is README.md "Branches". The hook: `/srv/git/{free-llm-studio,free-llm}.git/hooks/pre-receive`
  is `rig/branch-guard` (`git -C <repo>.git show origin/future:rig/branch-guard > hooks/pre-receive`, mode 755), with
  `git config branchguard.model studio|core` and, in the studio, `receive.advertisePushOptions true` (the rollback push's
  `-o rig-rollback`; accepted rollbacks are logged to `branch-guard.log` in the repository). Tests:
  `tests/test_branch_guard_2026_11_19.py`, `tests/test_rig_ship_branch_model_2026_11_19.py`, `tests/test_release_main_2026_11_19.py`.
  rig-ops `deploy_parity` compares against the stale `main` checkout, so its "differ" results say nothing about what is
  installed: compare against `installed`.

### One commit per change; the history before 2026-10-20 is archived
- Rule: the installed line takes one commit per change, never a merge commit. An agent's branch (its steps, review fixes,
  retries) is squashed onto `future` before a ship: on `future`, `git merge --squash <branch>`, then one `git commit` per change,
  each "area: what changed and why". A task file goes in the commit of its change, or one commit per batch. rig-ship
  refuses a shipped range that holds a merge commit (`merge_refusal`); a stale branch is rebased on `future`, not merged.
- Why: owner, 2026-10-20: «хотілось би зробити повний сквош + надалі чисто, щоб в нас на кожну маленьку зміну не робився
  коміт». 1838 commits in 30 days (135 "Merge … into ship/X", 183 task-filing commits, 505 one-file agent steps) made
  the history unreadable.
- History: on 2026-10-20 the line was rebuilt as 14 per-component commits with the identical tree (`5724987`). Everything
  before is kept: tag `archive/pre-squash` (the old installed tip), `archive/*` tags for branches with work outside it, and
  `refs/archive/agents/*` for 193 agent branches, all on the 105 mirror and in CT 109's test repo (tier tests read old
  commits as fixtures). Task evidence that cites an old sha carries the commit's subject next to it.
- `main` no longer follows `installed` (2026-11-19): the record step never moves it; `rig/release-main` does (section "Branches").

### Commit messages: the essence in one line, no trailers (owner, 2026-10-23)
- Rule: in every repo under ~/Domains (this one and the projects it runs) and ~/Develop a commit subject is one short line with
  the essence of what was done (`release 0.3.1`, `adapters: opt-in entries`); details go in the task file or a research doc. No
  `Co-Authored-By:`, no "Generated with", no `@authored` or other attribution lines. Every agent brief says so.
- Why: the owner read the vue-edit-form-inputs and vue-block-builder history before publishing them: 27 commits carried
  Co-Authored-By trailers and many subjects were paragraphs.
- Apply: briefs ask for a short subject and no trailer; the rig's own generated commits (task moves, scout, route, split,
  project map) follow the same rule (the noise they add is a proposed task).

### Git mirrors
- Rule: MEGA syncs project files but excludes `.git` (`-dnG:.git` in `.megaignore`), so git history travels only
  through the bare mirrors on the app host, `/srv/git/<project>.git`.
- Why: without them the server and local copies drift into unrelated histories (vicus once had a 20-day gap and
  no common ancestor). GitHub is deliberately not in the path.
- Apply: this repo (the rig) pushes to `free-llm-studio.git` (`origin`, verified). The core is `free-llm`, mirrored at
  `free-llm.git`. Other mirrors: vicus, kontrl, php-foundation, pie-js, vue-block-builder (unverified, from memory,
  2026-09-09). `mirror-sync` keeps them level (next section). If histories are unrelated, never use
  `--allow-unrelated-histories`; branch the local state aside and `git checkout -B master rig/master`.
  `components/pie-js` has its own git now (base branch `future`, mirror `/srv/git/pie-js.git`, checked 2026-10-14).

### Canonical project trees vs mirrors; operator commits go to the canonical tree
- Rule: rooms branch from and test in the canonical project trees on VM 105
  (`/opt/data/cloud/mega/Domains/<project>`); the rig's merges land there. The `/srv/git` mirrors are secondary
  (the canonical tree has them as remote `mirror`) and `mirror-sync` keeps each one level with its tree.
- Why: on 2026-10-12/13 a kontrl base fix and a vicus task close were pushed only to the mirrors; a day later the
  canonical kontrl base was still red and the task still open.
- Apply: after any operator commit to a mirror, merge it into the canonical tree (check first that it touches none
  of the tree's dirty files), or commit in the canonical tree and push to the mirror. Verify with
  `git -C <canonical> merge-base --is-ancestor <sha> master`. pie-js is the exception: its base is `future`.
- `mirror-sync` (app host, `devtools-stacks/app-host-scripts/`; the list of trees is data, `/etc/mirror-sync.conf`) is the one
  owner of "the mirror is level": any change of a branch or tag in a listed tree (commit, ff-merge, reset, rebase, update-ref)
  fires the `reference-transaction` hook it installs, and `mirror-sync.timer` (every minute) catches what no hook saw - the
  panel's owner commits run on CT 109 over NFS, where `/srv/git` and the tool do not exist. The tree wins: a mirror tip it
  overwrites is kept as `refs/overwritten/<time>/<ref>` in the mirror; refs only the mirror has are never touched or deleted.
  A new project is one line in the conf (the next run makes `/srv/git/<name>.git`, the remote `mirror` and the hook, and removes
  the old hand-written `post-commit` push). `mirror-sync check` lists what is behind (exit 1). After a ship of these files the
  operator runs `systemctl enable --now mirror-sync.timer` once and `mirror-sync` once by hand (first sync of pie-js' room
  branches is large). A tree that must not mirror every room branch is not supported: the old hooks pushed `--all` too.

### The projects tree: one reader of where it is, one registry of its syncs, one tool that moves it (design 2026-10-25, s1-s4)
- Rule: no script, unit or compose file spells the projects root. Python asks `rigconf` (`projects_root()` this host's view,
  `app_host_projects_root()` the app host's path and every room tree's spelling, `canvas_root()`, `view_roots()` every spelling,
  `projects_mount()` the hypervisor's NFS mount, `kit_path()`), a shell asks `python3 /usr/local/lib/rigconf.py root|app-root|view-roots|mount|kit`,
  a compose file reads `${PROJECTS_ROOT}` (sk-run exports it) or a value rig-stack-env writes. The defaults and the alias list
  (`ROOT_ALIASES`: the target `/opt/data/projects` and today's two spellings) live in rigconf, in `rigcore.common.config` (the bridge container
  has no rigconf) and in `canvas-workspace/canvasroots.py` (the hooks' container has no rig.conf); `tests/test_projects_root_one_place.py`
  holds the three equal and fails on any other live literal. rigconf is on every host now, serv1 included (rig-ship, with envfile).
- Rule: which project syncs where is ONE registry, `rigcore.common.projectsource` (seed `devtools-stacks/sync/units.json`: today's ten MEGAcmd
  pairs, kontrl-mobile <- /Develop/Flatter/kontrl, the rig-owned units read-only; later the panel's `sync_units`). A `.megaignore` is generated
  from the unit's list and the global list `devtools-stacks/sync/ignore.default` (regenerable things only: never `.env`, keys, locks); an
  imported unit has `inherit: false` (today's file is its own list) until the owner moves it onto the global list, one unit at a time. Before
  any write, `projectsource.py check-ignore` (or `rig-projects check-ignore` on VM 105) compares every file BY MEANING; on 2026-10-25 all 15
  were equal, writes needed 0. Nothing writes a `.megaignore` by hand.
- Rule: a new MEGAcmd pair, a bare mirror and a canonical tree's git are made by `rig-projects ensure [--apply] [name]` (VM 105) from a
  registry entry and a mirror-sync.conf line; never by hand (the 2026-10-24/25 kontrl-mobile steps). Dry run first; it re-points nothing.
- Rule: a secret-shaped file (`secretmask.FILE_SHAPES`: `.env`, `.env.*`, `*.env`, `*.key`, `*.pem`, `id_*`, `keys.md`; not an example,
  not an ssh `.pub`) under the projects root is never open to other users: shared-perms-guard narrows it to owner rw + group (www-data) r,
  0640 at most, copies in MEGA's `.debris` too. `shared-perms-guard --secrets --dry-run` lists every one still open.
- Rule: a secret-shaped file in a unit's `.debris` is deleted by rig-apphost-gc (hourly, VM 105) once it is older than `sync.debris_secret_keep_days`
  (default 7); nothing else of the trash. Each removal is journaled by name in /var/log/rig-apphost-gc-debris.log. `rig-apphost-gc --debris --dry-run` lists them.
- Rule: a rig writer into a project tree takes the tree lease first (`rigcore.common.treelease.held`, the lease project sync takes); a sync is never waited for
  (a merge answers `tree_busy` and retries next pass, a panel write 409 with the seconds left); no other lock on a checkout.
- Rule: a retired stack (a whole `/opt/stacks/<name>` on VM 105) is a row of `rig-retired.conf`; rig-apphost-gc deletes it with its compose
  networks once no compose file and no container of it is left, credentials included (the old rclone stack, owner Q10).
- Rule: the root rename is `rig/rig-layout` and nothing else (check / quiesce / move / rollback / unquiesce, each host journaled in
  `/var/lib/rig-layout/journal.json`); `rig/rig-layout check` is read-only and runs any time. `move --apply` refuses an unquiesced rig.
- Rule: `quiesce --apply` does not wait for rooms to end. On 109 it sets ONE rig-wide hold, the file `/var/lib/rig/quiesce-hold.json`
  (`rigcore.common.quiescehold`, read by `admission.may_start` and `dispatch.create_room`: no room of any kind starts or resumes, `force` and the
  owner's own run included), and pauses every live room through the panel's `/api/dash/room` `stop` (resumable); both are journaled with their undo.
  `unquiesce --apply` lifts the hold first, then sends `continue` to exactly the journaled rooms. The hold has no timer: only unquiesce lifts it,
  so a window left open leaves the rig starting nothing (the file is the thing to look for).
- Why: the 2026-10-25 window waited an hour for zero live rooms while the bridge kept starting reviewers, fix rounds and resolvers (2 -> 4 rooms).
- Why: the rename touched ~500 lines in 199 files; with one reader it is a change of rig.conf on three hosts plus one `mv -T`, and a
  rollback is renames and restored files. The registry and the generated filters replace 15 hand-kept `.megaignore` files and the
  operator's hand steps (owner rule 2026-10-25: everything installs through the repo's scripts).
- Rule: this repository's directory rename (`free-llm` -> `free-llm-studio`, phase B) is `rig/rig-rename-kit` and nothing else. Its verbs:
  - `check`: read-only, covering the repository, the owner's PC and four hosts;
  - `move`, `rollback`: journaled as the `kit` segment of rig-layout's journal, and refused unless rig-layout quiesced the rig;
  - `repo`: the live literals, as one commit;
  - `pc`: the owner's checkout and Claude folders.

  The steps, the gate and the rollback are in `docs/rig/rename-kit-runbook.md`. Never run a `mega-*` command while mega-cmd.service is
  stopped: the client spawns a server outside systemd (2026-10-25). Never name a sync in a `mega-sync` listing: with `--output-cols` it
  pauses that sync.
- Why: no filesystem alias is left. Every root scan would list the kit twice, and the core takes the name `free-llm` in the next window.
- Rule: the bridge's stack (its directory under `/opt/stacks`, its compose service, its container) has ONE name, the setting `BRIDGE_STACK`.
  A host script asks `rigconf.bridge_stack()` / `bridge_dir(...)` (shell: `python3 /usr/local/lib/rigconf.py bridge` / `bridge-dir`; the hypervisor's
  `rigguests`), rigcore asks `rigcore.common.config.bridge_stack()` / `bridge_dir(...)`, and none carries the literal. The code default is the name the
  stack has until the window (the old one); the window is `rig/rig-rename-bridge` (check, move, rollback, journaled as the `bridge` segment of
  rig-layout's journal) and its `repo --apply` flips the default to `studio-bridge`. Steps and gate: `docs/rig/rename-bridge-runbook.md`. The LiteLLM
  key alias prefix `oh-telegram-<chat id>` is a name in the gateway's key store, not this stack, and is never renamed.
  The old names live on only as `ALIASES` in the tool: the mirror's old name, a symlink in `/srv/git`, for one release.

### Project sources, MEGA folders, SFTP and the projects' backup come from the panel (design 2026-10-25 v1, owner's answers 12)
- Rule: the panel changes VM 105 through ONE door, `rig-projects serve`, a forced command on the panel's own key
  (`/var/lib/review-server/rig-projects-key`, separate from serverkit's sk-run key). rig-ship makes the key on CT 109 and authorizes it on 105
  (`KEY_PAIRS`: `rig-projects authorize`, one `command="... serve",restrict` line) whenever it writes `/usr/local/bin/rig-projects`; nobody adds
  it by hand. The caller is `rigcore.panel.projsync.host_call` and nothing else; every call carries the panel's members on stdin, and a secret
  (a git token, the backup storage) only on stdin - never in an argument, a log line or a file of the panel. A secret is typed only on :8100.
- Rule: the panel owns the sync registry and the global ignore list: the settings store's members `sync_units`, `sync_projects`, `sync_ignore`
  (`settings.put_members`), read by `projectsource.registry()` / `global_lines()` on both hosts. VM 105 keeps the copy the verb writes from each
  call (`/var/lib/rig/sync-registry.json`), with `listed`: the rig's project list without the rig repository and the rig-owned units. That one
  list is what SFTP exposes and what the projects' backup covers (`projsync.listed_projects`).
- Rule: a refused verb writes no copy (2026-11-29). The members ride on stdin with every call, so `serve` writes
  `/var/lib/rig/sync-registry.json` from the verb that runs and never ahead of a refusal: that copy is this host's
  registry projection where the panel's store is not here (`projectsource.registry`), and a forced command the door
  refuses must not carry its payload into it. A verb that runs (`status`, `megacmd pause app`, ...) still writes it.
- Rule: a `.megaignore` is written only by `rig-projects megaignore write <unit>` (the page's "write"), under the last-written rule (M8): it
  writes only while the file is the one the rig last wrote or accepted (`/var/lib/rig/projsync/megaignore.json`); a file edited elsewhere is
  "edited" and the page offers "adopt" (its rules become the unit's own list) or "overwrite". One unit at a time: another unit is not written
  while the last one written is not `Synced` (a day lifts it). An imported unit stays `inherit: false` until the owner switches it onto the
  global list on its page (the switch keeps what it excludes, `projectsource.on_global`). `.env` is a per-unit switch (today's exclusions kept).
- Rule: a symlink inside a MEGA unit is a sync issue that never clears (MEGA does not sync links: `Detected symlink: 'php-foundation'`, the
  vicus pair stuck at `Sync Issues (1)`, and a stuck pair cannot be re-pointed by `rig-mega-repoint`). So the generator excludes every
  symlink of the unit as an exact path rule (`-pG:libs/php-foundation`): `rig-projects` finds them when it writes a unit's file
  (`projectsource.unit_rules` = `effective` + `scan_symlinks`; the pure rule is `symlink_rules`), skipping the trees the rules already
  exclude (`node_modules`, `vendor`, `.git`). No per-project list: a new link is covered the next time the file is written, and a link
  made after the write shows as a sync issue until then. The linked files travel through their own pair (the libs layout: `libs`).
- Rule: a new MEGA pair is a registry unit plus `rig-projects ensure --apply <unit>` (the page's "make the pair": the generated .megaignore
  first, then `mega-sync`). A pair is found under ANY spelling of the root (the pairs still carry `/opt/data/cloud/mega/Domains` after the
  rename): before 2026-10-25 `ensure` would have asked MEGAcmd for a second pair of the same folder.
- Rule: a project from git is the panel's "new project / from git": the URL has no user or password in it (`projectsource.git_url_ok`, one
  rule for the form and the verb), a token goes to the store as `git-<host>-<user>` and reaches git only through GIT_ASKPASS; the app host
  clones it (`ensure`) and writes its mirror line to `/etc/mirror-sync.d/panel.conf`, which mirror-sync reads beside its conf. "Upload" is the
  empty project, filled over SFTP.
- Rule: secrets of the verb (git tokens, the SFTP password, the backup storage and the repository key) are sealed in `/etc/credstore.encrypted`
  with the host key (`systemd-creds`); the folder and `/var/lib/systemd/credential.secret` are both in `rig-backup.d/projects-secrets.toml`
  (shipped by rig-ship). Names, presence and lengths only, ever.
- Rule: SFTP (`projaccess.py`): account `projects`, chroot `/srv/files` (root 0755), one bindfs mount unit per listed project (every file seen
  as the account's, new files root's, a client's chmod ignored), an sshd drop-in `Match User projects Address <this host's LAN>` with
  `internal-sftp` and no forwarding; from any other address the account has no login method. The drop-in is checked with `sshd -t` and taken
  back when refused. A ship of rig-projects re-applies it when access is on (`RUN_ON_WRITE`). "Show password" exists only over https, with no panel
  password needed (owner decision 2026-11-25); it is the one `/api/sync` answer the mask leaves alone.
- Rule: the projects' backup is `rig-backup run` with its own config, written per run into `/run/rig-projbackup` (removed after): repository
  `rclone:rigbackup:<path>` on a storage the owner pastes as ONE rclone config section (no provider name in code), `keep_within = "14d"`,
  `verify_days = 0` (no store host prunes or restore-checks it), daily 03:30 in the owner's zone (the timer's drop-in from `clock.zone_name`).
  Secret-shaped files are excluded unless the unit's red opt-in is on (owner Q5). No storage, no run: the timer is enabled by "set storage".
- Why: owner, 2026-10-25: v1 = git and upload sources, MEGA folders, SFTP, the global ignore list and restic backup, all from the panel and
  installed by the repo's scripts; v2 = Storages and rclone sources, WebDAV, bisync.
- Still by hand (existing gaps, not new steps): `rig-backup.d/app-host.toml` and `panel.toml` are hand-shipped (rig-ship refuses the prefix);
  the panel's key rows were added to `panel.toml` in the repo.

### Storages, rclone jobs, bisync and WebDAV come from the panel too (design 2026-10-25 v2, s9-s10)
- Rule: a storage is an rclone remote in ONE config on VM 105, `/etc/rig/rclone/rclone.conf` (0600 in a 0700 folder), encrypted by rclone with
  a password sealed in the credential store (`rclone-config`). The Storages page (`/storages`, `rigcore.panel.storages`) draws rclone's own
  form from `rclone config providers` and answers its state machine through `rig-projects storage ...` (`projstore.py`), which starts an
  `rclone rcd` of its own per call on a unix socket in `/run/rig-projsync` (0700) and asks only a fixed method list. No provider and no type is
  named in code (a test reads the recorded providers JSON and greps the modules). A secret travels only on :8100 and only on stdin. Nobody
  edits the config by hand; the old `/root/.config/rclone` is not read.
- Rule: OAuth (a Drive-type storage): the token question names `rclone authorize ...`; the owner either runs it on a PC with rclone and pastes
  the token, or presses "sign in through the app host" and pastes the `127.0.0.1:53682` address the browser failed to open (`oauth-relay`
  replays it on VM 105; the token never reaches the panel). rclone's shared Google client id is being retired in 2026: the owner makes his own
  client id ("In production", or its refresh token expires after 7 days) and types it in the form.
- Rule: an rclone unit belongs to a listed project that is NOT on MEGAcmd (itself or its container) and is never the rig's repository
  (`projectsource.rclone_problems`, one rule for the panel and the verb). Modes: pull, push (`copy --update`, never delete), backup (`sync` with
  `<far>/.versions/<date>`), bisync. A job is a transient unit `rig-projsync-<unit>` (`projjobs.py`): `ProtectSystem=strict`, only the unit's
  folder and the sync state writable, the credential store and root's home inaccessible, the config's password by `LoadCredentialEncrypted=`;
  every rclone path explicit (`--config`, `--cache-dir`, `--workdir`). A third-party storage never gets a secret-shaped file
  (`secretmask.FILE_SHAPES`) unless the unit's red per-shape opt-in says so. A job holds the unit's lease (`<root>/.rig-leases/<unit>.json`,
  `projectsource.lease_take`).
- Rule: bisync is offered only for a storage whose test (`fsinfo`) showed modtimes or a hash shared with VM 105's disk; it runs with
  `--check-access`, `--max-delete <unit %>` (10 by default: more deletes ABORT the run, state `blocked`), `--resilient --recover`,
  `--resync-mode newer`, backup dirs on both sides (14 days) and `--conflict-resolve path1 --conflict-loser num`. The first run needs a resync:
  run the dry resync first, read it, then the resync. A conflict is one inbox card per unit (keep the server's, the far side's, both; the
  loser goes to `<root>/.rig-sync-backup/<unit>/`).
- Rule: **bisync is a canary on ONE non-MEGA unit** (`projectsource.BISYNC_CANARY = 1`, the panel and the verb refuse a second). It stays a
  canary for 7 clean days from its first good run (no `blocked`, no `needs_resync`, no failed run, conflicts answered); only then a commit
  raises the number. MEGA units stay on MEGAcmd, and the rig's repository is never bisynced (serv1's pushers and rig-ship write it without a lease).
- Rule: the schedule is `rig-projsync.timer` on VM 105 (5 min; `rig-projects sync apply` switches it on while any rclone unit has a mode, off
  otherwise): `every` is manual, 15m, 1h, 6h or `daily HH:MM` in the owner's zone, two jobs at once. It tells the owner (rig-notify from
  VM 105, which rings) only what needs him, once per incident: an abort on max-delete, a resync due, three failures in a row, a day without a good
  run, new conflicts. A good run says nothing. (These notices come from VM 105, so `noticerules.RULES`, the bridge's table, has no key for them.)
- Rule: the sync page's OBSERVED branch (design 2026-11-27, project base branch and sync health) is a read-only observation, never a guess:
  `rig-branchobs.timer` on VM 105 (5 min, installed by the ship; enable with `systemctl enable --now rig-branchobs.timer` on VM 105) runs `rig-projects branchobs tick` (`projbranch.py`), a bounded
  pass (10 s per git call, 2 min total) over the registry's projects only, and keeps its readings in the sync state (`branchobs.json`): a project
  whose checkout is verified exactly (its own `.git`, top level of exactly its directory, HEAD on a branch whose ref exists - a sound linked
  worktree is one) is on that branch at the pass's time; a detached, unborn, broken or symlinked pointer, a parent's git or a missing directory
  is ABSENT, and a reading is never carried on with a fresh time. The host's `status` (the door, behind GET /api/sync) reads that file only - it
  runs no git - and carries the mapping as `branch`: {project: {branch, at}}. Git runs with the host's default trust and no override of it
  (a repository git does not trust is absent until the runtime identity is explicitly configured to trust it), with no GIT_* of the process's
  own environment in the call; a path whose resolved form leaves the projects root (a symlinked ancestor) is no project and stays absent.
- Rule: WebDAV is part of the Access switch (`projwebdav.py`): the stack `files` (`/opt/stacks/files`, `rclone serve webdav` of the SFTP chroot,
  image pinned by digest, no published port) behind traefik's TLS entry point only, with an IP allow-list of the LAN
  (`sk-traefik-route.py secure`), `https://files.local/` published over mDNS; account `projects`, the same sealed password as SFTP (htpasswd
  bcrypt, rotated with it). Written by `rig-projects access apply`, never by hand.
- Rule: MEGAcmd pairs move to the root's own spelling (8.6) only through `rig/rig-mega-repoint` (`check` read-only; `apply` per pair, smallest
  first, journaled in rig-layout's journal, stops at the first pair that transfers; `rollback [--only R]`), run by the operator with the owner.
  The kit's pair is rig-rename-kit's.
- Why: owner, 2026-10-25: v2 = Storages and rclone sources, WebDAV, bisync, all from the panel, installed by the repo's scripts.

### The task store `refs/rig/tasks` (bookkeeping design 2026-10-23; steps 1-9 in the tree; a NEW project starts on the store, and an existing one says so in its own `.freellm/taskstore` or the rig's list)
- Rule: a project's task files may live in the git reference `refs/rig/tasks` of its own repository (not a branch: clone, `push --all` and
  `branch` never see it), written ONLY by `rigcore.common.taskstore` (private index, `commit-tree`, one compare-and-swap `update-ref`; every
  write names the blob it expects per path, a stale one is refused "<rel> changed meanwhile"; the lock is `<git dir>/rig-tasks.lock`, stale
  after 120 s; the bridge's script form puts payloads through files in chunks of at most 64 KB, never in arguments). `commit` NEVER writes the
  disk: the copy on disk is laid down by `sync` (and `rig-state`), and the pages of the panel write through `commit_copy` (= commit + sync).
  Operator door: `rig-taskstore {init,status,log,put,sync,replay,shadow,cutover,rollback}` (CT 109).
- Which revision a reader asks is decided in ONE place, `taskfile.place_rev` (where is the task now) and `taskfile.history_rev` (when did the file
  move). Nobody reads the store until the project SAYS it is on it, in one of two places and never both: its own tracked `.freellm/taskstore`
  (first line the word `store` - what a NEW project starts with, 2026-11-30, read from the base's COMMITTED tree and the MAIN tree, so no working
  copy and no room branch can move the project) or the rig's list `RIG_TASKS_STORE_PROJECTS` (env or /etc/rig.conf, data - `rig-taskstore cutover`'s
  door, for a project that lived on its branch first). `taskfile.marked_store` and `taskfile.cut_over` are the one reader; nothing infers it from
  the store ref's existence or from `docs/TASKS`' absence from the branch. A reader whose revision does not resolve says UNKNOWN, never open or done (`taskfile.rev_sh` / `rev_resolves`).
- Mirror and publication (step 2): `mirror-sync`'s TIMER (and a plain run) carries `refs/rig/tasks` and `refs/rig/best/*` to `/srv/git`, which is
  what restic backs up; the `reference-transaction` hook does not (a store write must not wait for a push); the list is the conf's `@carry` line.
  GitHub gets the base branch only: `rig-publish setup` sets `remote.origin.push` to the base on every tree with an origin, `rig-publish <project>`
  prints what it would send and sends nothing without `--yes`, and refuses `--mirror/--all/--tags/--prune/--delete` and a `refs/rig/` ref. No
  client `pre-push` hook (yorkie owns those in kontrl and vicus). Never push a project to GitHub by hand.
- History and the shadow (step 3): `rig-taskstore replay <project>` builds the store from `git rev-list --first-parent --reverse <base> -- docs/TASKS
  docs/plans` (`rigcore.common.taskreplay`): one store commit per base commit that changed a store path, the original author, committer, dates and
  subject plus a `base <sha12>` line, `index.json` left out, a room plan `docs/plans/PLAN-<task>*.md` stored under the store's own `plans/` directory. `--incremental`
  continues after the last `base` line, `--force` replaces. `rig-taskstore shadow <project>` is the dry run: it builds the store in a scratch repository
  that borrows the project's objects and compares every store commit with the base commit read another way; it writes nothing in the project.
  Measured 2026-10-23 on a copy of components/vue-edit-form-inputs (main, 110 first-parent commits): 40 store commits, 0 mismatches, and
  `taskfile.open_at_close` answers the same from the store and from the base for all 320 (done task, task) pairs. Nothing runs `replay` by itself yet.
- Readers (step 4): every git reader of a task place takes its revision from `taskfile.place_rev` / `history_rev` (shell: `rev_sh`, `show_script`):
  `taskdone.task_probe_script` (and through it leftovers, passfacts, `git.task_done_check`), `mergetruth.closed`, `taskfile._first_commit` /
  `open_at_close`, `state.inputs._on_base` / `_reopened` / `_project_dirs` (`taskfile.is_task_project`), `gate.check._task_file_body`,
  `review.static._bundle_task_file_text`, `merge.policy._carry_names` / `_carry_probe`, `panel.throughput`, `audit.taskfacts`, `overseer_facts`.
  A revision that does not resolve is UNKNOWN (`None`, "unread", an empty answer the caller reads as not known), never open and never done; `gone`
  from the base while the store holds the file open is UNKNOWN plus one notice (`taskdone.gone_notice`). Until a project is listed nothing changes.
  `tests/test_task_store_readers.py` holds the proof (a fixture whose base has no `docs/TASKS`) and the ratchet: a new line that names `docs/TASKS`
  to git (`show`, `ls-tree`, `log`, `:(glob)`, `$BASE:docs/TASKS`) outside the owner fails it. A new reader goes through `rev_sh` / `show_script`.
- Cut over to it (steps 5-9, pilot `components/vue-edit-form-inputs` on `task/studio-taskstore-pilot-20261129`, measured on CT 109 on 2026-11-29/30,
  nothing installed): ONE base commit takes `docs/TASKS` and any tracked `docs/plans/PLAN-<task>*` out of the index (`git rm --cached`, the files stay
  on disk as the store's copy) and writes `/docs/TASKS/` into the project's `.gitignore`; then `/etc/rig.conf` through `rigconf.set_values`; then `sync`.
  Rooms see that copy as READ-ONLY (`canvasroots.tasks_copy_closed` reads the project's own `.gitignore` line, and the canvas guards, the
  hook dispatcher's fail-closed rule and `shared-checkout-write-watch` ask the same question; a project on its branch keeps the carve-out it
  always had).
  A room's tree is seeded from the store at branch time (`git.seed_task_tree_script`), the panel's form editor writes the store with the blob it
  read (`taskedit`, 409 `stale` on a form that moved meanwhile), a task the owner files is ONE store commit of its new
  `proposed/<id>.md` (`taskwrite.add_task_write`: measured before 2026-11-30 on CT 109, that door still took the branch path and its
  `git add` refused the project's own ignored `docs/TASKS`, HTTP 500), and a merged task is closed in the store (`merge/finish`, `merge/conflicts`,
  `taskclose`) instead of being moved out of the branch. Runbook: `docs/rig/taskstore-cutover-runbook.md`; the panel's dry pass
  (`dispatch.mode` = `dry`) and the pause (`rig/rig-layout quiesce --apply`) are the operator's, and `cutover` says so. Exit codes: 0 done, 1 data or half done, 2 declined with nothing written.

### The core/rig split
- Rule: `free-llm` (this repo) is the private rig; the publishable core (gateway, `providers.yaml`, catalogue,
  `model-*` tools) is `free-llm`. The seam is `docs/contract.md` (version 1). The core measures and writes;
  it never notifies.
- Why: the rig carries one person's opinions, host addresses and inventories; a publication audit over one repo
  would have to cover the private half forever.
- Apply: the split is done (2026-09-15) and, since design step 2 (2026-10-19), the core is a dependency of this rig, not a second
  copy: `core/` is a read-only copy of `free-llm` pinned to one commit (`core.pin`), and the old gateway copies under
  `devtools-stacks/` are deleted. Compare against the core's `origin/main`, not working files. The old drift test
  (the core parity test and its allow-list) is gone with the copies it compared. Do not touch `/mnt/mega/free-llm-core` on the
  server (a partial mirror; deleting it would spread through MEGA to the owner's machine). Unverified: that server path (from memory,
  2026-09-28).
- Changing a gateway file (the rule, 2026-10-19): **fix it in `free-llm` first, then re-pin.** A file listed in `rig/core-bound.txt`
  (every gateway tool, proxy callback module, the planner, their units and shared libraries: `core/litellm`, `core/lib`, `core/systemd`,
  `core/policy`) is never edited in this repo: `tests/test_core_pin.py` and the merge gate refuse a hand edit of `core/`, and
  `tests/test_core_copy_parity.py` refuses a second copy under `devtools-stacks/` (the only two that exist are the checked copies rigcore
  keeps of `filestore.py` and `pkginstall.py`, which the rigcore package and its installer import by name; after a re-pin that changes
  one, copy the bytes into `devtools-stacks/rig-core/` in the same commit). The steps: (1) a worktree of `~/Domains/free-llm`
  branched from its `future`, the change and its test there; (2) a rig branch from `future`, `rig/core-pin <core-branch>
  --allow-unmerged`, plus any rig-side change, then a CT 109 slot with `pytest core/tests` where the core has them and the rig's gateway tests;
  (3) merge the core branch into the core's `future` and push it (`free-llm.git`), release it (the core's `main` fast-forwarded to that
  tested commit, `git push origin <sha>:main`: the server refuses a `main` not in `future`), `rig/core-pin origin/main` again; (4)
  `rig/rig-ship <sha>` (it maps `core/<p>` onto the live targets of the old path through `CORE_TO_OLD` and writes `/etc/litellm/CORE_PIN`).
  Briefs for gateway work say so and carry `project: free-llm-core` (the project name of the existing task files). The rig's own gateway-side files stay in `devtools-stacks/litellm/`:
  the live records (`config.yaml`, `providers.yaml`, `*.json`), the `rig-*` tools (`rig-notify`, `rig-api`, `rig-health`, `rig-run`,
  `rig-unit-failed`, `rig-inventory-local`), `oh-model-bench`, `oh-model-audit`, `hooks.env` and the drop-ins; they are changed here as before.
- Core-bound files: the gateway files listed in `rig/core-bound.txt` (now core/ paths) are the core's
  (`docs/research/2026-10-18-core-as-a-dependency-design.md`). They take no new rig-only coupling: no
  `rig-notify` call or `OnFailure=rig-notify` line, no `/mnt/mega` or private address, no task-id citation in a
  comment (say the reason in words), no import of `rigcore` or `rigconf`. The patterns are data in `rig/core-greps`;
  `tests/test_core_greps.py` is the ratchet, and fails when a count rises against `tests/core-greps-ratchet.json`; the core is read-only
  here, so a count falls when a re-pin brings a cleaner file, and the baseline is lowered in that re-pin commit:
  `python3 tests/test_core_greps.py --update` (on a CT 109 slot, like every test run). A gateway file the core gains is added to the list in
  the re-pin commit (`tests/test_core_copy_parity.py` fails until it is). The pin tool is `rig/core-pin`; "Switching the gateway to the
  pinned core" under section 4 is how the switch was made.
- This rig's names for the core's settings live in `devtools-stacks/litellm/hooks.env` (shipped to
  `/etc/litellm/hooks.env`), never in core code: `AGENT_CALLERS`, `SERVICE_CALLERS` and `CLIENT_CALLERS` (key aliases of the three caller classes, core
  `litellm/caller_classes.py`; they replaced `LANE_WAIT_CALLERS` and `ROOM_STICKY_CALLERS`, which are deleted as switches: the class says whether a caller is kept on the link that
  holds its prompt cache and how long it waits; this rig: agent = the 8-hex room keys, service = `oh-telegram-*`, client = `client-*,rig-ide,workstation,pc`; the policy `callers: {other: {wait: 0}, client: {wait: 0}}` in
  the live `providers.yaml` keeps the master key, every key no class claims and the client keys from waiting, as the narrowed `LANE_WAIT_CALLERS` did; delete `client: {wait: 0}` to give a client its 20 s), `LEAD_CALLERS` and `LAST_CHANCE_CALLERS` (key aliases that may call those lanes; core defaults are
  the lane names). Values are shell patterns, read at each decision by `callers.py`. A change to a core name
  (`room-*`, `oh-telegram-*`, `rig-lead`, `rung-last-chance`) is a change to this file, shipped BEFORE the code that reads it.
  An EMPTY value is an unset one in every core setting (core `lib/env.py` `first_set`, rule 11 of 2026-10-23): `NAME=` in the environment, a unit's `Environment=` or hooks.env falls through to the next source and
  the default. So `FREE_LLM_NOTIFY=` does not switch the hook off (name a hook that does nothing: `FREE_LLM_NOTIFY=/bin/true`), and an empty `*_CALLERS` gives the default, not "no caller" (name a pattern no alias has).
  A provider's day (what a pause, a per-day hold and a daily counter end at) is the core's `day_window`: the provider's own midnight, 00:00 UTC for a provider with no `adapter.day_zone`;
  `rig-stale-holds` reads a `paused:` `retry_after` through it.
  A provider added on a host goes in `/etc/litellm/providers-registry.local.json`, which `provider_map` lays over the
  shipped registry; never edit the shipped file on a host, an install replaces it. The proxy's executable is
  `LITELLM_BIN` (unit default `/root/.local/bin/litellm`, override in `/etc/default/litellm`); the core ships a default
  `MemoryMax` drop-in, and this rig's `litellm/92-memory-max.conf` sorts after it and wins.

### Never put project or package lists in a skill
- Rule: dependency facts come from the generated `shared-map.md` (`shared-map-gen`); skills carry rules only.
- Why: a hand-written list reads as authoritative while stale. Measured: "who uses a package" cost 1.08M input
  tokens without the map and 43k with it.
- Apply: when something is missing from the map, fix the generator. Briefs say "read the map before your first
  shell command".

### Shared layer imports
- Rule: `libs/@foundation` imports by bare name, so each consuming app must install and alias every package the
  shared layer uses (its vite config alias list).
- Why: a package used by the shared layer breaks an app's build even if the app never touched it.
- Apply: add the dependency and the alias in each app. In those containers `npm install` can fail; use
  `--no-save --no-package-lock --legacy-peer-deps`. `libs/@foundation/tools/barrel-default.cjs [--fix]` finds default
  imports of barrels that re-export names only. Shared libraries live in `libs/` (moved 2026-08-05).

---

## 4. Install procedure

### A rig timer that counts from its own service also carries `OnActiveSec` (2026-10-25)
- Rule: every timer unit in the repo with `OnUnitActiveSec=` or `OnUnitInactiveSec=` also has `OnActiveSec=` (relative to the timer's own
  activation; the value of its `OnBootSec=`, or `1min` when it has none). The existing lines stay. A new timer is a repo file
  (`*.timer`), never text inside an installer script: only a repo file is held by the test below. The ten timers of the pinned `core/`
  are owed the line in the free-llm repo (`core/` is never edited here); the test lists them and the list only shrinks at a re-pin.
- Why: a timer started mid-uptime (rig-layout quiesce/unquiesce, a ship) has its boot point behind it, and when its service has not run
  since there is nothing for `OnUnitActiveSec` to count from: `SubState=elapsed`, no next elapse, never again. On 2026-10-25
  `rig-gateway-watch`, `rig-hv-pull` and `mega-revert-watch` sat like that for hours. `OnActiveSec` makes every restart a base.
- Apply: `tests/test_every_timer_schedules_after_a_restart.py` holds it for `git ls-files '*.timer'`. `rig-failed-units sweep` (every host)
  reports an enabled, active timer with no next elapse in the same notice as a failed unit, and `rig/rig-layout unquiesce` starts the
  service of any timer it started that has none. Repair by hand: `systemctl start <the timer's .service>`.

### Verify by md5, and install from a trusted source
- Rule: before and after any install, compare the md5 of the live file with the md5 at `installed` (or the commit
  you are installing). Install from git (`git archive` piped over ssh), not from the MEGA mirror.
- Why: the MEGA mirror is not trusted for code, and an unknown live state means a hand edit or unfinished install.
- Apply: the `rig-change` skill is the procedure (idempotent patch scripts, md5 parity, restart, commit).

### rig-ship: one command to install a commit
- Rule: install a change to `devtools-stacks/` with `rig/rig-ship <sha> [--from installed] [--dry-run] [--yes]`, run
  inside WSL, not with a hand-written per-change script.
- Why: the hand scripts cost 5-10 minutes each and broke twice; this one checks live md5 against the base, stages and
  syntax-checks on the target host, backs up (`.bak-<date>-<sha8>`), writes via temp + mv, restarts each service once,
  verifies, then moves `installed` (branch, origin, main checkout, CT 109's checkout).
- Run it from a worktree, not the main checkout: it refuses (exit 2) when `rig/rig-ship` differs from HEAD or the checkout is
  MEGA-synced; `--from-synced-tree` is the operator's override ("Operator tools run committed code", section 2). Same for
  `rig/core-pin` and `rig/slot-test` (a tool you edited must be committed before you run it).
- Apply: `--dry-run` first. The path table is `TARGET_LISTS` in the script; a file it does not know is refused, never
  guessed (live-owned gateway state, baked-image stacks and per-host configs are refused with the procedure that owns
  them). Units get a daemon-reload and are never enabled; the enable command is printed. Tests: `tests/test_rig_ship.py`.
  A row this change adds for an existing repo file is a `create` (judged against the table at the base commit), not
  drift. The same holds for a row that gains a target for a file the diff does not list (a host added to an EXACT row,
  a unit added to `TARGET_LISTS` so the shared `rig-onfailure.conf` drop-in gains a `<unit>.d` copy): rig-ship compares the
  base commit's table with the new one over every file of `<sha>` (one `git ls-tree`, no per-row scan) and plans each new
  write target as `create` (or `already`), marked "new target of an unchanged file" - no installer is run for it
  (2026-10-19: serv1 never got `filestore.py`, ~60 drop-ins were laid by hand). A batch with nothing for any host (docs, tests, rig-only) still moves `installed` and the checkouts, after
  the ancestry check. A data file (.json/.yaml/.env/.conf) mapped into /usr/local/bin is refused; `providers-registry.json`
  is repo-owned and lives in /etc/litellm. A changed service is only reported unless `--restart-units` is given (then
  every active Type=simple one is restarted and named; never litellm.service). rig-ship writes to stdout only and no
  child reads its stdin: `| tee log` is fine, never put it in a pipeline that feeds ssh.
  Moved source (core design step 1d): a path under `core/` (the pinned copy of free-llm) is the same file as
  the old `devtools-stacks/` path, through the one table `CORE_TO_OLD` in rig-ship. Its targets come from the old
  path, its base blob is read from whichever place held it at the base, so a byte-equal move reads `already`, a move
  with a change is a `write`, and deleting the old copy is a skip ("moved to ..."), not a refusal (a file really
  deleted is still refused). Once `core.pin` exists rig-ship refuses (exit 2) when `<sha>:core` is not the tree it
  pins (lines `commit <sha>` and `tree <sha>`); until then that check does nothing. When core/ files ship, the pinned
  core commit is written to `/etc/litellm/CORE_PIN` on 104 and read back in VERIFY.
  Refused before any host is read or written (dry runs too): a commit that does not contain `installed` (nor its `--from`
  base) - a branch cut before a newer ship would put the older files back, so `git rebase installed` into it first; a commit
  that is not on `origin/future` (fetched first; branch model, section 3 "Branches") unless it is a rollback commit; a commit
  with `core/` and no `core.pin` (a rollback removes both and passes); a `core.pin` whose commit is not in the core
  checkout (`$CORE_PIN_REPO`, else `~/Domains/free-llm`; until the next release the old directory name `free-llm-core` when the new directory is missing), whose tree there is not the tree it names, or which is not
  on that checkout's `origin/main`. `--allow-unmerged-core` waives the last test, and the whole core check when there is no
  core checkout on the machine. Tests: `tests/test_core_pin_guards.py`. The rig's own base branch is `future`
  (`.freellm/branch`, since 2026-11-19), so the merge gate judges a rig branch against the development line; the gate
  also refuses a branch whose `core.pin` names a tree other than the branch's `core/`.
- Lock, journal, exit codes, parity and rollback (2026-10-19; `rig/rigship_journal.py` is the helper module beside rig-ship, tests
  `tests/test_rig_ship_hardening.py`):
  - **Lock and journal.** A ship that writes (not a dry run, not `--parity`, not `--rollback`) holds an flock on the operator machine
    (`$RIG_SHIP_STATE_DIR`, else `~/.local/state/rig-ship/ship.lock`): a second ship exits 5 and names the holder. Every step goes to
    `journal.jsonl` there (fsynced): `begin`, each phase, `host_begin` / `host_end` per host with the files it was about to write (and which
    of them it creates, and the installer it runs), the dispatch timer's stop and start, `end` with the exit code. A `begin` with no `end`
    while the lock is free is a dead ship (a kill, a WSL crash): the next ship prints `PREVIOUS SHIP DID NOT END`, deals with the dispatch
    timer (see "A dead ship's timer" below) and closes the entry (`exit: interrupted`). A torn last line of the journal does not cost the
    next entry. `--json` also gives the lock refusal (exit 5) and the recovery refusal (exit 4) a result line. SIGHUP and SIGTERM run the `finally` blocks, so a closed terminal still restarts the timer and ends the journal.
  - **VERIFY's panel probe** waits for a panel the ship restarted: `/api/now` up to 6 tries of 10 s with 5 s between (90 s; one cold
    start of ~20 took ~45 s, 2026-10-24), then a panel still down fails the verify. Tracebacks are counted before the probe.
  - **Exit codes** say how far a ship got: 0 shipped, verified, recorded; 1 written but VERIFY failed (or the hosts could not be read back),
    `installed` not moved; 2 refused, nothing touched; 3 live drift, nothing touched; 4 usage, an unreadable host before any write, a declined
    prompt; 5 another ship holds the lock; 6 failed while staging (no live file written; the dead-man timer could not be armed counts here);
    7 a write, installer, daemon-reload or restart failed, hosts may be partly changed (a failed write's per-host rollback prints its result); 8 shipped and verified but a record step (branch, push, main
    checkout, CT 109 checkout; `main` the branch is never a record step) failed or was refused. `--json` (with `--yes`) prints one JSON line per phase change (`plan`, `check`, `stage`,
    `write`, `verify`, `record`: running / ok / failed / refused / drift) and a last `{"event": "result", "exit", "reached", "phases", "log"}`;
    the human text is in `log`. After exit 8 the files are on the hosts: when `installed` did not move (a refused main checkout), put the
    checkout right and run the same `rig/rig-ship <sha> --yes` again (every file reads `already`, the record step runs); when it moved and a
    later step failed (push, main checkout, CT 109), finish that step by hand.
  - **Record step.** It is refused (exit 2 before any host is written; exit 8 if it happens at the end) unless the main checkout's HEAD is
    the old `installed` and detached - `git reset --mixed installed` there moves whatever branch is checked out - and the checkout has no
    `index.lock`. Put it right with `git -C ~/Domains/free-llm-studio checkout --detach installed`. "The main checkout" is the first entry of
    `git worktree list`: ship from a worktree of the main repo. From a standalone clone that entry is the clone itself - the tree rig-ship
    runs from - and the refusal says so (its note names the fix: `git -C <main repo> worktree add --detach .claude/worktrees/ship-<n> <sha>`).
  - **Dead-man timer.** Before `rig-autodispatch.timer` on CT 109 is stopped for a ship that changes CT 109, rig-ship arms a transient
    systemd timer there (`systemd-run --on-active=30min --unit=rig-ship-deadman-<sha8> systemctl start rig-autodispatch.timer`); a clean
    finish starts the timer and stops the dead-man. A WSL crash mid-ship therefore leaves dispatch stopped for 30 minutes at most. One
    ship's timeouts add up to about 57 minutes (writes 300 s a host, modelplan 600, rigcore 900, litellm-reload 300), so the dead-man is
    armed again - cancelled and armed with a full window - before every host after the first and before litellm-reload; a re-arm that
    fails is said so (a crash from there could leave dispatch stopped) and the ship goes on. If the dead-man cannot be armed at the start
    the timer is not stopped and the ship stops (exit 6). To cancel by hand: `systemctl stop rig-ship-deadman-<sha8>.timer` on CT 109.
  - **The library hold (2026-11-10).** A host step that runs a library installer (rigcore on CT 109, modelplan on LXC 104) holds, from
    before its first write until the installer is done, every active timer on that host whose service runs a file naming the library -
    read from the host's own unit list (`systemctl show -p ExecStart`, then `grep -I <library>`), never a hand list - behind its own
    dead-man (`rig-ship-hold-<lib>-<sha8>`, 30 min), and starts them again after, failed or not. Why: at 06:41 UTC canvas-lane-follow
    fired between the write of its new script and the rigcore install and failed on a name the new release adds. A hold that cannot arm
    its dead-man stops nothing and the ship goes on unheld (journal `timers_hold` with `timers: null`). Tests:
    `tests/test_rig_ship_holds_library_timers.py`. To release by hand: `systemctl start <timers>` then
    `systemctl stop rig-ship-hold-<lib>-<sha8>.timer`.
    2026-11-19 19:13 (ship 565489a1): the rigcore installer failed 2 s in, after `rig-autodispatch` and `review-server` were written; the ship
    started every held timer and the dispatch timer again at once and the 19:15 pass failed on a module only the new release has. Now a failed
    library installer is settled first (`settle_failed_library`): link on the new release = keep, link on the old = this host's writes rolled
    back from their backups; when that cannot be shown the host stays held (no timer, no dispatch) until the dead-man. The hold also waits up to
    90 s (`HOLD_WAIT_S`) for a run already begun (a held timer's service, a dispatch pass) before the first write.
  - **A dead ship's timer.** The next ship starts `rig-autodispatch.timer` only while the dead ship's dead-man is still `waiting`
    (nothing has started dispatch since; the dead-man is cancelled after); if it has fired (it started dispatch) or is gone, the timer is
    left alone - someone may have stopped it on purpose - and the dead-man is removed. A stop script of the dead ship still running on
    CT 109 is waited for (up to 30 s) before the dead-man is read. If the timer must be started and will not (masked, CT 109 down), the
    ship exits 4 and stays out of the way until `rig/rig-ship --close-stale` closes the dead entry by hand (takes the lock, touches no
    host, `exit: abandoned`; the dead ship's files stay pending). Look at `systemctl status rig-autodispatch.timer` first.
  - **`rig/rig-ship --parity [<ref>]`** (read-only, no lock): the md5 of every table target (files, installer-checked files, `CORE_PIN`)
    on every host against the file in `<ref>` (default `installed`). It lists each target that differs or is MISSING and exits 3 when
    there is any, 4 when a host could not be read, else 0. It does not cover the rigcore/modelplan releases or baked-image files (the
    last line it prints says so). `rig-ship installed --from installed --dry-run` reads no host (empty diff) and proves nothing about parity.
  - **After a failed ship** (VERIFY, write, record, or dead) every file it began to write is *pending*: the next ship also drift-checks
    each of them against its base, whatever its own diff changes - so a sibling candidate cannot ship green and move `installed` over
    unrecorded files. A pending file that is not the file at the base is `UNRECORDED FILES OF A FAILED SHIP` (exit 3). It stays pending
    until a ship ends 0. Re-ship the failed commit (`rig/rig-ship <failed sha> --yes`: its files read `already`) or roll it back.
  - **Rollback** of a failed ship (also a multi-commit one, a file it created, a table row it added; `git revert <tip>` covers none of that):
    1. `rig/rig-ship --rollback [<failed sha>]` (default: the newest failed ship of the journal). It builds a commit whose tree is
       `installed^{tree}` and whose parent is the failed sha (`git commit-tree`; no branch and no host is touched), prints its sha, and lists the
       files the failed ship CREATED from the journal, one `rm -f -- <path>` line per host.
    2. Remove those files by hand on the hosts: rig-ship never removes a live file.
    3. `rig/rig-ship <rollback sha> --from <failed sha> --dry-run`, then `--yes`. The diff failed..rollback is the whole of the failed ship,
       so every file it changed goes back (`classify` reads a file the failed ship never got to write as `already`). A file it created is a
       deletion in that diff; rig-ship accepts it - and only once it is gone from every host the table maps it to (still there: refused with
       the list) - when the journal names it as created by that ship, or, with NO journal, when the commit is a rollback (its tree equals
       installed's, which is what `--rollback` builds) and installed never had the path. A file the failed ship created as a new target of an
       unchanged file (a table row it added) is expected absent too, because the table of the rollback commit does not map it. The record
       step then moves `installed` to the rollback commit, whose tree is the old `installed`.
    4. **Shipping the feature again.** `installed` is now the rollback commit, which contains the failed ship, so rig-ship will ask the
       feature branch for `git rebase installed` - and that rebase brings in the rollback's reverts: the feature is silently gone from the
       branch. Right after the rebase run `git revert --no-edit <rollback sha>` (`--rollback` prints both lines); the revert puts the feature
       back on top of the rebase, and the branch ships as an ordinary change.
    A failed ship from before the journal existed has no created-files list in `--rollback`'s output (the commit still accepts the deletions
    as above): compare `rig/rig-ship --parity` after the rollback.
  - **Rollback date.** The write script prints `STAMP <yyyymmdd>` (the host's date naming its `.bak-<date>-<sha8>` backups) and a
    rollback within the ship uses that date, not today's, so a write before midnight and its rollback after it restore the backups instead
    of deleting live files; an existing file with no backup is left alone, and a rollback with no stamp is not attempted.

### Switching the gateway to the pinned core (design step 1c)
- Rule: the gateway half of the rig becomes a pinned, read-only copy of `free-llm` at `core/`, written only by
  `rig/core-pin <core-ref>` (it rewrites `core/` and `core.pin` together and commits `core: pin <sha8>`). The switch is that
  one commit, shipped once. That commit kept the old copies under `devtools-stacks/`, byte-equal, so nothing on any host
  changed: rig-ship read every file `already`, and its only write was `/etc/litellm/CORE_PIN` on 104. Step 2 deleted the copies
  (next subsection).
- Why: a hand-kept port drifted (49 shared names, 48 different). With one pinned tree and three mechanical guards the core
  cannot fall behind unseen: `tests/test_core_pin.py` (tree hash of `core/` against `core.pin`, plain Python, works in a
  tar-loaded slot, skips with no `core.pin`), `tests/test_core_copy_parity.py` (no copy of a core file stands outside `core/`,
  but the two checked helpers rigcore imports by name, and every core gateway file is on `rig/core-bound.txt`),
  and the merge gate `rigcore.merge.policy.core_pin_gate` (a branch that changes `core/` without `core.pin`, or deletes
  it, never merges; it applies wherever the base has a `core.pin`, so it names no project). rig-ship refuses (exit 2) a
  commit whose `core/` is not the pinned tree.
- Tools built for it: `rig/core-pin` (`--dry-run`, `--rehearse`, `--allow-unmerged`; tests in `tests/test_core_pin_tool.py`),
  rig-ship's rows for `core/lib/{filestore,envfile,pkginstall,env,notify,...}.py` (they keep the targets of the rig copies
  they equal and never run the rigcore installer), `core/litellm/modelplan/**` and `model-plan` (the planner installer is
  staged from `core/litellm` when the commit has `core/`, from `devtools-stacks/litellm` otherwise; an installer whose files
  only moved byte-equal is not run), and a skip with a reason for core files this rig never installs (`ollama-watchdog`, the
  core's `model-audit`, its docs, tests, `install/`). `tests/test_rig_ship_core_switch.py` proves the dry run reads `already`
  for all ~150 files and writes nothing.
- Before you start (stop if any is false):
  1. The core `main` holds the port, pushed to the mirror, and the core has what the rig still lacks there: `allowance-rename`
     (core-bound, not in the port), the genericised `measured-rating.service`/`.timer` of the port differ from the rig's copies
     (the dry run shows two `write` rows, daemon-reload only; converge them first, in either direction, and ship that), and
     `lib/notify.py` still names `rig-notify` in three comments.
  2. The `rigcore` gate is live: `rig-ship <prep sha>` of the commit that carries `core_pin_gate` (installer: CT 109), so the
     rule binds the switch branch itself and every branch after it.
  3. `rig/core-bound.txt` lists every gateway file (it now includes `allowance-rename`, `measured-rating.*`, `lib/env.py`,
     `lib/notify.py`) and `tests/core-greps-ratchet.json` is current.
- Procedure (in WSL, in a worktree of a branch cut from `installed`):
  1. `rig/core-pin --rehearse <core-sha>`. It builds a dangling commit (`installed` + `core/` + `core.pin`; no branch, index or
     file changes) and runs `rig-ship <it> --dry-run`. Expected: no `REFUSED`, no `DRIFT`, no `installer:` line, every row
     `already live`, one `CORE_PIN ... write core commit <sha12>` row, `skip` lines for core docs. Anything else stops the switch.
  2. `rig/core-pin <core-sha>` (a commit on core `main`; `--allow-unmerged` is for an integration branch only). Read it:
     `git show --stat HEAD` shows `core/**` and `core.pin` only, and `git diff installed HEAD --stat -- devtools-stacks` is empty.
     The pin runs the planner goldens first (`tests/test_model_plan_golden.py` on CT 109, ~1 min) and REFUSES, rolled back, when they
     are red (the pin changed the planner's output): `rig/core-pin --no-goldens <core-sha>`, then re-record with `rig/slot-test <slot>
     tests/test_model_plan_golden.py --golden-update`, copy the slot's `tests/golden/model_plan` back (the refusal prints the command),
     read `git diff tests/golden` (only the pin's intended changes), commit it with the reason and rebuild the baseline.
  3. In a CT 109 slot: `tests/test_core_pin.py tests/test_core_copy_parity.py tests/test_rig_ship_core_switch.py
     tests/test_rig_ship.py tests/test_core_greps.py tests/test_merge_gate_core_pin.py`. Then the full `rig/slot-test c1c --full`
     once (`/root/suite.sh` is retired), and its "failures not in the baseline" list must be empty.
  4. From the repo root: `git merge-base --is-ancestor installed HEAD` and `rig/core-pin --rehearse <core-sha>` immediately
     before, then `rig/rig-ship <sha> --dry-run`, then `rig/rig-ship <sha> --yes`. Back up the live timer before any push
     (see the design doc, section 7). It writes `/etc/litellm/CORE_PIN` (one line, the core
     commit) and nothing else, reads it back (`CORE_PIN on 104: <sha12> OK`), and moves `installed`.
- Verify: (a) the dry run of step 1 and of `rig/rig-ship <sha> --from <sha>^ --dry-run` after the ship are all `already`, with the
  CORE_PIN row `already live`; (b) `ssh root@192.168.1.152 "pct exec 104 -- cat /etc/litellm/CORE_PIN"` equals the `commit` line
  of `core.pin`; (c) rig-ops `deploy_parity` has every row `match` (nothing was written, so this is a regression check; since step 2
  the rows name the `core/` files, and a `core.pin` row compares `/etc/litellm/CORE_PIN` with the `commit` line of `core.pin`);
  (d) gateway liveliness 200 and the panel `/api/now` 200, which rig-ship's VERIFY already prints.
- Retire `rig-carry-tools` (done in step 2, below, as a shrink, not a plain disable). It is `rig-carry-tools.timer` (+ `rig-carry-tools.service`,
  oneshot, `/usr/local/bin/rig-carry-tools`) on serv1, enabled and active, hourly. It carries two things. TOOLS (the live 104
  tool into the mirror's `devtools-stacks/litellm/<tool>`) is what `core/` replaces. FILES (`config.yaml providers.yaml
  providers-registry.json health.json usage.json guard.json bench.json bench-big.json quality-index.json reliability.json
  model-catalog.json`) are live records, not core files. Measured 2026-10-18: `guard.json` is read from the mirror by
  `room-outcome-audit` and `canvas-lane-follow`, `config.yaml` by `rig-autodispatch`, `quality-index.json` by
  `rigcore/review/independence.py` and the studio-bridge mount; `health.json` and `providers-state.json` have their own carrier
  (`provider-request-carry`), `usage.json` too (`litellm-usage-push`), and `config.yaml providers.yaml guard.json bench*.json
  quality-index.json reliability.json model-catalog.json` have none. `systemctl disable --now rig-carry-tools.timer` would freeze
  those for four readers. So it shrinks: in the commit that deletes the old copies (step 2) `TOOLS` is empty in
  `devtools-stacks/host-scripts/rig-carry-tools` (`RIG_CARRY_TOOLS` names one for a test) and `providers-registry.json` is out of
  `FILES`; ship it to serv1 with rig-ship, run `ssh root@192.168.1.152 "systemctl start rig-carry-tools.service"` once and read the
  journal. Disable the timer (`ssh root@192.168.1.152 "systemctl disable --now rig-carry-tools.timer"`; undo `enable --now`) only after
  every record has a carrier of its own. Until the shrunk script is shipped, the old carrier still runs on serv1 and would write every
  live tool into the mirror's `devtools-stacks/litellm/` again as untracked files: ship it before, or with, the commit that deletes the copies.
  Task: `docs/TASKS/done/rig-host-2026-10-18-retiring-rig-carry-tools-would-freeze-the-live-records-the-mirror-serves.md`.
- Rollback: before the ship, drop the branch (`rig/core-pin` only commits). After the ship the hosts differ only by
  `/etc/litellm/CORE_PIN`: `git revert <switch sha>`, `rig/rig-ship <revert sha>` (every deleted `core/` file has its twin at
  the old path, so the deletions are skips, not refusals), then remove the stale record by hand
  (`ssh root@192.168.1.152 "pct exec 104 -- rm /etc/litellm/CORE_PIN"`). Nothing else was changed on any host, and the timer was
  never touched, so nothing needs re-enabling.
- Day to day afterwards: change gateway code in a worktree of `free-llm`, merge to core `main`, push to the mirror, then
  `rig/core-pin origin/main` on a rig branch. Never edit `core/` by hand: the tests and the merge gate stop it. The rule and the steps
  are under "The core/rig split" (section 3), "Changing a gateway file".

### The rig stops carrying its own copies of core files (design step 2)
- Rule: after the pin, the gateway files exist in this repo once, at `core/`. The 155 copies that `rig/core-bound.txt` listed under
  `devtools-stacks/` are deleted (blob and mode of each were checked equal to its `core/` file before), and every reader of them reads the
  `core/` path. The list now names `core/` paths. A change to a gateway file is made in `free-llm` and arrives by re-pinning.
- Why: two copies drifted once (49 shared names, 48 different) and a copy that is edited and never reaches the core is lost at the next
  pin. With one copy a stale gateway cannot be tested, shipped or read by an agent by accident.
- What moved: the test suite (`conftest.GATEWAY_DIR` = `core/litellm`, `GATEWAY_LIB` = `core/lib`, `CORE_SYSTEMD`, `RIG_GATEWAY_DIR` for what the
  rig keeps; `conftest.gateway_tree()` for a guard that scans the whole gateway, `gateway_file(name)` for a list of mixed names; a
  test of a finished one-shot install script (`*_install*.py`, `*_patch.py`) still reads the history of the old path by sha, which is
  right); `rig/mcp/hosts.toml` (the gateway rows name `core/` paths; a `core.pin` row with `repo_line = "commit"` compares
  `/etc/litellm/CORE_PIN`); `devtools-stacks/rig-core/shared-copies.json` (the sources are `core/lib/filestore.py` and `core/lib/envfile.py`);
  `oh-provision` (reads `$CORE_DIR`, default `core/` beside `devtools-stacks/`: envfile and filestore from `core/lib`, `provider_map.py`
  from `core/litellm`, the core's units from `core/systemd` before the rig's own); the root `install.sh` and `setup.sh` (they install from
  `core/` and from the rig's `devtools-stacks/litellm`); `rig/model-plan-live-diff`, `rig/modelplan-state-map` and the move tool's default
  (`_movelib.py`: read the planner at `core/litellm`; a move itself is made in a core checkout with `--package-root` and `--source`);
  `rig-carry-tools` (see its section above); the ratchets (`rig/core-bound.txt`, `core-greps-ratchet.json`, `persisted-writes-ratchet.json`,
  the strict owner list of `test_flow_builders_ratchet`; the scans of `test_single_writer`, `test_one_door_for_json_stores`, `test_policy_writers_take_turns`,
  `test_no_private_addresses_in_working_code` and the other guards read `core/` as well as `devtools-stacks/`). Removed with the copies:
  the core parity test and its allow-list, `make-core.sh`, `core-manifest.py` and `split-inventory.py` (the inventory of the split is kept in `docs/core/split-inventory.md`).
- Kept in both places, on purpose: `filestore.py` (`devtools-stacks/rig-core/rigcore/common/filestore.py`, imported as
  `rigcore.common.filestore` all over the rigcore package) and `pkginstall.py` (`devtools-stacks/rig-core/pkginstall.py`, imported by the
  rigcore installer beside itself). The rigcore release is laid from a git archive of `devtools-stacks/rig-core`, which has no `core/`.
  They are checked copies: `tests/test_core_copy_parity.py` holds them byte-equal to `core/lib/`. rig-ship gives their `core/` and
  rig-core paths the same targets, and the rigcore installer still runs for a change of the rig-core one only.
- The record step removes what a commit deleted: `git reset --mixed` only moves HEAD and `git checkout installed -- <path>` cannot
  restore a path that is not in `installed`, so without this the 155 copies would have stayed on disk as untracked files in
  `~/Domains/free-llm-studio` and, through MEGA, in `/mnt/mega/free-llm-studio` (rig-mirror-drift alarms, rooms reading stale code, an installer
  laying a stale copy after `core/`). rig-ship now removes each path the shipped commit deleted, in the main checkout
  (`refresh_checkout_files`) and in CT 109's checkout (`REMOVE_DELETED_SH` in the bundle script), when its bytes are still the old blob
  (line endings aside), and prints `removed ... (deleted in the commit)`; a file someone edited is kept and listed. Tests:
  `tests/test_rig_ship.py` (real repositories). A copy left behind by an older ship is removed by hand: `git status` lists it as untracked.
- Installers: root `install.sh`, `setup.sh` and `oh-provision` lay the core's files first and the rig's own after, and never a rig file
  that has the name of a core file (a stale copy cannot win). `install.sh` lays `core/lib/*.py`, `provider_map.py` and `gateway_store.py`
  into `$PREFIX/lib/free-llm` (what model-probe, model-prune, model-watch, ... import by name) and the planner through
  `core/litellm/modelplan-install` (release named after the pinned core commit). Tests: `tests/test_install_never_prefers_a_stale_copy_of_a_core_file.py`.
- rig-ship on this commit: every deleted copy is a skip (`moved to core/...`: its twin is at the commit), never a delete on a host and
  never a refusal; no installer runs for them. What it does write is only what was edited and is installed: `oh-provision` and `rig-autodispatch` (109) and
  `rig-carry-tools` (serv1). `rig-core/_movelib.py` and `rig-core/shared-copies.json` are in no rigcore release, so rig-ship skips them
  (a change to either used to run the rigcore installer, which swaps a release and restarts review-server and studio-bridge).
- The carried registry: the gateway publishes `/etc/litellm/providers-registry.merged.json` (`provider_map.publish`: the shipped registry plus the
  host's overlay, with `_hash`; written by `provider-apply`, `litellm-reload` and the install), `litellm-usage-push` copies it into the mirror's
  `devtools-stacks/litellm/`, and the panel (`review-server`, `rigcore.panel.carried_registry`, `rigcore/panel/now.py`) and `rig-autodispatch` read that
  file and nothing else: no `docs/` fallback. A missing copy is "registry not carried" on the providers page, a copy that fails its hash is refused
  (`tests/test_registry_has_one_installed_copy.py`, `tests/test_carried_registry.py`). The file is a record, ignored by git (`.gitignore`); the tracked
  registry is `core/litellm/providers-registry.json`. CT 109's `provider_map` imports `identity.py` (rig-ship and oh-provision lay it beside it).
- A reader with no gateway module (the panel host) takes who a model is and what it costs from the catalogue, not from a rule of its own (standing rule,
  2026-11-10; identity R4/R5): core `litellm/catalogue_stamp.py` writes `identity` (`product`, `line`, `family`, `name`) and `price_class` (`class`, `source`)
  beside every row of `model-catalog.json` (`model-catalog` and `provider-discover` call it), and `rigcore.panel.allmodels.ident_of` / `models.settled_free`
  read the stamps. The models table merges rows of every provider by `identity.family`; a row with no stamp is its own model and unknown-priced. The panel's
  `modelident.py` and its price rule (kinds, free accounts, flat billing) are deleted. Test: `tests/test_panel_reads_catalogue_stamps_2026_11_10.py`.
- Which provider a spend row names is ONE answer (standing rule, 2026-11-09): core `identity.of_spend` / `identity.spend_lane` / `identity.spend_account`, from
  the endpoint, the route and the deployment the `model_id` answers at - never the log's provider column, which on a failed call is the LAST link's
  (12% of a week's failed routes had another `api_base` than their `model_id`; a request that exhausted its lane has no deployment at all). A request that
  exhausted a lane is `Who.lane`: its own row by error class, never a provider. Every reader (`model-reliability`, `model-usage-json`, `model-health`,
  `llm-stats`, `provider-state`, `identity-shadow`, and any new one) asks it; the core's `core/tests/spend-row-identity.py` fails when another file names the
  column. A rig-side reader of the spend log does the same through `identity`, and never decides a provider from a raw field.
- "Is this row free" is ONE answer (standing rule, 2026-11-10): core `identity.price_class` (a deployment: the planner's stamp `model_info.price_class`),
  read through `provider_map.row_price_class` / `entry_price_class` or `modelplan.quota.row_class`; the lanes' free/paid key and a spent window's scope
  read `identity.costs_nothing` (free, or an included row its subscription rates at nothing: Copilot's 0x models are `included`, owner 2026-11-10).
  No tool tests a `:free` suffix, a vendor marker or a zero cost by itself; the core's `core/tests/spend-row-identity.py` fails on a new reader of a row's
  free flag and on a deleted free rule coming back.
- A store or a live chain files a deployment under ONE key (standing rule, 2026-11-10): `identity.store_key` (`<store name>|<deployment key>`, the
  account the address proves), never a route string two providers share; an address no entry proves keeps the route, never a guess. A reader takes the
  store key first and a legacy route while a store still holds one (`limits.store_keys`). A provider's model listing is registry data
  (`adapter.listing`, `provider_map.listing`, `listing_price.listed_items`): a tool holds no parser of one provider's listing.
- Rollback: `git revert` the step 2 commit puts the copies back (they equal `core/`), then `rig/rig-ship <revert sha>`: every restored file
  has its twin, so it reads `already`. Restore the old `rig-carry-tools` on serv1 by shipping the revert.

### rigcore installer
- Rule: install the `rigcore` package with `devtools-stacks/rig-core/install --ref <sha> --source-dir|--source-tar`
  (runs on 109 as root); `--rollback` undoes it.
- Why: it is idempotent and refuses to overwrite a live file whose md5 differs from the installed release's record,
  and it keeps release directories so rollback is one command.
- Apply: use `--dry-run` first. Install several consecutive commits together once per batch, then run the live
  checks once.

### A new room starts on any fit link of its lane, not all on the head (`room_start`, 2026-11-03)
- Rule: the planner writes `model_info.room_start` weights on the links of a lane it would let lead (core `stability.room_start_fit`; the
  head bars stay the planner's), books each link its share of the lane's demand, and `room_sticky` picks a new agent room's HOME by a
  weighted rendezvous hash of its key over those links minus live holds (quota, cooldown, failing mark); every pin rule returns to the
  home. Clients (IDE keys) keep the head. Policy `room_start.mode`: `equal` (default, owner), `rating`, `outcome` (shadow), `off`
  (today's behaviour, proven identical); `room_start.ab: [equal, off]` buckets rooms for a concurrent A/B. Each covered request carries
  `spend_logs_metadata.rig_room_start` (mode, home, home_model, start, fit, first). Design: docs/research/2026-11-03-room-start-spread-design.md.
- Apply: a lane whose fit set is one link is unchanged (on 2026-11-03 only `reasoning` had two). Read the A/B by mode and home_model:
  rooms, success share, cache share of first calls, cuts and 429s.

### A reviewer room's chain holds only readers at the bar, not the author's model (merge-gate step 6, core `reader_bar`, 2026-11-04)
- Rule: `start_reviewer` writes `review_reader` (`independence.reader_ask`: the author's models - the reviewed turns' and the whole room's real
  shares, `pick.reader_exclude` - and the pick's `bar`) into the reviewer's record BEFORE the create; every writer of the room's spend header
  (`provision_room`, the panel's `/api/dash/room-key`, `switch_profile`) reads it there (`dispatch.room_reader_of`) and sends it as `reader`.
  The gateway's `room_sticky` then walks only the groups of the lane chain that hold a route that is not the author's model (deployment key,
  family or exact index key) and is rated at the bar (core `rating_match`), and its deployment filter keeps only those routes inside them.
  A chain with none stands as it is (fail open, `reader_bar: ... fail open` in the gateway journal). A fresh room on the author's own model
  (`fresh_same`, `review_second_same`) excludes nothing. Each reviewer call's spend row carries `rig_reader` (fit, open, out, min, excluded).
- Rule: the lane is picked by its chain's readers when no head is at the bar: `independence.choose_reviewer_lane` asks `readers_at_bar(only=lane)` of each lane whose head is under the bar and picks from the
  lanes whose chain (rows and `-fbN` links) holds a non-author reader at it (`chain_reader`, reason `CHAIN_READER`); `reviewstrength.assess` rates that round by the reader. A head at the bar still decides.
  Why: 8 of the 18 weak rounds went to a lane with no reader while another reviewer lane's chain had one.
- Switch: hooks.env `READER_BAR=off` on LXC 104 (read per request, no restart) restores today's routing; the rig keeps sending the ask.
- Why: replay of 671 judged rounds (10-15..11-04; core tests/reader-bar.py): weak 291 -> 18 (250 by an at-bar non-author reader of the
  round's own chain, 23 by the fresh-room rule), no strong round loses its reader. The judge's rating reads the index's `names` too
  (`independence.named_keys`; core `quality-index-build` writes them): a2a909a1 was refused for `mistral/mistral-large-4-0` "rating unknown".
- Later (step 7): the weak-round machinery (`answered_under_ask`, `reask_second`, `SAME_FIRST`, ...) is deleted once this holds 7 days.

### A working room is told its budget (`nudges.nudge_budget`)
- Rule: the bridge sends a running work room one fixed-wording message at 50, 75 and 90 percent of the larger of its steps/`max_iterations`
  and its chain's calls/call ceiling (`common.budget`, setting `BUDGET_RUNGS`, `off` disables): numbers, "wrap up", run the DONE WHEN calls, report.
- Why: room 902c23b8 ran 300 steps and died at the cap with no source change; nothing in its context carried a number. A hook cannot do it
  (a pre-tool hook's output is dropped, a post-tool hook cannot rewrite an observation), and a line on every observation would cost tokens
  on every call. A user message through `room.inject` lands at the end of the history, so the cached prefix is untouched.
- Apply: steps are the room's own action events counted by the bridge, the limit is read once from the canvas; a rung that could not
  speak (inject cool-down) is retried next cycle. Rooms say "the rig saves your files": the room cannot commit.

### A reviewer is paced like a room; a step-limit end is a void round
- Rule: a running reviewer gets the same budget rungs as a work room (`supervise.reviewpace` -> `nudges.nudge_budget(role=reviewer)`, the same
  `BUDGET_RUNGS`) with reviewer wording: "N of M steps used, K left. Submit your verdict now with what you have ... Run no more tests." The same
  test call made `REPEAT_TEST_AT` (3) times since the last change to the tree gets the existing loop advice (`supervise.testloop`,
  `common.testruns`), for rooms and reviewers. A reviewer that ends on `MaxIterationsReached` with no verdict is a void round
  (`void_why: max_steps` in the round history, `review_rounds` does not move), is NOT sent the "your verdict was text" nudge (that woke 180df90e
  for 39 more steps), and its last test run goes into the next reviewer's brief (`review.spent`, kept on the task record as
  `review_carried_test`, used only while the head is the same).
- Why: reviewer 180df90e (kontrl-api-40, 2026-10-18) used 80 of 80 steps on 97 terminal calls and 22 `run_tests` (13 for one filter, nothing
  changed between), called a tool that does not exist, never submitted; the task waited for a second reviewer that started from zero.
- Apply: a reviewer has no binding, so what was said to it is kept on its own goal record (`budget_*`, `testloop_told`, `pace_ts`). The pass
  speaks only to a `running` reviewer: a message with `run` would resume a stopped one. Text a model reads is in the model catalogue
  (`budget_hint_reviewer`, `loop_tail_reviewer`, `review_prior_test`); text a person reads is in en/uk (`nudge.reviewer_budget_told`,
  `nudge.tests_repeated`, `review.reviewer.max_steps*`). Deploy = rigcore install only (loop, review, supervise, common modules).

### An agent reviewer reads one packet the rig prepared, then at most ten named doubts (`rigcore.review.packet`, 2026-10-22)
- Rule: `start_reviewer` reads the diff, every changed file and the check's result once and hands the reviewer one markdown text: the task's DONE, the
  check and its result ON THIS HEAD (`check_head`; an older head's result is "has not run on this head yet"; a red run carries the tail of its output),
  the task's `files:`, the earlier findings, the three-dot diff (regenerated files left out) and each changed file with line numbers - whole when at most
  400 lines, else its hunks with 15 lines of context and an outline. Up to 6000 characters it is the end of the brief; larger it is
  `<tree root>/REVIEW-PACKET-<task8>-<head8>.md` (outside every repository) and the brief says `cat` it in one call. Never over 28000 characters (the
  agent's tool output is cut at 30000). The brief then allows at most 10 more tool calls, each for a doubt the reviewer can name, runs the check once
  only when the packet says it has no result on this head, and submits. The packet is masked (`scrub.mask_known` + `git.SECRET_SHAPES`), a secrets
  file by its name is named and not shown, and the file goes when the reviewer is retired. No packet (nothing read, a write that failed) = the old brief.
  The step limit (`REVIEW_ITERATIONS`) and the 50/75/90 percent nudges stay as the safety net.
- Why: 47 reviewer rooms of 14 days (spend rows by room key, read-only on CT 109): median 13 model calls, a quarter 39-112, and two second reviews of
  a 4-file diff made 58 and 44. The few recorded reviews show the steps going to finding files, reading the diff in pieces, `cat`-ing the touched files
  and looking for how to run the check.
- Apply: what a packet held is on the reviewer's goal record (`review_packet`: path, chars, inline, check_missing, head) - measure the next 14 days
  against the 13/39-112 above by the same spend read. The knobs are constants at the top of `review/packet.py` and `review/brief.py` (`TOOL_BUDGET`).
  Deploy = rigcore install only (review modules).

### What a reviewer notices that does not block becomes ONE improvement task per merged task (`rigcore.review.improvements`, `rigcore.panel.improvefile`, 2026-10-22)
- Rule: a reviewer returns two lists. `findings` (blocker/major, anchored, at most five) gate the merge exactly as before. `improvements` (kind: refactor, tests,
  style, readability, other; `where` path:line of a changed file; `what` -> the exact change; at most 8) never block and never reach the author as findings; the
  brief says they cost no tool call ("never spend a tool call looking for one"). The tool is `submit_review_v3` (a client tool is registered globally by
  name: a changed schema is a new name; v2 and v1 are still read). The static reviewer's JSON has the same `improvements` key. `landing.land_review_round`
  keeps them on the task's record (`review_improvements`, by `finding_hash`: a later round replaces an item, never repeats it; 20 at most) after dropping
  what is not about a changed file at a line, what the arbiter dismissed for the task (`review_dismissed`) and what a blocking finding of the round already says;
  `review_dropped` still counts them as `dropped_minor` and the round's `filter` adds `improvements_kept` / `improvements_dropped`.
  Once a room of the task has MERGED, `panel.improvefile` (a sweep every 120 s in review-server, thread `improvements`) writes
  `docs/TASKS/proposed/<task>-improvements.md` ("Improvements after <task>", `parent:`, `source: review`, `severity: minor`, `generated_by: review-improvements`,
  one numbered line per item) through `split.commit_files` (commit by `rig-review`). An improvement the rig already applied from the reviewer's own patch is not
  listed (`improvements.to_file`; see "A reviewer's small exact fix is applied by the rig at once" below). It drops what an improvement task of the project already lists - proposed,
  queued or rejected (a rejection is a dismissal) - updates its own file in place when the task lands more, and adds nothing once the owner has queued, done or
  rejected it. It is a proposal: the dispatcher reads only the queue, so nothing is dispatched until the owner moves it there on the Proposals page.
- An improvement task with nothing left to do does not land on the owner (2026-11-03; an improvement task is told by `generated_by: review-improvements`,
  `taskfile.is_improvement_task`, never by the `-improvements` id): (1) a room that left no commit and whose outcome note names EVERY numbered item as already
  applied / in place / not applicable (or "all items already in place"; any "except", "still", "remaining" voids it) is closed as done by the audit
  (`audit.judge.close_nothing_left`: one commit moving the file to `done/` with an `## Outcome` that lists the items; no `empty` mark, no park); (2) its `check:` on an
  existing test is `regression`, not `check_green_on_base` (`measure.base_class`, so `onbase.dispatch_verdict` and the readiness door agree; a base that is red
  holds it as `check_base_unrunnable`); (3) an item the reviewer's applied edit made (`review_patch_log` verdict `applied`, kept though a later sighting replaces the
  item's own `applied` mark) is left out of the file (`improvements.without_applied`, read by the sweep and `render_improvement_task`). An ordinary task keeps its
  `empty` and `check_green_on_base` parks. Check: `rig/slot-test <slot> tests/test_improvement_task_nothing_left_2026_11_03.py`.
- A task file is never a file of a task (owner, 2026-11-20): `taskfile.is_task_path` (anything under `docs/TASKS/`) - `render_improvement_task` leaves it out
  of `files:` and `screen_improvements` drops an item that points into one; `split.validate_plan` takes it out of a stage's `files`/`new_files`. Why: eight
  queued efi `-improvements` tasks named the task file of the stage they followed, which had moved to `done/`; the readiness door refused each of them
  (`files_missing`) on every pass for weeks. The eight were fixed through the panel's task-edit door the same day (one owner commit each).
- A refused advance leaves nothing behind (2026-11-20): `split.commit_files` puts back what a failed `merge --ff-only` wrote into the checkout
  (`taskstore.undo_failed_advance`: only while HEAD is unmoved and only content this commit wrote). Why: at 03:49:35 the improvement filer's advance in pie-js wrote
  the tree and the index, then failed on a lock the bridge's merge held ("remove the file manually to continue"); the proposal stayed STAGED and every
  pie-js task (100) was held `canon_dirty` from then on.
- A dead queue is said (owner, 2026-11-20): `rig-autodispatch` - open tasks (this rig's own repo not counted, `explain.DEAD_NOT_COUNTED`) and no eligible task
  for `dispatch.dead_queue_hours` (6; 0 off) -> the journal line `dead queue: 0 of N open task(s) eligible for H h - <code> [<project>] <n>, ...`,
  `dead_queue` in last.json (and `pool.zero_eligible_h`, the Now page's pool), one notice per window (kind `dead_queue`, category holds); rig-health-daily's
  summary adds `Черга мертва: ...` for the day. Why: 0 eligible of 235 open (106 held) was found by a review, not by the rig.
- Why not at each round: a task that is abandoned, split or re-planned leaves no improvement task behind. Why `proposed/` and not a setting: nothing is spent
  on an improvement nobody asked for; a project setting that lets the dispatcher take them when its queue is empty is a follow-up
  (`docs/TASKS/proposed/rig-review-2026-10-22-improvement-tasks-may-fill-an-empty-queue.md`).
- Apply: the review packet also carries the project's own validate and lint result on this head (`packet.checks_section`: what the gate already measured with
  the checkers the project declares - eslint, tsc, phpstan, phpcs, ruff - none invented; a result of another head reads "NOT measured on this head").
  Look at `/proposed` for the new rows; `improvements_filed` on a room's record says what was done (`filed`, `updated`, `nothing_new`, `exists`). Measured
  over the 14 days before: 229 landed rounds, 35 merged tasks, `dropped_minor` 0 (the old tool could not say it), 7 dropped as style-only, 2 merged tasks
  with any - so the count is the new reviewers' to show; read `review_dropped.improvements_kept` after a week.
  Deploy = rigcore install (review, panel, gate, findings, common) + restart of review-server (`rig/rig-ship`); the bridge picks the new tool name up with its
  next reviewer (a reviewer created before the install keeps `submit_review_v2`: its verdict is read all the same).

### A reviewer's small exact fix is applied by the rig at once, per project, on by default; the reviewer is never the fixer (`rigcore.review.patchapply`, project setting `project.review_fixes`, 2026-10-27, 2026-11-02)
- Rule: a reviewer gives its fix as `patch`, a unified diff against the head it read, with every blocking finding AND every improvement whose fix is a few
  lines it is sure of (`brief.PATCH_RULE`, asked by the tool's schema, by one `patch:` line of `brief.FINDING_RULE` in the agent brief and by the static
  prompt; tool `submit_review_v5` - v4 to v1 still read; the static JSON has the field on both lists; the text form is a ```patch N``` block).
  `findings.clean_patch` keeps only what `git apply` reads. An author's fix round carries each unapplied finding's patch as a ```diff block after the
  numbered items (`fixround.patches_block`).
- Rule (2026-11-02, later): the fix is asked for as `edits`, not as a diff. The first day both patches that came were `not_clean` ("patch does not apply":
  models get a diff's line numbers and context wrong), so tool `submit_review_v6` (v5 to v1 still read, `patch` included) carries `edits: [{file, find, replace}]`
  on a finding and on an improvement (`brief.EDITS_RULE`; the agent brief's one `edits:` line, the static JSON). `find` is an exact snippet of the file at the
  reviewed head that occurs ONCE; the rig reads the files at that head (`patchapply.read_files`), builds the diff itself (`findings.build_patch`), counts its
  changed lines against `review.patch_max_lines` and takes it the same way as a diff (task's files only, `git apply --check --recount`, one commit, a re-check
  by another reader). A `find` that is not there or is there twice is `not_clean` with `find_missing` / `find_ambiguous` (also `file_missing`, `no_change`,
  `unreadable`) in the item's `why` of `review_patch_log`; `rig/review-rounds-report` counts them in `patch_verdicts` as `edits_<verdict>` and
  `edits_not_clean_<reason>`. A finding keeps the built diff, not its edits. A reviewer created before the install keeps its tool version (v5 `patch`) and is read
  as before. Check: `rig/slot-test <slot> tests/test_review_fix_find_replace_2026_11_02.py`. Task:
  `docs/TASKS/done/rig-review-2026-11-02-a-reviewers-fix-is-a-find-and-replace-not-a-diff.md`.
- Rule: ONE switch, the project's own `project.review_fixes` (Projects page, a project's settings: the flag "reviewer's fixes at once"; on unless the owner
  turned it off; stored in the project's entry only when off). It replaced the rig-wide `review.patch_apply` (gone from the registry; a value left in a
  store is ignored). When a round lands with a verdict (`ok` or `changes`), `review.landing` asks `patchapply.apply_round` BEFORE it saves the verdict and
  publishes the gate. A patch qualifies only when it writes just the task's files (`gate.rounds.outside_task`, the round guard's own scope rule), changes
  at most `review.patch_max_lines` (40 since 2026-11-02, the owner: the reviewer knows the fix; 7 days of shadow had no patch refused for size) lines, and passes `git apply --check --recount` on the reviewed head in the room's own clean tree (room not working,
  one project). On: the qualifying patches of the round's findings and of the improvements that round gave go in ONE commit by `rig-review`; the findings
  and improvements are marked `applied` - no author round for such a finding (`findings.unapplied` is what the round, an heir's note and the stale-`changes`
  sweep read), no improvement task for such an improvement (`improvements.to_file`, read by `panel.improvefile`). Off: the same verdicts are recorded and
  nothing is applied. Either way every judged round is logged (`review_patch_log`: per item `no_patch`, `too_big`, `outside`, `not_clean`, `clean`,
  `applied`, an improvement's item flagged `improvement`; `author_round_saved`; `mode` `on` or `shadow`). An improvement's patch text is dropped once its
  round judged it (`patch_lines` stays). A patch that does not qualify goes the old way: the finding to the author with its patch, the improvement into
  the improvement task after the merge.
- Rule: the REVIEWER IS NEVER THE FIXER OF RECORD (whoever wrote a change is never its only reviewer; a static reviewer cannot edit): the rig applies, the
  reviewer is recorded as the patch's author (`review_patch_by`, excluded from the next pick by `independence.pick_for_task` until a round lands on a later
  head), and the moved head gets the gate and a re-review of only that commit (`review.recheck`: the earlier findings and the applied improvements say what
  the rig applied). After a `changes` round whose every finding was applied, no author round is sent; after an `ok` round whose improvements were applied,
  no verdict card is sent and the approval stays bound to the head it judged (`review_ok_head`): the branch moved, so the merge waits for the re-check of
  the rig's commit (`merge.policy.review_approval_stale`, `landing.drop_stale_approval`) and no second review is asked for the old head. At most
  `SIDE_CAP` (2) applied rounds a task (`fixbudget` kind `patch`) - which also ends a loop of approval, commit, re-check with new improvements; a round
  guard reset still applies to the rig's commit like any round.
- Rule (one path for a stale approval, owner 2026-11-20): an approval is bound to its head both ways - `landing.drop_stale_approval` drops it when the
  branch moves and RESTORES it (`review_ok_dropped` -> `review_ok_head`) when the branch is back on exactly that head; a dropped approval on another head
  is `review_stale` in the gate (`policy.review_approval_stale`) and in `refusal.refusal_gate` (`refusal.dropped_approval`), so the rig reviews again
  and no owner card says "the review approval is not valid on this head". Why: f59dbf19 (pie-js-30 ... s3) - approved 26343c52, the reviewer's patch moved
  the head, the approval was dropped, the round guard reset the branch back to 26343c52 (the patch made a test red), and the owner got a `merge_refused`
  card for a head that WAS approved, while 9f67880b with the same sentence waited as the rig's (`check_unmeasured`).
- Why: 14 days to 2026-10-27 (`rig/review-rounds-report --days 14`, numbers in the task file): 45 of 198 reviewed rooms had a fix round, 163 rounds were
  reset as worse in 51 rooms, a `changes` round was followed by an `ok` in the same room only half the time, and an author's fix round changed a median
  172 lines while 30 % of the findings named one line and a short exact fix. 7 days to 2026-11-02: 212 rooms reviewed, 26 fix rounds (median 91 changed
  lines), 54 rounds reset as worse; findings with a patch: agent 12 of 94, static 0 of 68; shadow verdicts clean 7, not_clean 3, no_patch 2, 8 patch
  rounds, 6 author rounds would have been saved. Owner, 2026-11-02: on by default - the reviewer that knows what to do right now should do it at once.
- Apply: nothing to switch - every project reads on; turn a project off on the Projects page. Measure on 2026-11-16 with `rig/review-rounds-report
  --days 14` on CT 109 against both tables above (fix rounds, rounds reset as worse, `patch_rounds`, `patch_verdicts` - improvements as
  `improvement_<verdict>` - and `recheck_*` after a rig commit); a project whose re-checks after rig commits come back `changes` is the one to turn off.
  Deploy = `rig/rig-ship` (rigcore: findings, review, panel, common, i18n; review-server restarts so the Projects page lists the flag and the operator card
  drops `review.patch_apply`); the bridge picks `submit_review_v5` up with its next reviewer (one created before keeps v4 and is read all the same, its
  improvements without patches). Check: `rig/slot-test <slot> tests/test_review_fixes_applied_by_project_2026_11_02.py
  tests/test_a_finding_carries_its_fix_2026_10_27.py`. Task: `docs/TASKS/done/rig-review-2026-11-02-a-project-applies-the-reviewers-own-fixes-by-default.md`.

### Baked-image stacks need a rebuild
- Rule: a stack whose code is `COPY`'d into its image (serverkit-mcp, conversation-mcp, websearch-mcp, snippet-mcp)
  is not updated by copying the file and `docker compose restart`. Rebuild with `docker compose up -d --build`
  and verify with `docker exec <container> md5sum /app/<file>`.
- Why: on 2026-10-11 serverkit-mcp was "installed" by file copy; the container kept the old `server.py`, two
  features stayed dead for a day, and a matching host md5 proved nothing.
- Apply: read the compose file first (bind mount or COPY). `devtools-stacks/host-scripts/baked-files` classifies
  and rebuilds, `stack-update.sh` runs it, and `deploy_parity` has container rows.
- rig-ship installs a baked file itself (toolchain packs G1, 2026-10-25): a changed file that `baked-files check` lists
  as baked is written into the stack's build context on CT 109 (`/opt/stacks/<stack>/<file>`, backed up like any
  write), then `baked-files sync --stack <stack>` rebuilds the service, and VERIFY reads the container's md5. A failed
  sync fails the ship. The stack's Dockerfile or compose file is still refused (`docker compose up -d --build`)
  unless its live copy already holds the change: a stack file of a `docker compose` stack on CT 109 (studio-bridge, agent-canvas, proxy,
  searxng, ntfy, playwright-mcp) whose `/opt/stacks/<stack>/<file>` md5 equals the blob, and `host-scripts/rig.conf` when every KEY=value line
  the commit adds or changes is in `/etc/rig.conf` on every host, are settled as `already live` (a `skip` line of the plan, read-only checks;
  2026-10-26). A stale or unread copy still refuses the ship, with the reason. The legacy `openhands/skills/` is deleted (2026-11-21; its rig-ship row stays a skip for old commits): its live twin is
  `openhands-canvas/skills/`, the one source. The other byte-identical copies went the same way (`litellm/rig-inventory-local`, `host-scripts/shared-perms-guard`,
  `app-host-scripts/shared-perms-guard.service|.timer`: skip rows in rig-ship, the kept file ships to the same hosts) and `tests/test_no_identical_copies.py` holds
  the rest to a count that may only fall. `systemd/openhands-serve.service` (the retired server's unit, disabled) is a plain
  write to CT 109.

### Client tools are versioned by name
- Rule: when a canvas client tool's parameter schema changes in `bridge.py`, bump the version in its name
  (`ask_user_v1` to `ask_user_v2`) and keep the reader accepting the old name while old conversations live
  (`ASK_TOOL` for what is registered, `ASK_TOOL_NAMES` for what is parsed).
- Why: the canvas registers tools globally by name; a changed schema under the same name answers every new
  conversation with a 422, so no reviewers get created and the symptom reads as a review problem.

### Gateway files on LXC 104 have one writer each and one lock order
- Rule: `config.yaml`, `providers.yaml` and the quarantine go through `gateway_store` (`update_config`, `update_policy` / `write_policy`,
  `update_yaml`, `restore_config`): each takes the plan lock (`/run/model-plan.lock`), reads the file again once the lock is ours, and
  installs atomically. The JSON stores (`guard.json`, `quota-state.json`, `usage.json` ...) go through `update_json` (read-modify-write, the
  store's own `<file>.lock`) or `write_json` (a whole replacement by the store's only owner). Lock order everywhere: plan lock first, a
  store's lock second, never the reverse; a callback given to `update_json` / `plan_limits.update` must not call a function that takes the
  plan lock. The plan lock is re-entrant inside one thread; another thread of the same process waits for it.
- Why: `rig-model-2026-10-03-five-policy-writers-share-no-lock`. A run that read a file, probed for minutes and wrote its copy back whole
  erased the other writers' changes (`model-prune` did this to `quarantine.yaml`, non-atomically and unlocked, until 2026-10-18).
- Proof: `tests/test_policy_writers_take_turns.py` (N threads and N processes writing one file all land; the lock-order scan),
  `tests/test_single_writer.py` and `tests/test_one_door_for_json_stores.py` (no hand-written write). New writer of a gateway file: use the
  door, never `open(..., "w")`; a long run that edits what it read earlier uses `update_policy` / `update_yaml` / `update_json`, whose callback
  sees the file as it is now. Open: a script that reads a store with `read_json` and later writes it with `write_json` is safe only while it
  is the store's one owner and runs one at a time (own lock); a second writer of such a store must move to `update_json` first.

### One policy loop: the policy writers are stages of `model-policy`, one write and one plan a pass (core, 2026-11-10)
- Rule: on 104 the tools that write `providers.yaml` or ask the planner on a clock run only as stages of `model-policy.timer` (every 5 min),
  in this order: the deciders quota-watch (5 min), quota-replan (5 min), model-daily-cap (30 min; `--recheck --recheck-max 3` at 03:50
  instead), model-refusals (10 min), litellm-unpin (04:20), last-chance-scrub (10 min); then the measurers model-guard (`--rotate` 45 min; the
  full sweep at 04:55 instead) and model-repair (2 h). The cadences, arguments, environment files and budgets are the old units', in one table:
  core `model-policy` `STAGES`. What the deciders decide is ONE write of the policy and ONE `model-plan --apply --write` a pass, and every
  stage that asked gets that run's real exit code; a measurer's repair is a planner run of its own (it measures after it). Their ten timers are
  gone (`rig/policy-loop-cutover` disabled them and moved the files to `/var/backups/rig-retired/<date>/`); their services stay for a run by
  hand. A tool run by hand, from the panel, by `systemd-run` (model-guard's paused re-check) or by `rig-stale-holds --lift` (which runs
  model-daily-cap and model-repair) writes and plans by itself, as before: the door is open only inside a `model-policy` process.
- The other rules that decide "when the policy or the config is rewritten" (found 2026-11-10, left as they are): the panel's owner actions
  (`provider-apply`, `model-favour`, `model-setup`, `allowance-rename`: at once); `model-prune` (10:20) and `model-watch` (09:20), config rows
  only, through `update_config`, no plan (a 45-60 min prune run inside the loop would hold the 5-minute quota path); `model-autoroute` (weekly,
  its own verified plan and rollback); `measured_rating` (hourly, a narrow plan at most every `PLAN_REQUEST_HOURS`); quota-replan's
  `model-plan --adapt` (each pass, timeouts and marks in place); and `litellm-reload`'s debounce, the one place a write becomes a restart.
- Why: until 2026-11-10 ten timers ran these eight tools on their own clocks, each write its own planner run and proxy restart. Measured
  2026-11-07..10: the deciders take 1-4 s at the median (192 s at most, their plan included), guard 3 s (79 s), repair 19 s (208 s), so one
  process in series fits the 5-minute tick. model-repair stays a stage, not retired: it re-planned four lanes whose head answered prose to a
  tool call on 11-05..09, while model-guard skipped most passes on its budget gate and rated that same head fit.
- Apply: `model-policy --status` (each stage's last run, exit, next due; `policy-loop.json`); the journal is one unit, a stage's lines carry its
  name (`journalctl -u model-policy | grep 'guard:'`); `model-policy --only guard` runs one stage now. A new policy writer on a clock is a row of
  `STAGES` in the core, never a timer. Ship the core change with `rig/rig-ship`, then `rig/policy-loop-cutover` (the host step rig-ship does
  not do: enable the loop's timer, retire the old ones); the way back is `rig/policy-loop-cutover --rollback`. Tests: core
  `core/tests/policy-loop.py`, `tests/test_one_policy_loop_2026_11_10.py`.

### LiteLLM and the canvas move only to their pin; the updater is the one migrator (design 2026-10-26 third-party updates, t1-t3)
- Rule: `rig-update litellm` and `rig-update canvas` with no version install the pin, the `[third_party]` tables of the release manifests
  that rig-ship installs on serv1 in `/usr/local/lib/rig-update/pins/` (with the LiteLLM lock). A pin moves only by a commit to the
  manifest. Another version needs `--off-pin --why "..."` and is journaled in `history.tsv` as `components.<name>.drift`; the next
  release pins it or a newer one. `DISABLE_SCHEMA_UPDATE=true` stays in 104's `/etc/litellm/.env` (`rig-update litellm --schema-switch`),
  and a version move refuses without it. The ledger is made once with `--baseline-only` and the drift repaired with `--migrate-only`, a dump
  before each, no restart. A LiteLLM lock is regenerated with `rig-update litellm --freeze-lock FILE`, never edited by hand.
- Security: an advisory against the installed LiteLLM is reported by `rig-update status --notify` as an URGENT notice when it is High or
  Critical (CVSS 7 or more, or the advisory's own word; score and id shown), once per advisory id and installed version (not per text), again
  every `RIG_UPDATE_SECURITY_RENOTIFY_DAYS` (3) while open. It names the SMALLEST release that fixes every open advisory (the newest is only an
  aside) and prints the working command: `rig-update litellm <fix> --off-pin --why <ids> --post-install /usr/local/lib/rig-update/litellm-local-fixes
  [--idle gateway]`. The `--idle gateway` part follows the setting `updates.security_gateway_idle_only` (default on): a security upgrade gates on
  in-flight gateway requests, not on idle rooms, which a busy rig never has (GHSA-7hp6-4w63-5g45 stayed open 22 days behind that wait).
- Why: LiteLLM after 1.99.0 migrates its own database at every boot unless told not to, and an unlocked reinstall re-resolves ~130
  packages under the core's patches (design sections 0.1, 5.0).

---

## 5. Rooms and agents

### Room-state checks include the rooms' own errors
- Rule: every room-status answer includes the canvas `AgentErrorEvent`s grouped by message (from
  `/root/.openhands-canvas/agent-canvas/conversations/*/events` on CT 109), with counts, affected rooms and the
  "Available: [...]" tool list of any "Tool 'X' not found" error.
- Why: on 2026-10-14 a clean-round room ran on the canvas default profile with no ServerKit tools and burned
  22.7M prompt tokens unable to run a test; the panel showed only "the review asked for changes".
- Apply: a worker room without `run_*` tools is a rig defect, not a model mistake.
- Tool: `room-outcome-audit --room-errors <full cid>...` prints exactly that grouping (read-only, by event kind, tool and
  message prefix, with the panel's `fail_kind`); the audit also keeps it on a task's mark (`errors`). The canvas
  ignores `kind__eq` on `events/search`, so a reader pages the whole log and filters the kinds itself.

### A settings-built room's tools are trimmed by data, from measured calls
- Rule: the tools a room built from the settings (`rigcore.dispatch.TOOL_PROFILES`, picked by `pick_profile`) is shown are
  `TOOL_PROFILES` minus the `rooms.<profile>` entry of `/etc/openhands/worker-tool-profiles.json` (`drop_tools`, `drop_mcp`,
  and a `serverkit` allow-list sent as `?tools=` to serverkit-mcp). The file is read on every room start: copy the repo's
  `devtools-stacks/etc-openhands/worker-tool-profiles.json` to 109 (md5 equal), no restart. The code reading it
  (`room_profile`) ships with `rig-core/install --ref`; without an entry nothing changes. The worker keys (`profiles`,
  `roles`) still need `canvas-worker-profiles` after an edit.
- The canvas's settings are one file, `devtools-stacks/etc-openhands/canvas.json` (rig-canvas-2026-10-05): `canvas-apply --check` on CT 109 is the
  read-only diff of the live canvas (MCP servers, agent profiles, worker profiles) against it, exit 1 when any differ; `canvas-apply` applies
  through the three writers, restarts nothing, and a running room keeps the profile it started with. `canvas-verify` and the timer-less
  `oh-pending-flush`, `oh-sandbox-reap`, `oh-conversation-monitor` are deleted.
- Why: 86 retained canvas conversations (58,050 events, 2026-09-24 .. 2026-10-18) called `workflow`, websearch_*,
  context7_* and conversation_* 0 times and browser_* 4 times; a `full` room carried 68-69 schemas (~79k characters,
  ~19k tokens) on every call and used 7 of 36 ServerKit tools.
- Apply: re-measure before adding a tool back or dropping another (the counts are `ActionEvent.tool_name` per
  conversation, offered tools from the `SystemPromptEvent`). Never drop `terminal`, `file_editor`, a runner a task
  `check:` maps to (`checkplan.plan_check`); the migration and app tools may sit behind the proxy below.

### Rare ServerKit tools sit behind find_tool/call_tool; a room asks for a tool set with need_tools_v1
- Rule (the proxy): a `rooms.<profile>` entry has `serverkit` (the long list, what an older rig-core or serverkit-mcp keeps using) and
  `proxy_serverkit` (the short list). rig-core gives a room the short list, `?tools=<short>&proxy=1`, only when the live serverkit-mcp lists
  `find_tool` for that URL (`dispatch.serverkit_proxy_listed`: one `tools/list`, 3 s timeout, cached 2 min; no answer, an old image or
  nonsense all mean "no proxy"), else the long list - so no install order strands a room without `list_apps`, `compose_*`, `start_app`,
  `run_php`, the migration tools. With the proxy the server adds `find_tool(query)` (the hidden tools matching the words, with their
  schemas; no words: every hidden name, one line each) and `call_tool(name, args)` (args checked against the real schema, a mistake comes
  back as one sentence naming the argument; the call then goes through the same library guard, under the real tool's name, as a direct one).
  A tool a task `check:` maps to is in both lists. Delete `proxy_serverkit` to list the long list always.
  `canvas-worker-profiles` can pass a worker profile's own `proxy` key on (none set: a worker's 8-13 tools cost less than the pair).
- Rule (need_tools): `need_tools.sets` in `worker-tool-profiles.json` maps a set name, PER OFFERING PROFILE (the canvas profile the asking
  room runs on), to the profile its heir runs on; a room gets the client tool `need_tools_v1(set, why)` when some set has an entry for its
  profile, and not when it is the heir of a room that already used the upgrade. `rigcore.supervise.needtools` reads the call and hands the
  task over (`handover._hand_over`, `agent_profile=`): one branch, same task, the heir's first message says what was asked and why, the card
  notes it. At most one upgrade per task (`tools_upgrade` on the heir's record, carried, and `heir_profile` keeps the profile); an unknown
  set, a second ask and a set the room has get one sentence back and no room; a canvas that cannot say which profile the room runs on is
  asked again next pass. The schema is static: a changed schema is `need_tools_v2` (client tools are registered by name).
- Rule (a library room never leaves the lib guard): `lib` and `lib-site` (worker-lib plus the browser) carry `profile=lib` on their
  serverkit-mcp URL (`guard: lib` in the profile row, written by `canvas-worker-profiles`): no e2e or suite of a consumer. A library task's
  upgrade targets only profiles whose guard is `lib`; the pass refuses any other, and `heir_profile` returns the library profile for a record
  that names an unguarded one (`default` and `worker-site` run e2e on a consumer's canonical checkout and have remove_app/host_reclaim).
- Why: the SDK cannot add tools to a live conversation, and a hidden tool is only useful if its schema can be had when it is wanted.
  A client tool answers only "dispatched to client", so the proxy had to be an MCP tool and the room-level ask a client tool.
- Apply, in this order (each step is safe on its own; the order only decides when the saving starts): (1) serverkit-mcp rebuilt
  (`baked-files sync`; `docker exec serverkit-mcp md5sum /app/server.py`); (2) worker-tool-profiles.json to 109 (md5, read per room start;
  an old rig-core reads `serverkit` only, the long list); (3) `canvas-worker-profiles` (writes `worker-lib-site` and the `serverkit-lib-site`
  MCP entry with `profile=lib`; idempotent - before (4), or a `need_tools` target the canvas does not offer is answered "cannot start a
  room"); (4) `rig-core/install --ref` (dispatch, needtools, supervise.needtools, loop, handover, i18n; restarts studio-bridge); (5) `rig-ship`
  for `skill-on-tool.py` (a hook, read on each call) and `room-tool-block`. No canvas restart: no `rig-tools` patch changed; new rooms see the
  lists at once. Measure with `room-tool-block` (per room kind: tool block chars, calls, failed calls and rate, the proxy pair's own calls;
  `--listing URL` for what an MCP URL lists): compare the first `full` rooms after the install with the baseline in the task file.

### The hygiene gate warns about big source files
- Rule: a branch that adds a source file, or makes one longer, past `hygiene.big_file_lines` (default 600, panel setting,
  0 = off) gets an advisory `big_file` finding naming the file and its line count: it reaches the review bundle, the card
  and the Telegram footer, and never blocks a merge. Generated and vendored paths and the project's `.freellm/readignore`
  are skipped.
- Why: three pie-js rooms read a 3,058-line file whole and finished empty (2026-09-29).

### A room can outlive its tree
- Rule: when a canonical project tree has staged changes, look for a running room whose `working_dir` is missing.
- Why: a merge or goal-watch retire removed the worktree but left the conversation running; resumed, every hook
  failed "Hook command not found" (counted as not blocked), the agent ran `git checkout` in the canonical tree,
  and `git-guard` (which refuses only at `reference-transaction`) let files and index switch. It looks like MEGA
  or crash damage but every staged blob equals a stale `mirror/task/...` ref.
- Apply: save the staged diff as a patch before restoring the staged paths to HEAD. The fix lives on branch
  `fix/room-escape`, installed 2026-10-14 (`installed` = cbbc7296 (archive: «Test: a released path is judged gone only when the .worktrees root is…») at that time).

### A remover asks the room's live status, and says every removal of a tree a conversation still references
- Rule: no remover deletes the worktree of a room the canvas says is running, or paused while its heir is pending, and
  an answer with no status is not "gone" (only a 404 is). A remover that JUDGES a room gone or idle (`rig-worktree-gc`,
  `room-superseded-close`'s three passes, `sk-worktree gc` through its roster, the panel's `abandon` for a rig timer) reads the
  status NOW, right before the removal, never a timestamp or the list it began with. A remover that acts on a decision
  (merge teardown, empty-branch drop, handover release, the panel's release and leak sweep) stops the room first and KEEPS the
  tree when the canvas does not confirm the stop. Every removal of a tree whose conversation the canvas still knows is one
  line, `tree-removal: <remover> room <cid8> (<status>) - <path> - <why>` (journal of the remover, bridge log, or the panel's
  `actions.log`): `grep tree-removal` answers "who took this tree".
- Why: room d6eb44ce (2026-10-14, `Stale file handle`): the auto-merge's teardown removed its tree at 04:16:22 (merge ledger
  `merges.jsonl`) and the room, in `error`, was woken again at 04:19:01; no scheduled remover touched it (`rig-worktree-gc` kept
  it "room is error" at 04:01 and listed it next at 12:05, `room-superseded-close` closed 0 rooms, `rig-stale-holds` only
  reports). The resume path was closed the same day (`room_may_run`); this closes the removers.
- Apply: the predicate is `rigcore.common.treekeep` (`keep_why`, `pending_heir`, `removal_line`); `rig-worktree-gc` keeps its own
  copy of the status rule (a host script that must run before the rigcore installer). `sk-worktree-rooms` writes the roster
  from EVERY page of the canvas list and refuses to write a cut-short one (it read one page of 100 before). `rig-stale-holds`
  and `rig-apphost-gc` have no door to a room tree (tests pin it: a slot that links a room's tree loses the link, never the tree).
  A new remover adds a case to `tests/test_a_room_keeps_its_worktree_while_it_runs_2026_10_19.py` with a running room's tree.

### The tree sweep and the tree restore share one rule of "healthy", and neither depends on `$HOME`
- Rule: a tree is healthy when `<tree>/.git` is a file and `git rev-parse HEAD` resolves in it - `rigcore.git.TREE_HEALTH_ARGS` (restore) and
  `rig-worktree-gc` `tree_healthy` (pinned equal by `tests/test_rig_worktree_gc_one_health_2026_10_21.py`). Every git call of a root-run host
  script that reads a canvas-owned tree (uid 10001) carries `-c safe.directory=*`: a systemd service has no `$HOME`, so the global config is not read.
  A clean tree the rig re-added less than `RESTORED_GRACE_S` (6 h) ago is not removed. A salvage never overwrites an earlier one. A sweep that
  re-adds a tree (`room_may_run`, `ensure_task_tree`) asks it only of a room that will really get the round, after the cheap refusals.
- Why: 2026-10-19..21, 13 old rooms had their tree re-added ~45 times each and removed every hour as "broken (git cannot read it)" (757 verdicts
  in two days, since the first run on 09-28): no `$HOME`, so "dubious ownership"; a dirty tree was tarred and `rm -rf`ed instead of kept, and the
  tarball was overwritten by the next, clean one. `journalctl -u rig-worktree-gc | grep -c "broken (git cannot"` should now read ~0.

### Ended rooms are deleted, not just marked
- Rule (2026-10-26): the hourly `room-superseded-close` DELETES an ended room through the panel's own `delete` (one door, `end_room`; the
  conversation, its key and its tree go, the BRANCH stays; never a branch). Ended is what the existing rules say, no second definition:
  a superseded attempt (`rigcore.superseded`), a reviewer whose room is over or replaced (`places.subject_over_why`, `places.ended_reason`), a
  room whose task is done or merged, an unexplained pause nobody resumed (`rigcore.unexplained`). The grace is the registry value
  `rooms.ended_grace_hours` (24): silence before the room goes; a room whose task is done or merged (rule `task_done`) goes after the shorter
  `rooms.done_grace_hours` (6; owner, 2026-11-20), every other category keeps the 24. The passes are live by default; the registry rows `rooms.stale_sweep_live` and
  `rooms.pause_sweep_live` turn each back to "only list" (they replace `STALE_SWEEP_DRY_RUN`, `PAUSE_SWEEP_DRY_RUN` and `STALE_SWEEP_HOURS` in
  `rig.conf`).
- The tree decides what happens first (`treekeep.tree_reading`): clean (only untracked files the hygiene junk list `HYGIENE_JUNK_DEFAULT` says are
  generated: `node_modules`, `coverage/`, `*.log`...) - deleted; real uncommitted work - saved (`work.patch` of tracked changes, the untracked
  files) under `ROOM_BACKUP_DIR` (default `/var/lib/rig/room-backups`)`/<date>/<cid8>`, then deleted; a broken worktree (HEAD unreadable or empty,
  or every tracked file missing) - tarred without `node_modules`, then deleted. A reviewer is never kept for its tree (it writes nothing).
  The saved copy is pruned after `rooms.backup_keep_days` (30). The logs carry NAMES only, never content.
- Never deleted: a room the canvas says is running now, or paused while its heir is pending (`kept`), one a person stopped by hand, one the
  panel says is the owner's turn, the recommended attempt, a room of a paused project (unless its task is done), a room whose work could not
  be saved, a room the panel refuses (`code: working` - a room is working on its task; it is tried again next pass).
- Quiet: each delete is one `room delete <cid> -> 200 why=room-gc ...` line in the panel's actions log (and `room-gc: deleted` in the journal).
  No Telegram notice: the daily summary (`rig-health-daily`, «Кімнати: ... прибрано (видалено) N, тем Telegram видалено M», and a morning line when N > 0) carries the counts.
- Telegram topics (owner, 2026-11-20): the topic of a deleted room is deleted too, by the bridge, not by `room-superseded-close` (the bindings, the bot token and the
  one writer of `state.json` are the bridge's): `rigcore.telegram.topicgc.gc_tick`, in its own bridge thread (`loop.topic_loop`, not a step of the events loop: a cycle of that takes minutes), every 10 minutes. A binding whose conversation
  the canvas no longer lists AND answers a clean 404 for is an orphan: its topic gets `deleteForumTopic` (the bot lacks the right: `closeForumTopic`; a topic Telegram no longer
  has: only the binding goes), then the binding (tombstoned), the task registry entry and the cards naming it are dropped. This one rule covers a room deleted a minute ago and the
  backlog of earlier ones: at most `GC_PASS_LIMIT` (20) topics per pass, so a backlog does not meet Telegram's rate limit, and a 429 ends the pass and the next one waits its
  `retry_after`. Only a topic the rig made for the room is touched: its binding has a conversation and the `topic_name` label of `create_topic`/`rename_topic`, in a group chat, not
  General. Never: the rig topic, the owner's `notify_chat` topic, a topic any live room (a reviewer too) speaks in through its binding, its card or its TASK's registry topic (one
  topic per task: a deleted attempt does not take its heir's topic), a conversation the canvas still lists or could not answer a 404 for (a canvas outage deletes nothing). Quiet: one
  row per topic in `/data/run-snapshots/topic-gc.jsonl` (the bridge's actions log: `{at, chat, thread, cid, result: deleted|closed|gone, why: room-gc}`) and one bridge log line; no
  notice. `rig-health-daily` counts the `deleted` rows of the day. Tests: `tests/test_room_topics_are_deleted_with_the_room_2026_11_20.py`.
- Why: 2026-10-26 the operator deleted 40 of 100 rooms by hand (31 reviewers stalled on a hung route, 9 older attempts); the old passes marked
  only, skipped every tree holding an untracked `node_modules`, and listed instead of acting (dry run). Task:
  `docs/TASKS/done/rig-room-2026-10-26-ended-rooms-are-deleted-not-just-marked.md`. Tests: `tests/test_ended_rooms_are_deleted_2026_10_26.py`.

### The icon of a room's Telegram topic says its state
- Rule (owner, 2026-11-20): `rigcore.telegram.topicicons.icon_tick` (in the same thread, every 2 minutes) sets a custom-emoji icon on the topic the rig made for a live room
  (`editForumTopic` with `icon_custom_emoji_id` only: the name stays, the icon's colour cannot be changed after creation and is left). The state is the panel's own
  vocabulary (`rigcore.panel.states`, read from `/api/now`; a room the page no longer lists but `/api/dash/rooms` calls merged is `merged`). Telegram allows only the
  icons of `getForumTopicIconStickers`; the set is fetched once a day and cached. THE table is `topicicons.ICONS` (icon key -> the emoji to look for, best first; the first
  one the set has is used) and `topicicons.STATE_ICON` (state -> key): queued/waiting = clock, working/deciding = lightning, needs (the owner's turn) = question mark, reviewing =
  eyes, mergeable = check mark, merged = chequered flag, paused = zzz, gaveup (failed/blocked) = exclamation. A state with no emoji in the set keeps the topic's icon.
- Change-only: the last icon per topic is in `topic-icons.json` (`/data/run-snapshots`, beside the task registry); a tick that changes nothing edits nothing. At most
  `ICON_PASS_LIMIT` (15) edits a pass, so the first passes after this shipped walk the existing topics in steps; a 429 ends the pass and the next waits `retry_after`. Never the
  General, rig or owner topic, a topic the rig did not make, or the topic of a room the canvas no longer lists. Tests: `tests/test_topic_icons_follow_the_room_state_2026_11_20.py`.
- Which state (2026-11-20, after a live ❗ on a healthy room): a ROOM topic takes its icon only from the room's OWN `/api/now` row (never its task's or a sibling attempt's); no own row =
  merged (per the merged set) -> chequered flag, else the icon stays. A TASK topic (an entry of `task-topics.json`) takes the task's state from `/api/now`. A change applies when the state was
  the same on two consecutive passes (the store keeps `pending`); merged/mergeable at once. No two icon keys share an emoji (test). Every change appends a line to `topic-icons-audit.jsonl`
  beside the store (topic, cid8, from, to, state, source `own row`/`task row`/`merged`; last 500 lines). The passes go round-robin (`_CURSOR`) so the per-pass limit starves no topic.
  An open paid-consent card (goal record `paid_consent` asked, not answered) is the panel state `needs` (reason `paid_consent`), so the topic shows the question mark.

### Stale rooms are ended by `room-superseded-close`
- Rule: the hourly `room-superseded-close` ends a paused, idle, errored or unmerged-finished
  room silent over `rooms.done_grace_hours` (6) when its task is merged or in `done/`, over `rooms.ended_grace_hours` (24) when a newer attempt replaced it (the
  panel's recommended attempt stays), or it is a reviewer of a room that is over. Never: a room a person stopped by
  hand, one the panel says is the owner's turn, the recommended attempt, a room the
  canvas says is running now or paused while its heir is pending (listed as `kept`; see the previous section). What it does to the room is the
  rule above.
- Why: 2026-10-18 nine rooms sat paused for days on merged or superseded tasks and the panel counted them as work.
- Fix (2026-11-20): a task the base branch REJECTED (`docs/TASKS/rejected/`) counts as closed for the sweep (`task_done` and the reviewer rule); the rig's own
  `superseded review: ` stop is not a person's stop (`places.RIG_STOP_WHY`); a reviewer whose subject is over is ended even when the panel names the owner (a
  task room in the owner's turn stays). Why: 12 rooms sat paused 9-25 days on closed tasks.
- Rule (2026-11-19): a fourth rule `ended`: a paused, idle or errored room the rig ended for good (`places.ended_by_rig`: a calls ceiling, the action
  budget or a repeat cut it, and its ladder ended in a split or a park and was told) is deleted once it stood still for `rooms.ended_grace_hours`, whatever
  its task says - its task goes on as stages or as the owner's card, never in this room; its branch stays, its tree is saved first. Never an owner's turn
  or a stop by hand (as above). `rig-stale-holds` reports such a room as overdue only past that grace (the sweep not ending it), not from the sixth hour.
- Why: 2026-11-19 `rig-stale-holds` reported 44 paused rooms, 34 of them cut by the action budget or a repeat (ladder `split`/`park`, told) with an open task
  and no newer attempt: none of the three rules named them, so e5c24e6a, 6ce2ff4a and c4f6fd01 sat paused for 2 to 8 days holding nothing (the dispatcher had
  released their places after six hours; a "release" never ended the room).
- Rule (2026-11-19): a task room that has taken `NO_COMMIT_RUNG2` (100) calls with no file of its tree changed is ended through the same ladder as the
  action budget (`handover.end_over_no_change`, called by the commit guard's second rung: stopped, committed, its task cut into stages); the rung no
  longer condenses and asks again. A room with no task is stopped there (rung 3's stop). Why: 564483f5 made 101 calls and changed no file, was condensed
  (the condense timed out) and asked again; the budget's no-progress cut came seven calls later, and with fewer than `ACTION_BUDGET_MIN_ROOMS` merged rooms
  the budget is the step limit and that cut never falls.
- Rule (2026-11-20, owner): before that end the room's model is switched, once. The first no-change stop (the guard's second rung, or the action budget's
  no-progress cut) moves the room one rung up its ladder (`handover.switch_before_end`, `lanes.stuck_rung`, `ladder.switch_rung`; switch_llm read back): a lane
  above its own that has not failed the task and is usable now, a free one first, a clearly larger context (x1.5) after context trouble, another model family
  (guard.json lane card, else the gateway's head), then the ladder's order; a paid rung only by the ladder's own money rules. The old lane is a failed attempt
  (`model_failures`, `model_switches` kind `no_change`), the move is stamped `stuck_switch`, the new model is told to start with one edit, the card and the
  notices say it. It then has a fresh budget (`lifecycle.switch_fresh_percent` of the limit, between `lifecycle.switch_fresh_floor_calls` and
  `..._ceiling_calls`: 40 calls with the defaults); the second stop, no rung left, a refused paid rung or a switch that did not take ends it as before. Never
  a room the review approved, one waiting for a merge, in a fix round or with a green run of its head. The guard's rungs of a task room come from data
  (`handover.no_change_limit`): the 90th rank plus 10% of the calls the merged, not heir-assisted rooms of 14 days took before their first changed file
  (`first_change_at_call`, stamped by `supervise.nudges`), between `lifecycle.no_change_floor_calls` (40) and `lifecycle.no_change_ceiling_calls` (100) -
  the ceiling while fewer than 8 rooms carry the stamp; rung 1 is half of it. A room with no task keeps 50/100; rung 3 (150) is unchanged.
- Rule (2026-10-25): "holds uncommitted work" has one reading, `rigcore.common.treekeep.holds_work`: `git status` with `safe.directory=*`
  (the trees belong to the canvas user, the service has no `$HOME`), an untracked path the hygiene junk list calls generated (`node_modules` first) is not work (2026-10-26), a directory with no `.git`
  holding nothing but an install is not work, anything git cannot read that holds files is. A task whose file says it was split into stages counts
  as done for its rooms (`split_why`). Rooms of a project the owner paused or held are left alone by the superseded and stale passes unless
  their task is done or merged; every note an ended room gets names the branch it leaves (`stale_sweep.*` `{branch}`).
- Why: 2026-10-25 the passes skipped 34 of 34 candidates as "uncommitted work": git answered 128 "dubious ownership" on every room tree, so
  nothing was ever ended (25 of them were clean, 4 held only `node_modules`, 2 had no `.git`). Read `journalctl -u room-superseded-close | grep skipped`:
  a skip should now be a real change in a tree.

### A card offers only what works; the attempt whose branch waits for its merge speaks for its task (2026-10-25)
- Rule: an action that can never work on a card is not drawn (`panel.inbox.NEVER`: no room, no task, the room's tree is gone or the room is
  over, an endpoint not built, a "clear" for a hold a `cleared_on` does not lift - `parked.NO_CLEAR`, the one list `panel.rungates` reads too). A
  passing reason (a room works, a hold) stays a greyed-out button with its why. A card of an open task none of whose own actions can work offers
  the task's way out (`WAY_OUT`: from a clean base, edit the file, close); a question no room can take on a task with no open file is not a card
  (info, stale). "From a clean base" on a task with no branch is the plain start (`worktrees.reset_task_branch`), never "no branch, nothing to reset".
- Rule: when the task's owner hold is `ready_unmerged` (a green, approved, unmerged branch: `parked.ready_unmerged`), THAT attempt is the room the
  task is judged by (`states.task_room` / `ready_room`; the hold carries its `cid`, and the task's `cause` is that record's), unless a room is
  active. A newer attempt that failed or lost its tree does not hide it, on the inbox or on Now.
- Rule: a merge conflict nobody has in hand (`cause.open_merge_conflicts`) is not a plain merge card: `cause.conflict` lists the files; when the
  rig owes the room its reconcile round (`review.redgate.round_due`, the one reading the red-gate sweep uses too) the task is the rig's
  (`queued`, `reconcile_pending`); else it is the owner's `conflict` card: "merge" starts the resolver, "park", "from a clean base".
- Rule: the `task_parked: held` mark a refused heir leaves on its predecessor (`admission.HELD_MARK`) is lifted by the red-gate sweep once nothing
  holds a room continuing it (`admission.held_mark_lifted`); the mark only stopped a pass from asking again, it must not outlive the hold.
- Why: 2026-10-25 the owner saw "no branch" and "no room" and could do nothing: efi-api-server-errors-channel's strongly approved green bbb2fe7b waited
  36 h for a merge while the card showed the newer d793857c (out of steps, tree gone) with "continue" greyed out; pie-js-30-s4's card named the old
  3059ae98 and said "merge" on a branch that conflicts while 2e79ccc0's reconcile round waited for a place; "from a clean base" on two
  `check_green_on_base` tasks with no room answered "no branch"; 47b80640's held mark outlived the park and its reconcile round never came.
- Rule: the panel reads a room's tree at `records.tree_checkout(<tree>, <project>)` (`<tree>/<leaf>`) when the canvas gives no working dir
  (`panel.roomadmission.room_run_check`); `<tree>/<project>` named a directory that never existed for every components/* and libs/* room, and
  "continue" said "its tree is gone" on d793857c and 6d1c6ec6 whose trees stood.
- Check: `rig/slot-test cards tests/test_a_card_offers_only_what_works_2026_10_25.py tests/test_panel_inbox.py`.

### Every pause the rig makes records who and why; a pause with no reason is resumed once
- Rule: a pause the rig makes (goal-watch reaping a hung reviewer, `room.stop_conversation`, a hand-over, the stuck, commit and
  stall guards, the next-task hand-off, Telegram /pause) calls `records.pause_and_note(cid, by, why)` or `records.note_pause`, which
  writes `paused_by {at, by, why}` on the goal record (`records.mark_pause`) and one `pause:` journal line. The panel card of a
  paused room says why (`pause_why`, `places.pause_why`: that record, the operator stop, ceiling cut, hand-over, park, stall
  give-up, supersede, merged), or "paused with no recorded reason". A paused room nothing explains and with no successor (no
  newer attempt, no newer reviewer, a reviewer's room still there) is handled by the last pass of `room-superseded-close`
  (`rigcore.unexplained`): silent 15 min -> resumed once through the panel (a start: lanes, places and a person's stop all
  apply; one info notice "resumed a room paused by an unknown caller"); paused again within an hour -> left paused, one warn
  notice, no loop; still unexplained after 24 h -> deleted (`end_room`; branch kept, card note, no notice). Reviewers of a handed-over room and
  reviewers replaced by a newer one are ended by the stale sweep's `reviewer` rule.
- Why: 2026-09-30 room cef83df6 stood paused 1.5 h and blocked its project; 2026-10-19 six of twelve paused rooms on CT 109 were
  reviewers goal-watch had paused as hung (its journal line: "hung reviewer, tidying it away") and left, 14-74 h, with no record.
- Apply: a new pause site calls `records.pause_and_note` / `records.note_pause`, never a bare `/pause` post that leaves the room.
  The registry row `rooms.pause_sweep_live` (on by default; off only lists "would handle", read `journalctl -u room-superseded-close`). A pause a person makes in the canvas page is unrecorded and is resumed too (after 15 min,
  once); pause from Telegram or the panel instead. Tests: `tests/test_a_room_paused_with_no_recorded_reason_2026_10_19.py`.

### During an outage the rig pauses dispatch only below 40 % battery (owner, 2026-11-03)
- Rule: Home Assistant's automation «Живлення - сервер і відключення світла» calls `server-outage-levers dispatch off` (and stops CT 110)
  only when the battery SoC is under 40 % (running rooms still finish); the autonomy-forecast clause (battery short of the grid +1 h) is gone - it paused the rig at 58 %.
  It restores what it changed 10 min after the grid is back, from `input_text.server_outage_state`.
- Apply: `dispatch.mode = off` (who `hass`) during an outage above 40 % is not this rule - read the memory text first. To resume
  mid-outage, drop `dispatch=` from that text (keep `llm=on`) and set dispatch on through the panel.

### Under host pressure the load governor stops new rooms and pauses rooms, then brings them back (owner, 2026-11-10)
- Rule: `rig-load-governor` (serv1, `rig-load-governor.timer`, every minute) reads PSI `some avg60` of CPU and IO on serv1 (`/proc/pressure`),
  CT 109 and VM 105 (their cgroups on serv1: the source of the Proxmox pressure graphs) and hands the reading to `rig-load-governor tick` in
  CT 109 (`pct exec`), which decides with `rigcore.common.loadgov` and writes `/var/lib/rig/load-governor.json`. Pressure = the highest of
  them; a file that cannot be read is no reading, never pressure. At or over `load.high_pct` for 2 readings: new rooms stop (its own hold:
  rig-autodispatch refuses with `load_held`; `dispatch.mode` is never written, the outage lever and the owner's switch stay theirs); then
  each further high reading pauses ONE running task room through the panel's `pause` (between steps, `paused_by: load-governor`): the least
  severe task first, the latest started among equals, never the last one running. Under `load.low_pct` for 3 readings in a row: one of ITS
  rooms is resumed per reading through the panel's `run` (oldest pause first; lanes and places apply), then new rooms are released. Under
  `load.high_pct` for 15 readings in a row (`STEADY_READINGS`) it gives back too, one item per 3 readings: the pauses did not lower the
  pressure, so the rooms are not its cause (2026-11-11: 9 rooms paused 6 h at 15-19.7 %, the low mark never reached). A room
  somebody else resumed or re-paused is theirs (not paused again that episode, never resumed by it); a resume refused
  `GOVERNOR_RESUME_TRIES` (3) times is left paused with its record. Other timers cannot resume its rooms (`roomstops.governor_refusal`,
  `admission.may_resume` -> `LOAD_HELD`); a person can. A state older than `LOAD_READING_STALE_S` (5 min) holds nothing.
- Marks (measured 2026-11-10 from the Proxmox RRD, one-minute points over 24 h): CPU some p50/p90/p99 serv1 7.6/18.4/34.5, CT 109
  5.2/14.4/33.4, VM 105 3.0/8.3/17.9; IO some p99 serv1 17, CT 109 9.8, VM 105 6.6; the evening of panel timeouts (22:10-00:40 UTC) 15-38.
  `load.high_pct` 20, `load.low_pct` 8: replayed over that day, 8 episodes, 4.4 h held, the longest 107 min (22:09); 60/25 never fires.
  Owner 2026-11-11: 30/15 (written through `settings.write`). 20 sat at the normal evening p90 (18.4): the night of 11-10/11 held 9 rooms
  6 h at 15-19.7 % with nothing slow; 30 is near p99 (34.5) and the panel-timeout evening (15-38).
- Apply: `load.governor` off | shadow | on (shadow only writes "would ..." and still gives back what it holds). Journal: `journalctl -u
  rig-load-governor` on serv1, one line a minute (`load 23.4% [ct109 cpu .. io .. | serv1 .. | vm105 ..] marks 20/8 (on) high 2 low 0;
  dispatch held, paused 1 -> paused 1a2b3c4d (p/task)`); state: `pct exec 109 -- rig-load-governor status`; the Now page has one line.
  Enable once after the ship: on serv1 `systemctl daemon-reload && systemctl enable --now rig-load-governor.timer`. Test seats are not
  capped: CT 109's pytest seats are pt.py's fixed count and the one registry knob (`tests.e2e_seats`) is read on VM 105 from rig.conf.
  Tests: `tests/test_load_governor_2026_11_10.py`.
- What a room status means to each reader (owner decisions, 2026-11-10; one table, `rigcore.common.places`, same table in its docstring; pinned by
  `tests/test_one_room_status_table_2026_11_10.py::test_the_owner_decisions_hold`). The governor pauses a `running` room (`LANE_STATES`) and so
  moves it into the `paused` row. "yes" = the status is in that set.

  | status | spends a lane `LANE_STATES` | working `WORKING_STATES` | busy now `BUSY_NOW` | holds a place `HOLD_STATES` | holds the project for dispatch `BUSY_FOR_DISPATCH` | alive on the rooms page `ALIVE_ON_PANEL` | live on the state pages `LIVE_ON_PANEL` | failed `FAILED_STATES` | resumable `RESUMABLE_STATES` |
  |---|---|---|---|---|---|---|---|---|---|
  | running | yes | yes | yes | yes | yes | yes | yes | - | - |
  | starting | - | - | - | yes | yes | yes | yes | - | - |
  | waiting_for_confirmation | - | - | - | yes | yes | yes | yes | - | - |
  | idle | - | - | - | yes (until stale) | yes | yes | yes | - | yes |
  | paused | - | - | - | only until stale (`SILENT_STATES`) | yes | yes | yes | - | yes |
  | stuck | - | - | - | no: released at once (`RELEASED_STATES`) | no | - | - | yes | yes |
  | error | - | - | - | - | for the machine only (`TROUBLED_FOR_DISPATCH`) | - | - | yes | yes |

  The decisions: `starting`, `waiting_for_confirmation` and `idle` hold the project place and are live everywhere, and none of them counts as
  working right now (the work counters read `running` only; the regate, the merge pass, `continue` and the panel's action lockout still
  wait for a room that may be writing its branch: `HANDS_ON` = running, starting, waiting_for_confirmation); `paused` holds its place until stale and is shown
  as live on the state pages (the Now page and the lane count still leave it out: `ON_PAUSE`); `stuck` releases its project place and the
  dispatcher's project hold at once, keeping its branch, record and tree (`treekeep`, `rig-worktree-gc` still keep the tree); it is not reopened
  by this rule. The load governor reads `LANE_STATES` only: a paused room is never "running" for its never-the-last rule.

### After an unclean host stop the rig resumes where it stood (owner, 2026-11-02)
- Rule (rooms): ONE reading of "interrupted by the host" - `rigcore.common.hoststop.interrupted`: the room's newest
  `execution_status` is `error`, written within `START_WINDOW` (15 min) after a canvas start, its newest activity is older than
  that start and no error event of its own lies between. `rigcore.common.lastevent.last_event` turns that end into an error event
  coded `interrupted-by-host`, classified retryable (`scrub.fail_kind`: `restart`, an infra and transient kind), so every reader of
  a room's end answers the same without a rule of its own: the panel (`room_fail`, `states`: "waiting / resuming", never "gave
  up"), the state model (`_fail_of`), `infra_fault` (the breaker does not count it, model-outcomes excludes it, canvas-lane-follow
  resumes it), the outcome audit (`resume_transient`), room-failures (no record) and rig-autodispatch (`stale.transient_waiting`:
  first in line for a lane). It is resumed through the panel's `run` of the same room - once, because after the resume its newest
  state is no longer that error; no new room opens, so no attempt is counted. A room a restart stopped (`stale.RESTART_KINDS`, also
  a tool cut by "A restart occurred") holds its project and its turn `ERROR_HOLD_H` of up time, not the 20/60 min of a timeout.
- Rule (clocks): down time is not silence. `hoststop.quiet_age` is the age of a stamp with the host's down intervals taken out, and
  every silence and hold clock of a room reads it: `places.stale` (the place of a silent room), `stale.error_hold_left_h` and
  `resumes_itself`, the stall guard and every nudge (`nudges.event_age`), the pages' quiet/stuck minutes and error window
  (`states.silent_minutes`, `room_state`), the no-finish resume (`nofinish.stop_kind`).
- The record: `/var/lib/rig/host-stops.json` on CT 109 (`/rig/host-stops.json` in the bridge's container) - every boot's first
  journal entry and every canvas container start is a start, every gap between a boot's last journal entry and the next boot's
  first is a down interval, 30 days kept. Its one writer is `hoststop.refresh()`, the first thing `canvas-lane-follow` does on every
  pass (the timer starts 5 min after boot). canvas-lane-follow's "paused by a canvas restart" reads the same starts
  (`hoststop.start_near`); its own docker read of the container start is gone. An unreadable record is no start and no down time:
  every clock runs on the wall clock, as before.
- Rule (git stores): a git store the rig writes on a host repairs itself before its writer runs (`rigcore.common.gitstore`, stdlib
  only): empty object files or a HEAD that names no readable commit -> a tarball of `.git` in `/var/backups/git-store-repair/`, the
  empty objects removed, the branch moved back to the newest whole commit of its reflog (`git archive` reads it all), the index
  rebuilt, the working files untouched, one `gitstore:` journal line; no whole commit left -> exit 1, the unit fails and its failure
  hook tells a person. On 104 it runs as `ExecStartPre` of `litellm-snapshot.service` (the rig's drop-in
  `systemd/rig-dropins/litellm-snapshot.service.d/20-git-store-repair.conf`, beside the core's notify.py as
  `/usr/local/lib/free-llm/gitstore.py`); the core's script is untouched.
- Rule (boot-time units): a unit a boot starts that needs something not up yet waits for it or retries, bounded:
  `litellm-config-backup.service` (serv1, now in the repo) is `After=pve-cluster.service pve-guests.service` and
  `Restart=on-failure`; `model-outcomes.service` (109) retries after 10 min. A bounded retry still reaches the failure hook.
  `rig-backup-stale-check` is left as it is: an archive older than its limit after an outage is a true fact (the nightly job fell in
  the outage), not a boot race.
- Why: 2026-11-01 serv1 stopped uncleanly three times. Room fac0a94c (last action 15:18 UTC) got `error` from the canvas at 15:24:20,
  20 s after CT 109 booted; the panel carded it as given up, the dispatcher let its project go after "6 h" that ran across the
  15.5 h the host was off, the audit recorded a failure, nothing resumed it. /etc/litellm/.git was left with empty objects and HEAD
  on an empty commit; two boot-time units failed and waited for a person.
- Apply: a new reader of a room's end goes through `lastevent.last_event` (never its own "no error event" rule); a new silence clock
  goes through `hoststop.quiet_age`; a new periodic writer of a host git store runs `gitstore.py repair <repo>` before it writes.
  On deploy: `daemon-reload` on 104 and serv1 (new drop-in, new/changed units), on 109 (model-outcomes). Tests:
  `tests/test_resume_after_unclean_stop_2026_11_02.py`.

### A resume the rig owes a room is not lost to a slow canvas; `running` with an AgentErrorEvent last is not dead (2026-11-03)
- Rule (resumes): canvas-lane-follow's room lists for a resume (`resume_infra_error_rooms`, `resume_canvas_restart_paused_rooms`,
  `resume_held_rooms`) go through `list_rooms`: a list that times out is asked again in the same pass (`LIST_TRIES` 3, `LIST_RETRY_S` 30 s
  apart); one that fails every try is one `[!!]` line, and the later lists of that pass try once (the unit's 600 s timeout). A resume POST
  that fails (a 500, a timeout - not a refusal with `ok: false`) is asked again on the next pass as before; the failures in a row are counted in
  `lane-follow.json` `infra_resume_failed`, the second is said once as a notice, a resume that takes clears it. goal-watch's no-finish resume
  (`supervise.nofinish`) whose message the canvas refused marks the room due (`common.due`): the next goal-watch tick serves it first; the
  second refusal is said (`[!!]`, `nofinish.fails` on the record) and the room is left to its normal turn.
- Rule (liveness): an `AgentErrorEvent` is not the end of a room. The canvas writes it for a tool call it refused (a validation error: the
  agent goes on within seconds) and, after a restart, as "A restart occurred while this tool was in progress" together with
  `execution_status=error` - so a room the canvas still calls `running` is running. The one rule for a `running` room that makes no step is
  the bridge's stall guard (`supervise.stall.stall_watch`: silent `STALL_SILENT_SECONDS` 45 min, a tool in flight `STALL_TOOL_SECONDS` 90 min,
  10 min after a `ConversationErrorEvent`; revive twice, then stop it and mark `stall_gave_up`, which frees its place). No second rule.
- Why: 2026-11-03 01:00-01:23 UTC the dispatcher logged "lanes in use: 4 of 4" with 9098818e, 7db54611, af7cbfba `running` (reviewer
  914ed4bc beside them), and the Now page, read after the 01:24 reboot (01:28:57), called them waiting/resuming. Their event logs on CT 109 show steps up to 01:24
  (9098818e every few seconds, 7db54611 slow tests of 5-15 min each, af7cbfba ~3 steps a minute from 00:54): they were working, the lanes were
  full, nothing was a zombie. The holes were elsewhere: the infra list timed out on the first pass after both boots (21:47:56, 22:37:10),
  and c9f38cdb's one no-finish resume got a 500 at 23:16 and was never asked again (goal-watch served 59 rooms an hour among every record).
- Apply: a new resume path in canvas-lane-follow lists through `list_rooms`; a new "resume once" sends through a path that marks the room due on
  a refusal. Tests: `tests/test_a_resume_outlasts_a_slow_canvas_2026_11_03.py`.

### Rejected rooms are decided by evidence after two, not counted to six
- Rule: after `rooms.decide_after` (2) rooms of a task whose own review rejected them, `rigcore.common.attempts` reads them together: the same
  finding again and no room above its own lane yet - one escalation to `strong` with those findings in the brief; findings over 4+ files - the
  existing splitter cuts the task, only a task the splitter can cut (`parked.cut_state`: a task or a stage, not a stage of a stage, not `run_whole`, not already split, no `carried_from:`, no stage-0 check); the same finding after the strong lane, or three failed rooms -
  the same cut while the task can be cut (2026-10-24), else park with the repeating findings and the lanes tried (the plain count of rooms, `max(3, decide_after+1)`, stays as the backstop). An heir's carried verdict, findings and lanes are its predecessor's: only its own review counts, a ladder park lifts when a room's own review is ok after it, and the lane ladder is not carried either: an heir starts with an empty `model_ladder`/`model_failures`/`ladder_state` and decides on its own rejections; the chain's are kept as `ladder_history` (shown, never added; read only so a lane or a model that already failed the task is not taken again; a record made before this change is read the same way, no migration). A new room is never opened on the failed room's lane with nothing new.
  Only rooms that worked count (not a reviewer, a duplicate, or a heir the rig removed before it ran: `editsig.unnote_room`).
  The escalation lane is `strong`, the ladder's own second rung: its chain may end in the flat-rate subscription purse (`opencode-go`,
  `free: strong_last` in providers.yaml), so an escalated room can draw steps from it as the last link - the same as any rejected round already did.
- Why: a room is ~68 M tokens; pie-js-32-s2 and pie-js-42 burned 6-8 rooms and the owner got "edit the task file".
- Apply: `parked.attempt_decision(rows, project, task)` is the one reading (dispatcher, admission, review-server's lane pick, `lanes.end_ladder`).

### The ladder climbs on a room that ran out of steps, and the first rung follows the size of the work (owner, 2026-10-21)
- Rule (amends the 2026-10-12 ladder, `docs/research/2026-10-12-rejected-task-ladder.md`; the rest of it stands): (1) a room that ends at its step limit
  with no result (`MaxIterationsReached`, the panel's `out_of_steps`) is a failure of the lane it ran on, credited like a counted rejection
  (`ladder.steps_out_credit` -> `lanes.rotate_worker`, record only -> `model_failures`/`ladder_state`, stamp `steps_out` on the goal record): its heir, a
  fix round or a new room starts one rung up (`strong`), and a strong room that runs out of steps ends the ladder (split; park or the one last-chance
  attempt for a stage). A room counts as a failed attempt for `parked.newest_rejected`/`attempt_decision` like a rejected or ceiling-cut one
  (`attempts.cut_short`). NOT counted: an end by infra (a gateway or canvas restart, the planned reboot: another error code), a room the operator
  stopped (`operator_stopped`), a merged room or a task that merged through a room that BEGAN at or after this one (an older merge belongs to an earlier life of a re-opened
  task) or sits in `done/`, a handed-over room, a parked task, an approved room; and (review, 2026-10-22) an END BY THE LANE'S OR THE GATEWAY'S FAULT: the room's lane in guard.json
  `dead_lanes`, a room the outcome audit holds (`room-audit.json` `held`), or recent events that are mostly LLM or gateway errors (`common.infraend`, the one reading, which
  `audit.hold` shares for the dead lane) - stamped `steps_out_skipped`, never credited, so no heir is walked towards the paid rung by a lane that was dark. A tool call written
  as text is the model's fault and moves to the next link of the same lane (unchanged). A credit that ends a ladder goes through `handover._end_over_ceiling` (stop,
  commit, release the claims) and is stamped only when that is done; `steps_out.lane` is the lane the room RAN on. (2) The first rung follows the WORK, not the file
  count: `scout.work_size` = the lines the files a task or stage must change hold in the project tree now (the `files:` field minus `new_files:` - never a path named in the
  prose, the evidence or a `## Plan` - and test files, non-sources and new files not counted) plus `heavy_check_lines` when the `check:` command or the path of a test it runs
  matches `heavy_check_patterns` (a DOM environment, a browser or end-to-end runner; acceptance prose is not read); small (< `medium_min_lines`) -> `code` as before, medium -> `medium_lane` = `strong` as the FIRST rung, large -> split as before. All
  four are scout policy data (`DEFAULT_POLICY`; the policy file's `scout` object overrides): `medium_lane` "strong", `medium_min_lines` 600, `heavy_check_lines`
  300, `heavy_check_patterns`. The route is written as `lane:` in the task file: by the scout for a task, by the dispatcher (`scouting.before_room`, one `route:` commit
  before the room opens) for a stage or a direct task, by the splitter (`stage_lane`) when it renders a stage; never over an author's `lane:`, not for `scout: skip`,
  never a paid, last-chance or presiding lane (`ladder.routable`). A stage that starts on `strong` has no `code` rung under it, so (2026-10-22) it gets a second FREE
  attempt before its one money attempt: `strong`, another free strong-class lane the gateway lists (`ladder.STRONG_CLASS`, passed to `build_ladder` as `peers` by
  `lanes.rotate_worker`; a peer served by the model that failed is skipped by `pick_lane` as no escalation), then `last-chance`. MONEY IS BY THE GATEWAY'S POSITIVE WORD, never by
  a lane's or a provider's name: a lane is free only when EVERY deployment behind it is, and there is ONE rig reader of that (`ladder.deployment_class`, 2026-10-22, audit F2): the
  planner's stamp `model_info.price_class` (free | included | priced | unknown; core `identity.price_class`), else for a row with no stamp a price above zero is priced, `model_info.free`
  true is free, anything else (zero cost fields included - an included row and a pay-as-you-go one are written at zero too) is unknown. Only `free` is free for a money rule: `included`
  is a subscription's purse (paced, few high-value calls, never a room's step lane), `unknown` counts as money. `gateway.litellm_tiers` rows carry `price_class`, `free` (class free) and
  `paid` (any other class) - no provider prefix is read; `ladder.lane_is_free` (every row `free`), `ladder.row_class`; the dispatcher reads the router config's own entries the same
  way, `laneread.router_lane_is_free`; the guards (automatic ladder `attemptlane`/`lanes.usable_worker_lanes`, the heir, the reviewer `independence._paid`, an agent's switch
  `dispatching.agent_lanes`, Telegram `/models` and `commands_settings.paid_profiles`) read the row's `paid`. A lane the gateway lists with unstamped rows reads as money
  until the planner stamps them. A stage that starts on `code` is unchanged.
  (3) Complexity beside size (2026-10-22): the scout (a task) and the splitter (a stage) write `complexity: low|medium|high` and a one-sentence `complexity_why:` into the
  task file (never over an author's value); the route is the larger of the size route and the complexity's (`scout._max_route`; policy `complexity_medium`, default `["high"]`),
  `scout.text_route` / `stage_lane_for` apply it to stages and direct tasks, and the goal record of each room keeps `complexity`, `complexity_why`, `planned` (and
  `steps_out`) next to its outcome (`panel.brief.outcome_marks`, `room-failures` records) so the ratings can be calibrated. (4) A strong plan before the first room
  (2026-10-22, `rigcore.roomplan`): for medium work (by size or by complexity) and for the complexities in policy `plan_complexities` (`medium`, `high`; low is skipped) ONE
  single-shot completion (not an agent) on the first of policy `plan_lanes` (`strong`, `reasoning`) that the router config says is free all down its chain (never a paid,
  last-chance or presiding lane), client timeout `plan_timeout_s` (600 s: a reasoning lane may be slow) inside ONE deadline `plan_deadline_s` (900 s) over every lane, retry and
  truncation re-ask, the model's own answer only (never its reasoning text: `gateway_complete(reasoning_ok=False)`; an answer cut off by the token limit is asked again shorter
  once, then recorded as `truncated`), over the scout's own context, writes a `## Plan` section into the task file (what changes where, the approach, edge
  cases, how the check proves the acceptance, what could break) in the same `route:` commit as the lane (`scouting.before_room`, which re-reads the file after the call and lays
  lane and plan on it as it is then: an edit made meanwhile is never reverted, an author's `lane:` or `## Plan` stands; a plan made and not committed is kept in the state and
  committed next tick without a new call; a step that made none is not repeated for `SPLIT_RETRY_H`; a commit renews the scout's cached `text_sha`); the worker brief carries it
  (`PLAN (written for you...)`, at most 4200 characters). After a failed rung (a rejection, a room out of steps) the next room's plan is made again once, given the findings and
  where the last room stopped (`plan_failed:` counts the rungs: `parked.failed_attempts`); a `## Plan` an author wrote (no `planned:` stamp) is never touched; when no lane
  answers the room starts without a plan and the dispatcher log says so (one model call per tick: a plan that must wait leaves the task for the next tick).
- One time budget per tick (2026-10-23: 19 ticks in ~15 h were killed by the unit's 420 s mid scout, split or plan): `knobs.TICK_BUDGET_S` is the unit's own `TimeoutStartSec=`
  (`knobs.unit_timeout_s` reads the installed unit file, then the shipped one; nothing copies the number) less `TICK_MARGIN_S` (20 s), counted from `scouting.begin_tick` in `main()`.
  A scout, a split or a plan starts only when the budget left holds its own deadline (`SCOUT_DEADLINE_S` 240, `SPLIT_DEADLINE_S` 300 of which the first lane never takes the last `SPLIT_ALT_RESERVE_S` 60, `PLAN_START_S` 300), else the log says
  `left for the next tick` and nothing is written; a step that starts is given what is left (`gateway_complete(deadline=)`, the plan's `plan_deadline_s` cut to it). A base SUITE run
  is not under this budget (one a tick, `onbase.SUITE_TIMEOUT_S`).
- Why: pie-js-30-s3 (2026-10-20/21) had eight rooms, four ended at the 300-step limit, and every later room started on `code` again - only a review rejection moved the
  ladder; its stages 4 and 5 change a 1279-line `tool-panel.ts` and a 2918-line `pie-editor.ts` and add a jsdom test, work the `code` lane does not finish. Replay over 21 days
  of room records on CT 109 (all the file holds): `docs/TASKS/done/rig-dispatch-2026-10-21-the-ladder-climbs-on-out-of-steps-and-starts-by-size.md`.
- Apply: `rigcore.handover.credit_out_of_steps` (called by `maybe_auto_handover` before its hand-over threshold; an heir of such a room starts on the ladder's lane exactly
  as after the calls ceiling), `rigcore.scout.work_size`/`work_route`/`work_route_of`/`text_route`/`stage_lane_for`, `rigcore.roomplan`, `rigcore.dispatcher.scouting.before_room`. Tests:
  `tests/test_a_room_out_of_steps_fails_its_lane_2026_10_21.py`, `tests/test_the_first_rung_follows_the_size_of_the_work_2026_10_21.py`,
  `tests/test_complexity_plan_and_second_strong_attempt_2026_10_22.py`, `tests/test_smart_ladder_review_fixes_2026_10_22.py`. The live router config carries `model_info.free: true` on
  87 of its 122 entries (every deployment of `strong`, `reasoning` and `code`), so the plan and the second attempt find free lanes there; a lane whose entries say nothing is not
  free and gets neither. No scout policy file exists at the dispatcher's default path (`/var/lib/review-server/scout-policy.json`) and nothing in `/etc/rig.conf` or the units
  names one, so no `medium_lane: ""` of the old default is pinned; a file written later must not pin it. On install nothing running moves:
  a lane is chosen when a room starts; a room already at the step limit is credited only if it is not stopped, handed over or over (the seven now are all stopped or handed over).

### The dispatcher has no "same day" pause: the ladder moves on at once, a short guard stops only a repeat (owner, 2026-10-22)
- Rule: the same-task cool-off used to hold a task for 24 h (6 h for partial work) after any room - from before the ladder existed. The owner asked what that is for
  when there are stronger lanes and agents to go to. Now the runaway guard is the ladder's own end (split, park), the failure breaker (`BREAKER_PROBE_H`), the per-task caps
  (`cause.ATTEMPTS_PER_SIG` / `ATTEMPTS_PER_DAY`) and the rejected/park holds; a clock only answers two questions (`common.cooloff.cooloff_hold`, one pure function;
  `dispatcher.eligibility.same_task_cooloff` gathers the facts): (1) NO clock when the previous attempt FAILED on its rung (`eligibility.attempt_moved`: the newest real attempt was
  rejected by its own review, or was cut at the step limit or the calls ceiling - `parked.failed_attempts`, the ladder credited its lane) - the next attempt goes at once on its rung
  (a higher lane, a refreshed plan, a re-split, a stage's second free strong-class attempt) - and none when the owner changed the task file after the dispatch (a brief edit seen by
  `editsig`, a `cleared_on:` first seen on or after it, FILES widened; a file mtime is no lever) or the cause rules already decided the next step (a fix round, the next rung, one
  retry of an empty room). (2) A SHORT guard, `TASK_COOLOFF_SAME_RUNG_MIN` (45 min, env `AUTODISPATCH_TASK_COOLOFF_SAME_RUNG_MIN`), for a repeat of the SAME attempt: the same rung
  on the same brief - an infra end that credited nothing, a room with no commit or barely started, partial work nobody reviewed, a room the dispatcher cannot read yet. The line reads
  `dispatched N min ago (cool-off M min) - the same rung on the same brief is not re-sent at once`. `TASK_COOLOFF_H` and `TASK_COOLOFF_PARTIAL_H` are gone. While somebody else acts on
  the room's result the line says so: `on review: room X finished ... its review is running` (hold code `on_review`) and `waiting for its merge: ...` (`merge_pending`), bounded by
  `TASK_REVIEW_WAIT_H` (6 h, env `AUTODISPATCH_TASK_REVIEW_WAIT_H`) so a review that never comes back cannot hold a task for ever; an approved, merge-ready branch is the owner's
  hold (`ready_unmerged`) without a clock, as before. A red base, a red gate's fix round (`FIX_FIRST_MAX_H`) and an unmeasurable check keep their own rules.
- Why: a room that ends rejected or out of steps credits its lane and the ladder has a next rung; the clock only delayed it. Measured 2026-10-22: the dispatcher's held list said
  "dispatched 1.9 h ago (cool-off 24 h) - a machine does not re-send the same task the same day" for two stages (pie-js-30-s4, pie-js-40-s2) whose rooms had finished and whose review was
  running - the real reason was the review, not a cool-off.
- Apply: tests `tests/test_the_cooloff_moves_on_with_the_ladder_2026_10_22.py`. Nothing to migrate: the knob names are read from the environment at start; a unit file that sets the old
  `AUTODISPATCH_TASK_COOLOFF_H` or `..._PARTIAL_H` is simply ignored.
- The same list names an UMBRELLA truthfully (owner's screenshot, 2026-10-22). A split parent whose `blocked_on:` starts `split into <its stages>` (pie-js-30, pie-js-40) used to read
  "the file says the task is blocked -> remove blocked_on in the task file when the reason is gone" - wrong advice: nothing is to be done, it closes itself when its stages merge.
  `judge_task` now words it `waits for its stages: s4, s5 (closes itself when they merge)` (`parked.umbrella_wait`; the open stages are `taskfile.umbrella_stages`: the ids `blocked_on:`
  names and the `<task>-s<N>-...` files that are still open, not under `done/`), hold code `umbrella`, the panel line «чекає на свої етапи: s4, s5 (закриється сама, коли їх зіллють)»
  and the action «нічого: rig закриє її сам, коли етапи зіллють» (next actor: the rig). The advice to remove `blocked_on:` stays for a `blocked_on:` that names something else (a person,
  an external fact). Tests: `tests/test_an_umbrella_waits_for_its_stages_2026_10_22.py`.

### A stale branch gets the base merged in (`rigcore.gate.refresh`)

- Rule: a red task check that died loading a file OUTSIDE the task's FILES, which the base head has since repaired (the blob differs), makes
  the rig merge the base head into the task branch in the room's own tree (no rebase), then measure the check once more. Only a clean
  merge (`git merge-tree` first, an aborted merge never left half-done); a conflict is a card note and a `base` item in the next fix round's
  brief naming the files. Never into a room that is running or has a rig step on its record; it waits and is asked again after 5 min.
  The same step runs before a red-gate fix round and a resume when the branch is more than `BASE_REFRESH_BEHIND` (default 25) commits
  behind. The verdict is on the record as `base_refresh`; one attempt per (base head, branch head).
- A base that still holds the defect is not this: `gate.basered` parks the task for the owner.
- The FULL SUITE run is not refreshed this way: it is measured as the branch would land (next section). The old path that merged the base into the
  branch after a red run (`refresh.stale_run`, `test_stale_base`, kontrl-api-41 2026-10-18) is gone with it.

### The gate judges a branch as it would land (`rigcore.gate.landing`, 2026-10-24)
- Rule: every suite run of `gate.tests.gate_run` (an application's `run_tests`; a component's or library's `npm test`, per-package `npm test`, `phpunit`,
  desktop e2e, and the build/syntax fallback of a package with no suite) runs on the task branch MERGED WITH ITS CURRENT MERGE TARGET (the base rule,
  `git.base_branch_cmd`): `git merge-tree --write-tree` + `git commit-tree` make an unnamed merge commit and a detached worktree of it stands at
  `<CANON_ROOT>/.worktrees/_<cid7>/<leaf>` (sk-run key `_<cid7>`: 8 characters, so an application's test database `<app>_test__<cid7>` is the room's own).
  The project's manifests (`project_runners`) and `.freellm/e2e-smoke` / `.freellm/e2e-known-red` are read from that commit; the branch's changed
  files stay its own diff. The tree is removed after the runs (`git worktree remove`, then sk-run `tree-rm`). Nothing moves: no ref names the commit, the
  room's branch and tree and the canonical checkout are untouched.
- A branch that already holds the target head is measured in the room's own tree, as before (no cost). A branch that does not merge into the target is
  NOT measured (`test_unmeasured`, merge closed): the conflict is recorded the way the merge records one (`conflicts[project]`, key `<branch short>:<target
  short>`, state `unstarted` unless the merge already holds that very conflict), so `cause.open_merge_conflicts` (which now also reads `test_unmeasured_head`)
  gives the room its reconcile round. When git cannot build the tree (`failed`, `skipped`, or a scratch tree younger than 2 h: another pass measures in it)
  the room's own tree is measured as before and the log says why.
- Cost: the scratch tree gets no node_modules - sk-run mounts the package's shared volume read-only, as for a room tree that links to it. Only when sk-run
  refuses because the tree's lock is not the one that volume was installed from ("Run install_deps") is `install_deps` run in the scratch tree, once
  (`landing.run_in_scratch_tree`; sk-run seeds it from its lock-keyed cache when it can). One merge-tree and one checkout per gate pass of a stale branch.
- A red verdict carries the target head it was measured against (`test_target`) and is measured again once the target moves (`landing.target_moved`); a
  green one stands for its head as every run does.
- A tree whose key starts with `_` is the rig's own scratch tree (`_<cid7>`; `_merge-`, `_cfapply-` and `_taskclose-` are left by builds before 2026-11-02): `rig-worktree-gc`, `rig-tree-skeletons` and
  `sk-worktree gc` never judge, link or remove it (`panel.roomstops._room_of_tree` reads the same mark).
- Rule: the hourly `sk-worktree gc` removes the REAL `node_modules` directories (never a link, a `.rig-links` directory or anything git tracks) of a kept tree whose room is not live and whose files outside node_modules/.git are `SK_NM_IDLE_DAYS` (2) old, logs `freed N MB`, and relinks the shared dependencies at once (`prune_idle_deps`; 2026-11-04: 19 GB of dependencies in kept trees, `/` 98 % full).
- Why: rooms 413ca6a2 and c6cffa54 (pie-js-document-source-by-reference-s1) were refused "said done, but the run is red: e2e 464 passed 12 failed": 6 were the
  project's known-red, 6 the `[wrappers]` playground tests, because the branch was cut before `packages/playground` was restored on `future`. And the record
  said "the report does not name every failing test" of a log that named all twelve: `rigcore.serverkit.sk_parse` read the MCP event stream as Latin-1
  (`text/event-stream` has no charset), so every `›` came back as three characters. The body is now read as UTF-8 (`common.text.utf8_body`, also for
  `canvas.McpSession`).
- Not on the merged tree: the task's own check (`check_gate_run`, the room iterates against it in its tree; its stale-file refresh above stays), validate and lint.
- Install: rigcore (gate/landing, gate/tests, gate/e2e, gate/base, gate/refresh, actions/result, common/cause, common/text, serverkit, canvas, i18n en+uk) on
  CT 109; `rig-worktree-gc` and `rig-tree-skeletons` on CT 109; `sk-worktree` on VM 105 (rig-ship). Check: `rig/slot-test <slot>
  tests/test_the_gate_judges_the_branch_as_it_would_land_2026_10_24.py tests/test_the_gate_runs_a_components_desktop_e2e.py`.

### A conflict only in task files resolves itself; a moved base is a new failure (`lifecycle.task_file_conflicts`, 2026-11-03)
- Rule (owner, task lifecycle plan step A; one rule, `rigcore.common.taskconflict`): a conflict whose every path is under `docs/TASKS/` and none is the
  task's own `docs/TASKS/done/<task>.md` takes the BASE's copy of those files and the merge goes on - in the gate's landing tree (`gate.landing`,
  `RIG_LAND_TASKFILE:`), the squash (`merge.squash`, with the generated files), the refresh of a room's branch (`gate.refresh`, a merge commit) and the
  automerge's clean check (`merge.policy.merge_tree_clean`). Such an entry on a record is no open conflict (`cause.open_merge_conflicts`): no round, no
  park, no resolver. A conflict naming the task's own `done/` file whose task the task-done probe finds done on the base is marked `task_done`
  (`gate.landing.conflict_state`; the merge, the landing note and the red-gate round ask it): no resolver, no round - the task-done sweep
  (`room-superseded-close`, `superseded.run_done`) closes the room and keeps its branch.
- Rule: the `base` source's "same failure" is its conflict key (`cause.conflict_key`: the files AND the base head), not the file list. A round that only
  reconciles (every item `base`) is bounded by `redgate.RECONCILE_ROUNDS` (3) per branch, not by the `check` side budget; when the base has moved
  again after three, the owner gets ONE card `base_moves` ("the base moves faster than the branch", `redgate.block_on_moving_base`), lifted like
  `red_gate_same` (`cause.RED_GATE_BLOCKS`).
- Why: 2026-11-03 on CT 109, of 24 conflict entries 7 were only the task file and 3 named the task's own done/ file (all three done on the base);
  all 4 open `red_gate_same` parks were base conflicts read as "the same failure" by their file list.
- Off: `lifecycle.task_file_conflicts` false restores every conflict as a round and the file-list signature. Check: `rig/slot-test <slot>
  tests/test_task_file_conflicts_resolve_themselves_2026_11_03.py`.

### A cap on rooms is the rig's wait, not "the rig gave up" (`lifecycle.caps_are_waits`, 2026-11-03)
- Rule (owner, task lifecycle plan step B): the two room caps (`attempts`: `ATTEMPTS_PER_SIG` rooms per version of the task file; `attempts_day`:
  `ATTEMPTS_PER_DAY` per day) are counted ONCE, by `parked._cap_hold`, over the rooms that worked (`parked.worked_rooms`, `attempts.worked`: a room
  made and removed, or one that never ran, is not counted). The hold still stops a new room, but it is a `waiting` hold whose next actor is the rig
  (`parked.wait_fields` -> `panel.states` `cap_wait`): the rig list, never a "gave up" card; `attempts_day` says when it lifts by itself. A stored park
  of a cap kind holds nothing (the counter is read now); `cause.decide_end` answers no cap (`caps_by_hold`, set by its two callers), so no cap park is
  written. A rig-keyed wait older than `parked.WAIT_DIGEST_DAYS` (7) is `wait_old` and listed in the inbox's `digest` for the operator - never a card.
- Rule: `parkclose.list_parks` (`/api/dash/task-parks`, the MCP `parks`) lists only the parks that hold their task; the lifted, outranked and cap ones
  only with `include_closed`.
- Why: 2026-11-03 on CT 109 the inbox had 14 "gave up" cards, 3 of them `attempts` caps; 34 of 47 listed parks no longer held their task.
- Off: `lifecycle.caps_are_waits` false restores the caps as owner parks counting every opened room and lists every park. Check: `rig/slot-test <slot>
  tests/test_caps_are_waits_2026_11_03.py tests/test_owner_hold_caps_by_cause.py`.

### A gave-up card means a real owner decision (`parked.park_over`, `lifecycle.final_attempt`, 2026-11-11)
- Rule (owner, "again 10 tasks the rig gave up - can this be fixed for good?"): a stored park holds its task only while its cause does. THE reading is
  `parked.park_over`, every kind a park is written with is in `parked.PARK_ENDS` (ratchet `tests/test_a_park_ends_with_its_cause_2026_11_11.py`):
  a room of the task merged; a newer attempt (a room opened fresh after the park, no heir, none the park paused); the owner edited the file since (every
  kind now, not only the ladder and the version kinds); a `check_unmeasurable` park whose line is sk-run refusing for want of a tree (`measure.tree_refusal`).
  `owner_hold_detail` asks these on every read (dispatcher, bridge, panel agree at once). The hourly `rig-stale-holds --lift` (`parkclose.close_dead_parks`)
  asks them with the base's git too (`parkclose.BaseFacts`): a base commit after the park whose subject names the task (its slug, or `<number id>:` of a
  numbered task that is not a stage), the `new_files` of an `empty` task added on the base since, the red test of a `red_gate_same`/`base_red`/`same_red`
  park gone from the base or changed by it since (the next room measures it). It closes the park (`closed_why`, `closed_code`); a `LANDED` close (merged,
  named, files added) also moves the task file to `done/` (`split.close_measured`, one commit), else the next tick opens a room on done work.
- Rule: the panel's requeue closes the task's park (`roomstops.requeue_lifts_park`, before the room goes): "try again" is not "still parked".
- Rule: the readiness run of a component's e2e check runs in a scratch tree of the base (`onbase.run_in_scratch_tree`: `<projects root>/.worktrees/onbase-<app>-<base>`,
  deps installed, always removed), as a measure job (`onbase.RED_JOB`) - the task waits as `check_measuring_on_base`. sk-run's "pass --in=" / "room retired" is
  `unreachable` (asked again after `RETRY_S`), never `unmeasured`, so never a `check_unmeasurable` owner park; a refusal an older rig kept is measured again.
- Rule: a burned task is the owner's card only when the rig has no move left. After the re-cut (`recut_state` used) or where no cut is possible, the burn
  decision (`burn_hold`, `ladder`/`rejected`) answers nothing while `parked.final_state` is `due`, `lanes.end_ladder` parks nothing (`ladder_state.final_due`),
  and `panel.attemptlane.final_attempt_lane` opens ONE room on the strongest free agent lane (`independence.AGENT_POOL`, never money or `lead`) whose head
  is rated, in the category of the published floor of the task's size lane (its `lane:`, else `code`), at least that floor - a lane whose model already
  failed the task only when no other clears it. `dispatching.dispatch_task` records it (`final-attempts.json`, per `editsig.version_tag`: the hard cap, an
  owner edit is a new count); from then on the burn decisions read the final room's rooms only. When it burns too, the card ends with what was tried
  (`parked.final_sentence`: the parent's re-cut, the final lane and room); no lane over the floor is recorded at once and the card says so.
- Why: 2026-11-11 on CT 109, 10 "gave up" cards: pie-js-67 and text-on-phone s4 merged by the operator (empty parks), vbb-ux-locked s5-s3 requeued, vbb-api-emits
  s3-s1 red on a spec the base deleted (948ca8e), pie-js-70/72/73 refused "pass --in=" on the base, pie-js-30 s4-s3, multi-page s8-s4 and touch s1-s4 depth-2
  stages ended by the action budget with `strong`/`last-chance` never tried after the re-cut.
- Off: `lifecycle.final_attempt` false gives the card at the ladder's end as before. Check: `rig/slot-test <slot> tests/test_a_park_ends_with_its_cause_2026_11_11.py`.

### A green room is not cut; a burned stage of a stage re-cuts its parent once (`lifecycle.measure_at_budget_edge`, `lifecycle.parent_recut`, 2026-11-03)
- Rule (task lifecycle plan step C1): at the action-budget edge (`handover.end_over_action_budget`) a head the record has not measured gets ONE run of
  the task check OFF the events loop (a daemon thread per room, `handover._edge_start`; it waits while another rig step - the merge loop's own run - works
  on the room, so two runs of one room's check never overlap). While it is pending the room is not cut; still pending after `EDGE_DEADLINE_S` (30 min,
  `waits.EDGE_MEASURE_DEADLINE_S`) it is cut as before. Only a record that names a check (`check_cmd`). The run is
  the task check (`handover.green_at_the_edge` -> `gate.check.check_gate_run`, stamped `budget_edge_check` before the run); green on the room's head =
  no cut, the room reports and the gate goes on. A head already measured, a task with no check, or the setting off: the record decides, as before.
- Rule (C2): a base's own failures are the per-head base-failures store (`config.BASE_FAILURES`), read by `gate.basered.base_failures` (never a run);
  `gate.basered.is_base_red(project, row)` (every failing id fails on the base too - `onbase.red_only_where_base_is_red` - or the base does not load and
  the run failed to load files) is what `parked.should_park` subtracts. `parked.BASE_FILE` (`base-red.json`), `note_base_red`, `read_base_red` are
  gone: nothing wrote that file, so no base failure was ever subtracted; the dispatcher's cool-off gets no `base_red` any more (`base_broken` stays).
- Rule (C3, owner): a depth-2 stage (`ladder.CUT_DEPTH_MAX`) whose ladder ends is not the owner's card on its first end. Its ladder still ends (`park`,
  no room goes on), but `lanes.end_ladder` parks nothing and names `recut_parent`; `parked.owner_hold_detail` holds nothing (an older `ladder` park
  of it neither); the dispatcher (`dispatcher.picking.recut_parent`, one model call a tick like any split) cuts the PARENT once more with
  `split.run_split(recut=)`: told what is done (`split.recut_note`: the merged stages, the burned stage's findings and branch), new stages numbered
  on after every stage it ever had, its open stages moved to `rejected/` with the reason, the parent's `blocked_on:` naming the new ones. The one
  re-cut is recorded per (parent, its brief hash) in `parent-recuts.json` (`parked.note_recut`; the re-cut rewrites only `blocked_on:`, outside the
  hash): a stage of that parent that burns again, or a re-cut that fails (`person`, `rig_gap`), is ONE owner card (`ladder`, "its parent was re-cut
  once already"). An owner edit of the parent's brief allows one more.
- Rule (2026-11-05): the depth of a cut and the parent to re-cut come from the task files' `parent:` chain (`parked.stage_depth`, `ladder.cut_depth` with
  a reader; a link counts as a cut only when the child is `<parent>-s<N>-...`, a `-improvements` follow-up stands at its parent's depth), never from the
  `-s<N>` marks in the id - those are read only where the chain stops at a file with no `parent:`. The splitter takes an echo of the parent's id and any
  `s<N>` mark off the planner's slug (`split.stage_slug`; `stage-<N>` when nothing is left). A stage of a stage its REJECTED rooms burned (`parked.burn_hold`
  kind `rejected`, the same reading the `ladder` end uses) re-cuts its parent once exactly like one whose ladder ended (`recut_state`, dispatcher
  `taskstate.recut_due`); only a burn after that one re-cut is the owner's card.
- Why: 2026-11-03 on CT 109, 3 of 9 ladder parks had a check measured green on the room's head after the cut; 8 of 16 "gave up" cards were a
  depth-2 stage parked on its first end.
- Install note: with C3 on, the live `ladder` parks of depth-2 stages whose parent says it was split lift, and their parents are re-cut, one a tick.
- Off: `lifecycle.measure_at_budget_edge` false cuts on the record alone; `lifecycle.parent_recut` false parks a burned depth-2 stage for the owner at
  once. Check: `rig/slot-test <slot> tests/test_budget_edge_and_parent_recut_2026_11_03.py tests/test_owner_turn_not_another_room.py`.

### Who fixes a hold: the rig fixes its own task files (task lifecycle D1, D2; `lifecycle.who_fixes`, 2026-11-04)
- Rule (D1, shadow): every hold - a park, a cap, a hold at the queue door or before dispatch - has ONE next actor, `cause.who_fixes` (owner / splitter
  re-cut / wait on a key / done), read from stored evidence by `parked.hold_fix` (who wrote the file: `taskfile.is_rig_written`, `generated_by` in
  `taskfile.RIG_WRITERS` = `split`, `review-improvements`; any other value is the owner's file; the split parent; the burned-stage re-cut state; a base
  conflict; the base head; the rig version). It acts on nothing: the dispatcher says it in one journal line per change (`eligibility.fix_shadow`,
  `last.json` `fix_shadow`), the panel puts it on the row (`owner_hold.fix`) and counts it in the inbox (`fixes`: `by_actor`, `cards_off`).
- Rule (D2a): a file the rig wrote whose check is green on the base before any work is closed as done (`eligibility.rig_file_done` ->
  `split.close_measured(said=CLOSED_GREEN)`, one commit to `done/`), never parked; a stored `check_green_on_base` park of such a file holds nothing. An
  owner's file still parks (one card).
- Rule (D2b, D2d): a check that ran on the base and proved nothing is measured ONCE per (base head, command) (`onbase.dispatch_verdict(once=True)`; only an
  unreachable ServerKit is asked again). What follows is `eligibility.door_fix`, asked where the answer is measured (`check_on_base`) and wherever the
  kept answer holds the task (`judge_task`): a stage the splitter wrote -> its parent is re-cut with the finding (`proved_nothing` keeps it in
  `state["proof"]`; `picking.recut_pass` -> `recut_parent(proof=)`), once per (parent brief, base head) (`parked.proof_recut_due`,
  `note_proof_recut`: kept beside the burned-stage re-cut in `parent-recuts.json`, never using it up); a file the owner wrote -> ONE owner card
  (`check_unmeasurable` park of the file's version); any other rig file -> waits for the next base head. Never an open-ended re-run, never an owner
  card for the rig's file.
- Rule (D2e, 2026-11-05): the gate's `check_unmeasurable` (the named test missing on two heads, `gate.check.unmeasured_round`) of a file the rig wrote is no park and no card: `parked.gate_proof_kept` leaves the finding (`gate-proofs.json`), `picking.recut_pass` folds it into `state["proof"]`, and the parent is re-cut by the same path and once per (parent brief, base head) as a check that proved nothing; an owner's file keeps its one card.
- Rule (D2c): a split the rules refuse for the plan's FORM after the mends and redos is `refused` (`split.run_split(form_waits=True)`): nothing is
  written, no person is asked; the dispatcher holds it (`split_refused`) until the rig version or the brief changes (`parked.split_wait_key`), the
  same for a re-cut. An unreadable plan is `unavailable` (retried after `SPLIT_RETRY_H`). The splitter's own `wants a split by a person` marks
  are lifted (`split.is_parse_park(form=True)`, `unpark`) and a `split_person` park holds nothing.
- Why: CT 109, 2026-11-04 replay (`tests/fixtures/lifecycle_d_2026_11_04.json`): 11 of 13 `check_green_on_base` parks were rig-written (11 cards ->
  0); 2,332 "proved nothing" base runs in 7 days on 34 stages (-> 34, one each, then a re-cut or one card); 18 open `split_person` cards -> 0;
  3 owner-written files held silently at the door -> 3 cards. D1 agrees with the independent review's blame of the live parks in 92.7 %.
- Off: `lifecycle.who_fixes` false restores the parks, the person marks and the re-run every `RETRY_S`; D1's shadow line and count stay. Check:
  `rig/slot-test <slot> tests/test_who_fixes_a_hold_2026_11_04.py`.

### A mergeable task always has a next actor: auto-merge merges it, or the owner is asked once, with the reason
- Rule: on an auto-merge project the auto-merge pass never schedules a head it will not merge. When it will not act (the project's
  breaker is tripped, the due-time run refused it, git refused the merge, the
  owner pressed "stop") it writes
  `automerge_blocked` on the goal record (`rigcore.merge.policy.automerge_hold`: key = head + gate, `kind`, `why`), which
  `cause.gate_of` turns into the owner's merge card carrying the reason, and it asks the plain merge question once per head
  (`merge_asked_key`). `capped` and `breaker` are re-read every pass and clear themselves when the cap lifts or the breaker is reset;
  `stopped` and `refused` are sticky for that head until the head or the gate moves. The Telegram note is said when the hold is new,
  never while it stands (a `breaker` hold has none: the breaker said its one notice).
- Why: pie-js-43 (2026-10-18) was green, approved and mergeable on a project already at 3 of 3 merges. The pass scheduled it, the due-time
  run found the cap, cleared the schedule and re-posted the merge card, and the next pass scheduled it again: two cards every ~34 min for
  12 h, no merge, and the inbox called it the rig's (`mergeable`, next actor `rig`) while the dispatcher said "waits for the owner".
- Apply: a task that sits in the inbox's `rig` list as `mergeable` for more than `AUTOMERGE_DELAY_MINUTES` plus a few minutes is a
  bug, not a wait: read `automerge_at`, `automerge_key`, `automerge_blocked` on its goal record and the `held=` count of the
  `auto-merge: pass` log line.
- Rule (2026-11-01): a task check recorded red outranks a stale `merge_ok` (`parked.waits_for_merge`; a stage 0's `check_expect: runs` is
  exempt). The fail-to-pass retry can turn a green check red (its new test passes on the base) after the gate was written, and nothing computes
  the gate again: 7b8a776a held `merge_ok: True` with `check_state: red`, the pass skipped it as red, and the card said "the rig merges it itself".
- Apply: "waits for auto-merge" on a project at `auto-review` is the owner's button by design (Settings → projects, `policy__<project>`);
  check the project's level first. efi and vbb went to `auto-merge` on the owner's word, 2026-11-01.

### Auto-merge stops on a consequence, not on a count (the breaker, `rigcore.merge.breaker`)
- Rule: there is no daily limit on automatic merges (the optional `AUTOMERGE_DAILY_CAP`, 0 = off, was removed 2026-10-23: the
  count and its `automerge-daily.json` are gone). What stops auto-merge is the PROJECT's breaker. After an automatic merge lands, the base is measured
  (`onbase.failures_on_base` at the base's head now: one full suite in the canonical checkout the merge fast-forwarded, the failing-test
  identities the gate uses for "red only where the base is red") and compared with the base's failures at the head the merge was made on
  (`base_before` on the merge's ledger line, read from `base-failures.json`; unknown means green, unless the gate itself accepted a
  red-only-where-the-base-is-red run, then no verdict). A test failing more times than before, or a suite that no longer loads, trips
  the breaker; so does the owner reverting an automatic merge from its card. A red the merge did not add never trips it.
- A flapping base test is not a merge (`breaker.remeasure_red`, default on, 2026-11-03): a red `after` with ids the baseline lacks is measured once more
  (`failures_on_base(fresh=True)`) and the base before the merge is read again from the store (`breaker_confirm`); the breaker trips only on a failure that is
  new in both looks. A second measurement with no verdict is asked again later, a baseline unknown stays no trip. Off: the first look trips. (efi,
  2026-11-03 21:14: `pack-smoke > holds the build...` was red on 9 of 16 base heads, merge 37243fdb tripped it.)
- Rule: a known flaky test never trips the breaker (`breaker.ignore_flaky`, default on, 2026-11-05; off restores the above): a failing id that was red on any of the
  project's last 10 measured base heads in `base-failures.json` (the head under judgement left out; `breaker_flaky_ids`) is dropped from the new failures before the second
  measurement; only an id not seen red recently trips. It is logged (`breaker: ... flaky: <ids>`) and told ONCE per project and id (one notice; `flaky` in
  `automerge-breaker.json`), so file the test. (efi, merge af96b177: `pack-smoke > holds the build...` red on 9 of 16 heads, merge or not.)
- What a trip does: auto-merge in that project stops; every mergeable task of it becomes the owner's merge card with the reason
  (`automerge_hold` kind `breaker`, picked up by `cause.gate_of`, within one pass); ONE notice names the merge (task, sha) and the new
  failures. Until the merge is measured the next automatic merge into the project waits (a suite run), so the first bad merge is the last.
- Rule: a card's reason ends whole (2026-11-05, efi card cut at "нові паді"): the reason is built to fit `cause.WHY_SHOWN` (300) - at most 2 failure names that
  fit, then "and N more", else the count; a long task name is shortened at a word - and every slice of it (`panel.rooms`, `state.model`, `automerge_hold`) cuts
  with `text.trim_words`, never `[:N]`. The full failure list stays in the notice and in `automerge-breaker.json` (`failures`).
- Reset: only the owner (`POST /api/dash/project` action `automerge_reset`, rig-ops `automerge_reset(project)`), or the base measured green on
  a later head (rechecked every 10 min). State: `run-snapshots/automerge-breaker.json` (`watch`: merges not yet judged, `tripped`: per project).
- Why: a count slows a good merge as much as a bad one (components/pie-js hit 3 at 01:30 on 2026-10-18 and merged nothing for the rest of the
  day) and does not stop the first bad merge. Every automatic merge already passes a green run, the review, the diff caps and a head check;
  what is left to watch is what it did to the base (owner decision, 2026-10-18).
- Apply: the base being unmeasurable (ServerKit down, a checkout that does not hold the merge, a report that names no failing test) trips
  nothing; the watch is dropped after 90 min (`BREAKER_SETTLE_MAX_S`) with a log line `breaker: ... no verdict`. Read a project's state in
  `automerge-breaker.json` and `docker logs studio-bridge | grep breaker:`. A merge made by hand is never watched.

### A missing branch is not a merged one; a merge answers codes, not words (F1 step 1, F10 step 1, 2026-10-22)
- Rule: "merged" has one owner, `rigcore.common.mergetruth`. `git_finish_branch` answers `(project, code, detail)` with a code from
  `rigcore.common.mergecode` (`merged`, `already`, `missing`, `no_green`, `no_task`, `no_state`, `dirty`, `overlap`, `conflict`,
  `not_merged`, `patch_failed`); a branch the canvas view does not show is `already` only when git proves the work is in the base (the
  branch or a measured head is, or the merge commit the rig's own merge recorded is: `git.room_merged_proof`), else `missing`: the record
  and its branch field are kept, no sibling attempt is superseded, and the owner is told which branch to check. The merge gate's refusal
  carries its code too (`mergecode.GateWhy`, published as `merge_code` beside `merge_why`): `needs_review` starts a reviewer from the
  merge buttons, `red` and `no_run` are what the panel's bucket reads. Words (`merge.result.<code>`, the gate sentences) are for display
  only: no code reads a sentence in either language, and a new reader of "merged" asks `mergetruth.is_merged` / `tags_merged`.
- Why: `finish.py` took "no such branch in the canvas view" for "merged" - a force-delete or a wrong root spelling stamped the record
  merged for good and parked the task's other attempts. The merge buttons looked for "рев'ю" in the gate's sentence (an English rig
  never matched, a weak approval's text did), and the panel for "червоний" while the stage check says "червона".
  The merge step's own record (`merged`, or git's answer `merged_git`) is itself the proof; a record with a merge commit and no
  `created` is still asked for that commit; and for a gone branch only, a recorded head that is in the base and newer than the room
  counts (a hand fast-forward merge, then `branch -d`). The card of a `missing` branch offers "mark merged" (`mark_merged`): the record
  then says `merged_via: owner`, `merged_by`, `merged_at`, and the task's other attempts close as after any merge. A gate published before
  it carried a code is republished once at bridge start (`policy.republish_unpublished_gates`).
- Apply: a `missing` answer is a person's question, never a retry loop; find why the branch is gone (`git reflog`, the room's
  record), then press merge again or "mark merged". Not yet moved (audit F1 steps 2-5, F10 steps 2-4): the `branch -D` sites without a merged check, `review-server:400`,
  `taskdone BRANCH:merged`, `breaker._landed`, `throughput._TP_MERGE_TEXT_RE`, the dispatcher's `blocked_code` (`policy.REMEASURABLE_REFUSALS`,
  `panel/ending.RED` and `common/refusal.REFUSAL_TABLE` are gone, 2026-11-04, below).

### The gate is read by its code and asked again when its inputs move; review waits for a green suite (merge gate plan steps 4-5, 2026-11-04)
- Rule (2026-11-05, room 06e812e0): a validate verdict is reused only for the same head under the same rules (`validate_rules` == `gate.validate.VALIDATE_RULES`).
  Bump `VALIDATE_RULES` whenever what counts as a validate FAIL changes; the hourly stale-run sweep then re-measures every unoverruled FAIL measured under
  older rules (`fail_under_old_rules`). Without the bump a fixed validator never reaches a head it already refused.
- Rule (step 4): no reader decides from the gate's sentence. `cause.gate_of` -> `refusal.refusal_gate` maps `merge_code` (`KIND_OF_CODE`: `red` -> red,
  `no_run`/`unmeasured` -> rig_unmeasured, `review_stale` -> review_stale; `blocked`, `other`, `needs_review`, `weak_approval`, `consumer` read the run and
  validate fields; `outside`, `owner_tree` are the owner's); `panel.ending` reads `merge_code == red`. The codes are finer at the source: a stale approval
  is `review_stale`, an unread head / owner tree / validate that saw no file is `unmeasured`, validate errors are `red`, the owner's uncommitted work is
  `owner_tree`; the merge button starts a reviewer on `mergecode.REVIEW_DUE`. `blocked` is only a room that says `partial`/`blocked`/`wrong-task`: a `done`
  over a red run or red check at the head is `red`, a `done` no green run of this head backs is `no_run` (`outcome.done_claim_code`; the rig measures it).
- Rule (`gate.on_read`, default on): `publish_merge_gate` writes `merge_inputs` (`mergecode.inputs_key` over `GATE_INPUTS`) beside its answer. A refusal
  whose inputs moved (or that has none: published before) is asked again by goal-watch (`policy.refusal_due_again` in `republish_remeasurable_refusal`)
  and by the start pass (`republish_unpublished_gates`), and reads as `none` (no answer yet) meanwhile. Codes asked again regardless:
  `policy.REMEASURABLE_CODES` (`no_run`, `unmeasured`, `outside`, `owner_tree`). Off: only those codes are asked again; the codes and readers stay.
- Rule (step 5, `review.green_suite`, default on): `gate.check.red_at_head` refuses a review on a head whose suite is red AT that head (`test_head`), as it
  did for a red task check; not for a stage 0, a suite red only where the base is red (recorded green), or a room with 3 red heads (check or suite,
  `test_history` entries now carry `head`) since its last round (`red_heads_need_review`). A green task check over a red suite goes to the room as a
  red-gate round (`cause.red_gate_reason` item `run`). Off: the task check alone decides.
- Why: 0061c36f/030d9a39 (vbb) stayed "blocked: no acceptance quote" on a green, strongly approved head (030d9a39's problem was gone since 10-31; 5 such stale refusals in the window, 2 of them approved: 030d9a39, e7d53397); 40 of 64
  `done` refusals in the window were "done over a red suite" coded `blocked` (panel bucket "waiting for review"); 101 of 638 rounds read a red suite, 66
  approvals of them, 62 in rooms never merged; the new rule would have started 1 of the 101. Replay: `tests/test_gate_steps_4_5_replay_2026_11_04.py` (fixtures `tests/fixtures/gate_steps_4_5/`).
- Check: `rig/slot-test <slot> tests/test_gate_steps_4_5_replay_2026_11_04.py tests/test_needs_me_refusal_kinds.py tests/test_gate_rules_regate.py
  tests/test_gate_states_are_codes_2026_10_22.py`. Install: rigcore (common/mergecode, refusal, cause, settings, outcome, merge/policy, gate/check, gate/tests,
  gate/hygiene, decide, review/start, panel/ending, state/inputs, state/model, i18n en+uk), the bridge restart (the start pass republishes every open
  refusal once), review-server restart. Read: `merge_inputs` on a goal record; `docker logs studio-bridge | grep ворота:` shows the re-asks.

### A task lands as ONE squashed commit; a moved base is built on again; a refusal stays on its card (owner report, 2026-10-31)
- Rule: every merge (`merge.finish.git_finish_branch`: the panel, Telegram, auto-merge, the fix loop) and the resolver's patch
  (`merge.conflicts.apply_conflict_patch`) land as ONE commit on the base (`merge.squash`, owner decision 2026-10-27): the squash of the branch
  plus the task file's move to `done/` (with its Outcome section) built on the base's head AS IT IS NOW with NO checkout (2026-11-02, below), one commit
  whose subject is the task id, whose body names the rooms, the branch at its head, the gate it passed and `file: <task> merged, task moved to
  done/` (the line `mergetruth`'s probe and the throughput page find). The room's own commits are kept as `refs/rig/merged/<task>/<cid8>` (the
  branch head, written after the advance; mirror-sync's `@carry` takes `refs/rig/merged` to the /srv/git mirror and so into the backup), then
  the branch is deleted as before. A squash that adds nothing (only a generated file the base's copy won) is still the task's one, empty, commit.
- Rule: a merge and a close by hand never check a project out (2026-11-02). The merge builds in a scratch index under `/tmp` of the canvas container
  (`squash.scratch_dir`, removed after; nothing registered, no ref moved): the squash is `git --attr-source=<base> merge-tree --write-tree` (the
  attributes the old checkout of the base gave the merge: a `merge=` driver or `binary` reads the same), the resolver's patch `git apply --cached`; only
  `docs/TASKS` of the result is written out (the move and `parents_closed_by` read it); the commit is `commit-tree -p <base>`, the message cleaned
  by `git stripspace` as `git commit -F` cleaned it, author/committer `agent`. A conflict is merge-tree's conflicted list (exit 1) - the same paths, the
  same `CONFLICT` code and resolver; a merge git cannot make (no branch, unrelated histories) is `NOT_MERGED`, never an empty commit. The close
  (`panel.taskclose`) writes HEAD's `docs/TASKS` into a temp dir through a scratch index, moves there, and commits the changed files with
  `split.commit_object` - the one "commit these files onto that head" helper (`commit_files` lands it the same way). Measured on CT 109 over the NFS
  share (throwaway `--shared` clones): the old scratch worktree cost kontrl 82 s to add + 21 s to remove (pie-js 26 + 8 s) per merge or close,
  plus again per rebuild on a moved base; now a kontrl merge builds in 0.34 s and commits in 0.08 s in the canvas container (pie-js 0.3 + 0.8 s), a close
  0.7 s (pie-js 0.3 s), same tree. ~10-20 merges a day (`/opt/stacks/studio-bridge/data/merges.jsonl`: 146 from 2026-10-14 to 11-02, 100 in the
  last week). Needs git >= 2.40 where the merge runs (2.47.3 on CT 109 and in agent-canvas). Tests:
  `tests/test_merge_squash_without_checkout_2026_11_02.py`. The scratch worktrees that stay are those something runs in: the gate's merged tree
  (`gate.landing`), the fail-to-pass tree (`gate.base`), room and reviewer trees (`git.py`, `review/tree.py`).
- Rule: the base advances in ONE place, `finish.advance_base` (both doors): a compare-and-swap of the ref when the base is not checked out,
  else `git merge --ff-only` in the owner's checkout after checking the base is still the head the commit was built on. A base that moved
  (another rig writer committed into it) is `BASE_MOVED`, never a refusal: the merge builds again on the new head, up to `MERGE_ATTEMPTS` (3).
  A conflict is refused naming its files, the branch kept, the resolver or the room's reconcile round asked (`_conflict_result`, unchanged rule).
  The canonical tree is the base's truth; the /srv/git mirror follows it (mirror-sync, within a minute; CT 109 runs no hook) - a merge is never
  built "from the mirror", which can only be behind.
- Why: the owner's merges of ced26954 (vue-block-builder, 2026-10-31 19:23:29), f389ff8c, 5737d2a7, 1b7a15f6, 7d25cc45 (2026-10-28) were refused
  "не злилось (hint: Diverging branches can't be fast-forwarded ...)" by the old `_run_ff` (`merge/finish.py:938` on installed 2f702197): the merge
  read the base at the start, built a `--no-ff` merge commit on it, and fast-forwarded minutes later. Between the two, review-server's
  improvement task of the PREVIOUS merge ("task: <slug>-improvements proposed by the review of <slug>", `panel.improvefile` through
  `split.commit_files`) landed on the base (7295edb at 19:23:06, 3da27b9 at 22:03:13). The tree lease did not stop it: in the bridge's container
  the lease file is `/mnt/mega/.rig-leases/components.json`, which no host process sees
  (`docs/TASKS/proposed/rig-bridge-2026-10-31-the-bridges-tree-lease-is-a-file-only-it-sees.md`).
- Rule: a refused or failed owner's action stays on its card, in red, until the card moves on. The bridge writes `card_key`
  (`common.cardkey.of(goal)`: branch, settled/test head, review verdict and head, merge gate and code, fix rounds, hygiene head, merged) beside
  `reviews/<cid>.decision.result`; ONE reader, `panel.decisions.last_refusal` / `refusals_all`, gives the inbox and the task page the refusal while
  the record's key is the same (a result from before the key: while fresh, 6 h), the card carries it as `refused {action, state, text, at}`
  and `cards.js` draws «злити» не виконано, N хв тому: <why> (`i_lastRefused`) with the danger colour. The toast is unchanged.
- Rule: files outside the task (the hygiene findings: junk, a mass deletion, a new root file, a big binary) are named on the merge card (the
  refusal lists them) and stop only the AUTOMATIC merge: the gate's code is `mergecode.OUTSIDE`, one of `OWNER_DECIDES`, so the owner's press
  merges them (`policy.owner_merge_allowed` records `hygiene_accepted_head`; a new head is judged afresh).
- Rule: an index removal of a file whose matching ignore rule the BRANCH added is not a mass deletion: the rig's commit
  (`git.untrack_newly_ignored_cmd`) and the hygiene gate ask the same predicate, `git.NEWLY_IGNORED_FN` (the gate reads the branch's own
  `.gitignore` blobs, `rig_ref_ignores`). Why: cdec7488's pie-js-untrack-example-bundles was refused "масове видалення: 1" for the 7 bundles its
  own task untracked.
- Check: `rig/slot-test <slot> tests/test_merge_is_one_squashed_commit_2026_10_31.py tests/test_untracked_on_purpose_is_not_a_mass_deletion_2026_10_31.py
  tests/test_a_refused_action_stays_on_its_card_2026_10_31.py tests/tier2/test_a_refused_action_on_its_card_api_2026_10_31.py`, and `--tier3
  tests/tier3/test_a_refused_action_on_its_card_page_2026_10_31.py`. Install: rigcore (merge/finish, merge/squash, merge/conflicts, merge/policy,
  gate/hygiene, git, records, common/cardkey, common/mergecode, panel/decisions, inbox, taskpage, pageactions, throughput) on CT 109 and the bridge
  restart; review-server restart for the panel; `review-panel/cards.js`; `mirror-sync` + `mirror-sync.conf` on VM 105 (rig-ship).

### An owner's press is taken within seconds; projects run side by side; the card says "taken" (`rigcore.presses`, owner report 2026-10-31)
- Rule: the owner's mailbox (`reviews/<cid>.decision.json`, `.ask.json`, `.confirm.json`, `.reviewer.json`, a note `<cid>.json`) has ONE
  consumer, `presses.serve_forever`, a thread of the bridge (`loop.start_work_loops`; `decisions_loop` is gone). It scans the folder every
  `SCAN_S` (2 s, a listdir: no inotify in the stdlib) and wakes at once when a lane ends; each file runs `decide.take_reviews([name])` in a
  thread of its own as soon as its keys are free: its room (`room:<cid>`: two files of one room never run at once) and, for a decision, each of
  the room's projects (`project:<p>`: one project's decisions in PRESS order, i.e. file mtime, never name order). At most `LANES` presses
  (env `RIG_PRESS_LANES`, default 2) run at once, different projects in parallel; the notes have one lane of their own (serial, as before), so
  a press never queues behind a retried note nor a note behind a merge. A file put back (its room cannot take it yet) is looked at again after
  `RETRY_S` (10 s), at once if something new was posted to it.
- Rule: the locks are the ones the rig already had, now taken from separate threads: the claim (`common.mailbox.take`, a rename under the
  file's lock: a file is carried out once), the tree lease of every project the merge writes (`merge.finish.git_finish_branch`; another
  thread of the bridge is another writer, so the automatic merge sees `treelease.busy` and skips, or waits as a writer). A scan never puts a
  claimed file back any more (`mailbox.waiting` lists only posted files); `mailbox.recover` does that once, when the bridge starts.
- Rule: the card says whether the bridge has taken the press: `panel.decisions.pending` carries `taken` (the claimed `.taking` file; a
  claimed one is read before a newer posted one), `/api/inbox` and `/api/state` give it in the deciding reason's vars, the task page's
  `/api/decide/result` in `pending`; `cards.js` draws «рішення прийнято, rig ще не взяв його… 0:05» (`tr_deciding_queued`) until then and
  «зливаю… 0:45» after; the inbox's rig line shows it too.
- Why: four merges pressed at 20:30 on 2026-10-31 landed 20:34 (cdec7488, pie-js), 20:38 (52af3422), 20:43 (a5657902) and later
  (ced26954): `decisions_loop` ran `take_reviews` over the whole folder in one thread, 3.5-5 min per merge, so each press waited behind every
  merge before it, of any project, and the card said nothing about it ("the rooms do not react to my actions").
- Watch after shipping: `docker logs studio-bridge | grep presses:` - every press logs `<file> taken after N s (M running)`; N over 10 is a
  regression (a lane held by a slow decision of the same room or project is the expected exception). Two merges of different projects must
  overlap in the `merge:` lines. A press stuck on «рішення прийнято...» for minutes means the worker thread is not running (a bridge without
  the `presses:` lines).
- Check: `rig/slot-test <slot> tests/test_an_owners_press_is_taken_at_once_2026_10_31.py tests/test_stores_wave2.py tests/test_panel_batch_5.py
  tests/test_auto_merge_does_not_hold_the_events_loop.py` and `--tier3 tests/tier3/test_a_press_is_taken_at_once_page_2026_10_31.py
  tests/tier3/test_panel_batch_5_pages.py`. Install: rigcore (presses, decide, loop, common/mailbox, panel/decisions, panel/states) on CT 109
  and the bridge restart; review-server restart; `review-panel/cards.js`, `review.js`, `pages/inbox.html`.

### An owner's start is never refused for full lanes: one queue, one door, served first; a merge_ok attempt is a merge card (owner report 2026-10-31)
- Rule: every owner's START - continue / run a room (`/api/dash/room`), dispatch / from scratch / run whole / "run now" a task
  (`/api/dash/task`), Telegram's resume, retry and `/resume` - goes through ONE door, `common.ownerstarts.door_answer`, applied by
  review-server's `_json` hook (`_owner_door`) to whatever the start path answered. A person's 409 `full` (`places.admit`) becomes HTTP 202
  `{ok, queued, position, text: "queued: the next free lane is yours"}` and an entry in ONE queue (`<PANEL_STATE>/owner-starts.json`, press
  order; a second press of the same room or task keeps its place and takes the newer request); a press while earlier presses wait goes behind
  them untried (`wait_behind`). The rig's own timers (`roomstops.AUTOMATIC_AGENTS`) still hear 409 `full`; `admit` (a question) is never
  queued; any other refusal passes unchanged. A `whole` that already cleared its split mark waits as a plain dispatch. Telegram's doors ask
  `admission.queue_owner_resume` (the gate's refusal carries its code, `admission.CodedRefusal`), which POSTs the panel's door as the person.
- Rule: rig-autodispatch serves the queue FIRST on every pass in `on` and `dry` (not `off`, not a manual `--dry-run`), before the breaker, the
  caps, the fix rounds and its own picks (`dispatcher.panelio.serve_owner_starts`): `GET /api/dash/owner-starts`, then each entry POSTed back
  to its own door with `queued: <id>` (`ownerstarts.door_caller` judges it as the person who pressed; a dispatch carries `override: owner`, so
  it goes ahead of the fix rounds). Still full: it stays first and the rest wait; any other answer settles it (a refusal stays on the card,
  `START_REFUSED_KEEP_S`, 6 h). While one waits, the pass opens nothing of its own. A queued press asks a dispatcher pass at once (`_nudge`).
- Rule: the card says it: `/api/inbox` cards and rig lines carry `queued {state, action, at, position, text}` (`ownerstarts.by_target`), the
  task page `queued`; `cards.js` draws «продовжити» у черзі (№1), N хв тому: наступний вільний лейн - твій (`queuedHtml`), a queued start its
  door refused later in red; the toast after the press says «У черзі (№1)...»; the run dialog no longer shows `full` as a gate (`rungates.gates`
  `queues`).
- Rule: a task whose CURRENT attempt (`task["room"]`, `taskrows.current_attempts`) has its branch merge_ok (`parked.waits_for_merge`) is a merge
  card whatever that room or an heir does next - idle, stuck, errored, out of steps, the task parked (`states.mergeable_attempt` in
  `states.task_room`, and `_judge` asks it before every gave-up rule). Only a room that works right now (running, asking a yes) still speaks; a
  merge conflict and a refusal the owner decides keep their own reason; a carried stage 0 and a merged room are not merge cards.
- Why: 2026-10-31 21:00-21:30Z the owner's continue / scratch / whole answered "the rig's lanes are full: 4 of 4" six times (again for
  fb221094 at 22:4x) while `/api/decide fix` answered "queued"; the doors were `review-server` `/api/dash/room` (`admit_existing_room`,
  `roomadmission.py:178`), `/api/dash/task` dispatch/scratch (`roomguard.dispatch_project_guard` -> `dispatching.py:148`), `run_now`
  (`rungates.py:99`), whole (`pageactions.task_owner_action`), and Telegram (`callbacks.py` resume/retry, `commands_room.py` `/resume`).
  ebb293cb was merge_ok, approved three times, and carded `room_stuck` with scratch/continue and no merge (idle after one call -> `room_dead`).
- Watch after shipping: `journalctl -t rig-autodispatch | grep "owner start"` - each queued start is served on the first pass with a free
  lane; `grep "owner start queued" /var/lib/review-server/actions.log`; `cat /var/lib/review-server/owner-starts.json` must empty itself.
  An entry that never leaves while lanes are free means the dispatcher is `off` or cannot reach the panel.
- Check: `rig/slot-test <slot> tests/test_owner_starts_queue_2026_10_31.py tests/test_an_approved_mergeable_attempt_is_a_merge_card_2026_10_31.py
  tests/test_one_start_gate.py`, `tests/tier2/test_owner_starts_queue_2026_10_31.py`, `--tier3 tests/tier3/test_owner_start_queued_card_2026_10_31.py`.
  Install: rigcore (common/ownerstarts, common/waits, common/i18n, admission, panel/states, panel/inbox, panel/pageactions, panel/rungates,
  dispatcher/panelio, telegram/callbacks, telegram/commands_room) on CT 109 + bridge restart; review-server and rig-autodispatch; the panel's
  `cards.js`, `review.js`, `taskctl.js`, `panel.css`.

### An owner's fix note goes first to the next free lane, waits quietly, and the card says where it stands (owner report 2026-11-01)
- Rule: a fix note marked `owner` (`decide.card_fix`) that the mailbox pass cannot start for a full rig (`admission.lanes_full`) is an entry of the
  ONE owner-start queue above (`admission.queue_owner_resume(cid, why, fix=True)`: a `run` of the room posted to the panel's door with `for: fix`),
  not a second queue. rig-autodispatch serves it before its own picks like any owner start; it wakes the room, and the note goes out on the next
  look (`may_resume` of a running room passes). Who gets the next free lane, in order: (1) the owner's queue (`dispatcher.panelio.serve_owner_starts`,
  `host-scripts/rig-autodispatch` pass top); (2) the rig's own resumes - fix sweep, fix round, nofinish resume, stall redrive, all `admission.may_start` -
  are refused `owner_first` while the queue is not empty (`admission.owner_waiting`, the panel's queue over HTTP, cached 5 s, unreadable = no hold);
  (3) the dispatcher's new rooms, behind the waiting verified rounds (`places.admit` `fix_first`). A person's own act (`operator`, `owner`) and reviewers never wait for it.
- Rule: a note put back waits (`presses.NOTE_RETRY_S`, 60 s; a press keeps `RETRY_S`, 10 s) and is asked again on the lane-free signal
  (`admission.lane_free`: a lane is free, or the note's room already holds one), read every `FREE_PROBE_S` (10 s) only while a note waits and acting on
  the change to free. `presses: <file> taken after N s` counts from the last put-back, not from the file's time.
- Rule: the card says "fix accepted - waiting for a lane (N ahead of it)" (`ownerstarts.by_target`: `kind: fix`, text `ownerstarts.fix_waiting` in
  `rigcore/i18n/{en,uk}.json`, N = the entries ahead, live on every read; `cards.js` `queuedHtml` shows `q.text` for `kind: fix`).
- Watch after shipping: `docker logs studio-bridge | grep presses:` - a waiting note logs a take about once a minute with N counted from the last put-back,
  not every 20 s; `cat /var/lib/review-server/owner-starts.json` shows the entry with `"for": "fix"` and it empties when the room runs. An entry that never
  leaves while lanes are free means the dispatcher is off: the rig's own resumes are held behind it (`owner_first` in the bridge log).
- Check: `rig/slot-test <slot> tests/test_an_owners_fix_note_goes_first_2026_11_01.py tests/test_an_owners_press_is_taken_at_once_2026_10_31.py
  tests/test_owner_starts_queue_2026_10_31.py tests/test_waits_registry_2026_10_23.py tests/test_user_text_catalogue.py`. Install: rigcore (presses,
  admission, decide, common/ownerstarts, i18n catalogues) on CT 109 + bridge restart; review-server (queue read) unchanged; `review-panel/cards.js`.

### A stopped room's work is committed before its mark; a turn that ended without finishing is resumed once (owner report 2026-10-31)
- Rule: a room the rig declares stuck, gave up on or ended has its tree committed by the rig's one commit path (`git.git_commit_task`: junk
  unstaged, the untrack rule, the key scan, only on the room's own branch) BEFORE its record is marked: `git.commit_before_mark` in the stall
  guard's give-up (before `stall_gave_up`), `handover._park_task` (stop, commit, then `task_parked`) and `handover._end_burned` (stop, commit,
  then `ceiling_cut` + `ladder_state`; a stop seen late is committed by `finish_end` as before). goal-watch looks at the tree of a room the
  canvas calls `stuck` or `error` (`commit_left_work`, the recorded look `left_work_state`) once per change of the room, so no reader - the
  card, the dispatcher's attempts, the audit - meets it with the work still in the tree.
- Rule: a turn that ended without finishing - the room's last agent event is a message with no tool call and no finish, or it is idle after
  the brief with at most `CALLS_MAX` (2) tool calls - is resumed ONCE (`supervise.nofinish`, from goal-watch, BEFORE its tree is looked at):
  the start gate (`admission.may_resume`; a full rig waits and is asked again next pass), the next link of its lane (`lanes.tier_chain`, read
  back), the model-facing `nofinish_resume` nudge. The record keeps `nofinish {kind, at, resumed, lane_from, lane_to}`. Not for a reviewer, a
  merged, handed-over, parked, cut, stopped or abandoned room, nor one whose branch waits for a merge; a stop fresher than
  `NOFINISH_QUIET_S` (5 min) is left to the bridge's own turn nudges, and one older than `LOOK_GRACE_S` (2 h) or whose tree was already looked
  at (`left_work_state`) is the audit's as it is - a ship never wakes the fleet's old rooms.
- Rule: until that resume is spent the room is not judged (`cause.classify_end` reads `nofinish` as `deferred`, at most `LOOK_GRACE_S`), so
  neither the `empty` park nor the attempts cap counts it; after it, the room is judged like any other - once, never a loop.
- Why: fb221094 (components/vue-edit-form-inputs, efi-dx-no-served-playground) did the whole task (KitchenSink.vue, main.ts, index.html,
  vite.config.ts, the spec, package.json, README; check and `npm test` exit 0) and it sat UNCOMMITTED for 3 days under the canvas's `stuck`
  (its goal record had no look at all) while its task parked "attempts: 6 rooms" (the tree is backed up in
  /var/backups/rig-operator-2026-10-31/ on CT 109). 4b895b9d: three malformed tool calls, then a plan as prose - "empty on the top rung";
  2020406d and ebb293cb idle after the brief with one call.
- Watch after shipping: goal-watch's journal on CT 109 - `ended without finishing (message|idle_brief) - resumed once on <link>` and `stopped
  (stuck)` looks; a `nofinish` record that stays `resumed: false` for hours (`waits` names the gate) means the lanes never freed for it.
- Check: `rig/slot-test <slot> tests/test_a_room_that_stops_without_finish_2026_10_31.py tests/test_no_lost_room_work.py
  tests/test_goal_watch_stops_measuring_dead_rooms.py tests/test_cause_classify_end.py`. Install: rigcore (git, handover, supervise/stall,
  supervise/nofinish, common/cause, common/i18n, common/waits) on CT 109 + bridge restart; goal-watch.py.

### Read the branch, never the status
- Rule: a room's `finished` status, or a `branch` tag, does not prove work happened.
- Why: specified tasks once produced zero commits across repeated runs while reporting `finished` mid-thought
  (a missing `max_iterations` made the canvas apply its own default of ten; a second "first, do X" instruction
  from the operator was read as the job).
- Apply: `git rev-list --count <base>..<branch>` plus `git status --porcelain` in the worktree is the real test.
  A brief gives one instruction, not two.

### "Merged" is what git says; the record's flag is a cache (`common.mergetruth`, `merge.seen`)
- Rule: a room is merged when its branch tip or a head its record measured is in the project's base (a merge made by the rig, by a
  person or by an operator integration branch), when the base holds its work under other ids (cherry-pick, rebase merge, squash:
  `git cherry` and patch ids), or when the base carries a task-close commit made after the room began that names the room.
  `mergetruth.merged_in_git` is that rule, `merged_cached` keeps the answer per head (a yes for good, a no for 2 minutes), `is_merged(row)`
  and `tags_merged(tags)` read `merged` (the merge step's own flag, the fast path: it also covers a fast-forward, which git's probe does
  not see) or `merged_git`. Never test `row.get("merged")` in new code.
- Writer: goal-watch calls `rigcore.merge.seen.note_git_merge` for every unmerged room each pass (a no is remembered on the record for
  30 minutes per set of heads) and writes `merged_git` + `merged_via: "git:<branch|head|same|task>"`, mirrored to the tags
  `mergedgit`/`mergedvia`; `merge-crosscheck --apply` writes the same at night. The merge step's `merged` is never overwritten.
- Readers on it: panel room rows (`merged`, `merged_via`), the dispatcher's room rows (`places.room_row`, `dash_tables`),
  `parked.ready_unmerged`/`awaiting_fix_round`/`auto_round_coming`, `admission.task_done_refusal`, goal-watch, `model-outcomes`
  (in memory per run: it asks git itself, so a model is rated by what its rooms achieved). Since 2026-11-10 EVERY reader asks it (the last:
  previewgc, places.ended_reason, nofinish, the dispatcher's rows, the panel's states/taskpage/taskrows/now, the gate's re-measure, conv-retire,
  room-failures, merge-crosscheck, revert). `tests/test_merged_readers_read_the_one_truth_2026_10_22.py` fails on a new raw `x.get("merged")`;
  "this attempt was replaced" is the same for `places.superseded_why` (`tests/test_a_superseded_room_is_left_alone_2026_11_09.py`).
- Measured 2026-10-18 (CT 109, 102 goal records of 21 days): flag and git agreed on 99; git alone said merged for 3; the flag alone for
  none. Of 86 panel rows 2 read unmerged for a merged room. Fast-forward hand merges are not seen (a branch tip on the base's
  first-parent chain is indistinguishable from a branch reset to the base); no such case in the sample.
- Rule (2026-11-09): a squash of any number of commits is merged when merging the branch into the base changes nothing but task files
  (`same()`: `git merge-tree --write-tree`, no checkout), also when the base moved around the work; and `merge-crosscheck` asks again a "no"
  written before the base's newest commit (a hand squash moves only the base). The panel's task close takes `merged_via: git:same` as the proof.
  Why: the operator's squashes of d48577a3, b06a7cd8, 6d6ed893 were skipped on goal-watch's older "no". Check:
  `rig/slot-test <slot> tests/test_a_squash_of_a_room_branch_is_merged_2026_11_09.py`.
- Rule (2026-11-10, the nightly `merge-crosscheck` fits its budget): `same()` asks `merge-tree` first and a clean merge is the answer (yes or no);
  `git cherry` and the patch-id search run only when merge-tree conflicts or the branch changes only task files, and the search is one
  `git log -p | git patch-id` pass over the base commits that touch the branch's files (it was one `git show` per commit, 14-25 s on pie-js, repeated
  per recorded head). Rooms are asked most recently active first. A "no" is not asked again when `mergetruth.no_check` proves it (same branch tip, base
  only grew, nothing of the room in the base, and the base's changes since touch none of the branch's files nor delete a directory holding one;
  kept as `crosscheck_no` on the record, ends after 7 days). Run: `merge-crosscheck` prints rooms, probed, skipped and left over budget.
  Check: `rig/slot-test <slot> tests/test_merge_crosscheck_is_cheap_2026_11_10.py`.

### A green run counts for the head it measured, and every file that is not documentation is code (`rigcore.common.runverdict`, 2026-10-22)
- Rule: a recorded test run or task check counts for the exact head it measured, or for a head whose diff since touches documentation only
  (`.md .markdown .txt .rst .adoc` and `LICENSE`-like names, a positive list). Every other file type is code: `.tsx .jsx .json .css .html` too.
  A result that names no head is stale; a branch whose head cannot be read is stale; unknown is not green.
- Owner: `runverdict.run_verdict(green, head_then, head_now, changed)` returns green / red / stale / unmeasured and why. Readers on it:
  `gate.tests.run_still_valid` (merge gate, re-gate sweep), `gate.check.check_gate`, `outcome.gate_green` (takes the branch's current head; a caller
  that names none gets "not green"), `review.brief.check_measured` (so the packet's check section), `gate.rounds`, `panel.worktrees`. A new reader
  asks `runverdict`; it never compares `test_head` to a head by hand and never keeps its own list of code extensions.
- Why: kontrl-tariff-34 merged on a run measured at another head (a049dad): the old list of code extensions had no `.tsx`/`.json`/`.css`, an
  empty head read as valid, and the reviewer's brief said "green" without a head. Audit `docs/research/2026-10-22-decisions-without-one-owner-audit.md` F3.
- Left on purpose: `gate.tests.CODE_EXT` answers "where do code signs make sense" for `review.static` only; the readers of `test_green is False`
  (`common.refusal`, `review.escalate`, `common.cause`, `handover`) do not decide a merge.

### A task is open, proposed, done or rejected in ONE place; a rejected task is never done (`rigcore.common.taskfile`, 2026-10-22)
- Rule: `taskfile.place_of / task_place` say where a task is: the queue (`docs/TASKS/`), `proposed/`, `done/`, `rejected/`, none (`gone`) or a queue copy
  beside a closed one (`both`: re-opened, which is open). The folder decides; only a `status:` that closes without doing (`rejected`, `superseded`)
  moves a file to rejected whatever folder holds it; any other `status:` is a note. A proposal left beside a closed copy changes nothing.
  `common.taskdone` is the same rule for the base branch through git (`TASKFILE:rejected|both|done|open|gone`); its states are DONE, REJECTED, OPEN,
  OWN, UNKNOWN, and `taskdone.CLOSED` (done and rejected) is what every start gate, the superseded sweep and the inbox refuse a room on. A rejected task's
  sentence says "was rejected", never "already done".
- `depends_on` has one reading, `taskfile.depends_ids` (commas, spaces, a list, brackets and quotes; no length or case limit), shared by the dispatcher
  (`dispatcher.eligibility`), the panel (`states`, `taskpage`, `dash_tables`, `state.model`) and the edit form. A task that depends on a REJECTED task is
  held for good and says so: hold code `dep_rejected` in the dispatcher, state `needs` / reason `dep_rejected` in the panel (a decision card: edit the
  file or close it). A dependency still in the queue is waited for, one in `done/` is released, a proposed one is not waited for (as before).
- Why: 72 tasks in `rejected/` read "already done on the base branch" (or open) to `taskdone`, a task with both copies was DONE for one reader and OPEN for
  three, and an id of fewer than 7 characters (`pf-04`) was ignored by the dispatcher while the panel showed "waits for pf-04". Audit F7.
- Left for later (audit F7 steps 3-4): `acceptance()` read from the section as well as the front matter everywhere, the branch-to-task id rule
  (five copies), and `BACKLOG.md` / `TRIAGE-*.md` counted as tasks by five listers.

### An heir room carries its task; a merge without a task is an error (`rigcore.roomtask`, 2026-10-19)
- Rule: a room made from another room (an heir, a fix-round child, a reviewer, a resolver) works the task of the room it continues. The task is
  read along the lineage (`roomtask.of_room`: the record's `task`, else the nearest of `inherit_of`/`task_of`/`review_of`/`conflict_of` that has
  one; the canvas tag is the last resort), and the heir's record carries it (`_hand_over`). A merge of a task room (branch `task/...`) that no record
  and no tag names a task for is REFUSED, by name (state `no task`, `roomtask.NO_TASK`; the room and the branch in the text, on `git_finish_branch` and
  `apply_conflict_patch` alike); it is never done with an empty task, and the ledger line (`merges.jsonl`) carries the resolved task slug.
- Why: pie-js-40, 2026-10-18: the heir 6a396b94 had `task_of`/`inherit_of` and no `task`; its auto-merge (e3344c3) had `"task": ""`, the task
  file was never moved to `done/`, the dispatcher kept opening rooms and two more were spent on a merged task.
- Apply: when a merge is refused this way, write `task: <slug>` into the room's goal record (or its ancestor's) and press merge again. To
  sweep what an older merge left behind: `merge-crosscheck --leftovers` on CT 109 (read-only) lists merged rooms whose task file is still open on
  the base, and merged task rooms that name no task; a listed task is a candidate (a file rewritten on purpose after the merge is open rightly).

### An heir's `review_ok` counts for the head a review of its own approved; a lineage rejection of a head blocks it (`rigcore.merge.heirok`, 2026-10-20)
- Rule: the merge gate (`merge_gate`, after `review_approval_stale`) judges an heir's (`inherit_of`) `review_ok`. A round of the heir's own
  (`parked.has_own_review`) that approved exactly the head being merged counts. Otherwise a head - or a tree: a rebase or an amend that moves the
  head and leaves the code - that any room of the lineage (`roomtask.lineage`) rejected is refused until a review of the heir passes it; an
  approval bound to no head at all (nothing says what it judged) is refused as carried. An approval bound to exactly this head, with nothing
  rejected on the way, and an owner's overrule are not touched. The refusal (`merge.heir_*` in the catalogues, uk and en) is not one the rig finds
  by itself: it is the owner's card (`merge_refused_other`), who has the review run again or overrules.
- Why: pie-js-40, 2026-10-18: the heir 6a396b94 merged over a `review_ok` while its predecessor's round 1 had rejected the code. The 30-day record
  (23 merges, 10 of them on a predecessor's branch) holds no merge of a head or tree a lineage review had rejected: the gate was open, not used.
  What did happen twice (6a396b94, 9a6c51e2) is an heir's own review passing a LATER head than the one rejected, with the carried findings in its
  brief (`review.recheck.brief_block`: "fixed, or still there"); that stays allowed. pie-js-40's was a `lower-rated reviewer` on the last-chance
  lane that did not see `annotate-object.ts:225` still open: a reviewer's miss, which no gate on the record can tell from a right `ok`.

### An approval from a reviewer rated under the review lane's floor or under its author does not merge alone (`rigcore.common.reviewstrength`, 2026-10-21)
- Rule: every landed round records `review_strength` (`strong`/`weak`) and `review_strength_info` (model, `overall` rating, floor, floor source, author rating,
  `clause`, round); the history row carries `strength`, `strength_clause`, `reviewer_rating`, `floor`, `author_rating`. Weak is a rating under the floor
  (`below_floor`), more than the tolerance (5 points) under the AUTHOR's (`below_author`: the best `overall` of the model that served the reviewed turns and any other with a quarter of them, as
  `independence.pick_for_task` reads them; an unknown author rating switches that clause off, the floor still applies), an UNKNOWN rating (`unknown`,
  fail-closed: an unrated model is no evidence) or a round with no reviewer pick. A round whose pick carries no `overall` was chosen before this was
  installed (a reviewer in flight): it is not judged, and a record with no `review_strength` is read as one from before. The floor is the one the planner PUBLISHES: `guard.json` `lane_floors.lanes.review` (core `modelplan.lane_rules.publish_floors`, written on every
  `model-plan --apply --write`, carried to CT 109 by `litellm-usage-push` with the rest of guard.json; the bridge container mounts it as `/guard.json`;
  `independence.published_floor`). A file missing, unreadable, older than a day, of another version, without the lane, or read in another rating than `overall`
  publishes nothing, and `independence.review_floor` then falls back to the stand-in: the planner's own rule (0.5 quantile of `overall`) read over the
  distinct rated models the gateway serves. The stand-in is no close copy: 59.9 against the planner's 57 on 2026-10-21, 69.0 against 59 on the same evening's
  config (it reads what the gateway serves, the planner what passes its hard checks). `floor_source` on the pick says which one answered (`published by the
  planner (...)` or `derived: ...`). A published lane with a null floor (fewer than 3 rated routes pass the hard checks) is an answer: no floor, nothing to be under.
  No model or provider name is in the rule; with fewer than 3 rated models there is no floor: the floor clause is off, an unknown rating is still weak and the author clause still applies.
- A weak `ok` is refused by `merge_gate` (button, command, auto-merge and watchdog alike; `merge.weak_approval`, uk and en): it names the reviewer's model, its
  rating against the bar it failed (the floor, or the author's rating) and the findings still open (those of the last `changes` round and the approving round's own).
  Its code `weak_approval` names no kind of its own (`refusal.refusal_gate`), so it is the owner's card (`merge_refused_other`); the owner's overrule passes as always. `start.second_review` asks ONCE
  per approved head, automatically, for a review on a model rated at or over BOTH the floor and the author's rating less the tolerance (`reviewstrength.needed_rating`; `review_min_rating` on the record -> `choose_reviewer_lane(min_rating=)`, `review_refused` lets that head be read again; the other
  refusals stand), and says so on the card; with no such model it says that instead (`review_second: none`). A stronger reader that asks for changes withdraws a weak `ok` at once,
  without the arbiter's hold that protects a strong one. A weak `no` blocks exactly as any `no` does.
- Read it: `rig/weak-review-report --config -` on CT 109 (read-only; `ssh <104> cat /etc/litellm/config.yaml | ...`) lists the merges of the last 30 days by the reviewer they rested on.
  Reading of 2026-10-21 (56 merged rooms on record): 21 would have been held - 0 under the floor, 5 with an unknown reviewer rating (records from before
  `reviewer_model` was kept) and 16 over the floor but under the author (usually a 61-72 reviewer over a 77 author). pie-js-40's heir (6a396b94, reviewer
  rated 70.5, author 77) is one of the 16: the floor clause alone would not have held it, the author clause does. The owner chose this on 2026-10-21 ("a second review, automatic").
- Review fixes (independent review, same day). (A, B) The record says only what is true: `review_second` is `pending` while the ask is made and no reviewer runs
  (a refusal that passes - no place, a reviewer still due, a tree not ready - or an error; `landing.collect_reviewer_verdicts` retries every 5 min through
  `start.sweep_second_review`), `asked` only once a reviewer STARTED, `none` only when a lane answers and none reaches the bar (or 6 h of pending), `done` when a
  round landed; a second reader that gives no verdict with no other to follow, or a stop, makes it `none` (`reviewstrength.give_up_second`), never "running".
  (C) While a weak `ok` has its second review `asked` or `pending` for the CURRENT head (`review_second_head == review_ok_head`; another head's state is ignored)
  the refusal is the rig's wait: `refusal_gate` says `second_review`, `cause` does nothing, the panel says "waiting", and no verdict card is sent (the second review
  speaks); the review is asked BEFORE the card. (D) The first pick prefers a lane whose head reaches max(floor, the author's `overall`) by `overall` (the ranking is
  by `agentic`, the strength by `overall`); with none, the ranking stands. (E) The reviewer is judged by who answered its room (its key's spend, `independence.judged_pick`):
  every model with a quarter of its calls counts and the weakest decides (an unrated one: unknown); a lane that fell to a weak `-fbN` link is that link's word; a static
  review has no key of its own and keeps the lane head. (F) The author bar counts models with a real share (a quarter) of the work over the WHOLE room, on the room's
  work lanes only (`independence.WORK_LANES`: the review pool's agent lanes and the ladder's rungs; a call on the condenser or another one-shot lane, read from the spend
  row's `model_group`, is nobody's work; a row naming no lane stays); the reviewed-turns window still names the author model itself.
- Author tolerance (2026-10-22). The author of most rooms is the top model (step-5-preview, `overall` 77); no other model reaches 77 and the author is refused as
  its own reader, so the exact `reviewer >= author` clause made EVERY merge of its work the owner's (live: pie-js-30-s3 and pie-js-40-s1, a 61 reviewer over a 77
  author, no lane to ask). The clause is now `reviewer >= author - tolerance` (`reviewstrength.AUTHOR_TOLERANCE`, 5 points): 75 against 77 is strong, pie-js-40's
  70.5 against 77 (a gap of 6.5) stays weak. The number is data read where the floor is (`independence.author_tolerance`): `author_tolerance` on the planner's
  `lane_floors.lanes.review` entry in guard.json if one is written, else `RIG_AUTHOR_TOLERANCE` in the environment of the process (bridge container, panel), else 5;
  it rides on the pick and on `review_strength_info.author_tolerance` (a record without one is read with the default). The floor clause has no tolerance. The second
  review's bar is `max(floor, author - tolerance)` (`needed_rating`, `choose_reviewer_lane`'s `bar`); the card says "рейтинг R нижче за рейтинг автора A більш ніж на T".
- The second review's order, with no stronger model (owner, 2026-10-22: "if there is no stronger model, the same model without context and with the right prompt is enough"):
  (1) the best available non-author model at or over the bar; (2) none: the AUTHOR'S OWN model, read as a fresh reviewer room (`review_second_same` + `review_min_rating` on the
  record -> `pick_for_task` -> `choose_reviewer_lane(allow_same=True)`); (3) neither can run: the owner's card (`review_second: none`, the sentence says "nor the author's own
  model in a fresh room"). The author's own model counts as the reader only for this: a FIRST review still prefers a different model (the 2026-10-03 rule stands) and
  `allow_same` is read only while the second review is `pending`/`asked`. The room is the one every review gets (`start.start_reviewer`): a NEW conversation (own id and
  gateway key), the reviewer profile and the brief (task, acceptance, the branch's diff, the carried findings of earlier rounds) as its only message - no `parent`, no
  `inherit_from`, nothing of the author's conversation or its memory (`tests/test_weak_reviewer_approves_alone_2026_10_21.py` pins the spec, the body and the call). Its
  approval is STRONG and says whose it is: `review_strength_info.clause` and the history row's `strength_clause` are `same_model_fresh`, and `same_model` is on the round.
  The card says so ("no other model reaches the bar, so a second review was asked on the author's own model, in a fresh room"). A weak model is weak whoever it is; a reviewer
  room that was answered by another model than the one picked (a lane that fell to a link) is judged by the model that answered, and `same_model` is read again for it.
- No weak first reviewer that decides nothing (owner, 2026-10-26: "too often a weaker model reviews first, then the author's own model reviews again in a fresh room"). The FIRST review is
  picked by `independence.first_review_pick`: a non-author model at the bar (`reviewstrength.needed_rating`: floor, author less tolerance) as before; when none reaches it, the author's own
  model in a fresh reviewer room at once (`pick_for_task(allow_same=True, min_rating=need)`, the pick carries `fresh_same`), strong with clause `same_model_fresh` - no weak round, no second
  review after it. A first round a lane merely FELL to the author's model with (no `fresh_same`) stays weak (`same_model_first`). When the author's own model cannot serve either (it
  gave no verdict, or heads no lane), the pick is as it was: the weak round, then `second_review` and the owner's card. The floor, the unanswered-model exclusion and the re-ask are untouched;
  a second review (`review_min_rating` on the record) is not routed through this.
- A reader that is only away is waited for (2026-10-23: 3 of 3 approvals of the day went to the owner because the review head answered 429 and no head reached the bar in the second
  the second review asked). When neither read reaches the bar (another model, then the author's own, fresh), `second_review` asks `independence.bar_reachable(need)`: does ANY route of a
  review-pool lane (head or `-fbN` link, free, not a model that gave no verdict) carry a reader rated at or over the bar? Yes: the record stays `pending` (no card, the gate says it is the rig's
  wait), `sweep_second_review` asks again every `SECOND_RETRY_S`, the author's own model comes first again on each ask, and the only give-up is the existing `SECOND_PENDING_MAX_S` (no new clock; the
  gateway's own lane wait and replan are what bring a head back). No: `none` and the card at once, as before. The gateway or the ratings not answering reads as "yes" (not knowing is not a verdict).
- Refusals carded under the old rule are judged once more (`start.rejudge_refusal`, from `sweep_second_review`, i.e. the goal-watch pass after the install). A weak approval whose
  second review is `none` for the current head and that has not been re-judged (`review_rejudged_head` != `review_ok_head`, written first: each head ONCE) is assessed again from
  its recorded rating, floor and author rating with the tolerance in force. Passes: `review_strength` becomes `strong` (`review_strength_info.rejudged` = when, the second
  review's state dropped), the gate is published again, a card note says the refusal is lifted, and the merge goes through the normal gate (button, command, auto-merge,
  watchdog) - nothing is merged by the sweep. Still weak: `second_review(rejudge=True)` runs the whole order above (a non-author model at the new bar, else the author's own in
  a fresh room); `pending` -> `asked` when one starts, and with neither it stays `none` and says nothing (the owner holds that card). Read it: `review_rejudged_head` on the record.
- A round answered by another model than the one asked is not the reviewer's word on the head (2026-10-24, `reviewstrength.answered_under_ask` / `reask_second`). Live: pie-js-30 s4,
  efi-a11y-combobox s1 and pie-js-text-styles s1 were sent to `review`/`strong` heads rated 74.7 and 77 against a bar of 72; every call of those heads failed and a 70.7 `-fbN` link of the
  same chain answered the first round AND the second review, so both were weak, `review_second: done`, and the card was the owner's. No lane's chain holds only models at the bar (each ends in
  a weaker or unrated link), so sending a reviewer only to such a chain would make every second review the owner's. Instead: `judged_pick` also carries the asked head's rating
  (`picked_overall` -> `review_strength_info.picked_rating`); a weak `ok` whose answering model is not `picked_model` while `picked_rating` reaches `needed_rating` was answered under the ask.
  Its asked model goes on `review_unanswered` (`{head, models, asks}`, bound to `review_ok_head`): the next pick of that head (`pick_for_task`, beside `review_void_models`) and the wait for a reader
  (`bar_reachable`) leave it out. A SECOND review that landed so is `pending` again (its wait starts anew) and is asked again on another model, at most `REASK_MAX` (2) times per head; past that it
  is `done` and the owner's card as before. A first round that landed so only records the model (the second review is asked as always, without it). Records that landed before
  this are not judged again (the three that showed it were overruled by the owner); an
  overruled one is left alone. A static review keeps the lane head (no key of its own; the completion's served model is not read).
- A second review counts only at the bar (2026-10-26, `reviewstrength.reaches_bar` / `lands_short`). Live: 1e09d3a4 (bar 72), 5f91db9d (bar 65.6) and aa54c740 (bar 72)
  had their second review read by a room on `strong`, headed by a 61.1 model: `second_review`'s pick reached the bar on a one-shot lane, the static read
  did not land (1e09d3a4 and aa54c740: one and two `lead` calls on the bridge key, the author's own model; 5f91db9d: no static call at all, refused before
  it), and `start_reviewer`'s agent-pool fallback picked
  again - `choose_reviewer_lane` keeps its ranking when no head reaches `min_rating` - and started that room unchecked. It answered as asked (1e09d3a4) or fell
  to the author's own model (5f91db9d), so `answered_under_ask` saw a head under the bar and the round was `done`, `asks: 0`, the owner's card. Two rules,
  one predicate each. (1) The reader a room is STARTED for, while a second review is asked (`review_min_rating` on the record), must reach that bar
  (`reaches_bar`; the author's own model only with `review_second_same`): `second_review` tests its pick and `start.second_reader_short` tests the pick
  `start_reviewer` really starts (first and agent-pool fallback, whichever door asked); none: nothing starts, the ask stays `pending` and
  `sweep_second_review` asks again until `SECOND_PENDING_MAX_S`. (2) A second review whose ANSWERING model (`judged_pick`) is not strong is asked again
  like the fallback case (`lands_short` -> `reask_second`, the model it was asked of left out, at most `REASK_MAX` per head); past the bound it is `done`
  and the card says every answer stayed under the bar (`merge.weak_short`), not that none could be asked. Whether another model answered is
  `answered_other` from `judged_pick` (`canonical`, the one identity), not a name comparison. Check:
  `rig/slot-test <slot> tests/test_reviewer_answered_by_a_fallback_2026_10_24.py`.
- The Telegram card's buttons are `cb_card` -> `decide.card_act` alone (2026-10-26): the per-button copies behind it (`cb_mrg_nomrg`, `cb_rvfix_rvskip`,
  `cb_rvtask`, `cb_rvmin`, `cb_revsub`) could never run - every prefix of `CARD_BUTTONS` matches `cb_card` first - and held a second copy of the merge
  and overrule rules (the overrule wrote no `review_overruled_by` and no `hygiene_overruled`); they are deleted.
- The owner's "merge" on a weak approval IS the owner's decision (2026-10-26). A refusal that hands the decision to the owner is listed in
  `mergecode.OWNER_DECIDES` (today only `weak_approval`); a merge a PERSON asked for (`policy.OWNER_SOURCES`: the panel's card and task page, the Telegram
  card, `/merge`) goes through `policy.owner_merge_allowed`, which on such a refusal records the owner's word on the approved head
  (`reviewstrength.owner_accepts`: `review_strength` becomes `strong`, clause `owner_accepted`, `accepted_by`/`accepted_at`, the second review's state
  dropped), publishes the gate and asks it again; every other gate (run, validate, hygiene, overlap, consumer) still stands, auto-merge (`auto`) never
  speaks for the owner, and a later head is judged anew. The task page keeps "merge" live on such a gate (`taskpage.decide_of` reads `gate.code`), as the
  inbox card always did. Why: 5f91db9d and 1e09d3a4 - the owner pressed "merge" on their cards, the bridge refused it with the same weak clause that asked
  him to decide (`reviews/<cid>.decision.result` state `refused`), the cards stayed and the task page's merge stayed disabled; the card had also said
  "Done." at the hand-over (`cards.js` now says "handed over", watches `/api/decide/result` up to 5 min and says the outcome, a refusal in red).
- A merge card whose gate is open but whose project does not merge by itself says why (`decide.automerge_why_not`: the level from `records.project_policy`
  or the hold from `projectmode.merge_hold`, the two readers the auto-merge pass uses). Why: c843943a (components/vue-edit-form-inputs, level `auto-review`
  in `/var/lib/rig/settings.json`) was carded, not auto-merged, and the Telegram card did not say why.
- Check: `rig/slot-test <slot> tests/test_the_owners_merge_decides_a_weak_approval_2026_10_26.py`.

### A record superseded on its branch gets no review, and a reviewer never holds the merge (2026-10-24)
- Rule: a review of a record is moot when a NEWER record on the same branch (created after it, not a reviewer) holds a STRONG approval (`review_ok`,
  `review_strength: strong`) of the head this record's review is about (the first of `review_ok_head`, `review_second_head`, `review_head`, `test_head`,
  `check_head`) or of a later head of the branch (`git merge-base --is-ancestor`, `git.head_contains`). The one reading is
  `gate.tree.superseded_review_why`; unknown (no head, no creation time, git silent) is not moot. Who asks it: the review door
  (`review.start.drop_review_if_subject_over`, so `start_reviewer`, goal-watch's ending pass, the panel's `.reviewer.json`, `retry_void_round`), the second
  review (`second_review`: nothing is asked, the state stays, only the retry clock moves - never the owner's `none` card), the running-reviewer watch
  (`gate.tree.fail_closed_child`: the reviewer is stopped and marked operator-stopped QUIETLY, a panel notice only - `end_superseded_reviewer`) and a
  reviewer's resume (`room_may_run`).
- Rule: the panel's merge (`/api/decide` `merge`, `panel.working.KIND_LAND`) is refused as `working` only while a room that can still change the branch
  is active (`room_writes`: any active room but a reviewer, `task_working(..., writers_only=True)`); every other changing action still waits for any
  active room, a reviewer included. The page draws the same (`inbox` card `writing`, `taskpage.decide_of`/`card_of`), the endpoint is review-server's
  `working_refusal`. The merge itself stops the task's rooms before it lands.
- Why: efi-a11y-aria-on-wrapper-div-s2 - 549ef54e was strongly approved on f36d053 at 13:03; at 19:28 the rig started reviewer def453d8 for the older
  45ef214d's weak approval (aff30e2, an ancestor), and the panel's merge of 549ef54e was refused "a room is working on this task" until the operator stopped it.
- Install: rigcore (gate/tree, review/start, git, panel/working, panel/inbox, panel/taskpage, panel/pageactions, i18n en+uk) and `review-server` on CT 109.
  Check: `rig/slot-test <slot> tests/test_a_superseded_record_keeps_no_reviewer_2026_10_24.py tests/test_panel_no_actions_while_a_room_works_2026_10_15.py`.

### A superseded attempt is over; the autofix does not flap a file; a record's review rounds are capped (2026-11-09)
- Rule: a record another attempt replaced (`superseded_by`) is over, read in ONE place, `places.superseded_why`: goal-watch drives it no further (no
  gate, hygiene, autofix, reviewer, merge question; a room still running is stopped; the stale sweep ends it), the review door
  (`places.subject_over_why`, so also the running-reviewer watch), `decide.ask_merge`, `gate.validate.autofix_gate_run` and the fix-round sweeps ask it.
- Rule: the autofix does not commit a change of a file each of its last `AUTOFIX_SAME_FILE_MAX` (2, `common/budgets.py`) commits on the branch
  already changed: the change is reverted and the card says so (`gate.validate.autofix_repeats`).
- Rule: a record with `REVIEW_ROUNDS_MAX` (10, setting of the same name) review rounds and no approval that holds gets no reviewer from any door
  (`review.start.rounds_cap_why`, asked by `review_refused`); the first time, the task is parked for the owner (`review_rounds`) with one card note
  and goal-watch asks no merge question (`rounds_capped`).
- Why: 8597df74 was replaced by 9adc673d on 2026-11-06 and went on to 32 review rounds and 130 commits (113 "lint: autofix" putting one unused constant
  out while its fix rounds put it back, each voiding the last approval): the supersede pops `branch`, goal-watch took it back from the conversation's
  tags and drove the ending again; every other bound was per head. 9ac107fb (superseded 10-28) got a reviewer patch and a merge card on 11-05.
- Check: `rig/slot-test <slot> tests/test_a_superseded_room_is_left_alone_2026_11_09.py`.

### A room that changed nothing on a branch with work is judged by that work (`cause.decide_end` `branch_ahead`, 2026-11-09)
- Rule: an `empty` room (no commit of its own) whose branch holds commits over the base (`endfacts.branch_ahead`) is decided as `committed`: a
  green gate waits for the merge, a red one is a fix round and then the next rung, never an `empty` park; the audit counts no empty for it
  (`EMPTIES_PER_SIG`) and passes the record's real gate (`audit.judge.note_verdict`, `dispatcher.taskstate.cause_step`).
- Why: 6 of 18 given-up cards on 2026-11-09 were `empty` on green committed branches (6d6ed893, b06a7cd8, b1402884, 6088833b).
- Check: `rig/slot-test <slot> tests/test_an_empty_top_rung_on_a_green_branch_is_merge_ready_2026_11_09.py`.

### The review lane is ranked by `overall` alone and its head is not `strong`'s head where an equally rated model can lead (core `lane_roles` `weights` / `apart_from`, 2026-10-21)
- Rule: a review is judged by the reviewer's `overall` rating against the author's, so the planner ranks the `review` lane's routes by that rating and by nothing else
  (role field `weights: RATING_ONLY`; the hard checks still decide who may lead and sit), and the lane's head and first links are not the model that heads `strong`
  (`apart_from: [strong]`) where another model rated inside the same band (5 points of the best) can lead: it must pass `head_order`, meet the role's measured
  requirements and carry at most `apart_penalty_slack` (4) more lead penalty than the head it replaces. The same weights on another provider are one model. The displaced
  model stays in the lane, behind the band's other models. Both are role fields in the core's `lane_roles.py`: the policy's `roles:` turns them off or gives any
  lane the rule (`roles: {review: {weights: null, apart_from: []}}`); no lane's name or model's is in the planner's code. No other lane's score or order changes.
- Read it: `model-plan --check` prints, in the review lane, `review: <head> (rated 77.0) leads, and is not the model that heads strong`, or `... heads strong as
  well and no other model of its rating band may lead here - left alone`, or `<new head> leads (rated ..) - <old> heads strong`. The lanes keep the planner's demand order; a
  lane not planned yet in the run is read from the live config (the head of the previous run).
- Measured, `--check` on LXC 104, 2026-10-21 (installed planner against the branch): the chain of `review` went from step-5-preview 77.0, minimax-m3.1-flash:free 74.0,
  Qwen3.8-27B 70.5, minimax-m3.1-flash 74.0, beam-free, glm-5.3-flash 71.3 to step-5-preview 77.0, minimax-m3.1-flash:free 74.0, deepseek-v4.1-flash 72.5,
  Qwen3.8-27B 70.5, minimax-m3.1-flash 74.0, beam-free (the rating alone ranks the lane: glm-5.3-flash leaves, deepseek-v4.1-flash, rated higher, enters). The head did NOT
  change: step-5-preview heads `strong`, and no other model of its band may lead `review` - minimax-m3.1-flash:free 74.0 (p95 151 s over the 60 s bound), deepseek-v4.1-flash
  72.5 (no answer seen in 24 h), gemini-3.8-flash 75.0 and gemini-3.7-flash 74.6 (20 requests a day against the 300 a room lane needs). The rule gives way to that and says so.
- What it does not do: the supply, not the rule, is the limit. Of the 24 authors on record (321 rounds with a known author) a head rated 77.0 reaches 18 (271 rounds, 84%); the
  review head the LIVE config holds, gemini-3.5-flash-lite 61.0, reaches 7 (108 rounds, 34%); 5 authors (21 rounds) are unrated. The planner's next write puts step-5-preview at
  the head of `review` as well as `strong` - the reach rises, the concentration on one model stays, until another model rated within 5 points of it can lead a room lane.
  Authors rated 77 (step-5-preview itself, kimi-k3) have no reviewer at their level in `review` either way. Whether the weak-approval share falls is not measurable before the
  install; `rig/weak-review-report` is the reading to repeat after it (2026-10-21, before: 22 of 56 merged rooms would be held, floor 69.0 stand-in).

### A lane's head bars are its role's: head latency, the daily allowance it needs, and what a short allowance may do (core `lane_roles` `head_p95_max` / `needs_calls_per_day` / `short_quota`, 2026-10-22)
- Rule (owner, 2026-10-22): a model rated in the top band (gemini-3.8-flash 75, gemini-3.7-flash 74.6, minimax-m3.1-flash 74) is not weak because it is slow or has a small
  daily allowance; for a planner, a reviewer or any lane that needs reasoning that is fine («швидкість не критична»). The planner no longer holds every lane to the bars of a room's work
  lane (a head's p95 inside 60 s, 300 requests a day). Three role fields, data in the core's `lane_roles.py`, overridable per lane in the policy's `roles:`:
  `head_p95_max` (seconds a head's real p95 may be; unset = the policy's `head_p95_seconds`, 60; 0 = none): `plan`, `review`, `lead`, `arbiter`, `review-static`, `plan-paid` 300 s
  (a room client's patience for one attempt), `strong` and `reasoning` 120 s (half the chain's clock: a room waits on every step), `code` unset; `needs_calls_per_day` (what a
  head must afford: unset = a room lane's old reading raised to 300; `demand` = what the lane is really asked for over a week, its fallbacks counted, from `lane-demand.json`, with
  headroom and no room bar: `plan`, `review`); `short_quota` (what a model with less may do: `none` behind in the chain, `link` in the chain never leading, `head` may lead and the
  gateway's quota gate hands the lane on when it is spent: `plan`, `review`). A tier's own `head_p95_seconds` / `min_capacity` in `providers.yaml` still decide first. A route that answered
  the probe slowly (a thinking model takes 20 s over one word) is not sent to the tail of a lane with a longer bound. The cost of a hung head is still the row's timeout (half the chain,
  `latency_plan`): the p95 bound does not change it.
- Measured (spend log, 30 days, `-fbN` folded, calls a day: mean / busiest day): code 1137 / 3898, strong 803 / 2722, reasoning 715 / 5005 (last 7 days 161), review 591 / 2158 (159), plan
  290 / 2015 (70), bulk 297 / 1117, condense 90 / 262, lead 55 / 152, fast 32 / 116, review-static 22 / 97, arbiter 10 / 41, plan-paid 6 / 19. By task (session): `plan`, `lead`, `arbiter`, `review-static`, `plan-paid` 1 call at the median and at the 90th percentile (one call is a task); `strong` 79 at the 90th percentile, `reasoning` 19, `review` 13, `code` 10, `bulk` 30.
- Read it: `model-plan --check` prints, per lane, `the primary's capacity: from N requests/day (demand D/day, the primary's share 60%) - a model with less may stand in the chain until its
  allowance is spent and lead it`, and `<lane>: ... is over the <bound> s head bound` with the lane's own bound.
- The gateway holds such a lane to its bound (core, review of 2026-10-22): a role whose `head_p95_max` is over the link timeout (`plan`, `review`, `review-static`, `arbiter`, `plan-paid`: 300 s) is written with its HEAD row at `timeout: 300` (links stay 120 s)
  and every row with `model_info.chain_budget: 450` (head + one link 120 + 30 s margin). `live_timeout.lane_budget` reads it from config.yaml at call time (no restart), `chain_deadline.budget_for` gives the request that clock
  (a lane without one keeps 240 s, `lead` 900 s), `lane_wait` waits inside it, `--adapt` keeps the head's configured timeout as its base. A short allowance (`short_quota`) stands for FREE rows only: a priced row or a paced
  subscription's window keeps the room bar. `strong` and `reasoning` keep the probe-slow tail. The policy's old `roles: {lane: {head_bound: long|room}}` is read as `head_p95_max`; the live policy has none.
- CLIENTS that must wait at least the budget (450 s), read 2026-10-22 and NOT changed (a client that gives up first abandons a call the gateway still works on): (1) room LLM clients: `devtools-stacks/rig-core/rigcore/common/config.py:342`
  `SDK_LLM_TIMEOUT` 270 s (6 retries, `:341`), sent by `dispatch.sdk_llm_patience` (`dispatch.py:305-313`) to every `switch_llm`; `gateway.lane_timeout` (`gateway.py:73-91`) lifts it only for the `strong` rung (`rung_timeout`,
  `common/ladder.py:412`: 1.5 x the larger of the measured head and the longest row timeout, up to 900 s) - drop the `strong`-only gate at `gateway.py:78` so a room on `review` or `plan` gets 1.5 x 300 = 450 s too; and the
  profile-built rooms of `canvas-llm-profiles` (`devtools-stacks/host-scripts/canvas-llm-profiles:256`, the image default `timeout=300`, `:28`) - add `"timeout": 480` to the `llm` dict for `review` and `plan`. (2) single completions through
  `gateway.gateway_chat_completion` (`gateway.py:93`, default `timeout=150`): `arbiter` (`review/arbiter.py:222`, no timeout passed) and `review-static` (`review/static.py:463`, `extra = {}`, `:493`) wait 150 s - pass `timeout=480` at both
  (`static.py:463`: `extra = {"timeout": 480}`); `handover.py:1186` (`timeout=120`, the `strong` rung) is not such a lane. (3) `lead`, scout, splitter: `split.gateway_complete` (`split.py:861`) default `timeout=600`, 3 attempts, and
  `static.py:463` passes 600 for `lead-review`: above 450 s, below `lead`'s 900 s clock (a pre-existing gap, unchanged).
- What it does not do: `strong` and `reasoning` keep the room bars (strong 877 calls a day over 91 rooms, reasoning 205: a slow head is a slow room). When the rig's «strong plan before the
  first room» step has a lane of its own - or `strong` carries a few calls - give it the planner's bars: `roles: {strong: {head_p95_max: 300, needs_calls_per_day: demand, short_quota: head}}`.
  The top-band models that can lead a room lane are still limited by volume (a room needs hundreds of calls a day).

### Lane pools, the written lane order and a money ceiling's reset are the core's, published (2026-11-11)
- Rule (owner, 2026-11-11: close every "decided in more than one place" spot): the rig names no lane list, no lane order and no reset clock of its own; it
  reads what the core publishes. Task `docs/TASKS/proposed/free-llm-2026-11-11-the-core-publishes-lane-pools-written-order-and-ceiling-resets.md` holds the field list.
- Lane pools: `guard.json` `lane_roles` (core `modelplan.lane_rules.publish_roles`, every planner run): `lane_roles.lanes.<lane>` carries `paid`, `paid_by_design`,
  `steps`, `few_calls` and `pools` beside `client`/`shape`/`tools`; `lane_roles.pools` is `{pool: [lane, ...]}` in each pool's order - `work`, `start`,
  `escalation`, `resolver`, `presiding`, `review`, `agent_review`, `static_review`, `paid_rung`, `last_resort`, and from the role fields `loop`, `client`,
  `paid`, `paid_by_design`. The owner is core `lane_roles.POOLS` / `pools()`; `lead` is `paid: any` there.
- Written lane order: `guard.json` `lane_order` = `{version, written, lanes: {lane: [{alias, provider, model}]}}`, head first, written by `model-plan`
  after the config; `usage.json` `lead.queue` / `last_chance.queue` are the providers in that order (`place` 1 = the head's, `order` the policy's number).
- A money ceiling's end: `providers-state.json` `providers.<id>.money_ceiling` = `{usd, resets_at, reset_label, day_zone}` (the provider's own day, core
  `day_window`); the panel shows `reset_label`, never a "00:00 UTC" of its own.
- The paid switch has one reading: core `lane_policy.paid_accounts(pol)` / `paid_switches(pol)`, right for a policy holding only `lanes:` (the live one).

### The author of a review round is who served the turns since the last round
- Rule: `review_rounds_history[].author_model` is the served model with most successful calls of the room's key since the previous
  round landed (`independence.author_served`; all calls for a first round), and the round row carries `author_shares`. The reviewer
  must differ from every model with at least a quarter of those turns. Measured 2026-10-18: every live pick said "per lane head":
  `goal-watch.py` and the bridge run in the studio-bridge container, which holds no management key (its key is refused `/spend/logs`).
  The container now asks the panel, `GET /api/room-served?cid=` (rows derived from the room record, read-only).
- First-round verdicts per author route: the first landed round of each task is filed on its record (`first_round_review`) and
  summed per route by `route-verdicts` (after `model-outcomes`) into `/var/lib/review-server/route-verdicts.json`. A route is marked
  in `demote[stratum]` (stratum = task declares a runnable check or not) at Wilson upper bound under 0.35 over at least 10 first
  rounds in at least 6 rooms. Shadow: the planner's read point `rigcore.review.routerating.demoted_routes(stratum)` returns nothing
  until the file's `mode` is `enforce` (`RIG_ROUTE_DEMOTE=enforce` for `route-verdicts`). Nothing ranks routes.

### What a route's rooms achieved may reorder inside the 5-point rating band only
- Rule: outcomes may reorder within the 5-point band only; switch to apply after a week of shadow, on or after 2026-10-26; owner decision 2026-10-19.
  The planner reads `model-outcomes.json` (`since.lane_routes`: rooms, merged rooms, rooms rotated off, per lane and route; merged
  is judged from git) and `route-verdicts.json` (first-round verdicts per model) as `modelplan.outcome_rank`. A route is judged against the
  REST of its lane from 8 rooms on (Wilson interval; verdicts: the store's own 10 rounds in 6 rooms): class 2 clearly better, 1 not known
  or the same, 0 clearly worse. The class does two things: it orders routes of EQUAL rating (`head_order` and `banded`, after the rating and
  before the prompt-cache class), and a class-0 route sorts behind its peers inside the `TIE_WINDOW` band the head group is cut from
  (`outcome_demote`), and `hold_head` releases such a live head after its dwell. A better class never lifts a route over a higher rating, a
  rating outside the band always leads, it never admits or refuses a route, and a route with fewer rooms keeps the middle class. Policy
  `outcome_rank: shadow` (default) | `apply` | `off` (quote it: an unquoted `off` is a YAML boolean and reads as off too), `outcome_min_rooms`.
  Shadow prints the table (`model-plan` output, "outcome rank") and `[outcome shadow]` lines with the heads it would change; it moves nothing.
  Nobody flips `apply` before 2026-10-26.
- Why: owner, 2026-09-29, a rating of models by what their rooms achieve. The 2026-10-18 rule "a secondary signal never outranks the rating" stands
  for every other signal (the prompt-cache class, ties); room outcomes count as a primary measurement, limited to the band (owner, 2026-10-19).
  Measured 2026-10-19 (106 rooms, 33 merged): `code` served 35 rooms by one route, 10 merged; `strong` 9 rooms by its head route, 0 merged
  (the rest of the lane 4 of 10); every other route has under 8 rooms on a lane. Shadow on the live data changes no head today: the head of
  `strong` is class 0, and every peer inside its band (rated 71.8-77.1) is blocked from leading by the lane's latency bound or a daily allowance,
  so the band rule has nobody to give the head to; it acts the day a peer is free to lead.
- Apply: read the `[outcome shadow]` lines for a week; switch with `outcome_rank: apply` in providers.yaml on or after 2026-10-26, when they show heads
  you agree with. `model-outcomes` leaves a room that has not merged and called a model in the last 6 hours (`SETTLE_HOURS`) out of the lane
  counts (`settling_rooms`): it may still be working. "No commit" is not separable in a goal record (only a git walk says it), so it counts inside "not merged".

### Hold a task before you work it by hand, release it when done
- Rule: an operator or an agent that starts working a task by hand holds it first (`task_hold(project, task, who,
  hours=4, why)` in rig-ops, or `POST /api/dash/task` `hold`) and releases it when done (`task_release`). `task_holds()`
  lists what is held.
- Why: nothing told the rig a person had taken a task, so the dispatcher, fix rounds and heirs opened rooms on the
  same file (owner, 2026-10-18).
- Apply: a held task gets no room from any gate (`parked.owner_hold_detail` answers `held`: dispatcher, `may_start`,
  `may_resume`, heirs, fix rounds) and the rig's own rooms still running on it are paused with a card note
  "взято: <who> - <why>" (`review.parkhold`); a room the holder started itself is not. A hold lapses by itself
  (default 4 h, setting `holds.default_hours`; at most 72 h), so a forgotten one costs hours. Rooms it paused stay
  paused after the release: resume them from the panel.
- Whole project: `project_hold(project, who, hours=4, why, pause_rooms=False)` / `project_release(project)` (`POST
  /api/dash/project`) is the same hold on task `*`: every gate reads it as held for each task of the project, the
  dispatcher skips the project with one line; running rooms go on unless `pause_rooms=True`. It is not dry mode.
- Pause with no end (the panel's "until I resume", 2026-10-19): `POST /api/dash/task` or `/api/dash/project` `hold` with `indefinite: true` (no
  `hours`) is the same entry flagged `indefinite`, its `until` ten years away (`holds.OPEN_S`), so no reader and no 72 h sweep treats it as lapsed;
  only `release` ends it. It writes nothing else: **Pause and Resume never touch `project.level`** (the automation level is Settings'). The dispatcher
  says "project held by <who> until released - <why>" (code `project_paused`); a task of the project is held by the same rule. The MCP tools still
  send timed holds only.
- A pause also stops AUTO-MERGE (owner, 2026-10-22; audit F9): `decide._automerge_rows` asks `projectmode.merge_hold` and leaves out a room whose project is
  held or paused, or whose own task is held; a merge it had scheduled is taken back, so its card does not promise one. Approved work waits for the owner's merge
  button (the ordinary merge card is still asked once per head) or for the end of the pause. The pages are given `projectmode.automerging` (level `auto-merge`
  minus the paused), not the bare level. Live on 2026-10-22: kontrl, vicus, libs/@foundation and libs/php-foundation were paused (indefinite) and `auto-merge`,
  so none of them merged by itself from then on; components/pie-js, the one `auto-merge` project not paused, went on. Tests: `tests/test_project_mode_2026_10_22.py`.

### The panel's controls on the project list: a new project, run now, edit a task, pause (2026-10-19)
- Rule: the owner makes a project, runs a task now with a lane, edits or moves a task file, and pauses or resumes a task or a project from `/projects`
  and the task page (`review-panel/taskctl.js`, `rigcore.panel.{projectnew,rungates,taskedit}`). Every write needs the panel token and is one line
  in `actions.log` (`new-project`, `run now choice`, `task-edit`, `task hold`...) that names the outcome and never the text of a file.
- New project: `POST /api/dash/new-project` `preview` (writes nothing: the path, the files, the git steps and what is NOT done here) then `create` with
  the preview's `confirm` digest. An optional `branch` in either step names the initial branch of the local repository (the preview shows it, the
  confirm digest is the previewed branch's, so a create for another branch is refused stale; a name git may not start a ref with is refused
  `bad_branch`; omitted is `main`, the temporary door's shape). It makes `<PROJECTS_ROOT>/<name>` with README.md and .gitignore (holding
  `/docs/TASKS/`), `git init -b <that>` and one commit by `owner`; nothing outside the root, nothing cloned or pushed, an existing name (any case, or the last segment
  of a known project) refused. A new project also starts on the task store (2026-11-30, design 2026-10-23): one empty root commit in
  `refs/rig/tasks`, no tracked `docs/TASKS/.gitkeep`, and the project's OWN declaration of the store - `.freellm/taskstore`, a tracked file whose
  first line is the word `store` (2026-11-30), read from the base's COMMITTED tree (`git show HEAD:<path>` of the main tree) and never from the
  working copy, so a MEGA sync, a restore, a stray `rm` or a room's uncommitted edit cannot move the project. What `rig-taskstore cutover`
  leaves an existing project with, now what a NEW project starts with -
  but by the project's own door rather than the rig's list: the file rides the repository (every clone, push, mirror and backup carries it), an
  environment captured when the panel started can never route a new project the wrong way, and two creates cannot lose each other's list entry.
  The reversal is the same file coming out: `rig-taskstore rollback` takes it away in the one base commit that puts `docs/TASKS` back. A store
  that cannot be started is refused `failed`: what the call made is removed again and the project's tasks never fall back to the branch. The
  whole project is built in a hidden `.name.<random>.tmp` directory under the projects root, the final name is claimed with one `mkdir` that
  cannot pass over anything, and the staging is renamed into that claim: the path is not there and then is whole, a name that appeared meanwhile
  is refused `exists` (never entered, never replaced), and a step that breaks leaves nothing visible
  (`tests/tier2/test_new_project_starts_in_the_task_store_2026_11_30.py`). `adopt`, `clone` and `copy` keep the branch mode, and so does the
  Telegram door's rooms. The name rule
  and the promise of the minimal folder are `rigcore.common.newproject`, shared with the Telegram "new project" button; that door still asks an agent room
  to make the folder (the bridge cannot write `/workspace` and an agent may not `git init` there), so only the panel door commits. Not done: the guard hooks
  (`oh-hooks-apply`), the test suite, the VM 105 stack (`sk-run`), and the project's automation, which stays `off` until Settings says otherwise. The
  bridge's project list is cached for 5 minutes, so Telegram sees the new project after that.
- An EXISTING folder is taken in, never set up by hand (toolchain packs s0, 2026-10-25): the same form, given a name that is a folder already, offers
  `adopt-preview` / `adopt` (`rigcore.common.newproject.adopt`). It adds only what is missing - `git init -b main` and a first commit when there is
  no repository; the directories the project's tools regenerate (the `[deps] overlay` of the toolchain packs the folder resolves to: flutter344 -> `.dart_tool`, `build`) in
  `.gitignore` and `.megaignore` - as ONE commit of those two files only (the owner's other changes stay as they are), never a push. On a project
  that has it all (kontrl-mobile) it changes nothing. The mirror is still one data line in `mirror-sync.conf`.
- Run now: `GET /api/dash/run-options?project=&task=` lists what `dispatch_task` asks (`paused`, `task`, `hold`, `ticked`, `check`, `room`, `preflight`),
  which of them refuse now, the lanes a room may be started on (`CANVAS_LANES` the gateway lists, never a paid one) and the default. `POST
  /api/dash/task` `dispatch` takes `lane` and `override`; every gate is still asked by `dispatch_task` and refuses with its `gate`. "Start anyway" exists
  only where the dispatcher already has an owner override: `clear` for a park, a cap or an ended ladder (the same `cleared_on` line as the card's "clear",
  used once) and `owner` for the fix rounds waiting for a lane (`places.admit(owner=True)`, which also still refuses a second room on the same task).
  No override: the lanes full, the project's room limit, a hold taken by hand, a blocked file, a check that cannot be measured, a gateway with no lane.
  Quiet hours and the same-task cool-off are the machine dispatcher's alone (notifications only; a person's click never waited them out): not asked here.
- Edit a task: `GET/POST /api/dash/task-edit` writes title, text under the title, acceptance, `evidence` (a list), `files`, `check`, priority (the task's
  `severity`), `depends_on` and the place (`proposed/`, queue `docs/TASKS/`, `done/`, `rejected/`) as ONE commit by `owner` in the project's own tree through
  `rigcore.split.commit_files` (a commit built with a scratch index, no checkout, then `merge --ff-only`; a file with uncommitted edits is refused by name),
  never pushed; the answer carries `ready`, the readiness check of the file as written. Front-matter fields are replaced in place, boxes and
  sections stay, a rejection needs a reason (`status: rejected`, `outcome:`), a move into the queue needs an acceptance and a known severity, `depends_on`
  must name existing tasks and no loop. It answers 409 `working` while a room works the task, like every changing action.
- Pause: see "Hold a task before you work it by hand" above; the buttons ask for an optional reason and either hours or "until I resume".
- Deploy set: `rigcore` (`devtools-stacks/rig-core/install --ref <sha>`, restarts review-server and studio-bridge), `review-server` (route wiring; rig-ship),
  `review-panel/taskctl.js`, `panel.css` and `pages/{projects,task}.html` (rig-ship), then `rig/slot-test <slot> --panel-smoke`. Tests: `tests/test_panel_project_task_controls_2026_10_19.py`,
  `tests/tier2/test_panel_controls_api.py`, `tests/tier2/test_new_project_starts_in_the_task_store_2026_11_30.py`.

### The Proposals page: every proposed task in one place (2026-10-22)
- Rule: the drafts in each project's `docs/TASKS/proposed/` are listed at `/proposed` (nav entry «Пропозиції», top bar and the phone's «ще» sheet, with a quiet
  count), grouped by project, with a filter by project and priority and a sort by priority or age kept in the URL fragment
  (`#project=<name>&sev=critical,major,none&sort=age&rev=1`). The Projects page links each project's count to `/proposed#project=<name>`. Each row has
  «у чергу», «відхилити» (asks why) and «відкрити» (the task page); ticked rows move together with «у чергу (N)» after one question. Nothing here writes
  by itself: a move is `POST /api/dash/task-edit` (the owner's commit path above, one commit per task, a draft with no acceptance or no known severity is
  refused by name and the rest still go).
- Read: `GET /api/dash/proposed` (`rigcore.panel.proposed`, read-only, no token, cached 20 s; `taskedit.apply` drops the entry) answers `{total, projects:
  [{project, count, held, tasks}], severities, stale_days}`. A row: id, title, `severity` (canonical; the file's own word in `severity_given`) and the file's `priority`
  (`P3`), `source` (else `generated_by`), `proposed_on`, `depends_on`, `parent` (a `parent:` or a title "Improvements after <task>"), the first paragraph,
  `age_days` (`age_from` says from what: see the 2026-11-02 rule below), `held`, `ready` and `missing` (`acceptance`, `severity`: what the queue would refuse).
  It reads the project's canonical tree the way the tasks page does (`docs/TASKS/proposed/*.md` through `rigcore.common.taskfile`); `README.md` and names
  that are not task ids are skipped. `/api/now` carries `proposed` (the total) for the badge. Both routes are rooms-only (`ROOM_PATHS`).
- Rule (2026-11-02, owner report "the buttons do nothing, drafts are stale, «не готова» says what is not so"):
  - A project whose checkout stands on no working branch is `held` (`taskedit.held`: the rig's own tree, which rig-ship keeps at the installed commit). Its
    drafts are listed with no «у чергу»/«відхилити», no tick box and no readiness mark, under one sentence saying why; `task-edit` answers `409 held` before
    anything else. They are decided in the rig repository (rig-ops `proposal_decide`, the `rig-proposals` skill) and shipped. Measured: 205 of 381 drafts
    were there, every press on them failed at the commit; no room ever takes a rig task, so their 160 `no_check` and 114 `outside_project` marks meant nothing.
  - A write that changes what a cached answer reads drops its key (`_CACHE.pop`); review-server's cache counts the drops and never stores an answer whose
    key was dropped while it was produced (the list takes ~2 s, a move 1-4 s: a list read before the move was stored after it and the card came back).
    A new draft (`add-task`) drops `dash_proposed` too.
  - Age: `proposed_on:`, else the day git added the file to `proposed/` (`age_from: git`; 66 rig drafts had a file time from the last checkout), else the
    file's time. A draft older than the setting `tasks.proposal_stale_days` (30) is marked «застаріла» and the «старші за N дн» chip shows only those
    (`#stale=1`). Nothing is closed by itself: a stale draft is re-measured and decided by the `rig-proposals` skill.
  - The readiness check (`taskready`) counts an exact command in the acceptance as a check (`npm|pnpm|yarn run <script>`, `npx <tool>`, `sk-run`, and
    `grep`/`git`/`node`/`find`/... written as code or after `run:`), and calls a file of another project (`libs/php-foundation/...` from kontrl, or a path
    labelled `[project X]`) `other_repo`, not `evidence_missing`. On the 176 drafts of the application projects: `no_check` 35 -> 23, `evidence_missing`
    33 -> 11, ready 122 -> 130.
- Deploy set: `rigcore` (`rig-core/install --ref <sha>`), `review-server` (route wiring; rig-ship), `review-panel/{panel.js,panel.css,taskctl.js}` and
  `pages/{proposed,projects,now}.html` (rig-ship), then `rig/slot-test <slot> --panel-smoke`. Tests: `tests/test_panel_proposed.py`,
  `tests/tier2/test_proposed_api.py`, `tests/tier3/test_proposed_page.py`, `tests/test_proposals_page_2026_11_02.py`.

### A not-ready draft is fixed through the edit door, never around it; the lead lane only suggests (2026-11-02)
- Rule: a draft the readiness check refuses is fixed by editing its fields through `POST /api/dash/task-edit` (`acceptance`, `evidence`, `files`, `check`;
  the door writes them the way `taskfile.lines` writes a field and answers `ready`), never by a hand commit into the project's tree. On the panel it has
  no «у чергу» but «запропонувати виправлення» (Proposals page and task page; never on a `held` tree): `POST /api/dash/task-fix-suggest`
  (`rigcore.panel.taskfix`) asks the gateway's `lead` lane (`split.gateway_complete`, caller `panel-task-fix`, up to 4 min, two rounds) with the draft,
  its findings and the tree's facts (a new test file the runner collects and its command from `scout.make_stage0`, the tree's test files, the files of
  the same name as a missing evidence path), turns the answer into the file with `taskedit.fields_text` and checks it again. It WRITES NOTHING and is
  never applied by itself: the owner reads the diff and the findings left, and «застосувати» sends the answer's `fields` to the edit door (one owner
  commit). An agent fixing drafts uses the same door with the same fields.
- Rule: a rig write into a project's tree never checks the tree out. Measured 2026-11-02 on CT 109 (NFS projects share): the scratch worktree of
  `commit_files` took 88 s to check out kontrl (1878 files) and 22 s to remove it (pie-js 28 + 16 s), the commit 1 s - so each kontrl edit took about two
  minutes, and serial edits waited on each other's tree lease. `split.commit_object` builds the commit with a scratch index and git plumbing
  (`hash-object --path`, a file keeps its mode, no commit hook: no project defines one): kontrl 0.3 s, pie-js 0.2 s.
- Deploy set: `rigcore` (`rig-core/install --ref <sha>`), `review-server` (route wiring; rig-ship), `review-panel/{taskctl.js,panel.css}` and
  `pages/task.html` (rig-ship), then `rig/slot-test <slot> --panel-smoke`. Tests: `tests/test_not_ready_draft_fix_2026_11_02.py`,
  `tests/tier3/test_proposed_page.py`.

### The Changelog page: what was done, read from git (2026-11-02)
- Rule: `/changelog` lists the commits of each project's main branch, newest first: date, project, the task id (linked to its task page) or «не задача», the
  subject, the short sha and, for a task, an expandable «що зроблено». Filter by project and date range (kept in the fragment, `#project=<name>&since=&until=`);
  the Projects page links each project's closed block to `/changelog#project=<name>`. It is in the projects section of the bar (no tab of its own: the bar is one row).
- Read: `GET /api/dash/changelog?project=&since=YYYY-MM-DD&until=YYYY-MM-DD&limit=` (`rigcore.panel.changelog`, read-only, cached 30 s per query; limit 50, at most 500)
  answers `{rows, count, projects}`; a row is `{project, sha, at, date, kind, task, subject, title, summary}`. ONE `git log` per project, never one per row.
  The ref is the project's working branch (else main, master); the rig's own tree (held, detached at the installed commit) is read at HEAD.
- Mapping: a task is one squashed commit (`merge/squash.message`): a single-parent commit whose subject is a task id and whose body has a `rooms:` and a `branch:`
  line is `kind: task` (`title` = the body's first line when it says more than the id). A merge commit is `merge`, anything else `plain`: both listed, with no task.
  `summary` is the Outcome of the task's file in `docs/TASKS/done/` (`dash_tables._parse_done_task`, the projects page's «що зроблено»), "" when it has none.
- Deploy set: `rigcore` (`rig-core/install --ref <sha>`), `review-server`, `review-panel/panel.js`, `pages/{changelog,projects}.html` (rig-ship). Tests:
  `tests/test_changelog_page_2026_11_02.py`, `tests/tier3/test_changelog_page.py`.

### The panel's optional password and the IDE key (2026-10-21)
- Rule: the panel has an optional password (off until the owner sets one on `/settings`, "Access") and a separate gateway key for IDEs (on `/providers`,
  "Using the gateway from an IDE"). The master key is never shown. No password, key, cookie token or hash is printed, logged or put on MEGA: names,
  lengths and `md5` start only. A new caller of the panel has to be one of the three kinds below, or it stops working the day a password is set.
- Password: `rigcore.panel.auth`, wired in `review-server` (`auth_gate`, `/api/auth/*`, `/login`). Stored in `/var/lib/review-server/` (0600, root, outside
  every synced tree): `panel-password.json` (`{"hash": "scrypt$...", "set_at"}`, a salted slow hash, never the text) and `panel-devices.json` (per
  device the SHA-256 of its random cookie token, a label from its User-Agent, address, created, last seen). The cookie `panel_device` is HttpOnly, Lax
  (a Telegram link is a top-level navigation) and Secure on :8100; a device lasts 180 days from its login. A password is typed only on :8100 (:8099
  answers 409 `tls` with the https address, like a bot token). Three wrong tries per address are free, then 2 s doubling to 15 min (in memory); a try is
  counted BEFORE it is hashed and a waiting address is refused before it is hashed, and at most two scrypt hashes (~32 MiB each) run at once - another is
  a 429 `busy`, never a queue - so parallel logins can neither beat the throttle nor exhaust the container's memory.
  Changing or removing needs a signed-in device AND the current password; a change signs the other devices out. Devices are listed on `/settings`
  with "sign out" and "sign out everywhere".
- Forgot the password: delete the two files on CT 109 - `pct exec 109 -- rm -f /var/lib/review-server/panel-password.json /var/lib/review-server/panel-devices.json`.
  Nothing is cached and no restart is needed: the next request finds the panel open. Set a new one from `/settings` afterwards. Only a MISSING file (or one
  that says no password) opens the panel: a `panel-password.json` that is there but cannot be read (damaged, emptied by a crash, wrong permissions) is a
  503 for everyone but a machine caller, one notice and one `actions.log` line ("file unreadable"), and nobody can sign in or set a password over it -
  restore it from the backup (`panel.toml` carries it) or delete it as above. A damaged copy is kept beside it as `panel-password.json.corrupt-<mtime>`.
- The machine token is never in a page. `/var/lib/review-server/panel-token` (mounted as `/panel-token` into studio-bridge and conversation-mcp, read by the
  host scripts) is the credential of scripts and containers; a PAGE carries a value derived from it (`auth.page_token`, an HMAC): one for the open panel and,
  with a password, one per signed-in device that a write accepts only together with that device's cookie. So a page loaded before the password was set,
  or by a device since signed out, writes nothing and opens nothing, and the first password and "sign out everywhere" need no token rotation. Pages and
  API answers are `Cache-Control: no-store`. The settings page reloads itself after a first or removed password (the page token is made for one state).
  ONE-TIME ROTATION AT THE DEPLOY of this change: before it every page carried the machine token itself, so every browser that ever opened the panel
  holds it. Rotate it once, in this order, and never again unless the file leaks: `pct exec 109 -- rm /var/lib/review-server/panel-token`, restart
  `review-server` (it makes a new 0600 file), then recreate the two containers that mount the file (`studio-bridge`, `conversation-mcp`:
  `docker compose up -d --force-recreate`; a single-file bind mount keeps the old inode until the container is recreated, and rewriting the file in
  place was not chosen: it would be a second kind of write to a secret). Host scripts read the file on every call and need nothing. Verify with
  `rig/slot-test <slot> --panel-smoke` and a bridge log line that reads the panel (`review.sweeps`). Do this BEFORE the first password is set.
  A state backup taken before the rotation still holds the leaked token (`panel-token` is in its secret list): after restoring one, rotate again.
  With no password the panel is open to the LAN, the IDE key's `reveal` included: setting a password is what protects the IDE key.
- Who passes the gate when a password is set: (1) a browser with a device cookie; (2) any caller sending the machine token in `X-Panel-Token`; (3) a request
  from this host itself - a loopback address or the server's own address - with no `X-Forwarded-For`/`Forwarded` header (`AUTH_LOOPBACK_EXEMPT`, env
  `PANEL_AUTH_LOOPBACK_EXEMPT=0` turns it off). Open to all: `/login`, `/api/auth/login`, `/api/auth/status`, `/static/`. Machine callers found and
  how each passes: on 109, loopback - `rig-autodispatch` (`rigcore.dispatcher.panelio`), `rig-health-daily`, `rig-overseer`, `room-superseded-close`,
  `shared-checkout-write-watch`, `rig-stale-holds`, `canvas-lane-follow`, `room-outcome-audit` and goal-watch (`rigcore.audit.*`), `rig-ship` (`/api/now`),
  `rig-update`, the backup health check (`/api/now`), `rig/pt.py` and `rig/panel-smoke` (`https://127.0.0.1:8100`), `rig/mcp` (`curl` inside 109), the two
  hypervisor health jobs (`rig-health-daily`, `critical-notices-and-daily-health`: `pct exec 109 -- curl http://127.0.0.1:8099/...`) and every test slot; by token - the bridge in studio-bridge (`PANEL_BASE_URL`: `rigcore.room`, `dispatch`, `dispatchnudge`, `review.independence`,
  `review.sweeps`) and conversation-mcp (`_panel`; it sent the token only on writes before, and the bridge's recommended-attempts read sent none: both
  read with it now). Telegram buttons never touch the panel (they go through the bridge). Nothing on 104, serv1 or 105 calls the panel. A new caller on
  another host sends `X-Panel-Token`; one on 109 needs nothing. Tests: `tests/test_panel_auth.py`, `tests/tier2/test_panel_auth_api.py`,
  `tests/tier2/test_panel_auth_machine_callers.py`, `tests/tier3/test_panel_auth_pages.py`.
- Interactive lane (core 2afa97f, 2026-10-25): IDEs and the browser assistant (pie-js plugin-ai) use the lane `interactive` - free tool-calling routes at or above the median agentic rating, ordered by expected wait (p90 and failure share), head cut at 25 s inside a 60 s chain; the ONLY lane where latency outranks the rating. Rooms never get it: the core's `room_gate` refuses a room key with 403 and `CANVAS_LANES` does not list it. `code`/`strong` stay for long agent runs.
- IDE key: `rigcore.panel.idekey`, `GET/POST /api/dash/ide-key`. One LiteLLM virtual key, alias `rig-ide`, every model, `max_budget` per `24h` (a new key
  starts at the house 2.00; the owner changes it on the page; the gateway enforces it) and `rpm_limit` 30 requests a minute (editable beside it, carried
  across a reissue): the dollar limit bounds only PRICED spend, a free model costs nothing however often it is asked and the free-tier quotas are shared
  with the rooms, so the rate is what bounds those. No `tpm_limit` on purpose: one long-context step measured 128k tokens (`room_keys.py`), so a tpm small
  enough to catch a loop would refuse honest work. Create, reissue and limit changes run one at a time, and a `/key/generate` is never asked twice
  blindly (the alias is looked up first: a key that landed with its answer lost is deleted and made again). The panel asks the gateway with the restricted management key
  `room_keys` already holds (`/var/lib/review-server/room-keys-token`: only `/key/generate`, `/key/delete`, `/key/list`, `/key/info`, `/key/update`):
  no master key on 109, no new route on 104. LiteLLM keeps only a hash of a key and refuses `/key/regenerate` on this licence, so the VALUE is kept in
  `/var/lib/review-server/ide-key` (0600, root, not on MEGA) and handed out only by a `reveal` (show / copy), over :8100 only, uncached, the one answer
  `mask_known` leaves alone. The gateway is asked about the key by its SHA-256, never by the value.
- Reissue the IDE key: the "reissue" button on `/providers` (asks first), or `POST /api/dash/ide-key {"action":"reissue"}` with the panel token. It
  deletes the alias at the gateway and makes a new key with the same limit: the old key stops authenticating before the new one exists, and the spend
  starts from zero. If the gateway refuses the new key there is no key and no stale value (the page offers "create"). The new value goes into every IDE.
  A key the gateway has but this host holds no value for (`ide-key` lost) shows "reissue" only.
- Deploy set: `rigcore` (`rig-core/install --ref <sha>`: new modules `panel/auth.py`, `panel/idekey.py`, changed `panel/settings.py`, `review/sweeps.py`;
  restarts review-server and studio-bridge), `review-server` and `room_keys.py` (rig-ship), `review-panel/panel.js` and `pages/{login,settings,providers,task}.html`
  (rig-ship), `conversation-mcp/server.py` (baked image: rebuild the stack), the one-time token rotation above, then `rig/slot-test <slot> --panel-smoke`.
  `/var/lib/review-server/{panel-password.json,panel-devices.json,ide-key}` are created on first use (and are in `rig-backup.d/panel.toml`'s secret list,
  0600 on restore); nothing else is created at install.

### A park ends with its task
- Rule: a park (`task-parks.json`) whose task file is in `docs/TASKS/done/`, or in no task directory at all, is closed - `closed_at`, `closed_why`
  "task done" / "task rejected" / "task gone" - by the hourly `rig-stale-holds --lift` (`rigcore.common.parkclose.close_dead_parks`); a park is never closed by hand.
  `/api/dash/task-parks` and the MCP `parks()` leave closed parks out unless asked (`?include_closed=1`, `parks(include_closed=True)`).
- Why: five of six live parks (2026-10-18) were on finished tasks, so a count of parks said 6 where the inbox showed 1.
- Apply: done and rejected close at once; a missing file is closed on the second pass, half an hour on, so a file a sync replaces for a moment closes nothing. A
  directory this host cannot list, or a project it has no files for, closes nothing. A closed park holds no task (`parked.read_parks` leaves it out)
  and stays as a record for 30 days. A new park of the same task replaces the record.

### A freed seat starts a dispatcher pass at once; the timer is only the fallback (`rigcore.common.dispatchnudge`)
- Rule: when a room leaves `running` (finished, error, stuck, paused: the bridge's poll), a merge or a review lands, a room is stopped,
  deleted, requeued or abandoned, a task is added or cleared, or `dispatch.*` / `rooms.*` settings change, the panel starts ONE
  `rig-autodispatch.service` pass within about 10-40 s. `rig-autodispatch.timer` stays the 3-minute fallback (owner 2026-10-18: work must not slow down; a pass costs ~4.5 s).
- Why: the dispatcher was timer-driven only, so a freed seat waited a uniform 0-180 s (90 s on average, measured 2026-10-18 over 7 days:
  3183 passes, median run 4.5 s, p95 45 s) before the pass even began.
- Apply: the bridge and goal-watch call `nudge(reason)`, which posts `/api/dash/dispatch-nudge` with the panel token on a daemon thread
  (never blocks, never raises, no-op without `PANEL_BASE_URL`/token); the panel's own actions call `schedule_pass(reason)`. The first wish
  of a window fixes the due time (10 s: the room, its review and its merge become one pass), later ones ride along, two passes it started
  are 30 s apart at least, a running pass is waited out (up to 5 min, then dropped), and nothing starts while the timer is not
  active (`systemctl disable --now rig-autodispatch.timer` is still the off switch). It runs the same oneshot unit, so two passes never
  overlap, and every gate (mode, room limit, holds, parks, quiet hours, project locks, failure breaker, one dispatch per pass) applies
  unchanged: a nudge decides nothing. The pass's journal begins with `triggered by: <reasons> (first asked N s ago)` (the reasons
  travel in `/var/lib/rig-autodispatch/nudge.json`, consumed by the pass; a manual `--dry-run` leaves it). Nudges are not in actions.log.
  A change that no event sees (a hold or cool-off running out, a quota back, quiet hours ending, a hand-edited task file) still waits for
  the 3-minute tick. Look: `journalctl -u review-server | grep dispatch-nudge`, `journalctl -u rig-autodispatch | grep "triggered by"`.
- "Start request repeated too quickly" / `unit-failed:rig-autodispatch.service` is never a failed pass (2026-10-20): the suite on CT 109
  (tier 2 runs the real review-server in-process) asked the LIVE unit for passes through this very nudge - measured by sampling /proc
  during a full run, `systemctl start --no-block rig-autodispatch.service` from a pytest worker, 8-13 times in 40 s, 79 refusals in 6 days -
  not the timer and not rig-ship's timer stop/start (no burst at the 20:37:19 UTC stop/start). `tests/conftest.py` now names units that
  do not exist (`NUDGE_TIMER`, `NUDGE_SERVICE`: the nudge is dropped as "the timer is off"), and the unit carries `StartLimitIntervalSec=0`
  (no `Restart=`, several independent starters, each with its own rate rule: a refused start must not tell the owner a pass failed).
  A test that touches a live host unit is a bug in the test: `tests/test_a_test_run_never_starts_the_live_dispatcher.py`.

### One state model for tasks and rooms: `rig-state.service`, `/api/state` (design 2026-10-22, steps 1-3)
- Rule: a task's state, its card, its holder room and the counts are built ONCE, from one gather of every input, by `rigcore.state` (pure `roles`, `model`,
  `invariants`, `closeplan`; the readers in `inputs`). Design and the migration: `docs/research/2026-10-22-one-state-model-for-tasks-and-rooms-design.md`.
- Where: CT 109, `rig-state.service` (`Type=notify`, `WatchdogSec=90`, `Restart=always`) runs `/usr/local/bin/rig-state`: a build every 20 s, sooner after a
  poke (a decision, a room ending or a merge: `POST /api/state/poke`, the panel's `/api/decide` and `/api/dash/dispatch-nudge`), never closer than 5 s.
  It writes `/var/lib/rig-state/state.json` (atomic, not MEGA) and pings the watchdog after each build. The panel only serves it: `GET /api/state`, `?min_version=N`
  waits up to 5 s for a build number of at least N. The dispatcher writes its complete verdict map (`verdicts: {"project/task": [category, code]}`) into `last.json`.
- Step 3 (now): NO page reads the snapshot. For a day the unit compares the model with `/api/inbox` and `/api/dash/tasks` every 60 s and logs every open task on
  which they differ (`journalctl -u rig-state | grep shadow:`, `/var/lib/rig-state/shadow.jsonl`: `{key, what, new, old, rule, role_of_old}`), and logs the act and close
  plans it WOULD run (`dry:` lines). Classify every difference before step 4. `rig-state --once --folder /tmp/x` is a trial build; `rig-state-check --capture` keeps the inputs.
  The count line also says how many differences are STANDING (unchanged for `shadow.STANDING_PASSES` = 3 passes, longer than any page cache): only
  a standing one is two rules disagreeing; the rest is the pages (cached up to 120 s) reading a moment later than the model. The target is 0 standing.
- Rule (2026-10-27, the shadow's 22 standing differences classified, `docs/TASKS/done/rig-state-2026-10-27-drive-the-shadow-to-zero.md`): every
  reader of "which rooms exist" reads ONE list, `places.every_room` (every page of the canvas; the panel's `canvas_rooms()`), never a `limit=40/80/100`
  page; which room may speak for a task is `places.speaks_for_task` (an attempt, not a reviewer or resolver, not a room the rig stopped because its
  task moved on); the rooms of one branch are one attempt continued, the last of them speaks (`roles.branch_tips`, the panel's own fold); attempts are
  ranked by `attemptrank` alone; a task's cause is the record of the room its row speaks for (`rooms.task_cause_fields`).
  Since 2026-11-10 the bridge side too: rigcore asks `canvas.conversations(None)` (every page) for all rooms; a reader that keeps one page (only
  running or just-ended rooms) says why on that line, and `tests/test_one_state_shadow_causes_2026_10_27.py` names each with its reason.
- Off switch: `systemctl disable --now rig-state` (nothing depends on it yet). A restart after an install is automatic: the unit exits when the rigcore release moves.
- Install: `rig/rig-ship <sha> --restart-units` lays the scripts and the unit and daemon-reloads; a NEW unit is never enabled by rig-ship: `systemctl enable --now rig-state`.

### Concurrent agents need worktree isolation, and verify where they committed
- Rule: do not run more than one commit-making agent on the same checkout; use `isolation: "worktree"`. Afterwards
  run `git branch --contains <hash>` yourself.
- Why: five parallel agents on one checkout (2026-09-13) rewound each other's commits and reverted edits; one
  isolated agent (2026-09-14) still committed to `main` and its report named the wrong branch.
- Apply: merge the agent's branch back; do not assume its commits landed. Remove finished agents' worktrees
  (`git worktree remove --force`, branches stay) and orphan directories, then `git worktree prune`, right after the
  agent's branch ships, not "after the batch" (133 worktrees plus 205 orphans took 16 GB once and made the next launch refuse;
  2026-11-04 it was 48 directories, 8.3 GB, again). Do not prune from WSL while
  Windows-created agent worktrees are alive: WSL git cannot resolve their `.git` path and deletes the registration.

### Agent brief rules
- Rule: put every requirement in the initial brief. Scope sent mid-run with SendMessage is refused as possible
  injection (2026-09-29: two agents declined added items).
- Apply: use SendMessage only to warn, reprioritise or stop. New scope means a new agent or the next brief. If an
  addendum was refused, re-brief; never assume it was done.
- Also in every brief: the test-run sentence of "Test runs for agents" (`rig/slot-test`, never bare `uv run pytest`);
  "do the work yourself, no sub-agents" (an agent that hands work to a background helper dies
  waiting and loses its worktree); the route to hosts from section 2; "never run anything locally"; scratch files
  go in `.scratch/` (below). A worktree-isolated agent cannot `git clone` outside its worktree; for work on another
  repo launch it without `isolation` and authorise the clone in the brief.

### Scratch files
- Rule: throwaway probe scripts and working-note `.md` files go in `.scratch/` at the repo root and the agent
  deletes them before finishing. A `rig/.<slug>.py` patch script whose docstring names its measurement is kept
  documentation and stays tracked.
- Why: scratch files were scattered through project roots (owner, 2026-09-11).
- Apply: `.scratch/` is in `.gitignore` and `.megaignore` here (verified). Test: would a future reader learn
  something from the file's comments? If yes, keep it in `rig/`.

### Hand-off through task files
- Rule: work reaches an agent as `docs/TASKS/<id>.md` files with measured evidence (`file:line` or numbers from a
  live run) and an acceptance command that proves it done. Without both, do not write the task.
- Why: chat is lost when a session ends; dispatch, review and `room-outcome-audit` read the task files.
- Apply: drafts go in `docs/TASKS/proposed/` (nothing dispatches from there; a person promotes them).
  A `.megaignore` conflict freezes a whole sync pair, so keep run-artefact patterns in every `.megaignore`.

### A task enters the queue only through the readiness check (2026-10-23)
- Rule: `rigcore.common.taskready.check_ready` is the ONE door of the queue; every writer of a task and every road into the queue asks it and keeps no rule
  of its own. Agents file tasks with the rig-ops MCP `task_propose` (dry run first, `task_check` later), never by writing `docs/TASKS/**` and
  committing; how to write one is `.claude/skills/rig-task-writing/SKILL.md` (rooms are pointed at it by `devtools-stacks/openhands-canvas/skills/task-writing`).
- Why: tasks are written by strong reviewers and carried out by free models that see one project's tree. 2026-10-22: 40 pie-js tasks from an
  independent review were queued with estimates of 16-24 h and evidence kept outside the project; nothing checked it until a room gave up.
- Apply: the check refuses a move to the queue (`taskedit.apply`, `add_task_write` when queued or `strict`) with every reason in the panel's language
  (`panel.taskready.<code>`, en and uk); the Proposals page shows the "not ready" mark and the reasons; `improvefile` reports what is open in its
  commit; the owner's explicit `anyway` is the only way past and the commit says what was open. An estimate above the setting `tasks.split_above_h`
  is a note, not a refusal: `split.size_marker` reads the same rule, so the dispatcher scouts and splits first. A new rule goes into `taskready` and
  its tests; a skill, a brief or the MCP that restates a rule fails `tests/test_task_readiness_2026_10_23.py`.

### The overseer's drafts are commits on a branch, not files in the checkout
- Rule (2026-10-19): `rig-overseer` writes nothing into the owner's checkout. A draft (and the recurrence line on a task that already
  exists) is ONE commit on the branch `overseer-drafts` of the rig repo, made with git plumbing (a private index, `commit-tree`,
  one compare-and-swap `update-ref`): the checkout's HEAD, index and working tree are never touched, so `git status` shows no overseer
  file. The commit stacks on the branch's own tip while that tip is unmerged, else starts from the line. To promote, merge the branch
  (or cherry-pick one commit) into the line, then decide as the `rig-proposals` skill says; the next landing starts fresh.
- "Already filed" is read from git, never from the working tree: the ids of every queued, proposed and closed task on `HEAD installed
  main origin/installed origin/main` (rig.conf `OVERSEER_REFS`) plus the drafts branch. A closed id outranks a queued one, which
  outranks a proposed one. The prompt carries every task closed in the last 30 days with its `outcome:` / `triage:` line; a finding
  that restates one (the pass's `same_as`, or a title whose slug matches an overseer id) becomes a dated "Seen again" line on that
  closed or proposed file, never a new draft; one that restates a queued task writes nothing (a room dispatches from it). An unreadable
  index means no draft that pass. The checkout only knows what it has fetched: `git fetch` there, or the closures made on the
  operator's `main` reach the prompt late.
- A draft with no decision after 7 days is named once in the daily message, with its age. Deciding stays a person's (or the skill's).
- Digest facts (same date): a spend row keyed by a lane alias (a name in guard.json's lanes or floors) is one line "failed before a
  deployment answered", never a ranked deployment; fault counts print `last <slow_hours> h` and `last <client_faults.window_minutes>
  min` (older health.json: "fast window, width not recorded"); "task files touched" is `git log` over `docs/TASKS` of the rig and
  every project repo, not mtimes; a lane that shares a probe prints "probed once for <lanes> (same request)". Code:
  `devtools-stacks/host-scripts/overseer_drafts.py` and `overseer_facts.py` (installed beside the script in `/usr/local/lib/free-llm`).
- Do not add a warning to the prompt for a line the digest prints wrongly: fix the line.

### A live run beats reading code for UI
- Rule: for anything visible, open it and record console errors per load, whether the expected request happened,
  and the rendered text (`%s`, `undefined`, `NaN`, empty lists, disabled buttons).
- Why: a tariff flow that read as working from the controllers was dead in the browser (empty select, no request).

### Record the work in the repo
- Rule: read the committed session record and task files first; do not rebuild state from a transcript summary.
  When rig work happens, append to the record and commit in the same pass; `log.md` gets a pointer, not a copy.

---

### The lean room prompt is a setting, not a file (A/B per profile)
- Rule: two changes to a room's fixed prefix are switched by settings, read at each room start (a running room keeps its
  prompt): `rooms.lean_prompt_profiles` names the agent profiles whose new rooms use the trimmed system prompt
  (`prompts/room-system-prompt.j2`, SDK default minus the sections no room uses; default `worker-lib` since 2026-10-27, the A/B arm on the profile most rooms run (`worker-app` reached 2 of 78 rooms in a week); widen to `*` once rig/prompt-prefix-ab.py shows the lean arm is no worse; empty is none,
  `*` is all), and `rooms.repo_context_on_demand` (rig-wide, default on) sends the workspace skill's `## Reference` section
  as one pointer line and keeps the text in `prompts/workspace-rules-more.md`. The template `01-workspace.md.tmpl` is the one
  source of both: `oh-workspace-skill` renders the skill with the marker and writes the file from the same text. A section
  that holds never/secret/credential rules is never moved, whatever the marking says.
- Install and switch: `SRC=<git archive of the commit> rig/room-prompt-ab.sh install --apply` (files only, inert), restart
  agent-canvas between rooms (rigcore from the same commit first: the two settings must exist; worker-lib (the A/B arm) is then on by default); `on <profiles> --apply` changes the list, `off --apply` and `sections off --apply`
  are the way back, no file is deleted.
- Read it: after about a day, `scp rig/prompt-prefix-ab.py root@192.168.1.152:/tmp/ && ssh root@192.168.1.152 python3
  /tmp/prompt-prefix-ab.py all --since <first day>`: p50 prompt tokens per call by profile and arm (`sdk|lean / full|ptr`,
  read from each room's own SystemPromptEvent), from the gateway spend log, read-only. Compare `first call` first (only the
  fixed prefix and the brief); `all calls` moves with the work. Same profile and period, and look at the project line.
- Why: the repo-context block is about a fifth of all prompt tokens, resent on every call, and the trimmed prompt was built
  on 2026-10-13 and never switched on (no `prompts/<profile>.j2` on CT 109 on 2026-10-18).

### A room stays on the model that holds its prompt cache (room_sticky, 2026-10-19)
- Rule: a room's calls to a lane are served by the lane's link that answered last, until that link fails; the router does not choose a
  model per request for a room. The gateway callback `room_sticky` (core `litellm/room_sticky.py`) pins a room's key alias to the group
  of the lane's chain that answered (read from the answer's deployment id) and starts the next request there, the rest of the chain
  (head first) as its per-request fallbacks, context-window and content-policy fallbacks too. A call answered by another group is a fall;
  the pin moves after 3 falls among the last 6 answers (to the fallen answer closest to the head), a first answer from a link leaves the
  pin on the head with one fall counted, a pin on a link is released 900 s after it was set (it becomes a head pin carrying 2 falls: the
  head is tried, and one more fall puts the room back on the link; a failing head costs one failed attempt per 15 minutes, not one per
  request), after 600 s unused (the provider's cache is gone), when a request that started at the pinned link failed altogether, or when
  its deployment left the group. Only a lane whose fallbacks are all its own `-fbN` links, only the keys of a sticky class (`agent`, `client`: `callers.class_policy`), never a
  stream. In memory: a proxy restart forgets it. Nothing in the rule names a provider or a model; a room needs no change (its key alias
  `room-<id>-<task>` is the identity). Independent review 2026-10-19 (Opus, source of litellm 1.99.0 read): three must-fixes applied
  (release on a failed pinned request, per-request context-window and content-policy fallbacks, callers default `room-*`).
- Why (measured 2026-10-19, spend log on 104, 7 days, the five room lanes, `room_switches.py`): of 21,895 calls that followed another
  call of the same room 3,970 (18.1%) were answered by a different model: 72 with a failure row between, 1,448 answered by a `-fb` link
  (the lane's group failed the request without a logged failure) and 2,450 by the lane's own group (mostly the return from a fallback to
  the head). The cache read after a switch was 8-34 points below the read after a call on the same model (code 73% against 81%,
  review 51% against 70%, strong 44% against 53%, reasoning 44% against 78%).
- Apply: `AGENT_CALLERS` in `hooks.env` (room keys; ship it BEFORE the code, as for every core name); the module is a core file, so
  the change reaches the gateway by re-pin and rig-ship, and the proxy restarts once (a callback is imported at start; `lane_wait.py`
  changed with it - it imports `room_sticky` first so the pin is its inner wrap). Journal: `journalctl -u litellm | grep room_sticky:`
  (a pin moved to a link, a pin on a link released; never one per request). Switch off: an empty `AGENT_CALLERS` and `CLIENT_CALLERS` (nothing is a sticky class then).
- Read it: the figure is `usage.json` `room_switches` (per lane: switches, share, cache after a switch against after the same model;
  rooms: median and p90 of distinct models, share of calls from a room's non-dominant model), or the query in `room_switches.sql()`
  on 104 as `postgres`. Compare the same window before and after the install, from the install time on (the first hours are the
  figure that matters: the 7-day window mixes both).
- Open: a per-room event record (goal `model_switches`, kind `served`) from the journal lines; the pin does not cover streams.

### A route whose tail is a small share of its calls leads a lane at a time-box; the degraded flag reads the lane's own floor (2026-10-19)
- Rule (owner, 2026-10-19, `code`): a route over a room lane's head bound (p95 60 s) only because of a tail may lead the lane when its head row
  is cut at 45-60 s, so a stalled call falls to the next link and the room never waits on it longer than that. Universal: no route, provider or
  model name in the rule. `modelplan.evidence.timebox` decides from the spend log (`model-reliability` `_latency`, per deployment, the answering
  link's own seconds): the shortest of 45/50/55/60 s that (a) cuts at most `timebox_max_cut_share` (15%) of the route's calls - answers over the cut
  plus the cuts the chain already made, (b) is over 4 x the route's own p50 (a route slow at its pace has no tail), (c) keeps a step that falls
  (cut + 10 s for the next link's answer) inside the head bound, with at least 100 calls as evidence. `ordering.over_lane_bound` and `slow_tail`
  then read the step p95 inside the box, so the quality rule admits it; `writer.box_head` writes the lane's head row with `timeout` = the box and
  `model_info.adapt.box`; `latency_plan` holds the row there (no growth after a timeout, no rise with the p90, carried across a regenerated lane
  row); `chain_deadline` stamps every cut on the answering row (`spend_logs_metadata.rig_box_cuts`, journal `box-cut:`) because a cut link leaves
  no failure row, and `model-reliability` counts them - without that count the box would read the route inside its bound and be given up, then
  taken again. Policy: `timebox_max_cut_share` (0 = off) and `timebox_min_stall_ratio` (default 0: the p95 of the short half of the route's outputs
  over the long half; 1.0 asks for a stall), on the policy or on one lane's tier (`tiers.plan.timebox_max_cut_share: 0` keeps that lane unboxed).
  A fall is a fall for `room_sticky` (the answer comes from another group): one cut in six keeps the room on the head, three in six move it to
  the link that answers.
- Measured on the first route (7 days, link seconds, 5,034 answers; the 3-day figure the planner reads is 14.3% over 45 s): cut at 45 s 12.9%
  of calls (code lane alone 12.9%), p95 of the calls that answer 32 s, step p95 with a fall to the lane's standby 49 s; at 50 s 11.6%, 36 s, 54 s;
  at 55 s 10.4%, 39 s, 59 s; at 60 s 9.3%, 42 s, 63 s (over the bound). Raw p95 85-89 s.
- The tail is mostly long generations, not a stall: calls under 200 output tokens are over 60 s 2.6% of the time (p95 40 s), calls of 1,500 tokens and
  more 61% (p95 113 s); 127 of the 465 calls over 60 s (2.5% of all) had under 300 output tokens - that is the stall part. The figure "12.4% over 60 s,
  127 s p95 under 200 output tokens" is `endTime - startTime` of the request, which includes every earlier link of a fallback answer: read the
  answering link's seconds (`latency_plan.LINK_SECONDS`), never the request's, for a route's tail (`lane_demand.py` still reads the request's:
  filed as `rig-model-2026-10-19-lane-demand-latency-is-the-requests-not-the-links`). The rule therefore gates on the bounded cut share, and the
  stall test is a policy knob, not a default.
- One floor per lane: `served.lane_degraded` flags a lane whose serving model is rated under the lane's own floor (`tier.min_quality`, the
  number the plan admits a head by: the policy's, else derived), no longer under a constant 55; `supply_audit` counts the pool at that floor.
  `SERVED_MIN_RATING` is gone. The floor is not raised (that would empty `code`: derived 40.2).
- Apply: re-pin the core (`rig/core-pin`), `rig-ship` (it installs `chain_deadline.py`, `latency_plan.py`, `live_timeout.py`, `model-reliability`
  and a modelplan release); the proxy restarts ONCE because `chain_deadline` is imported at start (the box itself needs no restart: the row's
  timeout is read live); then `model-reliability` once by hand (it writes the new `_latency` fields) and a planner `--write`. Journal:
  `journalctl -u litellm | grep 'box-cut:'`. Read the effect: served share of the head (`guard.json` `served`), and per day
  `count(*) filter (where metadata::jsonb->'spend_logs_metadata' ? 'rig_box_cuts')` on the answering rows.
- Watch: every lane the rule admits the route to moves its traffic onto that route's provider; the planner books the day, not the minute. The
  first route is on NIM's 40 requests a minute shared by every lane that route heads.

## 6. Known hazards

### NFS deadlock when VM 105 dies
- Rule: do not assume a dead VM 105 recovers itself, and never restart it without asking.
- Why: serv1 mounts an NFS export served by VM 105 itself. When 105 ran out of memory and left the network, dirty
  pages became unwritable, memory compaction and journals went into D state, and `qm` stopped answering. The
  zombie QEMU thread then holds `105.scope`, so `qm start` fails with `timeout waiting on systemd`. `soft` mounts
  did not prevent it.
- Apply, cheapest first: `umount -f -l` the dead NFS on the hypervisor and affected containers; move the zombie
  thread out of the cgroup (`echo <tid> > /sys/fs/cgroup/cgroup.procs`) before any reboot; `ip link del tap105i0`;
  `echo never > /sys/kernel/mm/transparent_hugepage/enabled` if QEMU still wedges; only then a forced reboot,
  with the sysrq fallback armed separately (`systemctl reboot` blocks on the jammed systemd). The vhost worker is a
  thread of QEMU on that kernel, so `ps | grep vhost` finds nothing. `devtools-stacks/host-scripts/rig-vhost-nfs-guard`
  watches for it; it mentions `rig-vhost-nfs-unwedge --vmid 105 --run --i-accept-the-unclean-stop` (the repo has
  only the guard script and the task; the tool itself is in `/usr/local/bin` on serv1, seen 2026-10-19). Measured
  2026-10-19: serv1's fstab line and the live mount are `vers=3,soft,timeo=150,retrans=3,noatime,nofail` (v3 since
  before 10-12). Rooms that run vitest on a soft mount can get SIGBUS at stall bursts; section "NFS stalls: the
  7-day proof" below has the counter, the levers done and the ones held back.

### NFS stalls: the 7-day proof (`rig-nfs-stall-proof`), and the levers if it fails
- Rule: whether the share has stopped stalling is read with `ssh root@192.168.1.152 rig-nfs-stall-proof status --rooms`
  (exit 0 = proven, 1 = a stall or a room Bus error inside the window, 2 = not enough history), never by hand-counting
  `journalctl -k`. It prints the mount levers in force, lines per day, host swap and memory pressure, and (with `--rooms`)
  the rooms' tool results that say `Bus error (core dumped)` (counts against the proof) and `Stale file handle` (a tree
  deleted under a live room: reported, not a stall). A `soft` mount prints "not responding, timed out" only when it gives up
  and returns EIO, and never "OK", so each line is roughly one failed request.
- Why: task `rig-host-2026-09-27-rooms-run-their-tests-on-a-soft-nfs-mount-that-stalls`. Measured 2026-10-19: 627+ lines in
  10 days (09-23 to 10-11, worst 350 on 09-24), then, after the VM 105 restart at 2026-10-13 18:55 UTC that applied
  `memory 11264`, ONE line (10-14 06:06 UTC) in 5.7 days; the only room tool result with `Bus error` since is 10-13 18:51 UTC,
  the shutdown of that very restart, and the only `Stale file handle` (room d6eb44ce, 10-14) is a worktree directory removed
  while the room stood in it. `deny-test-runner.py` is live in the canvas container (same md5 as the repo, 1419 hook-state
  files, vitest/phpunit/`npm test` refusals counted). Levers in force: 4 cores on 105, NFS v3, the hook, tree-link repair
  (`rigcore.gate.tree`), 105's memory 11264 MB. Host swap is still 8189 of 8191 MB but memory pressure is 0 and the pages are
  cold, so it is not the active cause today. The window closes about 2026-10-21 09:06 serv1 local time if no new line
  appears; the acceptance's third clause (`git rev-parse HEAD` of each room tree at its end) is carried by `room_tree_ready`,
  not by this tool.
- Apply, installing the counter (changes nothing on the mount): `rig-ship` the files (`rig-nfs-stall-proof`, its `.service` and
  `.timer` go to serv1 only), then `systemctl daemon-reload && systemctl enable --now rig-nfs-stall-proof.timer` and one
  `rig-nfs-stall-proof record` to seed `/var/lib/rig-nfs-stall/days.tsv` (per-day counts that outlive the journal) and
  `samples.tsv` (swap, MemAvailable, allocstall, pswpout, memory pressure, daily). Rollback: `systemctl disable --now
  rig-nfs-stall-proof.timer`, delete the three files and `/var/lib/rig-nfs-stall`; nothing else reads them.
- If `status` fails (stalls again), the levers still open, cheapest first, each needs the owner and a window with no room running
  (panel `/api/now`): (1) in 105: `touch /run/rig-vm105-maint`, then in the guest-agent-clean way the owner chooses
  `qm shutdown 105 && qm start 105` after `qm set 105 --balloon 0` (stops the host squeezing 105 to 8 GB; applies at that start);
  rollback `qm set 105 --balloon 8192`, `rm /run/rig-vm105-maint`. Never `swapoff -a` on serv1 with 105 up (8 GB of swap
  needs more free RAM than the host has). (2) `timeo=600,retrans=2` (EIO after about 3 minutes, so a 96 s freeze becomes a wait;
  stays `soft`, never `hard`): `timeo` cannot be changed by remount, so on serv1: `systemctl stop rig-mega-mount-guard.timer`
  (it would restart the mount mid-change); `pct stop 109` and `pct stop 101` (both bind `/mnt/pve/mega-domains`); confirm
  `fuser -vm /mnt/pve/mega-domains` is empty; `cp /etc/fstab /etc/fstab.bak-nfs-timeo`; edit the line's `timeo=150,retrans=3` to
  `timeo=600,retrans=2`; `systemctl daemon-reload; umount /mnt/pve/mega-domains` (no `-f`/`-l` unless it is already hung, see
  above); `mount /mnt/pve/mega-domains`; check `grep mega-domains /proc/mounts` shows the new options and `ls` answers;
  `pct start 109; pct start 101`; `systemctl start rig-mega-mount-guard.timer`. Rollback: the same sequence with
  `cp /etc/fstab.bak-nfs-timeo /etc/fstab`. Do (2) only when the counter still shows lines after (1); a longer `timeo` also
  keeps serv1 processes in D state up to about 3 minutes during a stall instead of 90 s.

### The canvas must not live bound to an empty `/workspace` (`canvas-workspace-guard`, two "wait for the tree" drop-ins)
- Rule: a bind mount is resolved once, when the container starts. `agent-canvas` binds `/mnt/mega` (as `/workspace`
  and `/projects`); if the real tree is not mounted at that instant it binds the local directory under it for its whole
  life, and every room edits a lookalike. Three layers, none of them a hard `Requires=` (that would keep 109 down while
  VM 105 is down): (1) hypervisor `pve-container@109.service.d/10-wait-for-mega.conf` holds 109's start up to 300 s for a
  non-empty `/mnt/pve/mega-domains`; (2) CT 109 `docker.service.d/10-wait-for-mega.conf` holds dockerd up to 300 s for
  `$PROJECTS_ROOT/.keepme`, so the autostarted canvas binds the real tree; (3) the healthcheck on `/workspace/.keepme`
  in `agent-canvas/compose.yaml` shows `unhealthy`, and `canvas-workspace-guard` (2-min timer on 109) acts: it compares
  the filesystem (device, type) the host's root is on against the one the container reports for each destination bound
  from it, and after two bad passes runs `docker compose up -d --force-recreate agent-canvas`, notifies, and starts
  `canvas-lane-follow` to resume the rooms the recreate paused. Not repeated within an hour; if the recreate does not fix
  it, one critical notice and nothing more.
- Check by hand, read-only: `pct exec 109 -- canvas-workspace-guard --check` prints `agent-canvas: ok|confirm|recreate - why`.
  Proof of a start is `docker exec agent-canvas ls /workspace` naming real projects and `grep workspace /proc/mounts` in
  the container showing the NFS, not unit ordering. A guard that sees the host root unpopulated only waits (a recreate
  would bind the same emptiness): that is `rig-mega-mount-guard`'s case, not this one.
- Why / limits: `docs/TASKS/rig-host-2026-09-22-the-canvas-can-start-bound-to-an-empty-directory.md`. Only
  `agent-canvas` is watched (`CANVAS_GUARD_CONTAINER`); `studio-bridge` and `code-server` bind `/mnt/mega` too and would
  need the same watch. Ship: the `rig-ship` rows put the files; the timer is enabled by hand once
  (`systemctl enable --now canvas-workspace-guard.timer` on 109).

### The app host guard starts a stopped VM 105
- Rule: with `APPHOST_GUARD_MODE=on` in serv1's `/etc/rig.conf`, `rig-apphost-guard` (one-minute timer on serv1)
  runs `qm start 105` when 105 has been stopped on 2 probes in a row, and says so with one urgent `rig-notify`.
  Before any deliberate stop or long manual work on 105: `ssh root@192.168.1.152 touch /run/rig-vm105-maint`,
  and `rm` it afterwards. While it exists the guard does nothing; it lives in `/run`, so a hypervisor reboot clears
  it. A lock older than 12 h still blocks and is reported once.
- Why: the Proxmox MCP lives on 105, so nothing else could start it
  (`rig-host-2026-09-21-the-only-tool-that-can-start-vm-105-runs-on-vm-105`). The guard was installed in `dry`
  mode (logs "DRY: ... -> start", changes nothing) so it could be watched first.
- Limits: at most 4 actions per rolling 24 h with backoff 600 s * 2^(n-1); at the cap it only notifies. It also
  yields to a backup (`lock:` in `qm config`, vzdump) and to rig-update. Details:
  `docs/research/2026-10-13-vm105-recovery.md`.

### An application's vendor must match its committed lock (`app-vendor-guard`, `sk-run refresh-deps <app>`)
- Rule: a lock committed into an application's canonical tree (an operator commit, a MEGA sync, a merge) is followed by
  `sk-run refresh-deps <app> --restart` unless `app-vendor-guard` (VM 105, every 5 minutes) has already done it.
  The verb installs from the lock (`composer install` / `npm ci`, never update) in the stack's own `app` service, puts
  back a lock the install changed (exit 3), and with `--restart` restarts only the compose services that bind-mount the
  tree (never the database or the mail catcher; the list is read from the resolved compose file). `--composer` or `--npm`
  limits it to one kind. It refuses while an e2e run holds the app's containers and waits behind tests and builds. The
  guard repairs composer drift itself and tells npm drift once per lock (a node_modules newer than its lock crashes
  nothing, and `npm ci` replaces what every room reads). A container whose restart count rises by 5 in 10 minutes
  (`APP_VENDOR_LOOP_RESTARTS` / `_MINUTES`) is one critical notice with its last fatal log line, once per incident.
- Why: 2026-10-18 kontrl's queue restarted 659 times over hours after php-foundation was renamed and the application's
  composer.lock was committed directly: vendor/ was from August, every container mounts it, nobody was told. The merge
  step refreshed only libraries after a rig merge.
- Apply: `app-vendor-guard check` (read-only) lists every application's drift; enable the timer with
  `systemctl enable --now app-vendor-guard.timer` after `rig-ship` (units are never enabled by it). Same cause, same
  fix, whenever a service of a stack restart-loops on "Class/file not found" under `vendor/`.

- A library's own install is read too (2026-11-10): `app-vendor-guard check` also lists every `components/<name>` and `libs/<name>` whose checkout keeps a
  node_modules (package-lock.json against node_modules/.package-lock.json) and the timer tells it once per lock with `sk-run install <library> tree`; it never
  repairs it. Why: vue-block-builder's install (2026-09-02) lacked a package its lock needed from 2026-10-22, and every kontrl node run read it red with no
  failure named. `install <library> tree` writes `node_modules/.sk-lock-sha` as the volume install does. Test: `tests/test_app_vendor_guard_reads_library_locks.py`.

### A failed unit tells the owner once per incident (`rig-failed-units`)
- Rule: every service a host runs for the rig carries `OnFailure=rig-notify@%n.service`; the template runs
  `rig-failed-units tell <unit>`, which keeps `/var/lib/rig-failed-units/state.json` and tells ONCE per incident (a
  repeat failure with no clean end logged between, inside 24 h, is counted, not told; a daemon with `Restart=` is never
  held back). It says it through the host's own notifier (`rig-unit-failed` on 104, `rig-notify-unit-failed` on serv1),
  else through `rig-notify`. A report job that has said its piece exits 0 (`rig-stale-holds`, `rig-mirror-drift`;
  `--strict` keeps exit 1), so `systemctl --failed` lists only real breakage.
- Why: 2026-10-18 `rig-stale-holds.service` on 104 failed seven times in four days with a ModuleNotFoundError and nobody
  was told (no hook); VM 105 had no hook on any of its 14 rig units (`rig-host-2026-10-03-a-failed-unit-on-devtools-tells-nobody`).
- Apply: the hook is data-driven. rig-ship lays `devtools-stacks/systemd/rig-dropins/rig-onfailure.conf` as
  `<unit>.service.d/10-rig-onfailure.conf` for EVERY `.service` name in `TARGET_LISTS` of every host (`ONFAILURE_SHARED`,
  `onfailure_targets()`): a unit added to a table has its hook with no second edit. Exempt: `rig-notify@.service` (it must
  not hook itself) and the five core units that keep their own files (`ONFAILURE_DROPIN_UNITS`). `oh-provision` lays the
  same drop-in for every unit the mirror ships. Units no repo file describes (an installer script wrote them, e.g.
  `rig-backup-stale-check` on serv1): `rig-failed-units coverage` lists the rig service files with no hook (a rig service
  file = a regular file in /etc/systemd/system running a program under /usr/local or /opt), `rig-failed-units wire`
  (`--dry-run` first) lays the same drop-in on them. The net: `rig-failed-units.timer` (10 min) runs `sweep`, which
  reports in ONE notice every unit failed for over 3 minutes that `tell` never saw fail, and so catches a unit with no
  hook. The first sweep on a host also names units that failed before the gate existed. A new host: enable
  `rig-failed-units.timer` (rig-ship never enables) and run `rig-failed-units wire`. Tests: `tests/test_rig_failed_units.py`.
- Limits: an owner's `systemctl reset-failed` does not end an incident (a clean run or 24 h does). rig-backup and the like
  that also tell from inside their script send two notices on a failure (theirs and the hook's); the hook's is the one
  that proves the unit ended non-zero.

### Memory overcommit on serv1
- Rule: do not shrink CT 109; before any VM 105 restart, ask the owner and afterwards confirm the memory setting.
- Why: measured 2026-10-12: serv1 has 31.5 GB RAM and its guests may use 48.5 GB; swap was 93% used. NFS stalls
  and a VM 105 soft lockup trace to it (`docs/research/2026-10-12-nfs-and-room-tests.md`). CT 109 peaks at its
  12 GB limit.
- Apply: owner decision 2026-10-12: `qm set 105 --memory 11264`, took effect at the 105 start of 2026-10-13 18:55 UTC
  (measured 2026-10-19: `maxmem` 11811160064, balloon not squeezed, 4 cores). Host swap was still 8189 of 8191 MB then,
  memory pressure 0. After a 105 restart, check `qm config 105` and host swap. Autoballoon grows 105
  back when host use is under about 80%; a manual balloon command does not stick.

### Crash truncation and MEGA recovery
- Rule: after an unclean stop, the local copy is not a backup and `git checkout --` can lose work.
- Why: an unclean stop of VM 105 truncates files being written (zero bytes or spaces); MEGA syncs the damage both
  ways within minutes and uploads it as a new version. HEAD may be older than the working copy.
- Apply, in order: (1) `mega-ls --versions /Domains/<proj>/<path>`, pick the newest version before the crash
  minute, `mega-get '/Domains/<proj>/<path>#<handle>' /tmp/out`, diff before installing; (2) compare with
  `git cat-file -s HEAD:<path>` and restore from git only if git is genuinely newer; (3) `find <proj> -type f -empty`
  plus a whitespace-only check; files empty in HEAD too were always empty; (4) `mega-sync-issues --detail <id>`:
  delete a truncated local file so the cloud copy can come down. Commit new files early; untracked work is gone.

### MEGA file permissions
- Rule: when a suite dies at login or Laravel answers 500, check file modes before blaming your change.
- Why: MEGA sometimes writes a synced file back as `-rw-------`; the app containers run as `www-data` and
  `include()` fails "Permission denied". It shows up as `Unexpected token '<'` in a Playwright `auth.setup`.
- Apply: on 105, from `/opt/data/cloud/mega/Domains`:
  `find kontrl vicus libs components -type f ! -perm -o=r -not -path '*/node_modules/*' -not -path '*/.git/*' -not -path '*/.debris/*'`,
  then the same with `-exec chmod 644 {} +`.

### pie-js mobile e2e can kill WSL
- Rule: never run a pie-js e2e fixture over about 8 MP in the mobile Playwright project.
- Why: the mobile project has `deviceScaleFactor: 2.625`; fabric multiplies the backing store per axis, so an
  8 MP preview becomes a roughly 55 MP canvas (about 880 MB). On 2026-09-10 that killed the whole WSL distribution
  and the Claude shell with it. It is also a product defect (the editor cannot open an 8 MP photo on a high-DPI phone).
- Apply: use a small default fixture (400x300) and keep big sources behind a flag in a desktop-only spec.

### rig-backup: manifests are shipped by hand, and two notices are about the manifest
- Rule: `devtools-stacks/rig-backup.d/*.toml` is laid to `/etc/rig-backup.d/<name>.toml` on its host by hand (rig-ship refuses it); the tool
  `devtools-stacks/host-scripts/rig-backup` is a normal `rig-ship` file. Edit the repo copy, copy it over the host's, then `rig-backup run --dry-run`.
- A declared path that existed on an earlier run and is gone (a stack removed on purpose) no longer stops its component: the rest is backed up and the
  run ends critical with `backup of <component> on <host> is INCOMPLETE`, naming the manifest and the `[[path]]` block to delete, every night until
  the block is gone (2026-10-22: `/opt/stacks/dnsmasq`, four nights of no app-host snapshot).
- Every snapshot carries `def-<hash>` of its manifest's paths and dumps; the repository host's prune guard sizes a snapshot against the snapshots of the
  SAME definition, so removing something from a manifest needs no `rig-backup accept`. Such a shrink is named once in a notice; the older
  definition's snapshots are retired after two nights. `accept` stays for a shrink no manifest explains.
- "N secret file(s) readable by any local user: <component>: <path> <mode>" names the manifest that declares the file; the remedy is `chmod 600`.
  `/etc/litellm/opencode-session` (and any `<registry id>-session`) is NOT a leftover: `fixed_session` in `core/litellm/provider_map.py` reads it for a caller
  with no key of its own and the planner writes its value into the deployments; deleting it would turn that header into the shared fallback `rig`.

---

## 7. Work style

### File improvements immediately
- Rule: any usability idea or gap noticed during work becomes a task file in the same turn, at minimum in
  `docs/TASKS/proposed/`. Do not ask first and do not leave it as a sentence in chat.
- Why: owner, 2026-09-15; chat is not a backlog.
- Apply: use the frontmatter convention (id, project, source, severity, evidence, acceptance) with measured evidence.

### Fix important rig problems the same turn
- Rule: file the task and start the fix in the same turn: yourself for small ones, or a Sonnet agent with a full
  brief. "Important" means it stops rooms, loses data or work, or hides failures. Polish can wait in `proposed/`.
- Why: owner, 2026-09-30; nobody else picks up rig problems (the canvas does not work on rig tasks), so a filed but
  unfixed one keeps costing rooms and data.
- Apply: wait only on a real file-ownership conflict (another agent is changing that file now); queue it into that
  agent's next brief, not mid-run. Tell the owner what was found and what is already being fixed.

### Independent design review
- Rule: before implementing a non-trivial design, send it to an Opus reviewer with no conversation context, with the
  task files, measured facts and your own open questions, and say why Opus. Write its report to
  `docs/research/<date>-design-review-*.md`.
- Why: owner, 2026-10-04; the operator and its agents share blind spots, and the 2026-10-03 review found bugs
  nobody had seen (`docs/research/2026-10-03-independent-orchestration-review.md`).
- Apply: do it before implementation or in parallel while it can still change course. Verify its load-bearing
  claims yourself. For UI work also get an independent visual review from the operator's role on real screenshots
  (light and dark, desktop and phone), taken on 109, never in a local browser.

### Light, maintainable code
- Rule: shared components over per-page copies; new logic in small `rigcore` modules, not in `bridge.py` or
  `review-server`; a replacement deletes what it replaces in the same slice; one source of truth per rule or
  vocabulary; tests cover the rules (unit) and the pages (tier 3 on 109, including mobile).
- Why: owner, 2026-10-04; the rig became hard to change (a 14k-line `bridge.py`, review-server with its front end in
  Python strings, dozens of timers, two planners).
- Apply: put it in every implementation brief.

### Proof budget per step
- Rule: cheap checks per step, heavy live proof once per batch, one persistent test checkout per host, never wait
  for a natural event. A decision change is proved before install by replaying recorded live data through it in a
  test (current parks/conflicts/spend rows as fixtures, the model-plan replay harness); the live metric after install
  only confirms it (owner, 2026-11-03: test, don't wait on the live server).
- Why: owner, 2026-09-29: most of a refactor step's time was waiting and setup (a rebuilt test environment took
  10-20 min, tier-3 browser tests ran even for bridge-only moves, rooms were waited on for hours).
- Apply: per step run move-check or unit tests plus tier 1; tier 3 only when panel code is touched. Keep one test
  checkout (for example `/root/rig-test`) and update it with `git fetch && git reset --hard`. Commit steps
  separately, install once per batch, then run the live set once. Record un-triggered events as "not exercised".
  Targeted tests: `git bundle create - HEAD | rig-test-env load --slot X`, then
  `rig-test-env run --slot X -- tests/<files that load what changed> <the ratchet/md5-pin tests those files appear in>`.
  The full tier 1+2 runs once per merge of several branches or per release.

### Narrow e2e iteration
- Rule: iterate on failing e2e tests with
  `proj-test <p> e2e-mobile|e2e-desktop --slot N --branch B --spec <file> [--grep <title>]`; run the full four suites
  once before the merge.
- Why: on 2026-10-12 two UX agents ran 3+ hours, one re-running a roughly 430-test mobile suite four times for 2-5
  failures. `--spec` and `--grep` exist in `proj-test` (verified).
- Apply: put it in the brief from the start.

### One slot per branch, one build per change
- Rule: a branch's suites (typecheck, unit, e2e) run in ONE slot - give no `--slot` (proj-test then uses `b-<branch>`) or always the
  same one - and one after another; a project's e2e script builds only when its build inputs changed (pie-js:
  `scripts/build-if-stale.mjs`, a fingerprint stamp in the tree's own `dist`).
- Why: 2026-11-08 an agent took a new slot per suite (uid6c, uid6u, uid6e, uid6sf) and pie-js's `test:e2e` rebuilt everything on every
  run: a narrowed e2e was 261 s, of which the tests were ~100 s; the same run on an unchanged tree is now 29 s.
- Apply: briefs say "no --slot, or one slot for all your runs"; a project whose e2e script always rebuilds gets the same
  build-if-stale step (fingerprint of the build inputs, stamp inside its own output directory, never a shared cache).

### A component's merge gate runs its desktop e2e (`rigcore.gate.e2e`, 2026-10-23)
- Rule: a component whose own `package.json` has a `test:e2e` script is gated by its unit suite AND, once that is not red, by its desktop e2e in the
  tree the gate measures - the branch as it would land, `gate.landing` (`sk-run e2e <component> <spec,spec...> --in=<tree>`, serverkit `run_e2e`): one verdict, one line (`npm: ... | e2e: ...`), one record
  (`test_green`, `test_line`, `test_history`), valid for one head like every run (`runverdict`). What a branch earns: the `*.spec.*` files it touches under an
  `e2e/` directory plus the project's smoke set (`.freellm/e2e-smoke`, one spec path a line, `#` comments); no smoke set and no touched spec, or more than 30
  specs, is the project's whole desktop suite (slower, never a silent subset); a diff of documentation only earns none. A red unit run is not followed by a
  browser run (the next head is). The mobile project is never run by the gate (`sk-run` refuses it: an 8 MP fixture at 2.625 dpr has killed hosts): the
  operator runs `proj-test <p> e2e-mobile` narrowed, once per batch.
- Owner: `rigcore.gate.e2e` (`component_e2e_part` is the entry `gate.tests._component_gate_run` calls; `earned_specs` what is earned, `run_planned` how the answer is read). The decision "is
  this red new" stays `onbase.red_only_where_base_is_red` for suites the base can run; a component's e2e cannot run on the base (sk-run runs it only in a tree:
  it builds into the tree it runs in), so its base failures are the project's `.freellm/e2e-known-red` (`<spec path> > <describe> › <title>` as Playwright prints
  it, without line and column; a bare spec path forgives the file). A report that names fewer failing tests than its own `failed` count is red, never forgiven.
- Why: pie-js's element has 444 Playwright tests and no real unit coverage; the rig could not run them, so every agent stage of October merged on jsdom only
  and three "repair the merge" commits followed (task `pie-js-e2e-gate-before-merge`, review 2026-10-22). Measured 2026-10-23: the desktop suite on pie-js
  is 464 passed and 6 known failures in about 8 minutes, inside the gate's step timeout.
- Apply: narrow a project's gate by committing `.freellm/e2e-smoke`; list a base failure in `.freellm/e2e-known-red` in the commit that learns of it and delete
  the line in the commit that fixes it. Install: `sk-run-e2e.sh` on VM 105 (`/usr/local/lib/sk-run-e2e.sh`; it now takes up to 30 comma-separated spec paths) before
  the rigcore gate on CT 109 (rig-ship); serverkit-mcp's `run_e2e` docstring changes with the next image rebuild.
- Check: `rig/slot-test <slot> tests/test_the_gate_runs_a_components_desktop_e2e.py`.

### Prompt cache before context trims
- Rule: before building any context or prompt trim (masking, summaries, reordering), simulate uncached tokens per
  call against the measured cache share, not only total tokens.
- Why: providers cache about 59% of room prompt tokens (2026-10-13). Observation masking cut total tokens 4.7-8%
  but raised uncached tokens per call by 12-112% in an offline simulation over 70 rooms, so it was rejected
  (branch `p1-masking` exists in the repo).
- Apply: prefer trims to the stable fixed prefix (tool schemas, repo-context block): they cut both totals and
  uncached tokens.

### The prompt-cache class never outranks a rating, and counts only on token-bound routes
- Rule: the planner's prompt-cache class (`evidence.cache_held_class`) only breaks ties between routes of EQUAL rating, after the rating
  (`ordering.head_order`, `ordering.banded`), and is the neutral class unless the route's price or a limit is counted in tokens
  (`limits.token_bound`: per-token price, tpm, learned token limit, free-tier tpd, a meter whose unit counts tokens).
- Why: owner 2026-10-18, "we must not make better models lose their place"; on a request-billed or free request-limited route a cached
  prefix saves nothing (its latency is already in the speed rank).
- Apply: a new route-metering unit needs a decision in `limits.UNIT_COUNTS_TOKENS` (a test fails until it has one).

### The owner's favour is the one exception to "a secondary signal never outranks the rating"
- Rule: `model-favour set <provider:model> --lanes all --days N --why "..."` (on the gateway host; core `litellm/favours.py`, store `favours.json`,
  planner pass `modelplan.favour`) puts that deployment at the head of the lanes it passes the hard checks for, ahead of every rated model, until
  its end. Several may be live: in a lane they lead in `rank` order, then the time they were set. The hard checks stay (key, deny list, tool
  calls, context window, request cap, a free price class); the rating floor is the only thing a favour overrides. A deployment that fails one is
  not placed and the plan says which and why (`favour NOT placed`); an ended favour is ignored; the same deployment set twice is one favour.
  The plan's notes say which lane carries a favour, until when and why, and the row carries `model_info.favour`.
- Why: owner, 2026-11-08: a free model with no rating yet sometimes does very well, and our own measured-rating auditions are slow and never
  head a lane. A favour is not a signal: it is the owner's decision, with an end date, which is why it may outrank the rating while every
  secondary signal (the prompt-cache class, ties, an outcome class) may not.
- Apply: a favoured live head is no incumbent (`ordering._read_live_lanes` skips `model_info.favour`), so no head tenure keeps it after the end;
  the lane `lead` and the last-chance queue are planned apart from the lanes and take no favour. A pin (`litellm-pin`) still wins over a favour at the head.
  The panel's models page does not show favours yet (a task is filed).

### A free model on a paid account is a free row
- Rule: "paid" is a property of the ROW, not of the account: a row is paid when its account is one of the policy's `paid:` AND its price class
  (`identity.price_class`: a stated zero or the vendor's free marker) is above free (`lane_policy.paid_row`, asked by `modelplan.quota.row_paid` for a
  planned candidate and by `modelplan.limits.chain_rank` for a written deployment). A free row of a paid account may lead a `paid: tail` lane and stands in
  a `paid: no` lane; an included, priced or unknown row stays paid. A 429 or a balance refusal on such a free row holds that row (key and model) and never
  the account (`quota_gate.free_row_event`). There is no `if provider ==` for it; the favour-only exemption is gone.
- Why: measured 2026-11-09, 30 calls and 759,920 prompt tokens to three free models of the opencode-go subscription left every window unchanged
  (rolling 2 / weekly 3 / monthly 96), yet the planner kept them behind the free rows of every `paid: tail` lane and outside `strong` and `fast`.
- Apply: a subscription whose registry class is `subscription` marks its rows `included` unless the id carries the vendor's free marker
  (`adapter.catalog.free_marker`): copilot's zero-priced rows stay paid for that reason. A favoured row leads `paid_to_the_tail` by the owner's word.

### The `/goal` judge is bounded, and a done-then-interrupted room is not resumed
- Rule: the SDK's `/goal` judge never gets the whole transcript. `canvas_ui_tool._apply_goal_judge_bound` (a `rig-tools` patch, mounted into the
  canvas) keeps its prompt under `GOAL_JUDGE_CHARS` (120,000 characters, `RIG_GOAL_JUDGE_CHARS` overrides it): a smaller transcript goes through
  untouched; a larger one is judged on the condensed view the agent sees, each turn clipped to 4,000 characters, the first message and the newest turns kept.
  `rigcore.room.resume_or_push` does not restart a room whose last word is `submit_task_outcome_v2 state=done` and whose goal ended `interrupted`
  (or the run `error`) after it: that is the judge's end, and the room is read as finished for review. The bridge reads no goal status of its own;
  `resume_or_push` (`/goal/resume`) is the one door that restarts an interrupted goal.
- Why: room e13dab9e (2026-10-20) sent a 295k-token judge prompt (agent's own calls: 20-36k) through a lane whose links hold 262k: 13 tries of 240 s,
  then `interrupted`. Seven rooms in 14 days had judge calls over 240k tokens (up to 984k).
- Apply: the canvas patch needs `docker restart agent-canvas` on CT 109 (rig-tools is imported once at start; a restart interrupts running rooms:
  do it when none is running). The rigcore half is `rig-core/install --ref <sha>`. Look for `[rig] goal judge: patched` in `docker logs agent-canvas` and
  `[rig] goal judge: transcript N characters sent as M` when a room is bounded.

### The inbox says who acts: cards, rig, stopped (one classification, `rigcore.panel.inbox`)
- Rule: every open task is in exactly one place, and `inbox.inbox_answer` is the only thing that says which (Now, Projects and the task page read its
  judgement: `inbox.task_answers`, `states.task_state`). `cards` is the owner's turn, and a park of ANY kind is the owner's (attempts, rejected, the same red
  gate, a check green on the base, a split that ended with a person ...): a card with the reason and way out, what was tried (`tried`: the task's rooms newest
  first, how each ended) and the buttons (from a clean base, continue, lift the park, split, open the file, close). `rig` is only what the rig will act on
  (queued for a room, running, in review, waiting for something the rig resolves). `stopped` is what the rig will NOT act on and nobody has to: the rig's
  own repository (`holds.never_dispatched`, `AUTODISPATCH_DENY`, the dispatcher's `own_repo`: a person starts the room), a project the owner paused
  (`project_paused` until they resume, `project_held` until a time) and a task taken by hand (`taken`); state `paused`, next actor `nobody`, never `queued`,
  so `open.queued` counts only what the dispatcher will pick up. A stage is listed under its umbrella (`parent`), the umbrella says which stages it waits for.
- Rule: a room that says it runs (`running`, `idle`) and has said nothing for the stuck limit (`states.room_dead`, the lane's or `panel:` room_stuck_min,
  15 min by default) does not speak for its task: a park behind it shows, and without a park the task is `room_stuck`, as Now already said of the room.
- Why: 2026-10-21 the owner found tasks where nothing happens and that look like the rig's. pie-js s3 was parked (`attempts`) and the inbox called it
  `rig`/`working` because its newest room had been `idle` for 43 h; 64 of the 74 `rig` lines were the rig's own repository (never dispatched) and 9 more two
  paused projects; the umbrellas of two splits were separate rig items.
- Apply: a task in `rig` that never moves is a bug in this classification, not a wait: read its `/api/dash/tasks` row (`stop`, `owner_hold`, `cause`) and its
  newest room's `status` and `updated`. A project the dispatcher holds for `project_off` (nobody listed it in Settings, or its level is `off`) is `stopped` with
  that reason too (2026-10-22): `common.projectmode.why_no_room` is the one answer the dispatcher, the panel and the state model read. A fixture project of a
  tier-2 test is listed by name (`list_project` in `tests/tier2/conftest.py`).

### One table of key shapes, one masking function (2026-10-22, audit F5)
- Rule: what is secret-shaped is `rigcore.common.secretmask.SHAPES` and nothing else (stdlib only; a provider prefix plus the body length it issues, so a task id
  `sk-run-...`, a model id or a sha is never touched), and `mask_text(text, values)` is how text is made safe: the secrets in force first (exact), then every shape.
  `scrub.mask_known` is it (the panel's last guard, `actions.log`, the state bundle, the review packet); `telegram.transport.tg` masks every message with
  `config.held_secret_values()` before it is recorded or sent; `rig-notify` masks its text and title; `git.SECRET_SHAPES` is the table's patterns; the host
  redactors (`rig-failed-units`, `rig-unit-failed`, `app-vendor-guard`), `room-failures`, `kit-export` and the operator's rig-ops server read the table. Hosts with
  no rigcore have `secretmask.py` byte for byte beside the scripts (`shared-copies.json`; 109, 104, 105, serv1). The tree scans (CI `checks.yml`, `rig-carry-tools`,
  `make-public`, `publish-audit`, `make-rig`) carry the same table as one `grep -P` pattern (`rig/key-shapes.pcre`).
- Why: eleven lists stood, each missing what another had; the panel's last guard masked only `sk-` and a bot token, so an upstream error quoting an `AIza`,
  `nvapi-`, `gsk_` or `ghp_` key left in clear, and `rig-notify` masked nothing.
- Apply: a new provider's key shape is added to `SHAPES` (and `GREP_PCRE` follows; `tests/test_secretmask_2026_10_22.py` holds the grep files equal and fails on a
  new file that spells a provider prefix). The core's own greps (`core/`, `rig/core-greps`) are changed in the core repository.

### One base-branch rule (2026-10-22, audit F6 step 1)
- Rule: a project's base is decided by `rigcore.common.basebranch`: `.freellm/branch` in the main tree when it names a local branch; the branch the main tree has
  checked out unless it is a room's (`task/`, `openhands/`, `review/`); `master`, else `main`; what is checked out. `RULE_SH` is the shell form (`git.BASE_RULE_SH`),
  `working_base(run)` the Python twin (state input, dispatcher, audits, panel, review-server, room-failures); the app host has the shell text as `freellm_base_branch` in
  `sk-run-base.sh` (a part sk-run loads; also sk-worktree, proj-test and rig-test-env through `slotenv.working_branch`). With no `--branch` the runners ask the rule.
- Why: eight copies in eight orders: the state model's input checked `main` before `master` and ignored `.freellm/branch`, `sk-run-deps` denied a refresh on a project
  worked on `future` with a `master` beside it, and sk-worktree's gc kept every room tree of such a project.
- Apply: change the rule in `basebranch.py` and paste its `RULE_SH` into `sk-run-base.sh`; `tests/test_one_base_branch_2026_10_22.py` runs both and fails when they differ.
  Not changed: the base HEAD used for measurement (`git.branch_head`, audit step 4).

### One table for "was a room's end an infra fault" (2026-10-22, audit F8)
- Rule: `rigcore.common.scrub.fail_kind` is the single code table of what an error text says (`auth`, `quota`, `rate_limit`, `timeout`, `model`, `provider_down`, `restart`,
  `max_steps`, `bad_request`, `other`); `rigcore.common.infraend` decides: `infra_error(code, detail)` is the one answer for one error (`INFRA_KINDS`; `TRANSIENT_KINDS` are the ones that
  pass by themselves, `stale` reads that list), and `scrub.hit_step_limit(code, detail)` is the one reading of a step-limit end (`room.max_steps_stop`, the Now state, the out-of-steps
  card, the handover). `infra_fault.py` (breaker, auto-resume, outcome credit) and `room-failures` (the digest) call it; neither keeps a list. `infra_fault` keeps only its canvas
  reading (the last error event, the gateway-restart window) and `lane_fault` (a spent allowance or a gone model: the lane faults a resume on the same lane cannot cure).
- Why: three vocabularies stood; a 502 or an "overloaded" end was infra for the breaker and not for the digest, "overloaded" was not infra for the resume, and a step-limit end whose
  text said `(504)` read as a gateway timeout.
- Apply: a new provider wording goes into `scrub._KINDS` once (a test row in `tests/test_one_infra_vocabulary_2026_10_22.py` with the real text); never a marker list in a reader.
  Since 2026-11-10 the rest read it too: `stall.recovery_for` takes the kind (quota/rate_limit -> another model, provider_down/timeout -> resume) and keeps only what the
  kinds cannot say (`SWITCH_MARKS`, `LONG_MARKS`, `SHAPE_MARKS`, the bare-status guard); the lane-missing texts and the spent-allowance rule are `scrub.says_lane_missing` /
  `scrub.allowance_spent`; the panel's JS reads `fail_kind === "max_steps"`.
- Rule (2026-11-10): the npm scripts a room may run are `packspec.NPM_SCRIPTS`, one list: sk-run's `npm` verb reads it on the app host, a check may name
  `packspec.NPM_CHECKS` (the list minus `NPM_WRITES`, `lint:fix`); the canvas hook and the run_npm_script description are copies held equal by
  `tests/test_npm_scripts_have_one_owner_2026_11_10.py`.

### One owner per knob: the step budget, the slot TTL, an empty setting (2026-10-22, audit F13 steps 1-3)
- Rule: the step limit of a room made for a task is `config.TASK_ITERATIONS` and nothing else spells it: the panel's step ring (`panel.now.STEP_BUDGET`), the splitter's "spent its
  budget" mark (`split.MAX_ITER_CALLS`, `MAX_ITER_SHARE` 0.9 of it) and the default of the second ceiling (`config.SECOND_CEILING_CALLS`, twice it) are derived. The idle hours and the size cap of
  test slots are `slotenv.slot_limits()` (the settings registry's `tests.slot_ttl_hours` 2 and `tests.slots_max_gb` 8 where the registry is, else rig.conf's `SLOT_IDLE_HOURS` / `SLOTS_MAX_GB`, else
  the same constants); `rig-apphost-gc` and `rig-test-env` both ask it and pass no limit of their own. An EMPTY setting value is an unset one, everywhere: `rigconf.first_set` is the rule
  (`rigconf.get`, `slotenv.conf`; `config._setting` spells it for the environment alone in the bridge container, which has no rigconf).
- Why: `rig.conf.example` and `rig-apphost-gc` said a slot lives 24 h and the registry said 2 h, and the gc passed rig.conf in as an explicit limit, so rig.conf beat the registry; the ring and the
  splitter kept a 300 and a 270 of their own beside `TASK_ITERATIONS`; `SLOTENV_ROOT=` named the slot root "" where every other reader fell through to the default.
- Apply: a rig that wants another step limit sets `TASK_ITERATIONS` once; `tests/test_one_knob_per_decision_2026_10_22.py` fails on a literal back in either reader and on an example default
  that is not the registry's. Ship `rigconf.py` with `slotenv.py` (slotenv imports `rigconf.first_set`; on 105 and 109 they sit together in /usr/local/lib). The core's `lib/env.py` still lets an empty
  value win: a change in the core repository (`docs/TASKS/proposed/rig-settings-2026-10-22-the-knobs-f13-left-and-the-core-empty-value-rule.md`). A test run's memory is two numbers: `RIG_TEST_MEMORY_MAX`
  (`rig-test-env`, one run, default 4G) inside `rig-test-cap`'s cgroup (all runs, 4608M high, 5G max).

### Where things are: one name and one reader per place (`rigcore.common.config`, 2026-10-22, audit F11 steps 1-4)
- Rule: a place that differs between rigs is read through `rigcore.common.config`, under one name with one default, and never spelled as a literal:
  `goal_dir()` (**`RIG_GOAL_DIR`**: the goal records, `<cid>.goal.json` and the stores beside them), `projects_root()` (`PROJECTS_ROOT`),
  `kit_dir()` / `kit_stacks(*parts)` (`KIT_DIR`: `<root>/<KIT_DIR>/devtools-stacks/...`), `litellm_mirror()` (`LITELLM_MIRROR`, else `kit_stacks("litellm")`: guard.json,
  usage.json, quality-index.json, config.yaml), and the canvas's view of the tree: `CANVAS_PROJECT_ROOT` (`/workspace`), `WORKTREE_ROOT` and `BRIEF_TOOL` derived from it,
  `canvas_project_path(project)`, `canvas_to_host(path, root)` (the canvas's spelling to this host's), `canvas_tree_path(path)` (a safe absolute tree path for a
  script the canvas runs). `rig_setting_any(names, default)` is the reader of a setting that has old names: every name in the environment first, then every
  name in `/etc/rig.conf`, in the order given.
- The old goal-dir names (`RUN_SNAP_DIR`, `SNAP_DIR`, `AUTODISPATCH_GOAL_DIR`, `ROOM_AUDIT_GOALS`, `ROOM_FAILURES_GOALS`, `RIG_STALE_HOLDS_GOAL_DIR`) and the audit's
  `ROOM_AUDIT_PROJECTS` are aliases for one release: accepted, not logged. **A live `/etc/rig.conf` that says `RUN_SNAP_DIR=...` keeps working**; rename the line to
  `RIG_GOAL_DIR` when convenient (a rig.conf that holds both is read by the new name). `task-forge` had its own default, `data/goals`, a directory nothing else names
  (the records are in `run-snapshots`): it reads the one place now.
- Names: `rig-worktree-gc` called this host's projects root `CANON_ROOT`; that name is the application host's path in `config.CANON_ROOT`. Its own is `PROJECTS_ROOT`.
- Apply: a new script on the devtools host asks `config` (`import rigcore.common.config as _config`); a host without rigcore (104, 105, serv1) reads rig.conf
  through `rigconf` / `rigguests.conf` (the hypervisor has no `rigconf.py`: `rig-health-daily`). A new literal of `/workspace`, `/mnt/mega`, `/opt/data/cloud/mega`
  or the run-snapshots path in rigcore fails `tests/test_one_place_per_path_2026_10_22.py` unless it is in its `ALLOWED` table with the reason. `sk-run` reads
  `SK_CANON` / `SK_ROOT`, the names its sibling `sk-worktree` (which makes the trees) already reads.
- Why: the goal directory had nine names (one per script that grew its own, the default of one of them a different directory), the canvas root was spelled 21 times
  in rigcore and its translation to this host's path eight times (`workdir.replace("/workspace", PROJECTS_ROOT, 1)`), and `/mnt/mega/free-llm-studio/devtools-stacks` was
  hard-coded where `KIT_DIR` and `LITELLM_MIRROR` already said the same.
- Left (filed): `docs/TASKS/done/rig-host-2026-10-22-canvas-and-projects-root-literals-kept-by-hosts-without-rigcore.md`.

### The app host's images: toolchain packs, one GC (2026-10-23; packs 2026-10-25)
- Rule: every image a rig script runs a project's code on is named ONCE, by a toolchain pack: `devtools-stacks/app-host-scripts/toolchains/<name>/pack.toml` (+ its
  Dockerfile), shipped by rig-ship to `/usr/local/lib/sk-toolchains/<name>/` on VM 105 and, as rigcore package data, into the rigcore release (`rigcore/packs/`).
  One reader of a manifest for both hosts: `rigcore.common.packspec` (on 105 `/usr/local/lib/packspec.py`); on 105 `rigpacks.py` is the one builder and the
  CLI (`resolve`, `lint`, `base`, `tag`, `ref`, `ensure`, `keep`; `rigimages.py` is a one-release shim over it). A family's default pack is its image
  (`node` -> node22: `rig-node22:<md5 of its Dockerfile>`, unit, build, typecheck AND the browser, Chromium itself in the `sk_pw_browsers` volume; `php` ->
  php83 with GD/FreeType, the stable tag `rig-php-demo:8.3` moved onto it). A pack's `[image] base` is the image tag and its Dockerfile's FROM pins the
  digest: `rigpacks.py lint` holds the two together. A quoted image literal in a script of `app-host-scripts/` fails `tests/test_apphost_disk_gc.py`.
  `rig-images.conf` holds only the owner's `KEEP_IMAGES` globs. A changed Dockerfile is a new tag, built on first use under the lock sk-run uses.
- Removed files: rig-ship never removes a live file; a change that replaces one names it in `app-host-scripts/rig-retired.conf` (`<host> <path> <why>`), and
  the host's applier (105: `rig-apphost-gc`, every run) moves it to `/var/backups/rig-retired/<date>/<path>`. rig-ship accepts the repo deletion then.
- Retired core install paths: a core release that moves or removes an installed file lists the old path in the core's own `install/retired.tsv` (path, reason). `install.sh` backs a listed path up and removes it; rig-ship never runs `install.sh`, so when `core/` changes it reads the same file from the pinned `core/` of the commit it ships and, for each listed path that exists on 104, copies it to `/var/backups/free-llm-retired/<date>/<path>` and removes it (after the file writes and CORE_PIN). The dry run lists each as `retire` or `already gone`. Only exact listed paths; a path outside the manifest's roots, a `..`, a glob, a path the core's manifest still installs or one the ship writes is refused. The studio keeps no list of its own: it follows `core.pin`.
- A declarative pack (no `runner`: flutter344 first) runs its suites through ONE executor, `packrun.py` on 105 (`rigpacks.py run|validate|
  validated`): each suite in a named container `rigsuite-<pack>-<suite>-<pid>` (removed on exit, signal and timeout), as the tree's owner,
  `--cap-drop ALL` + `no-new-privileges`, the pack's memory = swap / cpus / pids, network none (bridge for `deps` only), the tree read-only
  unless the suite writes, the pack's generated dirs writable on top, caches in `rigcache_<pack>_<name>[_u<uid>]` volumes. Its first line is
  `---SUITE pack=<name>@<md5-8> suite=<s> parser=<p> tree=<sha>---`; the rig reads the run with that parser (`rigcore.actions.parsers`).
- A STANDALONE project is a top-level directory with no stack whose files resolve to a declarative pack (kontrl-mobile). `sk-run apps`
  says `kind=standalone`; sk-run admits it for `suite` and `tree-rm` only. An operator measures it with `proj-test <project> <suite>
  [--arg A] --slot K` (`<pack>:<suite>` names the pack; the declaration is the canonical checkout's), the log in `/var/lib/rig-packs/logs/`.
- A room runs a pack's suite with the serverkit tools `list_suites(app)` / `run_suite(app, suite, arg, worktree)` (sk-run `suites` /
  `suite <project> <suite> [arg] --in=<key>`; in every worker profile; the lib guard refuses an `e2e*` suite like `run_e2e`). Which packs a
  project has is read from the canonical checkout, never the room's tree. A check written in a pack's own words (`flutter test
  test/x_test.dart`, `flutter analyze`) is a `run_suite` step (`checkplan.pack_forms`, from the manifests' `check` lists). The gate of a
  standalone project is its packs' `gate=true` suites (`gate.packs`; `gate=fallback` when it has no unit suite), never `run_tests`; a run
  whose pack md5 is not the rigcore release's copy is unmeasured. The kind is the app host's (`common.projectkind` reads `sk-run apps` as
  project-shapes publishes it). `.freellm/e2e-smoke` and `e2e-known-red` are read from the merge TARGET's head, not the branch.
- node22 and php83 are packs on the rig's own runners (builtin:node, builtin:php; s6/s7): what each of their suites is - the sk-run verb, its
  argument, the parser, the heavy mode - is ONE table, `packspec.BUILTIN_SUITES`, read by sk-run (its `suite` verb rewrites `suite pie-js unit`
  to `npm pie-js test` before the dispatch: one verb body however it was asked), proj-test (`packnode.py`), checkplan (`proj-test <p> <suite>`
  is a `run_suite` step of any pack's suite; `_PROJ_SUITES` is gone) and measure (`as_runner_step` asks the kind's verbs and the runner facts
  of the verb that really runs). `list_suites` shows them as `gate=builtin`. Which built-in pack a library runs on is `packspec.runner_pack`
  (sk-run's `tool_of`: the declaration's first root line, else the packs' own `[detect]`). Every run of the node/php runner prints the suite
  header first (`---SUITE pack=node22@<md5> suite=unit parser=vitest|jest|playwright|phpunit|- tree=<sha>---`), so the rig reads it with the
  parser it names (vitest, jest, playwright and phpunit are ONE reader, `rigcore.actions.parsers.testrunner` - the chain result.py held until s6,
  moved unchanged after the corpus replay `tests/test_parser_corpus_2026_10_25.py`, an operator run over CT 109's /var/lib/rig/sk-raw; a run
  without a header is read by it too, and result.py parses nothing itself); `tests` (php artisan test, in the stack) and `phpunit` stay two suites. node20, node24, php82 and php84 are gone (no project
  named them; owner 2026-10-25); `rig-retired.conf` removes their folders. Every image a pack builds from is named by digest (P1, s7: php83's
  `COPY --from=composer:2@sha256:...`; `packspec.lint` has no exception list any more), and a pinned build stage keeps its plain tag in the GC's
  keep set.
- A Go project runs on `go127` (s8: the go template rendered at 1.27.3, CGO off; not a family default - a project names it in
  `.freellm/toolchain`). A Wails v2 app (devilboxLauncher, the owner's PC; taken in through the panel's MEGA-folder flow, never copied by
  hand) declares two lines and three parameters - the example is `tests/fixtures/devilboxlauncher/.freellm/`:
  `.freellm/toolchain` = `go127` + `node22@frontend`; `.freellm/suites` = `go127.target_os: windows` (analyze and build compile the Windows
  app; unit stays native), `go127.build_tags: desktop,production`, `go127.prepare_from: node22@frontend:build`. `prepare_from` makes the
  executor run node22's build in `frontend/` (`npm ci`, or `npm install` without a lock, then `npm run build`, the one step that reaches the
  network) before any go127 suite, again only when the folder's inputs changed (`packrun.prepare`); in a room's tree its `node_modules` and
  `dist` are volumes of the tree's key and every go suite mounts that `dist` read-only. Its checks are go's own words: `go test ./...`,
  `go vet ./x/...`, `go build ./cmd/app` -> `run_suite go127:<suite>` with the package set as the argument (a package set is no test file:
  the base class is `regression`). The real window is not run here (design Q8: logic, builds and the frontend only).
- Installed by the ship, never by hand (G1-G3): a baked server.py (G1, above); `/etc/openhands/worker-tool-profiles.json` written ->
  `canvas-worker-profiles` runs detached; `oh-subagents/*.md` (to `/root/oh-subagents`) and `canvas-workspace/hooks.json` -> `oh-hooks-apply`.
  An agent-canvas restart (between rooms) is still what makes the canvas read a changed sub-agent definition.
- A pack runs only when VALIDATED for its manifest md5 (`/var/lib/rig-packs/validated/<pack>.json`): lint, space (rig-apphost-gc --deep
  first when short; refused under `DISK_GC_MIN_FREE_GB` after its image and caps), the image within `budget_mb`, every suite green on
  `fixture/` as root and as uid 10001, the red suite red on `fixture-red/` naming the test the manifest says. rig-ship starts it detached
  after it writes a pack folder (`journalctl -u rigpack-validate-<pack>`); the first suite run does it when no record matches. A failure is
  one rig-notify. The allowlist is said as (family, version) (`packspec.allowlist`), so several versions may later share an image.
- A NEW pack is made from a template, never written by hand from nothing (s9, 2026-10-25): `toolchains/_templates/<t>/` (node, php: a new
  version on the built-in runner; flutter, go, python, rust: declarative) = `template.toml` (the fields a person may set, each a version
  pattern or an allowlist, and the pins), `pack.toml.tmpl`, `Dockerfile.tmpl`, `fixture/`, `fixture-red/`. ONE renderer for everyone:
  `rigcore.common.packtemplate` (on 105 `/usr/local/lib/packtemplate.py`). The name is the version's (`node26`, `php85`, `go127`); a pack
  or a (family, version) that exists is refused. Pins (base image digest from Docker Hub, release commit from GitHub) are looked up, never
  typed. A new version is never the family's default: a project takes it by naming it in `.freellm/toolchain`.
  - Operator: `rig/toolchain list`; `rig/toolchain new <name> --from <t> [--version V] [--set field=value] [--pin KEY=...] [--dry-run]`
    writes the folder into the repo (lint with the parser registry, or nothing is left); commit, rig-ship installs and validates it.
  - Owner (panel): Проєкти -> «набори інструментів» (`/toolchains`): the packs (validated, image size, projects using each), and the form
    (template + its fields only; no free-form Dockerfile). «перевірити» = `sk-run pack-check start <name> <form>` through serverkit's plain
    `/pack-check` route (never an MCP tool): `packsandbox.py` checks the form again with the same renderer, then a detached
    `rigpack-sandbox-<name>` unit renders it into `/var/lib/rig-packs/sandbox/<name>/` and runs `packrun.validate` there with
    RIG_TOOLCHAINS/RIG_PACKS_STATE pointing at the scratch folder ONLY (no installed pack or project in reach, no disk GC, no notice); one
    job at a time; afterwards its `rig-<name>:*` images, `rigcache_<name>_*` volumes, the base it pulled (unless an installed pack keeps it)
    and the scratch folder are removed - nothing of the docker side if a pack of that name is installed by then. A green result is ONE
    inbox card (kind `pack`, group decide: diff, size, every fixture run); «допустити» commits the folder into the rig repository through
    `split.commit_files` (one commit, `toolchains: <name> from the <t> template, admitted in the panel`) and installs NOTHING: the operator
    ships it like any change. A red result stays on the page with its log; «відкинути» forgets a candidate.
  - A built-in pack may carry `[fixture] cmd` (+ `red_fails`, fixture dirs): validation then runs it in the pack's image as a one-suite
    declarative view (space, budget, root + uid 10001, red named) - the node/php templates do (`node --test`, `php test/run.php`).
- A changed `rig-apphost-gc` starts its deep run DETACHED after the ship (`RUN_ON_WRITE` in rig-ship: `systemd-run --unit=rig-apphost-gc-deep`; its log is
  `journalctl -u rig-apphost-gc-deep`): new GC rules apply at install, not a week later. The build cache is held to `DOCKER_BUILD_CACHE_GB` 1 (was 3).
- The GC: `rig-apphost-gc` (hourly timer, the one owner of the app host's disk bound) also runs a DEEP pass when less than `DISK_GC_MIN_FREE_GB` (15) is free, or 7 days after the last (`DISK_GC_DEEP_DAYS`), or with `--deep`. It removes
  containers/networks of a preview stack with no directory under /opt/stacks, every tag of an unused image that no installed pack names, not a stack's (directory or compose file) and not in `KEEP_IMAGES` (the owner's: lampac, dockge,
  rustdesk, proxmoxmcp, serverkit, traefik, postgres, mailpit, nginx, `kontrl-*`, `vicus-*` ...) and older than 2 days, and `nodedeps_*` volumes of a deleted package. Never another volume, never `-f`. `--dry-run` says what would go.
  Under `DISK_GC_CRIT_FREE_GB` (5) free after a run: one critical notice. A run that freed space (a deep run, or 1 GB more free) then runs `fstrim -v /` in the guest, so serv1's thin pool gets the blocks
  back at once (`rig-guest-trim` on serv1 stays the daily owner of trimming every guest). Slots stay `slotenv.gc`'s (one rule, not copied).
- serv1's thin pool `pve/data` has one watcher, `rig-storage-guard` (hourly on serv1): its limits are `/etc/rig.conf` settings (`POOL_DATA_WARN_PCT` 80,
  `POOL_DATA_CRIT_PCT` 90, `POOL_META_WARN_PCT` 60, beside `GUEST_ROOT_*`), never an edit of the script; with data over the warning limit the notice also says
  what the thin volumes promise against the pool, and that alone warns above `POOL_OVERCOMMIT_WARN_PCT` (160: the pool runs at 128-158% by design). Before
  growing a guest's disk (`qm resize`) read `lvs --units g` for that ratio.
- Apply: a new image is a pack (or a version of one), never a literal in a script; an image the GC must keep goes in `KEEP_IMAGES` or in a stack under /opt/stacks. Canonical `node_modules` are never removed by the GC (consumers link them).
- Why: on 2026-10-23 the root disk filled twice; 7.1 of 14.2 GB of images were used by no container (two Playwright images of 2.3 and 2.5 GB, node:22, five php images), each named by a different script
  (`docs/research/2026-10-23-app-host-disk.md`).

### The action budget of a task room, and the brief of a room on a branch that holds work (2026-10-24)
- Rule: a task room that has taken more actions than the budget with no green run of its head is ended, and its task or stage goes to the re-split (a stage of a stage, past the bound of the cut, to the owner: see "A stage that burns rooms is cut once more" below), never to another room
  on the same brief. The budget is read from data, never written: the `ACTION_BUDGET_PERCENT`-th (90) rank of the actions of the merged rooms of the last `ACTION_BUDGET_DAYS` (14) days, heir-assisted merges left out, plus `ACTION_BUDGET_MARGIN` (10) percent of that rank so a room a few actions short of green is not cut (owner, 2026-10-24)
  (a room that continues another's branch, or another continues its own), between `ACTION_BUDGET_FLOOR` (100) and the step limit `TASK_ITERATIONS` (its ceiling, no second literal); fewer than `ACTION_BUDGET_MIN_ROOMS`
  (8) merged rooms say nothing, and the step limit stands. One owner of the number: `common.actionbudget` (pure) read by `handover.action_budget()`; the cut is `handover.end_over_action_budget` (the ending of a room over the calls
  ceiling: stopped, committed, claims freed, `ladder_state` rung `split`/`park` with `by: actions`, `ceiling_cut` set so it counts as a failed attempt). `supervise.nudges.nudge_budget` counts the room's actions, stamps them on its goal
  record as `actions` and asks. A room with a green run of its head, an approved one, one waiting for a merge and a fix round are left alone. The knobs are settings registered in `common/budgets.py`.
- Earlier for a room that is not getting anywhere (2026-11-01, docs/research/2026-11-01-calls-per-merge.md): the same cut falls at `ACTION_BUDGET_NO_PROGRESS_PERCENT` (60) of the budget when the room made no progress in the last
  `ACTION_BUDGET_PROGRESS_WINDOW_PERCENT` (33, "the last third") of its actions taken so far (`actionbudget.stalled`); a room that made progress in that window goes on to the whole budget. Progress is read by
  `nudges._progress_stamp` and stamped on the goal record as `progress_at` (the action count): a green test run of the room's own in its fresh events (`testruns.last_run` exit code 0), or an edit event after which `git.diff_signature`
  (the room tree's `--numstat` against its base, plus untracked files) differs from `progress_sig`, the signature at the last progress (an unread tree counts the edit). Same ending, same note; the why is `lanes.action_budget_stalled_why`
  and the cut is stamped `action_budget_cut.stalled`. Other rules that end or warn a room for spending: the budget rungs (`BUDGET_RUNGS`, `nudges.nudge_budget`: a warning only), the calls backstop (`handover.calls_ceiling_reached`,
  `SECOND_CEILING_CALLS`), `split.MAX_ITER_CALLS`, the stall and loop advice (`supervise.stall`).
- One stop meter (2026-11-04, efficiency plan step 4, docs/research/2026-11-03-room-efficiency-plan.md; replay: `tests/test_efficiency_3_4_2026_11_04.py` on `tests/fixtures/efficiency_3_4/`): the action budget with its no-progress
  cut (`handover.end_over_action_budget`, the green-at-the-edge check of lifecycle C kept) is THE room-ender for spending. The call ceiling derived from the merged tasks (6 x the median chain total, floor 200: `callceiling.ceiling`,
  `merged_totals`, `handover.calls_ceiling`/`calls_budget`) is deleted; `calls_ceiling_reached`/`second_ceiling_reached` stay as the hard backstop at the constant `SECOND_CEILING_CALLS` (600), beside the step limit `TASK_ITERATIONS`
  (300). The rungs (`BUDGET_RUNGS`) never ended a room: they only warn, and now speak of the step limit alone (no calls half). Rollback or tuning: the `ACTION_BUDGET_*` settings. Replay of the last 14 days: the derived ceiling cut 0
  rooms there, the meter already cut 25 of 120 unmerged rooms, and the same meter on the final records would save 75 more actions (0.6 %) - the -10-20 % of the plan is not in this change; it needs a tighter `ACTION_BUDGET_PERCENT` (80: 267 actions, 2.1 %).
- A refused `done` is terminal (2026-11-04, efficiency plan step 3, setting `rooms.done_refusal_terminal`, default OFF by the owner 2026-11-04: 33 of 64 refused rooms merged after a retry; turn on once the rig can tell those apart): a `done` over a red or unmeasured run (`review.claim.reject_done_over_bad_run`) ends the room as `partial` at once - the
  claim is kept as `outcome_claimed`, the note says why, `outcome_refused` marks the claim so the poll does not read it as a new `done` - and nothing is sent to the room; what follows is `cause.decide_end`'s by the gate (fix round, next rung,
  wait, owner). Off: the old refusal round (`done_refused_rounds`, the room told once, `fixbudget.SIDE_CAP`). Replay of the last 14 days: 64 rooms were refused (83 rounds), 33 of them are recorded merged anyway.
- Why: rooms over 200 actions were 81% of the prompt tokens of 2026-10-18..23 and 3 of 23 merged (two through an heir); 46% of all prompt tokens were spent after action 150; rooms told "wrap up now" at 150 ran on to 300.
- Apply: a room's actions are stamped from its next step on, so the budget takes effect when 8 merged rooms carry the stamp. Read the budget on CT 109 as the `actions` of merged goal records; `rig/room-steps --json` shows each room's `heir` flag
  and the series to compare with.
- Every task room is stamped (2026-10-24: 3 of 138 records were). One counting rule, `actionbudget.counted_actions` (an `ActionEvent` whose tool is not `finish`), used by `nudge_budget`; one
  predicate of the rooms it is for, `actionbudget.works_a_task` (names a task or stands on a `task/` branch, reviews nothing). The loop ran `nudge_budget` only for rooms supervised under a room key,
  so a task room a Telegram topic watched (2e79ccc0, ae9e1bc3) was never stamped, told its budget or cut by it; it now runs for those too. Records from before: `rig/action-stamp-backfill` on CT 109
  (`ssh root@192.168.1.152 "pct exec 109 -- env PYTHONPATH=/usr/local/lib/free-llm python3 - [--apply]" < rig/action-stamp-backfill`): task rooms of the last `ACTION_BUDGET_DAYS` days with no
  stamp, counted from `<conversations>/<cid>/events` by the same rule; dry run by default, `--apply` writes through `records.update_goal` (light) only onto a record with no stamp; it prints the budget the
  stamps give. A room whose conversation is gone keeps no stamp (nothing to count).
- A room that edits without running its check is nudged at the stretch merged rooms needed (2026-10-25; replaces `nudge_missing_tests`, which was PHP-only, fired after two edits and spoke once).
  The rules that already decided "when is a room nudged" were read first and none is repeated: the budget rungs (`BUDGET_RUNGS`, liveness), `testloop` (`REPEAT_TEST_AT`, the same test again with
  nothing changed), the commit guard and `NUDGE_LIMIT` (stall rungs), the one door `room.inject` (one message per cool-down, a nudge it refuses is tried again next cycle) and the finished-turn
  cascade; this one asks a different question - how long an editing room goes on without a check. A STRETCH is the actions since the room's last check (`testruns.ran_a_check`: a test tool, `run_e2e`,
  any `serverkit*` tool) once a file was edited in it (`testruns.is_edit`). `supervise.nudges.nudge_test_stretch` runs beside `nudge_budget` for the same rooms (while the room runs), advances the
  stretch from the fresh events (`common.teststretch.advance`, kept in the stage) and stamps the longest one on the goal record as `test_stretch`. The limit N is never written:
  `handover.stretch_limit()` = the `ACTION_BUDGET_PERCENT`-th rank of that stamp over the merged, not heir-assisted rooms of the last `ACTION_BUDGET_DAYS` days (`actionbudget.samples(key=)` /
  `budget`, no floor, no margin), the step limit while fewer than `ACTION_BUDGET_MIN_ROOMS` rooms say it - the same settings, no new knob. A room whose stretch reaches N is told once, naming the
  test tool of its own check (`prompts.check_tools(check.declared_check)`; "the DONE WHEN calls" when the check names none), and again only after another N. Records from before:
  `rig/action-stamp-backfill` also stamps `test_stretch` (onto a record that has none) and prints the limit it gives.
  Why: 2026-10-24, CT 109, 30 days of task rooms: the longest run of actions after an edit with no test-tool call was p50 8 / p90 43 for 44 merged rooms and p50 46 / p90 252 for 46 failed ones
  (10 of them with no test-tool call at all). Watch: after 14 days with the stamp, the failed rooms' stretch p50 against the 46 above (read from `test_stretch` of failed goal records).
- Rule: a dispatch that continues a branch which already holds commits briefs the room on that first, right after WORKDIR (`handover_note.branch_holds`: the branch state sentence, the newest commits, at most 8 changed files,
  the open findings of the earlier room, what is left), and its PLAN and STEPS are introduced as those of the whole task, part of which the branch already has. The branch state sentence has one owner
  (`handover_note.branch_state`, also the heir's); the commits and files come from `basebranch.branch_work`; a finding is cut at a word (`cut_words`). A fresh branch's brief is byte for byte what it was (the prefix a room caches).
- Why: room 3059ae98 continued a branch with three commits, read the brief of an empty one with the review at its very end, and ran 281 actions with no edit.

### A run that mostly did not load, a check judged on the task's base, a conflict nobody has in hand (2026-10-24)
- Rule: the excerpt of a red run keeps WHY a test file did not load - the line the runner prints under `FAIL <file> [ <file> ]` (`Error: Failed to resolve import ...`), up to 3 distinct
  reasons, inside the 12-line cap (`actions.result.excerpt`). A run where no test failed and more than half of the runner's test files did not load (`result.load_storm`, from its own
  `Test Files ... (N)` count) is measured ONCE more by the gate before the room is told it is red (`gate.tests._suite_run`); the second answer counts, never a third. Base runs (`onbase`) are not
  re-run (the dispatcher's 420 s tick).
- Why: 46942525 and 3d026c6b (vue-block-builder) were red with "285 passed · 65/66 test files failed to load" and only FAIL lines kept; the same tree passed under proj-test. The cause was not
  found (the output was not kept); two shared-state hazards were: vbb's `pretest:vue2` rebuilds the sibling `vue-edit-form-inputs/dist` (emptyOutDir) in the SHARED canonical tree every run
  reads, and a room tree's `node_modules` seeded from the slotenv cache carries `/work/...` absolute links baked by a proj-test install (dangling under sk-run).
- Rule: a node_modules cache entry (`/var/lib/rig-cache/node_modules`, slotenv `dep_cache_commit` / `dep_cache_get`, `COPIED_KINDS`) never holds an ABSOLUTE symlink: it is copied
  into trees mounted elsewhere. The commit refuses such a tree (`not cached: <link> -> <target> is an absolute link`; proj-test prints it, sk-run's nm-put drops it), and a get treats
  an older entry with one as a miss and removes it. Relative links stay (workspaces, siblings: they follow the tree); a composer vendor is mounted where it was installed and is not
  checked. An entry the commit checked says so in its marker's 4th line (`no-absolute-links`), so only entries from before are walked on a get. A project whose install writes
  absolute links is therefore never cached: fix the project's script (vue-block-builder's `setup-dual-vue.mjs`), not the cache.
- Rule: whether a task's check names a test that already exists is read on the commit the task's newest room was cut from (`parked.dispatch_base`, `onbase.dispatch_verdict(base=)`), not on
  today's checkout. A `check_green_on_base` park holds no room being continued (heir, fix round) and no task whose room's own review approved a live branch (`parked.approved_room`).
- Why: 47b80640 was cut from 03bef1f6 without `history-state.spec.ts`; an outside commit landed a spec of that path, the dispatcher ran it green on master and parked the task; the park refused
  the room's heir (`task_parked: held`) and showed its reviewed fix as given up.
- Rule: a merge conflict recorded by the merge (`conflicts[project]`) that nobody has in hand (`cause.conflict_in_hand`: a resolver with its `rcid`, or a proposed patch) is a red-gate `base`
  reason (`cause.open_merge_conflicts`): the room gets the reconcile round, bounded by the `check` budget and the same-failure block. A resolver that did not start leaves the entry
  `unstarted`, never `pending`.
- Why: 2e79ccc0 (overruled, approved) conflicted with the base; the resolver did not start ("a reviewer without a tree of its own"), the entry stayed `pending` and every merge press said
  "the resolver is still working" for nobody.
- Rule: a reconcile round never asks the room for a merge: `deny-git-writes` refuses `git merge`, and editing the room's own side leaves the three-way conflict (`git merge-tree`
  still conflicts; 1270df07 got the round four times on 2026-10-24 and the conflict stayed). The RIG starts the merge before the round (`gate.refresh.reconcile_branch`: `git merge
  --no-commit --no-ff <base head>` in the room's own tree, only when the room is idle; a dirty tree is committed first, a clean base is merged and committed by the rig), the round
  (`redgate.red_gate_note` `base`, `fixround.review_fix_note` conflict item) names the files with markers, and a round whose merge could not be started waits (`busy`, `dirty`, `failed`,
  `skipped`) - it is never sent with the old "merge the base" order. The round stays in the room (no clean-round heir: an open merge lives in this tree). The rig's commit of the room's work
  (`git.git_commit_task`) makes the merge commit only when no `<<<<<<<`/`>>>>>>>` line is left in the conflicted files (`git.merge_state`); else it makes no commit and the gate finds the
  conflict again. Measured on a real two-branch repository: after the round `git merge-tree` is clean.
- Rule: a conflict resolver (`role=resolver`) is `reviewer=True` for admission only (no task, no place) and is handed no directory: its tree is the server's native tree, cut from the base
  (`dispatch.start_conversation`, `native_tree`), where `prepare_conflict_tree` squash-merges the branch before its brief. The "a reviewer without a tree of its own" guard is about a directory
  handed from above and does not apply to it; a resolver with no native tree (`NATIVE_WORKTREE` off) is still refused.
- Why: the guard refused every resolver (it passed no directory and the guard counted `reviewer=True`), so the entry stayed `unstarted` and the room's round was the only way out - an impossible one.
### A stage that burns rooms is cut once more, not reopened, and not handed to the owner (owner, 2026-10-24)
- Rule: a stage whose rooms burned is cut into smaller stages by the rig, each with its own check, like a whole task whose ladder ended - never another room
  on the same brief and not the owner's card. Burned means its ladder ended (every rung rejected, out of steps on the last rung, no money for the one
  last-chance attempt), the action budget ended a room (`handover.end_over_action_budget`), two rooms failed the same way (`parked.should_park`: the same
  red line on the same head, the same review blocker, the heir cap - `ladder_state.by: repeat`), or the rooms' evidence says so (`attempts.decide_attempts`:
  the same finding after the strong lane, or the backstop count of failed rooms, now `split` while the task can be cut). One answer to "split or park" at the
  end of a ladder: `ladder.end_rung` at the task's depth (`parked.stage_depth`: its files' `parent:` chain) refined by `parked.cut_state` (the file). The bound (2026-10-24; one cut since 2026-11-20, `lifecycle.cut_depth_max` - see the split rules after the review): 2 cuts - a task is cut, a stage
  once more, a stage of a stage (`<task>-sN-<slug>-sM-<slug>`) never: its end is the owner's card with the findings that repeated (`lanes.end_ladder`, park kind
  `ladder`). A stage the splitter cannot cut (`carried_from:` - the last stage of a stage-0 split -, `check_expect: runs`, `run_whole`, `AUTODISPATCH_SPLIT=off`)
  is the owner's too (`lanes.stage_not_cut`). The money rung waits for the last cut (owner, 2026-10-24, "спершу перерозбиття"): only a stage of a stage (`ladder.money_rung`) gets the one last-chance attempt; a stage that can still be cut is cut first, and an older ladder that holds `last-chance` for such a stage has it dropped by `next_step`.
- Every new stage carries what the burned rooms left: `handover_note.burned_sections` in its body (the burned branch by name, its newest commits and changed files
  from `basebranch.branch_work(head=<branch>)`, not merged - the stage starts from the base and may take from it - and the open findings of the newest rejected
  room); the splitter's prompt gets the same (`taskstate.ladder_split_extra` -> `split.run_split(burned=)`). A stage's sub-stages name it as `parent:`; it says
  `blocked_on: split into ...` and closes when they merge (`stageclose`, which repeats upward), and the stages after it wait on it as before.
- Clearing a park does not reopen a burned brief: every burn decision (`parked.ladder_end`, `attempt_decision`, the rejected count) counts the rooms since the
  owner last EDITED the brief (`parked.brief_since`, `editsig.owner_edit_at`; the brief hash leaves `cleared_on` out), never since a `cleared_on`. The owner's
  levers on a burned stage are an edit of the brief, "let the lead split again" (`resplit`), "run it whole", or "from scratch"; a `cleared_on` still lifts the
  other parks and the caps. A stored `ladder` park also lifts on an edit; a `ladder` park of a stage the rules now cut (parked before this) lifts by
  itself and the stage is cut.
- The findings a new room is briefed with are the same reading: `parked.carried_findings(..., since=parked.brief_since(...))` takes only rooms made since the brief
  last changed, at the room's brief (`panel.dispatching`), the planner's failure text (`dispatcher.scouting`) and the splitter's account (`taskstate.ladder_split_extra`). A
  stage the operator narrowed (pie-js-30-s3, 2026-10-21: briefed with the findings against its old, wider scope) is told none of the old scope's findings.
- Why: pie-js-30-s3 burned 8 rooms (~1400 calls) on one brief; its park was cleared and cost three more; the operator then cut s3 into s3-s5 by hand. 96ad2c31
  (efi-a11y-combobox-...-s2) was ended by the action budget at 322 of 258 and parked for the owner. 30 days of goal records (CT 109, 2026-09-29..10-24, 179
  records, 90 tasks, 156 task rooms): 12 tasks had two or more failed rooms (3 stages); they cost 43 rooms, 9932 successful calls; 13 of those rooms (2975 calls)
  were opened after the second failure; 2 of the 12 merged.
- Apply: nothing to migrate - a record that says `park` for a stage is read under the current rule. To watch it: the dispatcher log says `splitting <project>/<stage>
  before dispatch: its ladder ended: ...`; the new stage files are `<stage>-s<N>-<slug>.md`.

### Four answers that disagreed with themselves (operator triage of parked tasks, 2026-10-26)
- Rule: the round guard (`gate.rounds`, s1 and s2) counts a deleted or emptied test only when the BASE has that file (`worse_reasons` asks the round's own
  diff over the base, `current["deleted_tests"]`/`["emptied_tests"]`), and reads every diff with rename detection (`-M`): a test the branch itself added and
  later removed, and a `git mv` of a spec, are not deletions. Why: room 38d600cf (vbb-tests-schema-roundtrip-fixtures) was reset twice to round 1 for removing
  the stray `roundtrip.spec.ts` fixture it had added and its reviewer asked it to remove.
- Rule: "з нуля" (`dispatch_task(from_scratch=True)`) means the base: the reset branch is continued as it is, never a `refs/rig/best` checkpoint of the
  abandoned head (`redispatch_base` is not asked). It lifts what the owner's "clear" lifts (one `cleared_on`, `dispatching.clear_task`, the same write as
  "start anyway") and the room is the owner's own start (`owner_started`), which the parked-rooms sweep leaves running. Why: f9ace640 (pie-js-30-s4) started
  from 7da63aad's checkpoint 7b9f8b7 after the owner's scratch, and the red_gate_same park the dispatch had skipped paused it after 7 calls.
- Rule: a piece of work that waits for the owner - a stage-0 branch carried to the last stage, a green, approved, unmerged branch (`ready_unmerged`) - outranks
  every park and cap in `parked.owner_hold_detail`: a counted failure does not undo a branch that works. It still holds every new room. Why:
  vbb-ux-delete-confirm-to-undo-toast showed as given up (the `attempts` cap) while room cbb5cab3 was green, approved and mergeable.
- Rule: the queue's door (`taskready.check_ready`) and the splitter's stage validator (`split.validate_plan`) refuse a `check:` that runs only test files
  already in the tree unless `check_expect: red` says the test fails on the base now (`measure.existing_on_base`, the static half of the dispatcher's
  `check_green_on_base`, which stays as the backstop); the door also refuses a `check:` test file the project's runner never collects
  (`collected.collected_by_runner`, which now follows a vitest config that re-exports another and its `root:`). Why: 3 of 11 parked owner cards on
  2026-10-26 (33-89 h) were checks on an existing test; two efi tasks named `tests/vitest/<id>.spec.ts`, outside the runner's `unit/**`.

### The owner's fix lands on the card's attempt, a room the rig ended frees its place, a room can untrack a file (owner report, 2026-10-27)
- Rule: a task has ONE current attempt, `attemptrank.pick_recommended_attempt` (`rigcore.common.attemptrank`; the panel's cards, the state model's holder and the dispatcher's branch choice all rank by it; served to the bridge by `/api/tasks`, to the inbox by
  `dash_tables`): after the dead ones, an attempt a newer one REPLACED is out (`replaced_by_newer`: an attempt that is not dead began - the
  goal record's `created`, never the file's mtime - after the older one last worked - the canvas's `updated`, else its start - and the older
  one is neither mergeable nor green); then the old ranking. The
  fix sweep (`admission.fix_round_startable`), the owner's fix (`decide.card_fix`) and a fix note waiting in the mailbox (`take_reviews`) ask
  the same `admission.not_current_attempt`. `records.latest_attempt` stays the "newest open record" reading for re-gating and re-identifying a
  branch's continuation (it answers which record continues a branch, not which attempt the card names).
- Rule: the owner's "fix" acts on the card's room or refuses with the reason (not the current attempt - which one is; done on the base; no
  branch). Accepted findings go as a note marked `owner`, and the mailbox pass wakes the room with a person's authority
  (`may_resume(operator=True)`: a park or an operator stop does not hold the owner's own act; the park stays for the rig's own rooms and the
  answer says so). The door says `done` only when that same gate lets the room resume now, else `queued` with the reason; a note for an attempt
  that is not the current one is moved to `reviews/failed/` and the card says so.
- Rule: a process with no projects tree (the bridge's container and goal-watch: `/workspace` is the canvas's) reads a task file through the
  canvas shell (`hooks.set_task_file_reader(admission.task_file_remote)`, registered in `loop.main` and goal-watch, never at import);
  `parked.cut_state` answers `unknown` when even that fails - never "no file".
- Rule: a silent room the rig ended on purpose holds nothing once that ending finished (`places.ended_by_rig`: `ceiling_cut`, `ladder_state`
  rung split or park, `told`); an ending whose stop came late (`_end_over_ceiling` saw it running) is finished on the room's next poll
  (`handover.finish_end` from `maybe_auto_handover`, without a second pause): work committed, claims freed, the end told.
- Rule: the rig's commit (`git.git_commit_task`) takes out of the index every tracked file the branch's own `.gitignore` newly ignores
  (`git.untrack_newly_ignored_cmd`: the matching rule is a line the branch's merge-base with the base does not have; at most `UNTRACK_MAX`;
  the files stay on disk). A room still cannot write git; `deny-git-writes` answers `git rm --cached` with "add it to .gitignore".
- Why: the owner's fix on 859ef521 answered "done" and then waited behind a `stage_not_cut` park the bridge made because it read "no file"
  under `/workspace`, while the fix sweep skipped it for 10 h as "not the recommended attempt" (the panel recommended b2ed8f46, approved and
  red, which 859ef521 had been cut from); 689747e6, cut by the action budget at 262 actions, stopped 16 min after the 3 s the ending waited,
  and held a pie-js place and its claims; 0e114731 ended `blocked` because `git rm --cached` is a git write.
- Check: `rig/slot-test <slot> tests/test_owner_fix_lands_2026_10_27.py`. Task files: `docs/TASKS/done/rig-bridge-2026-10-27-*`.

### A card names the task's current attempt and never offers what the door refuses (owner report, 2026-10-31)
- Rule: every card and page that names "the room of a task" reads ONE answer, `taskrows.current_attempts` (`tasks()`'s fold, `attemptrank`: the list
  `/api/tasks` serves the decide door), and compares with ONE function, `attemptrank.is_current` (the door's `admission.not_current_attempt` too).
  `dash_tables` puts the current attempt on the task row, else NO room - never another attempt's; the room that worked last stands in only when
  nothing names a current attempt. The task page opens on the current attempt (`taskpage.default_room`).
- Rule (owner decision 2026-10-31, narrowing the 2026-10-27 "a room whose task moved on speaks for nothing"): the task's CURRENT attempt speaks for
  its task even when the rig parked it for the owner (`places.speaks_for_task(current=True)`, `places.parked_for_owner`: a "parked ..." stop); the card
  names it and offers what its doors accept ("continue" through the resume door's own `room_run_check`, the fix). A superseded or older room, and
  an attempt the owner abandoned ("abandoned ..."), still speak for nothing. The state model agrees: `roles._eligible` lets a parked attempt be the
  holder by rank (rule d; rule c still never counts it as working), and it holds no place (`places.stale`).
- Rule: an action whose door acts on the current attempt only (`inbox.CURRENT_ONLY`: the fix) is not offered on a card whose room is another attempt
  (`states.task_room`'s real reasons: a newer room asking or waiting for a yes, a ready branch, a newer room that failed - their own doors take any
  attempt), and is off on a task page about another attempt (`not_current`, the title names the current one).
- Rule: a helper - a conflict resolver (`conflict_of`), a reviewer (`review_of`, from the `reviewof` tag for a room with no record) - is never a
  task's current attempt (`taskrows.fold_task_attempts`). The door refuses only on a fresh reading (`decide.fix_door_attempts`: the 120 s cache, then
  `sweeps.recommended_attempt_cids_fresh` before a refusal).
- Why: the owner's fix was refused 8 times since 10-28 ("not the current attempt"): the row named predecessor 58150580 while the current attempt
  was its parked heir 5b803737 (vbb-dx-...-s1), `/api/tasks` named resolver 5c87b1aa over attempt 0061c36f (vbb-api-emits-...-s2), and the door's
  reading could be 120 s older than the card. Check: `rig/slot-test <slot> tests/test_card_names_the_current_attempt_2026_10_31.py`.

### A paused holder past the hold holds no place; a fix round may add a test; the operator's hand split (2026-10-27)
- Rule: whether a room holds its project's place and file claims is ONE answer, `places.holds_place` (working: yes; silent - paused, idle, stuck - only
  until `places.released`: `places.stale` lets it go, i.e. handed over, ended by the rig, or silent past `HOLD_SILENT_MIN`, env
  `AUTODISPATCH_PAUSED_HOLD_H`, 6 h; an heir 1 h; never while a rig step is in flight; an unreadable age holds). The dispatcher
  (`room_still_holds`), the state model (`roles.holds_a_place`: a released holder stays the task's holder and holds no place) and the pages' room
  rows (`released`) read it, and such a task reads `queued` / `released` - the next room continues its branch, nothing is asked of the owner. The
  6 h is not a settings-registry knob: `places.stale` is pure and read on three hosts; the env stays its one owner (waits registry H01).
- Why: CT 109, rig-state build 21955: 15 open tasks were held by `current` attempts paused 30-100 h (e953d752 39 h, 19a8e666 101 h); the model gave
  every current attempt a place while the dispatcher had let them go after 6 h, and step 8 (the dispatcher reads `holds_place`) would have kept
  them for good. The design's step 12 keeps `HOLD_SILENT_MIN` (it IS this rule now).
- Rule: the round guard (`gate.rounds.worse_reasons`) never counts a test file the round CREATED as "outside the task" (`parse_diff`
  `added_tests`); an edited or new source file outside the scope still is. Why: room 2c5428a0's round 2 (beca221) added the unit and e2e tests
  its review asked for, ran green (1211 unit, 50 e2e) and was reset to round 0 for `packages/element/e2e/panel-zoom.spec.ts`.
- Rule: a room is reset once per (room, set of reasons) (`rounds.reset_once`, default on, 2026-11-03). `round_regression_check` compares the normalised reasons
  (`rounds.reason_key`: counts dropped, files sorted) with the room's `round_regressions`; a repeat is not reset - the head and its snapshot stand, one log
  line `rounds: ... not reset again` says so, and the reasons go into `round_guard` of the goal record, which `review.brief.guard_block` puts into the next
  reviewer's brief (agent and static). Off: every worse head is reset. Why: 80 of 192 resets in 14 days repeated the same one (room 1d29941e: 10 times in 11 h
  for its own notes file); `SIDE_CAP` bounds only the message, never the reset.
- Rule: the round guard judges the branch's OWN changes (`rounds.scope_own_over_base`, default on, 2026-11-03): outside = the changes of the branch over the base at
  the head (`current["files"]`, the three-dot diff `scan_branch` already takes) minus the best round's files and the task's named paths, never the two-dot
  `best..head` diff (what a base merge brought in is not the room's). `rounds.never_scope`: `docs/TASKS/`, `docs/plans/` and hygiene's generated/junk set
  (`path_is_generated`, `HYGIENE_JUNK_DEFAULT`: `node_modules`, `dist`, `examples/*.js`, `.freellm/obs/`, test-runner artefacts) are never scope - hygiene owns
  them. Failing and deleted test reasons are unchanged. Off: the two-dot diff and the room's own task/plan file (`own_doc`) only. Why: 105 of 192 resets were for
  such files; 1270df07 was reset 10 times for the rig's own refresh merge, 1d29941e for a `room-notes-s3.md` notes file.
- The operator's hand split goes through the splitter's own door: `rig/operator-split` on CT 109 (`python3 - <project> <task> <plan.json>
  [--write] [--branch <b>]`, the script on stdin, the plan a file on CT 109 in `split.SCHEMA`'s shape plus an optional `note`) runs
  `split.run_split` with the plan instead of the lead lane: `validate_plan` judges it, `render_stage` writes the stages with the burned rooms'
  sections, the parent gets `blocked_on: split into ...`, `commit_files` commits (dry run first, always). `rig/operator-task-edit` edits task
  files through the same commit door (`--rig` for a stage the operator just wrote; without it the edit reads as the owner's and starts the
  task's ladder afresh). Use them when the lead lane times out or its plans are refused (15 `split_person` parks on 2026-10-27).
- Check: `rig/slot-test <slot> tests/test_stale_holder_releases_its_place_2026_10_27.py tests/test_round_guard_a_new_test_is_in_scope_2026_10_27.py`.


### A stage check observes behaviour, never source text (2026-10-31)
- Rule: a task's or stage's check observes the product (a DOM, a pixel, a return value, a file that exists or is gone). It never reads
  another source or test file as text and asserts identifiers in it.
- Why: pie-js-25 and pie-js-29 left two specs green forever that tested other specs' text, and a room repeated the pattern in
  plugin-locales s3 (operator triage 2026-10-31).
- Apply: the task-writing skill and the review packet reject a source-text assertion; a reviewer names it as a finding.
### The splitter works without the owner (2026-10-31)
- Measured (CT 109 journal 2026-10-27..31, gateway spend log on 104): 42 splitter calls - 19 split, 19 "the lead lane did not answer", 4
  refused by the rules for their form; each failure was an owner `split` card. Causes: (1) the head of `lead` (kimi-k3.1-pro, opencode-go)
  answered EVERY call that carried `temperature: 0` with HTTP 400 "invalid temperature: only 1 is allowed for this model" (0.5 s; 129 requests
  on 2026-10-27 alone; the row's `drop_params: true` does not drop it), so every split, scout and lead review fell to the free fallbacks;
  (2) those are reasoning models that often spend the whole `max_tokens` thinking (minimax-m3.1-flash: 86 of 162 split answers at the 12000
  cap, 60-70 s each; Qwen3.8-27B 22 of 29, 200-290 s), and an empty answer cut by the limit was asked again twice on the same lane;
  (3) 11 of the 16 timeouts had one link that hung for its row's whole 300 s (step-5-preview, glm-5.3-flash, gemini-3.8-flash) while the
  split's own deadline (`SPLIT_DEADLINE_S`) was 300 s: the gateway moved to the next link as the splitter hung up, and that answer was paid
  and thrown away. With the head answering, kimi-k3.1-pro returns a 1.2-2.4 k-token plan in 59-95 s (probe on two real split prompts).
- Rule: the rig's single completions (`split.gateway_complete`: splitter, scout, plan; `gateway.gateway_chat_completion`: review-static,
  arbiter, lead review) send NO `temperature`. Each attempt asks the gateway for a per-link timeout of half its wait (`split.link_timeout`,
  the request's `timeout`, which the router takes over the row's and the chain clock still caps; at least `MIN_LINK_S` 60 s), so a hung
  link leaves time for the next one inside the split's 300 s. An empty answer with `finish_reason: length` is returned at once as a
  cut-off answer (`Answer.finish`): the splitter asks for a shorter plan, then the other lane; the planner asks once shorter.
- Rule: "one stage is not a split" no longer asks a person. A valid one-stage plan where two were asked for: a task whose ladder ENDED (the
  dispatcher passes `ended`, the panel's resplit door passes it for a stage) and whose id may still be cut gets that one stage as its next
  brief (`<task>-sN-...-s1-<slug>`, the burned rooms' sections in it, a fresh ladder - not the burned brief again); any other task gets
  `run_whole: <date> by the splitter (its plan was one stage)` - what the card's `whole` door writes - loses a person mark of ours, and is
  dispatched as it is (status `whole`). A stage of a stage is never cut again: it runs whole.
- Rule: form refusals are mended by rule in `split.repair_plan`/`_repair_stage` before the model is asked again, one rule per question:
  steps too many or too long -> `split.normal_steps` merges consecutive steps into at most 6 lines and cuts a line at a word (at most
  `MAX_STEP_CHARS` 240), the plan's own steps kept whole in the stage file under `## Steps in full (as planned)`; a check the runner cannot
  read -> `split.runnable_check` drops a redirect (`2>&1`, `>/dev/null`), an output trimmer piped after a step (`| tail`, `| head`, `| cat`),
  reads `;` as `&&`, and turns `[!] grep -q[EFi] <text> <file>` into a NEW vitest spec beside the stage's code that reads the file and
  expects the same (a first step writes it), only where vitest runs and the stage has room for a third file; a basic grep with `\|` or `+`,
  a pipe into anything else, or `||` is not a rule's call. What is still refused is the rig's wait (`refused`, `lifecycle.who_fixes`); with the switch
  off it names what a person decides (`split.person_decides`: "a person decides: ..." in the `blocked_on` mark and the card).
- The waiting `split` cards are re-attempted through their own door, never by hand-editing the file: the card's `resplit` button
  (Ukrainian label on the page), or `POST /api/dash/task {"action": "split", "project": ..., "task": ...}` - the panel unmarks the person
  mark and runs `rigcore.panel.taskfile.resplit` with the installed splitter; `GET /api/dash/task-job` says how it went.
- Check: `rig/slot-test <slot> tests/test_splitter_works_without_the_owner_2026_10_31.py tests/test_task_split.py tests/test_split_mends_plan_faults.py`.
  Task: `docs/TASKS/done/rig-dispatch-2026-10-27-the-lead-splitter-ends-most-splits-with-a-person.md`.

## 8. Shadow modes and pending switches (the register)

A change that could hurt runs in shadow first: it measures and records what it would do, and changes nothing. This register is the one list of
what runs in shadow now, since when, what it records, and the rule that switches it. Every new shadow (a setting with a `shadow` option, a policy
`*_shadow` key, a manual compare tool) adds its row here in the commit that adds it; switching it moves the row to "Switched" with the date and the
evidence. `tests/test_shadow_register_2026_10_27.py` refuses a settings-registry entry whose options include `shadow` and that has no row here, and a policy key whose reader has a shadow state (a `shadow | apply` word list like `room_start`'s, a `*_MODES` list holding `shadow` like `outcome_rank`'s, a backticked `*_shadow` key like `measured_rating_shadow`) that has none; a removed or switched one keeps its row under "Switched".
A date in "decide" is the operator's to keep: on that day read the evidence and switch, extend with a reason, or remove the shadow.

| name | where it is set | mode now | since | records | how to read it | switch when | decide |
|---|---|---|---|---|---|---|---|
| `consumer_checks` | settings registry | `shadow` | 2026-10-26 | a library merge's consumer suites, on the goal record (`consumer_checks`) | goal records; the merge card | a clean week: no consumer red the hold would have wrongly blocked, and no `unverified` the mechanism makes (`on` holds an unverified too) | 2026-11-27 (moved from 2026-11-17 in the owner's review of 2026-11-20). Blockers found: `kontrl unit` exits 1 with "no test named", an `unverified` case the mechanism makes itself (`on` holds an unverified too), and a package-lock mismatch (a neighbour's `nodedeps_<name>` volume against its `package-lock.json`). Switch to `on` only when neither shows in the records of the week. The 2026-11-17 note: 2026-11-17: the fix shipped on 2026-11-10 (installed 98b1b847, rules 3). An unreadable red is read on the base too, and an application's node run sees a library's `nodedeps_<name>` install where its checkout keeps none; vue-block-builder's stale canonical node_modules was re-installed. kontrl unit on the base is green (exit 0); the first two post-ship records of vue-edit-form-inputs (96eab1dc, 9a9e9e2a) are green on kontrl and vicus. Read the records of 11-10..11-17: switch to `on` if none is unverified by the mechanism and no red is red on the base (task rig-gate-2026-11-10-a-consumer-suite-red-with-no-readable-failure-is-read-on-the-base, done) |
| `load.governor` | settings registry | `on` (shadow only writes "would ...") | 2026-11-10 | every minute: pressure per host, the marks, held or not, the rooms it paused | `journalctl -u rig-load-governor` on serv1; `rig-load-governor status` in CT 109 | (on from the start, the owner asked for it) set `shadow` if a pause it makes is wrong | closed 2026-11-20: the owner's review read the episodes and the marks 25/15 are fine; no further date (it stays `on`; set `shadow` if a pause it makes is wrong) |
| `rig-state` | always on beside the pages | shadow of the one state model | 2026-10-22 | `shadow: N of M open tasks differ from the pages, S standing; T more say what the model said in the last 300 s`, `/var/lib/rig-state/shadow.jsonl` | `journalctl -u rig-state` on CT 109, lines with `shadow:` | 0 standing differences for a week; then the pages read `/api/state` only | 2026-11-28: the standing differences are read by field (7 days of `shadow.jsonl`: 45 keys, 469 rows). Two families. Room identity (~33 keys): state/next_actor/code agree, the model names its holder room and the page names none (27; the inbox card carries no room in a gaveup/queued/gate_failing/owner_park state) or the dash list names none while the inbox card agrees with the model (6), or a genuinely different room (1: the page's `states.task_room` names the failed recommended-or-newer room, the model's rule d wants an approved head - to settle in step 4). The page-names-none half is suspected to be the page's fallback standing in: while `state.json` is fresh (under 120 s) and `inputs_ok`, the page's final room pick is the model's holder itself (`common.stateholders`, `taskrows.current_attempts`), else the card's own pick - no input failure is logged in the 7-day journal, and the four sampled tasks re-read on 2026-11-28 all agree with every input ok. State words (~12 keys): the model's carried_by/waiting against the page's merge_refused/needs, 3 with next_actor. The shadow pass itself timed out 73 times in 7 days (a measurement gap, not a difference). The 2026-11-27 note: 2026-11-27 (moved from 2026-11-17 in the owner's review of 2026-11-20): the review still found 1-3 standing page differences, so the switch is not due. The 2026-11-17 note: 2026-11-17: since 2026-11-10 (installed 98b1b847) the pages take the task's room from the model's holder while the snapshot is fresh (`common.stateholders`, `taskrows.current_attempts`), and the shadow drops a page that matches a build of the last 300 s. The hour before: 10-14 differing, 9-11 standing; after: 0-3 differing, 0-2 standing (19:22-20:21 UTC), the room class 1 episode (a page built while the unit restarted). The rest is state/code words on the same room: classify them, and switch at 0 standing for the week (task rig-panel-2026-11-10-pages-name-a-superseded-room-where-the-state-model-names-the-live-one, done) |
| `rig-state dry plans` | `rigcore.state.producer` of the `rig-state` unit on CT 109; always on, no setting | shadow of the act phase: the plans `act.plan_acts` / `act.plan_closes` make (`close_task_file`, `resolve_card`, `regate`, `close_room`) are said, never run | 2026-10-22; compared with the live path since 2026-11-20 | `dry: would <kind> <key>` in the journal and `{plan, dry}` rows in `/var/lib/rig-state/shadow.jsonl`; each plan is followed in the next snapshots - `close_room` for 75 min (the live closer, `room-superseded-close.timer`, runs hourly, not on a cache; 2026-11-28: the shared 30-min window was shorter than that period and 465 of 1386 retained close_room disagreements had no sweep start in their window), every other kind for 30 min (the pages run on a cache) - and judged `agree` (the live path did the same act: the file closed, the room gone, the old card resolved, the regate measured), `disagree` (it did not) or `live_only` (the live path did an act nobody planned; `regate` leaves no trace, so it is never live-only): a `{cmp, kind, key, after_s}` row each in `shadow.jsonl`, a `close_room` row also carrying the plan's `rule` (done/superseded/orphan), a UTC day's count a row of `dry-summary.jsonl` whose line appends `(close_room by rule: ...)` when the day has close_room disagreements; `shadow.jsonl` keeps 14 days (`rigcore.state.compare`) | `rig-state --summary [--days N]` on CT 109; `journalctl -u rig-state`, lines `dry-compare` | agreement (agree over agree + disagree + live-only) of at least 99% on each of 7 days in a row with at least 50 comparisons in them, and every disagreement read and explained; then the act phase is built (step 7b: the pages stop doing these acts) | 2026-12-04 |
| `rig-taskstore shadow` | manual dry run, `rig-taskstore shadow <project>` | manual gate | task store design, step 3 | a scratch store against the base, commit by commit | its output | before the task store's cutover step | 2026-12-15: the store is built and INERT (the section "The task store": steps 1-4 done, no project is listed in `RIG_TASKS_STORE_PROJECTS`, nothing runs `replay` by itself, `cutover` and `rollback` refuse until step 9), so the dry run was measured once, on a copy of vue-edit-form-inputs on 2026-10-23 (40 store commits, 0 mismatches), and never initialised on a live project. On the date: run `rig-taskstore shadow <project>` on one real project, then give step 5 a date or retire the store |

Switched (kept for the record):

| name | switched | to | evidence |
|---|---|---|---|
| `measured_rating_shadow` | before 2026-10-27 | `false` (live) | providers.yaml on 104 |
| `review.patch_apply` | 2026-11-02 | removed: the per-project `project.review_fixes`, on by default (off = this shadow, per project; the per-round log `review_patch_log` stays) | 2026-10-31: 7 rounds carried a patch, 7 of 8 verdicts clean; 2026-11-02 (`rig/review-rounds-report --days 7`): clean 7, not_clean 3, no_patch 2, 8 patch rounds, 6 author rounds saved - under the 10-round bar, switched by the owner's decision of 2026-11-02. Measure on 2026-11-16: `rig/review-rounds-report --days 14` against the 2026-10-27 and 2026-11-02 tables (task rig-review-2026-11-02-a-project-applies-the-reviewers-own-fixes-by-default) |
| `tasks.queue_check` | 2026-11-03 | `on` (settings history: operator, shadow to on, 17:42Z; the register was not updated then) | 2026-11-04..11-10 the dispatcher journal holds 36,364 `not ready for the queue` hold lines, none for a task that was ready: the findings are real kinds (`files_missing`: improvement tasks that list their parent's task file, which the tree does not have; `check_not_collected`; `no_runner`; a check on a spec that already passes on the base). `task_check` of efi-validation-required-multilang-empty-improvements still says files_missing; efi-validation-comma-joined-rules-s1 held `no_runner` on 11-05..11-08 and is ready on 2026-11-10 (the runner arrived, the hold lifted by itself). Not every one of the 36k was read by hand |
| `outcome_rank` | 2026-11-10 | `apply` (policy, `gateway_store.update_policy` on 104, then `model-plan --verify` and `--apply --write`; a copy of the old file stays at /root/providers.yaml.bak-outcome-rank-20261110 on 104) | `model-plan --check` of 2026-11-10: the only `[outcome shadow]` line is plan lane, 1 route in the band with a better class and a lower rating (Qwen3.8-27B): the rating stands, so apply moves nothing there. Outcomes support the class: Qwen3.8-27B code 67 of 83 merged (clearly better), strong 28 of 39 (clearly better), first rounds 150 ok of 177; stepfun-ai/step-5-preview strong 11 of 27 (clearly worse than the rest, 60%); north-mini-code first rounds 18 of 38 (clearly worse). Lane heads before and after the switch are identical (agent lane heads and the room lanes); proxy restarted ok. Undo: remove the `outcome_rank:` line (or set `shadow`) in providers.yaml through `update_policy` |
| `litellm-health-test` | 2026-11-20 | removed (owner review of 2026-11-20): `litellm-health-test.service` and `litellm-health-test-record.timer` disabled and stopped on 104, their unit files, the tool and the test config deleted there, the repo files and the `rig-ship` rows deleted; `model-guard` / `model-health` stay as the liveness check | it failed its criteria before the decision date 2026-11-18 passed: wrong drops 3.9% of the checks (rule: under 1%), health calls 7.2% of Groq's allowance (rule: under 5%). Backups on 104: `/var/backups/litellm-health-test-removal-20261120/` (unit files, the tool, the test config, `var-lib.tgz` of `/var/lib/litellm-health-test`). Gateway on 104 before / after: litellm active / active, port 4001 listening / closed, `/v1/models` 252 / 252, a 1-token `code` call 200 / 200 |
| `identity-shadow` | 2026-11-20 | no longer a shadow: the identity cutover steps C6, C8c, C7/C10 and C11 are done and the tool stays on 104 (`/usr/local/bin/identity-shadow`, no timer) as a manual before / after run for any identity change | C6, C8c, C7/C10 and C11 DONE. C11: core 02e60b8, installed 98b1b847; the run of 2026-11-10 before and after is equal in every section, only the spend window and the registry hash moved. Remaining: R4/R5 (the panel's modelident, settled_free, cost_of). They need a core stamp of `identity.model_key` / `price_class` on the catalogue rows first (the panel host has no identity module). Run it before and after: `docs/TASKS/done/free-llm-2026-10-27-finish-the-identity-cutover-c6-to-c8c.md` |
| `room_start` Thompson (the policy block `room_start`, `thompson: shadow`, which is also its default) | 2026-11-20 | removed: the policy block `room_start: {mode: equal}` (written through `gateway_store.update_policy` on 104; a copy of the old file is `/root/providers.yaml.bak-room-start-20261120`). `thompson: off` is not a value (a word the policy reader does not know reads `shadow`); `mode: equal` is how rooms start as the owner chose on 2026-11-03, and `outcome` / `thompson` record a shadow pick only in their own mode. The core code (S6, `room_start.py`) stays, with `thompson` a valid mode; undo = delete the block | owner, 2026-11-20: no gain, 88% of its shadow picks were the pick `equal` made anyway. The gateway's own reader (`pool_limits.policy()`) says mode `equal`, picks by `equal`, on 104 right after the write; the last spend rows with a `rig_room_start` stamp before it (14:28 UTC and older) all say `thompson` and carry `shadow_model` |
| `STALE_SWEEP_DRY_RUN` (and `PAUSE_SWEEP_DRY_RUN`) | before 2026-10-26 | live: `0` in `rig.conf`, then removed on 2026-10-26 with the sweeps live by default; the registry rows `rooms.stale_sweep_live` / `rooms.pause_sweep_live` turn each back to "only list" | no row existed; `tests/test_ended_rooms_are_deleted_2026_10_26.py` holds that the knob is gone from the script and `rig.conf`. Listed here so a reader of the 2026-10-22 research table (H13) finds where it went |

Evidence read on 2026-10-31 (4 days after the register was made): `tasks.queue_check` 4 findings, all real (uncollected e2e/test paths, a
missing evidence file; one of the tasks ended as a gave-up card) - on 2026-11-03 unless a false one shows. `review.patch_apply` 7 rounds
carried a patch, 7 of 8 verdicts clean, 6 author rounds would have been saved - below the 10-round bar so far. `consumer_checks` 186 exempt,
82 red, 153 unverified - the reds are being classified (real catch vs red on the base already) before 2026-11-02.

Evidence read on 2026-11-10 (the owner: "time has come for some of them"): `tasks.queue_check` was already `on` since 2026-11-03; `outcome_rank` switched to `apply`; `consumer_checks` and `rig-state` extended to 2026-11-17 with their reasons (rows above); `identity-shadow` steps C6, C8c, C7/C10 marked done. `load.governor` (decide 2026-11-17), `rig-taskstore shadow` (with its cutover step) and `review.patch_apply` (measure 2026-11-16) are current and left.

Review of 2026-11-20 (the owner): `litellm-health-test` removed (criteria missed), `room_start` Thompson removed (no gain), `identity-shadow` and `STALE_SWEEP_DRY_RUN` moved to Switched, `load.governor` closed (marks 25/15 fine), `rig-state dry plans` added with a comparison against the live path (decision 2026-12-04), `consumer_checks` and `rig-state` moved to 2026-11-27 with the blockers found, `rig-taskstore shadow` dated 2026-12-15.

### A park tied to the task file is judged by the file's current hash, in every process (2026-11-01)
- Rule: a park of `parked.FILE_KINDS` (`split_person`, `check_green_on_base` of an owner's file; with `lifecycle.who_fixes` a `split_person` park and the green park of a rig-written file hold nothing) holds only while the task file is the version that was parked (`parked.task_sig`, the one check: the
  dispatcher, `admission.task_hold_detail`/`parked_hold` and so the room-stop sweep `review.parkhold` all read it through `owner_hold_detail`); a park for an older version is inert
  everywhere, with no second rule. The bridge's container has no projects tree (`/workspace` is the canvas's), so `task_sig` there asks the reader the process registered
  (`hooks.set_task_sig_reader` = `admission.task_sig_remote`, `sha1sum` through the canvas shell: the dispatcher's hash, not one computed from shell text). Before this the bridge got "" and
  kept the 10-28 park alive: four rooms opened for the edited pie-js s1 file were each paused "parked split_person" (2026-10-31, 21:16-22:04). A new process that reads parks without a tree must register the reader.

### Small rig fixes (owner-approved, 2026-11-04)

- Rule: the nightly vzdump job `rig-nightly` carries `--repeat-missed 1`, set by its own step of `rig/state-backup-hypervisor.py` (`pvesh set`, undo sets 0; the job predates the installer). A run missed while serv1 was down starts after boot. `rig-weekly` stays at `--repeat-missed 0` (not asked; a weekly gap is inside its stale limit). The live job changes only when the owner runs the installer.
- Rule: a due parent re-cut (`parked.recut_state`, once per brief, one per tick) is made by `picking.recut_pass` in the dispatcher pass BEFORE the pool is judged full and before any pick, for the eligible tasks and for those of a project whose seats are full (held `project_busy`/`project_busy_unsafe`, its tree not staged). A re-cut is one model call and takes no room seat or lane. The pick loop only skips a stage whose re-cut is due; the tick's one model call spent by the re-cut is handed on (`pick_with_lane_gate(called=)`), so a split or scout waits. Why: 2026-11-04, eight burned depth-2 stages waited behind components/pie-js 2/2.
- Rule: rig-ops `proposal_edit` and `proposal_decide` write the development line (branch model, 2026-11-19): a temp worktree on `origin/future`, one commit, pushed to `future`; when `future` held nothing unshipped (`origin/installed` was its tip and the local `installed` agrees) it is also recorded by `rig/rig-ship <sha> --yes` (the docs-only record step: `installed` moves, the main checkout and CT 109's checkout are refreshed), so `task_check` reads the edit at once; otherwise the answer says `recorded: false` and it goes live with the next ship (a task edit never ships someone else's work). A failed record returns the commit and the command that finishes it. Reads come from `origin/future`.
- Rule: rig-ops `room_action` takes the full cid or the 8-character prefix the views print: one resolver (`_room_row`, also `room`'s) turns a prefix into the one full cid before the post; an unknown prefix, or one that more than one room has, is refused with that reason (and `room` now refuses an ambiguous prefix too, where it took the first). A full cid goes unchanged. The panel's own answer, a refusal's body included, is returned as it gave it.

### A room's checkpoint commits are kept by a ref (`rigcore.common.checkpointref`, 2026-11-04)
- Rule: every checkpoint head the rig records (`git.checkpoint_commit`) and every head the round guard resets away from (`gate.rounds.round_regression_check`) is kept as
  `refs/rig/checkpoint/<full room id>/<n>` (n counts from 1, the same commit is never kept twice), so `git gc` cannot drop it. `handover_note.burned_sections` names the newest such head the
  burned room's branch does not hold (`checkpointref.off_branch`, read in `dispatcher.taskstate.ladder_split_extra`), and the stage cut from it can `git show` it. Removal: `checkpointref.drop_checkpoints` runs
  once the merge has archived the branch head as `refs/rig/merged/<task>/<cid8>` (`merge.finish.git_finish_branch`, `merge.conflicts.apply_conflict_patch`); a room whose task is never merged
  keeps its refs on purpose. Why: 2026-10-27, three goal records named heads no ref contained (pie-js export-scale: a whole implementation); `refs/rig/best/<cid>` pointed at the plan-only commit.

### The door refuses a check the dispatcher cannot run (`taskready` `check_unmeasurable`, 2026-11-05)
- Rule: `taskready.check_findings` asks `measure.unmeasurable` (the dispatcher's own rule, `onbase.dispatch_verdict`) of the `check:` and refuses what it answers (`no_runner`, `verb_refused`), with the dispatcher's sentence (`measure.unmeasurable_text`); only `runner_absent` (the checkout lacks the runner) stays the dispatcher's. A check is a command the runner maps (a vitest/playwright spec, an npm script), never a `grep -q a && grep -q b` chain; a component runs no mobile Playwright project (an 8 MP fixture at dpr 2.625 became a 55 MP canvas and killed WSL), so a mobile-only check is written as a desktop spec that emulates the phone itself with a capped fixture. Why: two pie-js tasks (ADR own-engine, mobile memory budget) passed the door and were held `no_runner` by the dispatcher for a day, and the spike task behind them waited.

### A stage's paths exist, and its tests sit where the runner collects them (`taskready.path_findings`, 2026-11-04)
- Rule: the readiness check (`rigcore.common.taskready`, the one door) refuses a `files:` path the tree does not have unless `new_files:` declares it (`files_missing`; an absent test file is a new one and is
  judged for where it sits instead), a test file the check runs or `new_files:` lists that the runner does not collect (`check_not_collected`; an e2e spec outside every Playwright `testDir` is one:
  `collected.e2e_why`, a spec run by Playwright is judged by its testDir and never by the unit runner's include), and a `files:` path into another repository (`other_repo`). The splitter's `split.validate_plan`
  asks the same `taskready.path_findings` for each stage before it is written - there is no second copy of the rule - and writes `new_files:` into every stage file (and the carried stage-0 files), so the door
  does not refuse what the splitter cut. The planner is given `git ls-files` of the directories the task names and of each Playwright testDir (`split.listing_for`). Why: pie-js dark-theme s2 burned 263 actions on
  two absent files; the multi-page s8 stages passed the door with a spec under a `test/e2e` the runner never reads.
- Rule: a splitter refusal of this kind is mended and re-cut, never sent to a person for form (task-lifecycle plan D2, efficiency plan step 2): `split._repair_stage` replaces an absent `files` path by the one file the
  tree holds under that name, and renames a new e2e spec into the testDir (`collected.rename_to_collected`); a refusal left after the mends and the redos is `refused`, the rig's wait for its next version (`lifecycle.who_fixes`, "Who fixes a hold"); only with the switch off is it the old `a person decides` line.
- Rule: the splitter asks the door's WHOLE rule set of each stage as `render_stage` will write it - `split.stage_door_findings` is one `taskready.check_ready` call (paths, collected specs, a check green on the base, scratch, other repo, host path, consumer's suite), and `validate_plan` keeps no separate path or on-base call. The stage-0 carry exemption (`known_specs`) is the spec's own path for the path and collection rules, never any file of the same name in another directory. Why: efficiency plan step 2; replay of the 36 "proved nothing" stages of 2026-10-26..11-04: 34 refused by `validate_plan`, 2 pass (both declare their spec in `new_files`).
- Rule: a ship whose range changes `core.pin`, `core/litellm/workstation-key` or `core/litellm/lane_roles.py` refreshes the gateway's client keys itself (record step `client_keys`, `client_keys_step`, 2026-11-20; incident: after the 3468fed pin ship `workstation`, `pc` and `devtools-opencode` kept 54 models and OpenCode got 403 on `code-free`). On 104 it runs `workstation-key --name <alias> --refresh` for `workstation` and every key whose `metadata.why` is the one `workstation-key` writes (one per machine, `devtools-opencode`, the paid client key), puts back the rpm / budget / window the key held before (`--refresh` rewrites 60 / 2 USD / 30d), prints each key's model count before and after, and VERIFIES with a short-lived probe key that the `-free` lanes are in `/v1/models` (no key printed, the probe deleted). A problem is a `WARN` in the record, never a failed or rolled-back ship; off with `--no-key-refresh` or `RIG_SHIP_KEY_REFRESH=0`. Skipped when none of those three files changed. Tests: `tests/test_rig_ship_client_keys_refresh.py`.
- Rule: the rig reads the gateway's spend log through ONE library, core `lib/spend_window.py` (installed as /usr/local/lib/free-llm/spend_window.py on 104 and 109), never by paging `/spend/logs/v2` (that route reads the wide row: 914 MB for a few columns). Source order: the database where it is readable (104), else the narrow route `POST /spend-window` that rig-api serves on 104 (same `X-Rig-Api-Token`, LAN only; `spend_window.serve`), else `/spend/logs/v2`. CT 109 reaches the route through `/etc/free-llm/spend-window.url` (0644, `http://<RIG_API_ADDR or the LITELLM_URL host>:<RIG_API_PORT, 4010>/spend-window`) and `/etc/free-llm/spend-window.token` (a copy of 104's /etc/litellm/rig-api-token, root:root 0600: any other mode and the library ignores it); `rig-ship` makes both files equal to 104's on every ship (record step `spend_window`), never by hand. `room-failures` and `model-outcomes` read through it (model-outcomes in one read for every room; its own spend cache is gone); `rigcore.review.independence` stays on `/spend/logs/v2` because the bridge container mounts /usr/local/lib/free-llm but not /etc/free-llm. Look at the files by mode and length only, never print the token.
- Rule: `validate` never turns a config-scope error into a room error: TS6059 (not under `rootDir`) and TS6307 (not in the file list) on a file no tsconfig covers (an e2e spec next to a `src`-only tsconfig) are dropped by `sk-validate-ts.cjs`, which also ignores `rootDir` (nothing is emitted); real type errors in the file still make it red. Why: pie-js room 0d437352 - every new e2e spec was refused for the tsconfig, not for its code.
- Rule: the merge gate says "рев'ю просило правки (кіл: N)" only when the last counted verdict is `changes`, and N counts the rounds that answered `changes` (`policy.review_changes_rounds`); an `ok` whose approval was dropped (branch moved), a void or a weak round is never a request for changes - the gate then says the approval is not current and a new review is needed (ca63944d, 2026-11-05).
- Rule: the commit the rig makes of a reviewer's patch is checked before it stays (`review.patchguard`, `patchapply.guard_commit`): a duplicate attribute on one template tag the reviewed head did not have, or a `validate_code` FAIL on the touched files that the base does not have, takes the commit back (branch reset to the reviewed head, only if it still stands on the rig's commit), logs it (`review_patch_log` state `dropped`), notes it on the card and leaves the findings unapplied for the author; a silent checker or an unreadable file keeps the patch (a44acf35, 020ac136: `:aria-hidden` twice and `v-show="open || true"`).
- Rule: `sk-validate.py` calls a relative TS2307 an ENV line, not the room's FAIL, when the target is not on disk in the room's tree but the tree's own HEAD tracks it and the canonical checkout holds it (`sk_wsprep.tree_lacks_import`): the tree is incomplete, not the code wrong (0431df9c, 2026-11-05: `src/` absent at 03:07, whole `src/` re-written at 03:52; the helper's program resolves the import on the repaired tree). A target the room's own commit deleted stays the room's error; the `app-host-scripts` change reaches VM 105 only through `rig-ship`.
- Rule: the base a task's check is read on (`onbase.dispatch_verdict(base=)`, from `parked.dispatch_base`) is a room's `start_head` only when it is the project checkout's head or an ancestor of it (`onbase.base_reachable_head`); a `start_head` on the task's own branch (a task resumed on an earlier branch) reads the base itself, or a test the base lacks looks existing and parks the task as unmeasurable (pie-js-remove-source-text-assertion-tests, 2026-11-05).
- Rule: `sk-validate-ts.cjs` reads a tsconfig (and its `extends`) twice before giving up; one it cannot read (TS5083/TS6053) is `unchecked`, printed by `sk-validate.py` as REFUSED (reported, counted, never the room's FAIL and never OK), because the errors that follow an unread config are its cascade (pie-js 520e0043, 2026-11-05).

### A project's canonical tree stays on its base (2026-11-06)
- Rule: every project declares its base in `.freellm/branch`; the canonical checkout under /opt/data/projects stays on that branch. Another
  branch (a spike, an agent's or a person's experiment) is opened in its own worktree (`git worktree add /opt/data/projects/.agent-trees/<name>
  <branch>`), never by `git checkout` in the canonical tree: MEGA syncs that tree to the laptop and the rig reads it. While the tree stands on
  another branch the dispatcher opens no room in the project (`canon_off_base`, the panel names both branches); merges advance the base by ref.
- Why: 2026-11-06 an agent checked out `spike/fabric-objects-agent` in pie-js's canonical tree; with no declared base the base rule followed
  the checkout for ~30 min and readers of the tree's files read the spike's.

### Sync guard: monitor only (2026-11-29)
- The host pause helper requires the full authorization (id, project, unit, pin and revision, observed mismatch
  branch, and issue time) on the shared projects lease mount. The future issuer must arm it under the project
  policy lock. Managed pin writes and base advances refuse while it exists, even after an SSH disconnect or a
  lease timeout. A deferred reply does not release the fence. The host clears the exact authorization under
  its execution lock after storing a verified terminal receipt. Future cancellation must use the same lock
  and fence late delivery. Issuance, fenced cancellation and guarded resume are
  unwired; `rig-projects serve` refuses `autopause enforce`.
- The fence orders managed writers. Shell Git, PC writes, and other out-of-band changes do not honor it.
  MEGAcmd revalidates after the final pair read under the adapter lock. The existing rclone seam waits on its
  own locks and has no pre-hold validation callback. That race must be closed before exposure to checkouts
  that can be changed outside the managed paths.
- An unconfirmed stop remains pending; retry the same authorization to verify death and cleanup. The host
  retains receipts under a single admission lock. An incomplete receipt from the earlier prototype cannot
  authorize a retry and requires reconciliation before use; do not infer completion from its age.

### opencode web on CT 109 (2026-11-09)
- Rule: `devtools-stacks/opencode/` is a rig stack (`/opt/stacks/opencode`, container `opencode`, port 4096 on CT 109, `http://opencode.local` through traefik). Everything is
  installed by `rig/rig-ship`: the stack files are plain writes to CT 109, `rig-stack-env` writes its `.env` (FREE_LLM_URL, WORKSPACE_ROOT, PROJECTS_ROOT from rig.conf; a
  OPENCODE_SERVER_PASSWORD fixed to the literal `opencode`), and the record step `opencode` (`opencode_step`) mints the stack's gateway key with the core's `workstation-key --name devtools-opencode`
  on 104, pipes it into `rig-opencode set-key` on CT 109 (never printed, never an argument) and runs `rig-opencode up` (`docker compose up -d --build`, waits `healthy`).
  A key already in the `.env` is kept; an alias that exists with no copy here is revoked and issued again.
- Login (owner's decision, 2026-11-21): open on the LAN through `opencode.local` / `opencode.home.local` with no login; direct port 4096 asks for `opencode`/`opencode`; anyone on the LAN
  can run agent commands on CT 109. OpenCode 2.3 `serve` always requires a password (unset or blank = a random one), so `rig-stack-env` fixes `OPENCODE_SERVER_PASSWORD` to the literal
  `opencode` (a `fill` row: a host with another value is brought to it on the next run) and the traefik middleware `opencode-login` (`devtools-stacks/proxy/dynamic.yml`) sends
  `Authorization: Basic <opencode:opencode>` for the browser. Change one, change both: a test decodes the header against the contract's value. `rig-opencode password-path` says this.
- Guards of `rig-opencode up` (2026-11-22): the kit checkout on CT 109 is MEGA-synced, so after a ship moved HEAD its files arrive one by one and an early copy held a new `runner.js` without its new
  siblings (the plugin did not load: `Cannot find module './consent.js'`). `up` now copies again every 5 s (up to 150 s) until every relative import of the build context's `.js` files resolves, else
  exit 10 naming the file; and after `healthy` it asks `/api/command` (the server's login from the `.env`, never printed) until `fl-run` is listed (60 s), else exit 11 with the log's
  `failed to load plugin` line. A non-zero `up` is a FAILED record step of rig-ship (`RECORD FAILED`, non-zero exit).
- Image (2026-11-21, OpenCode 2.3): `node:22-slim` + the OpenCode release binary `opencode-linux-<arch>.tar.gz` of `github.com/anomalyco/opencode` at `OPENCODE_VERSION` (2.3.2), checked against the
  per-architecture sha256 pinned in the Dockerfile (2.x is not on npm: `opencode-ai` ends at 1.19.x, and 2.x has no `opencode web`, its server is `opencode serve`),
  git, ssh, ripgrep; uid 10001 like a room, so it writes where a room writes. Config `opencode.json` is baked (`OPENCODE_CONFIG`), the key comes by `{env:FREE_LLM_KEY}`;
  2.x reads the 1.x keys (`provider`, `model`, `plugin`) and converts them itself (`opencode debug config` shows the result).
- The fl-orchestrate plugin (OpenCode 2.x only) is the pinned core's `agent-tools/opencode/fl-orchestrate`: `rig-opencode up` copies its runtime files (top-level `*.js`, `package.json`, the lock)
  from the rig's own checkout on CT 109 (`core/agent-tools/...`, which every ship moves to the shipped commit, so it is the commit `core.pin` names) into `/opt/stacks/opencode/fl-orchestrate/`, and the
  Dockerfile copies that to `/opt/fl-orchestrate` and runs `npm install --omit=dev`. `opencode.json` registers it (`plugin`): escalation `ask`, every role on the `free` band only, assessment
  mode `heuristic` with the key as its token (`tokenEnv`); the four managed agents (`fl-coordinator`, `fl-planner`, `fl-implementer`, `fl-reviewer`) are declared under `agent` with the model `free-llm/lane`
  and the plugin's own prompt, mode, steps, tools and permissions (2.x cannot create an agent from a plugin without a model, and a config-defined agent overrides the plugin's edits, so a
  model-only entry would leave the read-only planner with write access; `tests/test_opencode_stack_2026_11_09.py` holds the copy equal to the pinned core's `MANAGED_AGENTS`; the plugin's
  AGENTS_STALE line still names `write`/`apply_patch`/`patch`, which 2.x folds into `edit`, a false positive); `rig-opencode` adds `assessment.url` = the gateway's host at port 4100 (`/v1/task-assessment`, the core's task-assessment-http).
  That door listens on 127.0.0.1 of the gateway by default and the plugin reads the lane cards (`/v1/task-capabilities`) from it: until a rig publishes the door on its address, the plugin
  loads and lists its agents and commands but has no capability snapshot, so a managed run finds no admitted lane. The settings `policy: free_first` of the plugin's older versions is a
  removed setting there (ignored), so it is not written. A moved config makes `rig-opencode up` recreate the container (a bind-mounted file written by rename is the old inode).
  Session data is the named volume `opencode-data`. The projects are mounted as the canvas mounts them (`${WORKSPACE_ROOT}:/workspace`, `${PROJECTS_ROOT}` at itself).
- A change to `proxy/dynamic.yml` is a plain write plus a `docker restart devtools-proxy` (the single-file bind mount is the old inode after a rename).
- Not done: the rig-ops MCP is an operator tool (WSL, ssh to serv1) and does not run beside the container; the key's alias is not in `CLIENT_CALLERS` (hooks.env), so the gateway counts it as `other`.

### The split rules after the review: budgets per class, one cut, whole first, the partition shadow, sub-agent cost (owner, 2026-11-20)
Measured by an independent review of the split rules over the goal records and plan records of 14 days to 2026-11-20 (CT 109): first-level stages
merged 86% (200 of 233, median 58 actions); stages of stages 51% (83 of 162), and they took 23 of the 32 stall cuts. Most cuts were made before any
room had tried the task: of 43 first cuts, the scout's route 23, the file count 9, a size marker 3, the ladder 8; the ladder made most re-cuts (23 of 51).
15 stages were cut again only because their text named more than 3 files, while a stage already touches at most 3. `actionbudget.samples` pooled every
merged task room: the 90th rank + 10% would be 360 for whole rooms (n=9), 128 for first-level stages, 179 pooled - and the no-change limit and the
test-stretch nudge read the same pool, so a whole task was held to a stage's numbers.
- Rule (budgets per class): `handover.action_budget`, `no_change_limit` (the commit guard's rungs and the fresh budget after a switch) and
  `stretch_limit` take the samples of the room's own CLASS - `whole` (no cut above its task), `stage` (one), `deeper` (two or more):
  `actionbudget.row_class`, from the goal record's `cut_depth` (stamped once by `handover.room_class` from `lanes.task_cut_depth`, the files' `parent:`
  chain), else the `-s<N>` marks of the task id. A class with fewer than `ACTION_BUDGET_MIN_ROOMS` (8) samples is at its ceiling (the step limit, or
  `lifecycle.no_change_ceiling_calls`). Setting `lifecycle.budget_by_class` (default on); off pools them as before. Apply: nothing to migrate - old
  records are read by their ids; the stamp appears on a task room's record at its first budget check.
- Rule (a class's floor, owner 2026-11-20 evening): a class's ACTION budget never falls under the pooled one - `handover.class_floor` raises
  `ACTION_BUDGET_FLOOR` to the rank `lifecycle.budget_floor_<whole|stage|deeper>` (default 90, 0 = off) + `ACTION_BUDGET_MARGIN` of every class's merged
  rooms (`actionbudget.pooled_floor`; too few pooled rooms: the fixed floor). Why: the first morning of per-class budgets put stages at 128 (their own p90+10%,
  n=46, median 53, p95 130, max 252 - refactor stages such as vbb-8 live in that tail) against the pooled 179, and all three first-level stage parks after
  02:00 UTC were stall cuts at 88, 88 and 105 of 128 - under the pooled budget's 60% point (108); before the switch stages merged 86% under the pooled
  budget, and cuts fell at 103-123 of 167-186. The pooled rank, not a literal: it moves with the data, and the classes whose own reading is higher (whole
  186, deeper 188 on that day) keep theirs. The no-change limit and the stretch nudge keep their per-class readings.
- Rule (the stall cut falls on the next lane, owner 2026-11-20 evening): the action budget's no-progress cut waits until the room's move up its ladder was
  MADE (`handover.switch_attempt`: `SWITCH_TOOK` / `SWITCH_NONE` - off, moved once, no rung - / `SWITCH_FAILED` - lanes or rung unread, or switch_llm not
  read back). On `SWITCH_FAILED` the cut is held (`stall_switch_wait` {steps, n, at} on the record) and the move tried again every
  `handover.STALL_SWITCH_RETRY_STEPS` (5) actions; the whole budget still ends the room; a failed paid rung is not retried (its ledger entry is the one
  attempt). Why: c545625b, 5d73fba7 and 505f58bd were each cut in the same second their switch "did not stick"; 5d73fba7's switch took two minutes later.
- Rule (one cut): `ladder.cut_depth_max()` - setting `lifecycle.cut_depth_max`, default 1 (`ladder.CUT_DEPTH_MAX`). A task is cut; a first-level stage
  whose ladder ends - after its one model switch (`handover.switch_before_end`) - is parked (`ladder.end_rung` `park`, then the final attempt and the
  owner card of `parked`), never cut again; it re-cuts no parent (`parked.stage_parent` answers only for a stage at `ladder.PARENT_RECUT_DEPTH`, 2, or a
  deeper bound: the stages of stages cut before this keep their one parent re-cut). Past the last cut a stage's ladder holds the one money rung
  (`ladder.money_rung`) a stage of a stage had - by the money rules (the last-chance lane's daily ceiling, `last_chance_money`) AND, for a
  first-level stage, only with the owner's yes (owner, 2026-11-20; `ladder.consent_needed`, setting `lifecycle.stage_paid_needs_consent`, default on):
  when its ladder reaches that rung, `lanes.paid_consent_gate` sends the room's card (kind `paid_consent`, buttons `paid_yes` / `paid_no` on Telegram
  and on the panel's review page - `decide.card_act`), keeps the answer on the goal record as `paid_consent`, and the ladder waits (`rotate_worker`
  answers `wait`; the hourly sweep asks again; a record-only decision - the step limit, the calls ceiling - waits too). Yes: the paid switch is made
  as before. No, no answer within `waits.PAID_CONSENT_WAIT_S` (12 h), or a card that cannot be sent: the stage is parked. The commit guard's model switch
  (`stuck_rung`) takes the paid rung only after a yes already given; it never asks. Off: the money rules alone decide. 2 restores the 2026-10-24 rule below. The file count is no reason to cut a stage (`split.estimate`, setting `tasks.stage_skips_file_count`, default on).
- Rule (whole first): a task large ONLY for mid-size reasons - more than 3 and at most `tasks.whole_first_max_files` (6) named source files, and/or an
  `estimate_h` above `tasks.split_above_h` (6) and at most `tasks.whole_first_max_h` (12) - is not cut before its first room (`split.whole_first_why`, read
  by the dispatcher's `pick_after_split`): it gets `lane: strong` in its file (`dispatcher.scouting.before_room(lane=)`, never over an author's `lane:`)
  and ONE room, with the whole-task budget; the lane gate prices that lane like any room's (allowances, paid rules). It is cut only when that room's
  ladder ends (`ladder_split_why` forces the split). Never for a stage, a `size:`/`split:` word of the owner, or an earlier room that ended badly. The
  scout the same (`scout.route`): a plan routed `large` only by its count of files, whose files to change are at most the same 6 and whose lines and
  size are under the medium bounds, is `medium` (the strong lane), and a `small` plan of a task with such an `estimate_h` is `medium` too. Setting
  `tasks.whole_first` (default on). Look for `whole first:` in the dispatcher's log and `status: whole_first` in the plan record.
- Rule (partition shadow): every split plan record (`split.plan_record`, `<PLAN_RECORDS_DIR>/<task>.plan.json`) carries `partition`: the stage pairs
  sharing a file and their share, the files in 3 or more stages, the stages whose check is red on the base by construction (its spec is a new file of the
  stage, or `check_expect` red/runs), and `would_keep_whole` - false only when at most 20% of the pairs share a file, no file is in 3+ stages and every
  stage is red on the base. The dispatcher logs one line, `partition (shadow): ... - split OK | would keep whole (...)`. It gates nothing; setting
  `tasks.partition_shadow` (default on). Read it after two weeks against the parents' done rate before it may gate anything.
- Rule (the brief's length, 2026-11-20): the stage brief stays under 300 words (`tests/test_task_split.py`): `prompts.RUN_THEM` says the calls are the only
  test runner and to run the task's check and the tests of the changed files, not the whole suite, in fewer words; `GREEN_RULE` and the first step too.
- Rule (sub-agents): the room brief says `Sub-agents (task tool) read, search and run tests; you make every edit.` A sub-agent run stays ONE action of
  the room's budget (`actionbudget.counted_actions`); the room's record gets `subagent_calls` (its runs) and `subagent_tokens` (the canvas's `task:*`
  usage rows, read when a sub-agent starts or answers - `supervise.nudges._subagent_stamp`). The gateway bills sub-agents to the room's key with
  `caller: subagent` (rig-tools/canvas_ui_tool.py), so a room's gateway tokens include them; the canvas's own usage does not hold a keyed room's own
  tokens (it loses them at the key switch), so the room total is read from the gateway, not stamped.
- Measure: `rig/rig-split-report` (read-only, CT 109) - per class and period (`--date` splits before/after), rooms: count, merged share, median actions,
  hours to merge (median, p90), cuts (budget, stall, no_change, ladder), mean review rounds, median tokens per room, sub-agent runs and token share;
  parents (the task at the top of a cut chain; its class the deepest of its rooms): count, aged (first room older than `--age-days`, 5), done (its file in
  `docs/TASKS/done/`), done rate, rooms, tokens and hours per done parent. Tokens come from the gateway: `rig/rig-split-report.sql` on LXC 104 writes a
  CSV (room, caller, tokens) that `--tokens` reads; without it the token columns are `-`. How to read it: compare a class with itself across `--date`, not
  classes with each other; the rules work when `deeper` rooms fall towards none, the `stage` and `whole` done rates hold or rise, rooms and tokens per
  done parent fall, and stall cuts fall. Baseline (`--days 14 --tokens`, 2026-11-20, before this change): rooms whole 68 (merged 19%; cuts: budget 13,
  stall 20), stage 221 (42%; budget 19, stall 19, ladder 2), deeper 160 (36%; budget 23, stall 26); parents (aged / done / rate / rooms, tokens and hours
  per done parent, medians) whole 22 / 11 / 0.50 / 2, 6.1M, 7.2 h; stage 22 / 11 / 0.50 / 5, 9.6M, 23.1 h; deeper 26 / 8 / 0.31 / 5.5, 19.9M, 102.9 h.
  The after-run: `--days 28 --date 2026-11-21` from 2026-12-05.

### Every mechanism of 2026-11-19/20 leaves a trail (`rigcore.mechtrail`, `rig-mech-report`, owner, 2026-11-20)
- Why: the first measurement could not tell "did not fire" from "not logged" for the paid-consent cards, the same-end escalation, the rig-green newest room
  held for merge, whole first, the front-matter auto-commit and the cut-depth-1 park. Each now stamps the room's goal record, `mech_<name>` = `{at, detail, n}`,
  and writes one line in the panel's actions log, `mech <name> <room or project/task> -> <detail>` (never a change of what the mechanism does). Names:
  `paid_consent_raised|yes|no|timeout|unsent`, `same_end` (the loop guard raised a new room's first rung, stamped when the room opens), `ready_held` (once per
  head the rig measured), `whole_first` (logged where the dispatcher or the scout decides, by project/task; the room that opens on it is stamped from the plan
  record), `front_matter_commit`, `cut_depth_park`; `stuck_switch` and `evidence_done` add only the line (their own fields, `stuck_switch` and
  `outcome_quote_deferred`, stay the stamp). The panel process writes the line itself; the bridge and rig-autodispatch ask the panel's door `POST /api/dash/mech`
  (names listed in `rigcore.mechtrail.NAMES` only); a panel that does not answer leaves the line in the process's own journal.
- Measure: `rig-mech-report` (installed on CT 109 by rig-ship from `devtools-stacks/host-scripts/rig-mech-report`, into `/usr/bin` because `pct exec` has no
  `/usr/local/bin` in its PATH; read-only):
  `remote.py run pve/ct:109 "rig-mech-report --days 8 --date 2026-11-19"` (`--json` for the numbers). Per period (before / after `--date`, by the room's creation) and
  mechanism: firings, distinct rooms, merged (and share), tasks done, rooms stamped, rooms found by the old fields that predate the trail (`paid_consent`,
  `stuck_switch`, `outcome_quote_deferred`, a `task_parked: ladder` stage, a `whole_first` plan record, the old `loop guard` line), log lines that name no room.
  Check: `rig/slot-test <slot> tests/test_mechanism_trail_2026_11_20.py`.

### The rig changes of 2026-11-19/20 are measured again by themselves (`rig-remeasure`, owner, 2026-11-20)
- Rule: on 2026-11-23 09:00 and 2026-11-27 09:00 (Europe/Kyiv, the rig's `RIG_TZ` clock) `rig-remeasure` runs `rig-mech-report` and `rig-split-report` with
  `--date 2026-11-19` and sends ONE notice per date (`rig-notify --category rooms`, neither `--quiet` nor `--silent`). The dates and the start day are the settings
  `remeasure.dates` (default `2026-11-23 09:00, 2026-11-27 09:00`, local time) and `remeasure.since` (`2026-11-19`). The notice says, per class (whole/stage/deeper),
  before and after: merged/rooms, rooms per done task, median actions, median hours to merge, cuts by kind, mean review rounds; and the mechanisms that fired
  (fired/rooms/merged). The report window is the span since -> now, rounded up to days, TWICE: the "before" side needs as many days behind the date as the "after" side has.
- Why: the owner wants the comparison of the rules of 2026-11-19/20 without remembering to run it. A report run that fails (or a notice that is not sent) is tried on the
  next hourly run, three times at most per date, then the date is recorded as failed with a notice that says so; a date is recorded as done only after its notice was sent.
  State: `/var/lib/rig-remeasure/state.json` (written through filestore; `rig-remeasure --status`). `rig-split-report` runs from the CT 109 kit checkout (`rig/`, moved to
  the shipped commit by every ship), so there is still one copy of it; `rig-mech-report` is the installed one.
- Apply: the timer is NEW, so a ship installs `rig-remeasure` and its units but does not enable it. Once, on CT 109: `systemctl enable --now rig-remeasure.timer`.
  Try before the date: `rig-remeasure --dry-run --force 2026-11-23` prints the text and sends nothing; `--now "2026-11-23 09:05"` plays the clock; `--force <date>` runs a
  date again. Check: `rig/slot-test <slot> tests/test_rig_remeasure_2026_11_20.py`.
