# Every persisted store the rig owns: writers, readers, mechanism (2026-10-07)

Appendix to `docs/TASKS/proposed/rig-core-2026-10-07-every-store-gets-one-entry-and-exit-point.md`.

Read-only audit of `origin/main` e1c3ee4 (archive: «canvas: the room condenser runs on the condense lane, now that the…»), plus `ls`/`md5sum`/`grep` on the live hosts (104 gateway, 109 devtools,
105 app host, serv1). Nothing was run or changed. Line numbers are from e1c3ee4.

Prefixes: `L/` = `devtools-stacks/litellm/`, `RC/` = `devtools-stacks/rig-core/rigcore/`, `HS/` =
`devtools-stacks/host-scripts/`, `RS` = `HS/review-server`, `RA` = `HS/rig-autodispatch`, `CW/` =
`devtools-stacks/canvas-workspace/`, `AH/` = `devtools-stacks/app-host-scripts/`, `bridge` =
`devtools-stacks/oh-telegram/bridge.py`.

Mechanism codes:
- **S** = goes through a shared helper.
- **A** = private tmp + `os.replace`. `A/fix` = a fixed tmp name (two writers collide). `A/pid` = a pid-unique name.
  `+f` = fsync.
- **N** = plain truncating `open("w")`, or shell `>`.
- **RMW** = read-modify-write.
- **L** = a lock is taken.

**V** marks a row checked by hand or on the live host. The rest were read by the area sweeps and spot-checked.

## 0. Shared helpers that exist today

| helper | file:line | what it does | used by |
|---|---|---|---|
| `save_state` / `load_state` | `RC/common/state.py:141` / `:27` | flock `state.json.lock`, pid tmp, fsync, `.prev`, merge by section, tombstones, salvage on read | bridge only (72 calls). The module loads STATE at import time (`:194`), so nothing else can import it cheaply |
| `write_row`, `goal_lock`, `update_goal`, `save_goal`, `recall_goal` | `RC/records.py:436`, `:452`, `:496`, `:592`, `:697` | per-record flock, pid tmp + fsync | bridge, goal-watch, rigcore. Bypassed by host scripts (see 2.3) |
| `card_update` / `card_load` | `RC/records.py:869` / `:861` | flock `cards/.lock`, mkstemp, no fsync, no chmod (0600 files) | bridge, rigcore |
| `settings.write` / `read_store` / `get` | `RC/common/settings.py:410` / `:260` | mkstemp + fsync + chmod 644, a `threading.Lock` only | panel |
| `_parks_write` | `RC/common/parked.py:171` | flock, mkstemp | parked |
| `registry_save` | `RC/topics.py:87` | pid tmp + fsync, flock taken by callers | topics |
| `commit_files` | `RC/split.py:431` | scratch worktree + ff-only | split, taskfile |
| `tool_probe.update_store` | `L/tool_probe.py:657` | flock `/run/free-llm-bench-store.lock`, pid tmp, fsync | 4 bench writers |
| `quota_state.load` / `record_kind` | `L/quota_state.py` / `:435` | A/pid, no fsync, no lock | proxy |
| `plan_limits.load` / `save` | `L/plan_limits.py:39` | A/pid, no fsync, no lock | proxy, model-plan |
| `provider_map.load` | `L/provider_map.py:127` | cached registry reader | some (13 bypass) |
| `lane_policy.normalise` / `set_entry_text` | `L/lane_policy.py` | policy parse and text edit | about 9 readers (9 bypass) |
| `rigconf.get` | `HS/rigconf.py:21` | env > file > fallback | about 18 scripts. Installed only on 109 (`/usr/local/lib/python3.13/dist-packages/rigconf.py`, V); 104 and 105 run the private fallbacks |
| `obs_trim.save_raw` | `CW/obs_trim.py:137` | `max+1` name, then N | obs-cap hook, serverkit-mcp |
| `slotenv.read_meta` / `write_meta` / `port_alloc` | `AH/slotenv.py:196` / `:204` / `:566` | A/pid; `port_alloc` takes a flock | app host |

**No module offers a generic "atomic write + lock + read with status" helper that every host can import.** By count,
there are about 33 private write sites on the gateway, about 25 in rigcore, about 30 in the host scripts and about
20 in the sandbox hooks and the app host. The exact `_atomic_write` (same docstring) is copied four times:
`L/model-guard:60`, `L/litellm-unpin:27`, `L/model-prune:33`, `L/model-watch:42`.

## 1. Gateway (LXC 104)

| store | writers | readers | inconsistencies |
|---|---|---|---|
| `/etc/litellm/config.yaml` | **IN PROGRESS (gateway_store)**. `L/model-plan:1328`, `:6776` (A+f, PLAN_LOCK); `L/last-chance-scrub:76` (A+f, PLAN_LOCK); `L/model-guard:581`, `L/model-prune:228`, `:242`, `L/model-watch:325`, `L/litellm-unpin:213`, `L/provider-apply:868` (A, no lock); `L/model-bootstrap:450` (N); rollbacks `L/model-autoroute:313`, `L/model-repair:952` (`copy2`, N) | about 25 private `yaml.safe_load`/text readers | out of scope here |
| `/etc/litellm/providers.yaml` | **IN PROGRESS (gateway_store)**. `L/provider-apply:223` (A, 12 callers); `L/quota-watch:218` (A); N text rewrites under different locks: `L/model-guard:395`, `:434`, `L/model-refusals:353`, `:370`, `L/model-repair:501`, `:537`, `L/model-daily-cap:1660`, `L/litellm-unpin:155`; `L/model-setup:147-169` dumps a fresh 7-key document (V), which drops `lanes` and every other key | 9 through `normalise`, 8 raw, 3 regex | out of scope here |
| `/etc/litellm/.env` | `L/provider-apply:171`, `:684` (N, then chmod 0600, `shlex.quote`); `L/model-setup:143` (N, no quoting, no chmod) | about 40 private parsers, including 17 named `key()`/`env_value()`. Quote stripping disagrees: none (`model-daily-cap:111`, `model-autoroute:102`), `"` only (`model-guard:185`, `model-probe:103`), both quote kinds (`model-health:120`, `tool_probe.py:250`). `model-prune:104` takes the first line containing `sk-` | a value `provider-apply` quotes is read with its quotes by half the readers. The secret is written before the chmod |
| `model-catalog.json` (630 KB, V) | `L/model-catalog:703` (A/fix, full rebuild); `L/provider-discover:249`, `:493`, `:633` (N, RMW). No common lock | about 20 private `json.load` sites with defaults `{}`, `None`, raise | a discovery merge is lost to a rebuild. Live `model-catalog.json.corrupt` (2129 B, truncated, Aug 17, V) |
| `providers-registry.json` | deployed from the repo | `provider_map.load`; 13 raw readers (`last-chance-scrub:71`, `model-autoroute:225`, `model-health:193`, ...) | env override is `LITELLM_REGISTRY` in one place, `PROVIDER_REGISTRY` in others, absent in the rest |
| `bench-big.json` | `tool_probe.update_store` (S, L); bypass `L/nim-triage:126` (N, writes back a store loaded before a long probe loop, V) | `tool_probe.load_store`; private `model-plan:718`, `model-widen:223`, `provider-discover:223` | `tool_probe.py:610-616` says `update_store` is "the only way"; nim-triage does not use it |
| `bench.json` | `L/model-score:453` (N, key `provider\|model`), `CW/oh-model-bench:237` (N, key `model`) | `model-catalog:56` (tries both), `model-value:29` | two key schemas |
| `probe.json` | `L/model-probe:312` (N, a dict held across the probe run), `L/model-watch:250` (N, RMW) | `model-plan:2344`, `model-catalog:124`, ... | model-probe overwrites model-watch verdicts |
| `probe-spend.json` | three copies of `record_probe_spend`: `L/model-probe:~50`, `L/tool_probe.py:56`, `L/provider-state:~85` (flock on the data file, in-place truncate + write; a flock failure is swallowed) | `model-daily-cap:1794`, `budget_gate.py` | not atomic; undercount means the probe spend cap misses spend |
| `quota-state.json` | `L/quota-watch:824` `write_state` (A/fix+f) and `quota_state.record_kind:435` (A/pid, RMW, in the proxy) (V) | `quota_state.load`; path re-derived in `quota_gate.py:88`, `model-plan:2032`, `:2109` | no common lock: a kind learned between quota-watch's `keep_kinds` read and its replace is lost |
| `model-limits.json` | `plan_limits.save` from `quota_gate.py:723` (proxy) and `model-plan:2003` (RMW each) | `plan_limits.load` | RMW without a lock |
| `step-size.json` | `L/quota-watch:322` (A/fix+f) | `quota_state.py:191`, `model-plan:197` | default 55000 is duplicated (`quota_state.py:185`, `model-plan:200`); `model-guard:126` has its own constant 46000 |
| `usage.json`, `guard.json`, `providers-state.json` | `L/model-usage-json:530` (N), `L/model-guard:1092` (N, own lock), `L/provider-state:635` (N) | `model-plan`, `model-repair:313`, `quota_gate.py:90`; copied to 109 by `HS/litellm-usage-push` (`pct pull`); `RS:3951`, `HS/rig-overseer`, `HS/room-outcome-audit` | a copy taken mid-write ships a truncated file to another host |
| `health.json` | `L/model-health:488` (A `.new`, no fsync) | `model-plan:994` | |
| `reliability.json`, `tokens.json` | `L/model-reliability:52-64` (shell `> tmp; mv`), then a Python rewrite at `:190` | `model-plan:359`, `:429`, `:530`, `:624` | between the two steps the file has no `_daily`/`_latency` |
| `quality-index.json`, `ratings/*` | `L/quality-index-build:206` (A+f) | `rating_match.py`, `model-plan:3026`, `model-budget:26`; mounted into oh-telegram | fine |
| `quarantine.yaml` | `L/model-prune:178` (N) | `model-prune:171` (does not catch `YAMLError`), `prune_guard.py:61` (any error gives an empty keep-list) | a torn file silently removes keep-protection |
| `head-hold.json`, `stepped-off.json`, `plan-membership.json` | `L/model-plan:5512`, `:4684`, `:2991` (A, PLAN_LOCK) | model-plan | fine (single owner) |
| `slow-routes.json` | `L/model-refusals:217` (A/fix) | `model-plan:566` | |
| `continuation-signatures.json` | `L/strip_thinking.py:164` (A/pid, proxy) | itself | |
| `quota-replan.json` | `L/quota-replan:88` (A/fix, run lock) | `quota_gate.py:135` | |
| `/run/litellm/holds.json`, `cooldowns.json` | `quota_gate.py:510`, `cooldown_bound.py:140` (A/pid, proxy) | `L/model-cooldowns:122`, `:150`, `HS/rig-stale-holds:93` | path literal in 3 files |
| `/var/lib/{litellm-reload,litellm-unpin,model-watch,model-repair,model-refusals,model-prune,model-health,provider-upstream}/*.json` | each its own script; N except litellm-reload and model-health (A) | the same script | a torn read gives `{}`, which resets strikes and cooldowns |
| `/var/lib/rig-notify/{sent,kinds,queue,critical}.json` | `L/rig-notify:202`, `:243` (A/fix, RMW, no lock; called concurrently by every guard) (V) | `:56`, `:87` | two callers replace each other's tmp; `OSError` swallowed |
| `/var/lib/rig-notify/notices.jsonl` | `L/rig-notify:566` (append), `:625` merge, `:548` trim, all under `NOTICES.lock` | panel (via usage push) | correct |
| `/var/lib/litellm/{lead,last-chance}-refusals.jsonl` | `L/lead_gate.py:70`, `L/last_chance_gate.py:71` (O_APPEND) | none in repo | write-only log, no rotation (98 KB, V) |
| `/var/lib/ollama-floor/observed.json` (LXC 110) | `devtools-stacks/local-model/ollama-floor:174` (A/fix, RMW inside a `ThreadingHTTPServer`) | `:149` | concurrent requests lose updates |
| Postgres `LiteLLM_SpendLogs`, `LiteLLM_VerificationToken` | read only | 4 access styles: hand-parsed `DATABASE_URL` + `psql -h` (`model-daily-cap:130`, ...), `su - postgres -c psql` (`model-guard:727`, `quota-watch:263`, ...), `psql "$URL"` (`model-reliability`, `model-usage`), `latency_plan._psql:299` | the internal-health-check exclusion and the UTC-day window are repeated as raw SQL in 3 scripts |
| `/etc/model-autoroute.conf` | static | two identical `settings()` copies: `L/model-autoroute:~63`, `L/model-repair:~140` | |

## 2. Devtools (LXC 109): bridge, rigcore, panel, host scripts

### 2.1 Bridge `state.json` (`/opt/stacks/oh-telegram/data/state.json`, 962 KB, V)
- **Writer:** `save_state` (S, L). Called from the bridge, from goal-watch / conv-retire / mcp-health (they load bridge.py by path), and from one-off patch scripts that bypass it (`rig/topic-cleanup-20260929.py:370`, `rig/topic-merge-20261005.py:219`, each with its own tmp + replace).
- **Readers:** `load_state` (S). Second private merge reader `bridge.refresh_state` (`bridge:9910-9962`) with different binding rules. Raw `json.load` + `except: {}` in `RC/panel/notices.py:38`, `RC/panel/settings.py:336`, `RS:2283`, `RS:7819`, `HS/rig-overseer:167`, `HS/rig-stale-holds:99`. `HS/state-backup:11` copies it without parsing it.
- **Inconsistencies:**
  - `MERGE_SECTIONS` (`state.py:74`) lists 9 sections. The others (`stall_guard`, `commit_guard`, `lane_wait`, `refusal_guard`, `budget_warned`, `host_health`, `lang`, `pairing_until`, ...) are last-writer-wins from the saver's stale copy (`state.py:108`).
  - The whole 962 KB file plus a `.prev` copy is rewritten on every save.
  - Live `state.json.broken-extra-data` (Aug 22, V) is the two-writer mix that `save_state`'s docstring describes.

### 2.2 Settings registry `/var/lib/rig/settings.json`
- **Writer:** `settings.write` (S; the panel only). Bypass: `rig/owner-projects-level-2026-10-06.py:73-90` (its own copy of `_save`, no history, no lock).
- **Readers:** `settings.get` / `read_store` (S). Raw `read_store()` + `.get` without `check()`/defaults in `RC/notify.py:105-113`, `:252-290`, `:327-330`. Private hook readers `CW/obs-cap-guard.py:246`, `CW/deny-npm-install.py:70`, `CW/ai_command.py:52`. `L/rig-notify:141` on 104, through a copy pushed by `HS/litellm-usage-push:208` (md5 equal on 104 and 109, V).
- **Duplicated defaults:** quiet hours in `RC/notify.py:82`, `RC/common/settings.py:226`, `L/rig-notify:404`. "Language" lives in 4 places: registry `lang`, `STATE["lang"]`, rig.conf `DEFAULT_LANG`, env.
- **Orphans (V):** `/var/lib/review-server/settings.json`, `/opt/stacks/oh-telegram/data/panel-settings.json` and 104 `/var/lib/rig-notify/panel-settings.json` are md5-identical, last written Oct 4, and no code reads them any more. The same holds for `project-policy.json` in two places.

### 2.3 Goal records `run-snapshots/<cid>.goal.json`

**Writers**

| writer | mechanism |
|---|---|
| `update_goal` (15 callers) | read + fn + write all under `goal_lock`. This is the correct one |
| `save_goal` (102 callers: bridge 36, reviewer 18, handover 10, validate 9, ...) | V. The read happens outside the lock; only the write is inside (`records.py:619`) |
| `write_row` without any lock | `RC/records.py:75`, `:83`, `:109`, `:694`, `:720`, `:736`; `RC/dispatch.py:610` (V) |
| unlocked `os.remove` | `goal-watch.py:339`, `:363`, `RC/git.py:976`, `RC/review/reviewer.py:1374` |
| tag-fallback write-back | `RC/records.py:697-722` |

**Readers**
- `recall_goal` (S).
- Private parsers in rigcore and the bridge: `goal-watch.py:155`, `:241`, `:327`, `RC/merge/finish.py:237`, `RC/git.py:1010`, `RC/records.py:661`, `:1011`, `RC/common/parked.py:234`.
- Host side, all private: `RS:638`, `:1551`, `:1566`, `:4613`, `:7885`, `:7914` (V), `RA:543` (V), `HS/model-outcomes:125`, `HS/room-failures:136`, `HS/rig-stale-holds:489`, `HS/task-forge`.
- The `listdir + endswith(".goal.json")` idiom is copied at about 25 sites.
- The directory env var has 5 names: `SNAP_DIR`, `RUN_SNAP_DIR`, `AUTODISPATCH_GOAL_DIR`, `ROOM_FAILURES_GOALS`, `RIG_STALE_HOLDS_GOAL_DIR`.

**Schema**
- `projects` is read raw as a list in about 12 places; `row_projects()` (`records.py:851`) also tolerates a string.
- "Merge ready" is re-derived in `parked.waits_for_merge:249`, `bridge.merge_allowed`, `auto_merge_pass` (`bridge:4970`) and the panel.

**Litter (V):** 64 `goal.json` against 222 `goal.json.lock`. Lock files are never removed.

### 2.4 Cards `run-snapshots/cards/<cid>.json`
- **Writer:** `card_update` (S, L). Bypass: `RS:3036` `_outofsteps_card_write` (A/fix, RMW, no flock).
- **Readers:** `card_load` (S). Private: `RS:1442`, `:3033`, `:7915`, `:8256`, with `"cards"` hard-coded 5 times.
- **Live modes (V):** 229 files are 0600 (mkstemp without chmod) and 227 are 0644.

### 2.5 Review mailbox `reviews/` (panel to bridge)

| file | writer | mechanism |
|---|---|---|
| `.reviewer.json`, `.ask.json` | `RS:8636`, `:8667` | `.part` + fsync + replace (the right one) |
| `<cid>.json` | `RS:8721` AND `RC/room.py:356` | N, two writers, no lock |
| `.decision.json`, `.confirm.json` | `RS:8743`, `:8760` | N |
| `.decision.result` | `records.decision_result` | S |
| draft | `RS:1704 save_draft` | N |

- **Consumer:** `bridge.take_reviews` (`bridge:5302`). It reads, works for minutes (start a reviewer, a canvas call), then saves the goal row it read before (`:5329-5345`, V) and removes the file.

### 2.6 Other bridge-side stores (`/opt/stacks/oh-telegram/data/`)

| store | writer | mechanism / issue |
|---|---|---|
| `claims/<project>.json` | `RC/git.py:546` | N, no lock. It does not create subdirectories, so `components/x` and `libs/x` claims always fail. **Live (V):** `docker logs oh-telegram` over the last 72 h shows `claim: [Errno 2] No such file or directory: '/data/run-snapshots/claims/components/pie-js.json'` (also `libs/@foundation`, `components/poster-gen`), and the `claims/` directory is empty |
| `task-topics.json` | `topics.registry_save` (S, L) | `registry_load` returns `{}` on corrupt; the next save wipes the registry |
| `task-parks.json`, `base-red.json` | `parked` (S, L) | `RA` keeps its own reader copy |
| `room-burn.jsonl` | `RC/common/roomburn.py:28-39` | in-place truncate + rewrite (not atomic) |
| `automerge-daily.json`, `arbiter-daily.json` | `RC/merge/policy.py:147`, `RC/review/arbiter.py:64` | A/fix, RMW, no lock; under-counts across bridge threads |
| `notices-bridge.jsonl`, `held-notices.json` | `notify.gate_record` / `gate_held` (L) | `gate_flush` appends WITHOUT the lock (`RC/notify.py:227`) while `gate_record` can swap the file |
| `queue/<ms>.json` | `RC/dispatch.py:411` (N) | read by `goal-watch.py:87` |
| `allowed-users.json` | `RC/panel/settings.py:367` (A/fix) | 2 parsers: `bridge:235`, `RC/panel/settings.py:350` |
| `/canvas/allow-db-reset.json` | `bridge:7661` (N) | `CW/deny-db-reset.py:34` with a different literal path |
| `trajectories/`, `<cid>.json` tree snapshot, findings on MEGA (`RC/review/reviewer.py:629`) | N | |

### 2.7 Panel and host-script state (`/var/lib/review-server`, `/var/lib/rig-*`)

| store | writers | readers | issue |
|---|---|---|---|
| `room-audit.json` | `HS/room-outcome-audit:243` (A/fix+f). It loads once at `:1174` and saves the whole dict 24 times in a pass of up to 900 s (V); `RS:2877` `clear_audit_mark` (A `.tmp-clear`, RMW, no lock, V) | `RS:2501`, `:4077`, `:7543`, `RA:790`, `HS/rig-overseer:428` | the owner's "clear" is undone by the timer's next save, so RA keeps refusing the task |
| `lane-pause.json` | `HS/canvas-lane-follow:526`, `:553` (N, in place, V) | `RA:908`, `RS:4037` (a parse error means "no pause") | a read during the write dispatches into dead lanes |
| `lane-follow.json` | `HS/canvas-lane-follow:196` (N) | itself | |
| `actions.log` | `RS:7201` (O_APPEND, local time) | `HS/rig-idle-alarm:47`, `RA:692`, `:736`, `RS:7493`, `HS/canvas-lane-follow:401` | 4 parsers; some read the stamp as UTC, others as local |
| `/var/lib/rig-autodispatch/{state,last}.json` | `RA:463`, `:424` (A/fix, no fsync) | `HS/rig-stale-holds`, `RC/panel/now.py:358` | `read_state` gives `{}` on error, which drops the breaker and the dispatch history |
| `room-failures.jsonl`, `room-failures-state.json` | `HS/room-failures:784` (append), `:898` (A/fix); hook in `HS/room-outcome-audit:217` | `RS:4811`, `RA:1745`, `HS/model-outcomes:150` | `record_once` is check-then-append across 2 processes |
| `model-outcomes.json` | `HS/model-outcomes:700` (A `.new`, unit flock) | RS | ok |
| `notices-read.json`, `outofsteps-told.json`, `demos.json` | `RC/panel/notices.py:260`, `RS:3112`, `RC/panel/mcp_demos.py:126` | RS | A/fix or N, RMW, no lock |
| `panel-token` | `RS:6892` (N, chmod after) | `HS/room-outcome-audit:68`, `HS/canvas-lane-follow:87`, `HS/rig-stale-holds:103`, `HS/shared-checkout-write-watch:50`, `RA:155` | path literal in 5 files |
| `canvas-watch`, `rig-idle-alarm`, `rig-stale-holds`, `rig-vhost-nfs-guard`, `rig-gateway-watch`, `mega-revert-watch`, `shared-checkout-write-watch` state files | A/fix, no fsync | themselves | a torn file reads as "never happened" |
| `/var/lib/rig/ai-usage/<date>.json` | `CW/ai_command.py:86-104` (A/pid, RMW, no lock) | `ai_command.used_today` | the daily cap under-counts |
| `/var/lib/rig/sk-raw/<n>.txt` | `CW/obs_trim.save_raw` (`max+1`, then N; V) from serverkit-mcp | rooms, by path | two concurrent runs pick the same `n`; a room is told a path holding another room's log. Never pruned |

### 2.8 Canvas sandbox hook state (`/root/.openhands-canvas/hooks-state/`, 255 files, never pruned, V)

| store | writers | readers | issue |
|---|---|---|---|
| `<session_id>.json` | 3 private copies of `load`/`save` (N, no lock): `CW/dedupe-reads.py:63`, `:71`; `CW/big-read-guard.py:52`, `:60`; `CW/skill-on-tool.py:46`, `:54` | same | each hook writes the whole file |
| skill-on-tool key | `CW/skill-on-tool.py:117` keys by `event.get("conversation_id") or "session"`, but the payload carries `session_id` (V) | | every room shares `session.json`. **Live (V):** it was last written Sep 27 with `tool_skills` = 3 skills, so those skills have not been injected into any room since |
| `obs-cap-guard-<session>.json` | `CW/obs-cap-guard.py:268` | | a fourth copy of the same `save` |
| `pilot-<id>.json` | `HS/pilot-room-flag`, `RA:625-640` | nobody (`CW/obs-cap-guard.py:225`: "no longer gates anything") | dead store with a live writer |

### 2.9 Canvas conversation files (read side)

**Direct disk readers**
- `CW/dedupe-reads.py:83-159`
- `RS:5877-5911` (`meta.json`)
- `HS/oh-context-meter:37`
- `rig/mcp/rig_ops.py:483-545`
- `HS/rig-worktree-gc:576-700` (`bash_events`)
- `oh-telegram/conv-retire.py:32`

Everything else goes through the API.

**Disagreements**
- **cid form.** Five spellings are in use: hex, dashed, dashed under `.worktrees/`, hex in backup, and the first 8 characters.
- **`usage_to_metrics`.** Some readers take `"default"` only: `RC/room.py:277`, `bridge:2668`, `RS:3230` (V). That reads 0 for a switched room (`HS/room_keys.py:462` documents that such a room has only `condenser`). Others take the first entry, or "agent, else default, else largest".
- **Paging of `/conversations/search`.** `HS/sk-worktree-rooms:93` (the roster), `HS/canvas-watch:112` and RS (4 sites) cap at 100 without paging.

### 2.10 Task files `<project>/docs/TASKS/**.md`

**Parsers (12, none shared)**
- `RA:1431`; its copy `RS:2533`; yaml in `RS:898`, `:734`, `:4130`, `:6653`
- regex severity in `RS:3436`
- `RC/common/text.py:15`, `RC/common/checkplan.py:22`, `RC/common/ladder.py:41`, `RC/review/brief.py:49` (over the whole text)
- `RC/split.py:342`, `:392`, `RC/scout.py:477`, `RC/panel/taskfile.py:23`
- `rig/mcp/rig_ops.py:1107`

**Writers**
- `RS:5164 add_task_write` writes N in the owner's tree and commits there, with unquoted `acceptance:` (`:5217`).
- `HS/task-forge:393` (N, uncommitted).
- `HS/rig-overseer:960` (A).
- `RC/split.py` + `RC/panel/taskfile.py` through `commit_files`.
- `RS:2686 move_task_file_committed` is a private copy of `commit_files`.
- `RC/merge/finish.py:186` uses shell `git mv` + `echo >>`.
- `rig_ops.proposal_decide:1131` re-dumps the whole front matter with `yaml.safe_dump`.

**Inconsistencies**
- **Severity vocabularies (V):**

  | source | allowed values |
  |---|---|
  | `RS:5076` | minor, moderate, important, major |
  | `RA:327` | critical, major, minor (`:1594` refuses anything else) |
  | `rig_ops:955` | 5 values |
  | `task-forge:210` | emits `blocker` |

  Live open tasks today use only critical, major and minor (47 counted), so the clash is latent. A panel-created `moderate` task can never be dispatched.
- `RA:1440` splits on the first `---` anywhere in the text.
- `acceptance: ""` is truthy to RA.
- Three conventions say "closed": a `## Outcome` section, `status:`/`outcome:` keys, and a grep marker.

### 2.11 `/etc/rig.conf` and `.env` files

**rig.conf**
- **Per host (V):** 13 keys on 109, 3 on 104, 2 on 105, 1 on serv1.
- **Readers:** `rigconf.get` (first match wins) in about 18 scripts. About 14 more carry inline fallback copies. Own parsers in `HS/rig-update:109`, `HS/rig-hv-pull:99`, `RA:1726`, `HS/rig-backup:574`, `HS/project-map:437`, `HS/ai:25`, `AH/projects-root-watch:84`, `AH/slotenv.py:54`, `RC/panel/settings.py:79`. Bash `. /etc/rig.conf` (last match wins) in 8 scripts, and systemd `EnvironmentFile=` in 2 units.
- `PROJECTS_ROOT` is read from env only in `RA:172`, `HS/room-outcome-audit:62` and `HS/room-failures:51`.
- **Writer:** `RC/panel/settings.py:97 rig_conf_write` (A/fix `.panel-tmp`, no lock). It accepts values with spaces (`:113`), which breaks every bash consumer.

**`.env` files**

| file | writers |
|---|---|
| `oh-telegram/.env` | `RS:7062 env_set` (A/fix, chmod after, runs in `ThreadingHTTPServer`), `HS/rig-stack-env:147` (umask 077, fsync: the best one), `HS/oh-provision:668` (bash append) |
| `agent-canvas/.env` | `HS/oh-provision:647-720` (in-place) |

At least 8 reader functions exist, with 3 quoting conventions.

### 2.12 systemd units
- Static units are split between `devtools-stacks/systemd/` (installed by `oh-provision` step 5) and `HS/*.service|*.timer`. The `HS/` copies are copied into `/usr/local/bin` as junk, and 5 of them are in `OWED_TIMERS` with no installer path.
- Runtime writers: `AH/sk-run:813` (avahi units, heredoc), transient `systemd-run` (`L/litellm-reload:275`, `L/model-guard:1118`), and many `rig/*.py` patch scripts.

## 3. App host (VM 105)

| store | writers | readers | issue |
|---|---|---|---|
| `/opt/stacks/traefik/dynamic.yml` | `AH/sk-traefik-route.py:56-64` (`copy2` `.bak`, then N in place, no lock). It is called from `AH/sk-run:453` (the expire sweep every minute) and `:807`, `:809` (new-app) | Traefik watcher; `sk-run:796` greps it | lost route; Traefik can read a truncated file. The in-place write is needed because the file is a single-file bind mount, so the fix is a flock, not a rename |
| `.sk-port` (8400-8449) | chosen at `AH/sk-run:679-690`, written at `:812` after a build of up to 1500 s | `sk-run:681` | two concurrent `new-app` calls pick the same port. `slotenv.port_alloc` already does this correctly for 20000+ |
| stack markers `.sk-expires`, `.sk-demo`, ... | `sk-run:736-743` (bash `>`), `AH/sk-demo.py:319` (A/fix) | `sk-run:867` (a truncated `.sk-expires` means expired, which deletes a live stack) | |
| `/var/lib/sk-e2e/leases/<app>` | `sk-run:1163` (under flock) | `AH/sk-worktree:209`, gc `:327-355` (no lock; an empty lease is deleted) | |
| `.live-rooms`, `.kept-trees` | `HS/sk-worktree-rooms:101` (A/fix `.new`, roster capped at 100, no paging); `AH/sk-worktree:791`, `:933` (fixed `$KEPT.new`, N, no gc lock) | `AH/sk-worktree:415-443`; `HS/sk-worktree-rooms:157` (notifies the owner) | |
| `.slotenv-meta.json` | `slotenv.write_meta:204` (A/pid, RMW) | `read_meta` plus 3 inline readers (`slotenv.py:801`, `:862`, `:989`) | |
| `/var/lib/projects-root-watch/state.json`, `/var/lib/sk-mem/state.json` | `AH/projects-root-watch:356` (A/fix), `AH/sk-mem:317` (N, handle never closed) | themselves | |

## 4. Status after the critical wave (store-critical branch)

Owner: `rigcore/common/filestore.py` (one source file: atomic write, path lock, read with status, locked update, locked append, `iter_json`, `discard`).

| store | owner now | what changed |
|---|---|---|
| bridge `state.json`, settings registry, goal records, cards, `decision.result` | `state.save_state`, `settings._save`, `records` on `filestore` | private tmp/replace/flock bodies deleted; `write_row` deleted; `save_goal` reads and merges under `goal_lock`; `recall_goal` never writes over a record it could not read; `iter_goals` is the one directory walk |
| `claims/<project>.json` | `rigcore.git` | nested project folders are made by the write; check-and-take under one lock; release walks the tree |
| `hooks-state/<session_id>.json` (skill hook) | `skill-on-tool.py` | keyed by `session_id`; no id means no state and no injection |
| `lane-pause.json`, `lane-follow.json` | `canvas-lane-follow` | atomic; readers treat corrupt/unreadable as paused |
| `room-audit.json` | `room-outcome-audit.save` + `review-server.clear_audit_mark` | both under the file lock; the pass writes only what it changed |
| review mailbox | `rigcore.common.mailbox` | `<cid>.json` (merged with an untaken note), decision, confirm, ask, reviewer: whole-or-nothing |

Guard: `tests/test_persisted_writes_ratchet.py` + `tests/persisted-writes-ratchet.json` (495 direct write calls before, 446 after).
Not done yet (later steps): bridge state section merge, notify/settings accessors, `take_reviews` claim-by-rename, the other ~110 private write sites, shell writers, task-file parser, env files.

## 5. Status after wave 2 (stores-wave2 branch)

| store | owner now | what changed |
|---|---|---|
| bridge `state.json` | `common/state.py` (`_merge_state`, `merge_binding_fields`, `refresh_state`) | every `MERGE_SECTIONS` section is merged by key by ONE function, for both the write (`save_state`) and the read (`refresh_state`, which moved here from `bridge.py`; its private second merge, `_merge_binding_fields` and `_buried_keys` are deleted) |
| settings registry | `common/settings.py` | `quiet_window()` and `notice_enabled(category)` are the accessors `notify.py` uses (its `gate_settings`, `GATE_QUIET_DEFAULT` and raw key reads are gone); `list_project()` lists a project at the default level (the `rig/owner-projects-level` patch writes through it); `write` takes `filestore.dir_lock` and re-reads under it |
| review mailbox | `common/mailbox.py` + `filestore.claim/unclaim/settle_claim` | `take_reviews` claims a file by renaming it to `<name>.taking`, so a note posted while it works lands in a new file; a file it cannot deal with yet is put back merged with what came since; `panel/decisions` reads a claimed decision as pending |
| per-day counters (automerge per project, arbiter) | `common/counters.py` | `daily_count` / `daily_bump` under the file lock |
| `room-burn.jsonl`, `notices-bridge.jsonl`, `held-notices.json` (gate) | `common/roomburn.py`, `notify.py` | cut and append under one `filestore` lock; held list through `update_json` |
| `task-parks.json`, `base-red.json`, `task-topics.json` | `common/parked.py`, `topics.py` | `update_json` / `path_lock`; their private flock and tmp+replace bodies are deleted |
| goal records, whole walks | `records.iter_goals`, `goal_ids`, `peek_goal`, `goal_path(cid, snap_dir)` | reviewer.py x5, sweeps.py x2, conflicts.py, bridge x4, goal-watch, room-failures, model-outcomes, rig-stale-holds, rig-autodispatch, task-forge no longer list a directory for `*.goal.json` |
| runtime configuration | `common/config.py` `_setting()` | environment, then `/etc/rig.conf` through `rigconf`, then the default, for every value |
| task files, `.env`, `rig.conf` | `taskfile.write`, `envfile.write_text` / `set_values` | on `filestore.atomic_write` / `dir_lock` |

Left for another step: `panel/notices.py` (`notices-read`), review-server's `outofsteps-told` and card writer, `rig-notify`'s state, `goal-watch.py`'s process lock (a non-blocking singleton flock), the sandbox hooks' own reads of `/rig/settings.json`.
