---
id: rig-core-2026-10-07-every-store-gets-one-entry-and-exit-point
severity: critical
priority: P0
project: free-llm-studio
source: measurement
evidence:
- 'Audit of origin/main e1c3ee4 (archive «canvas - the room condenser runs on the condense lane, now that the…») plus read-only ls/md5sum/grep on 104, 109, 105 and serv1 (2026-10-07). Full inventory
  in docs/research/2026-10-07-store-inventory.md. Roughly 110 private write sites across four hosts; the same
  `_atomic_write` (same docstring) is copied four times (L/model-guard:60, litellm-unpin:27, model-prune:33,
  model-watch:42). The only helpers several writers share are state.save_state, records.goal_lock/card_update,
  settings.write, parked, topics and tool_probe.update_store.'
- 'Live, 109: docker logs oh-telegram over 72 h shows `claim: [Errno 2] No such file or directory:
  /data/run-snapshots/claims/components/pie-js.json` (also libs/@foundation, components/poster-gen). rigcore/git.py:546
  opens claims/<project>.json without creating the subdirectory, and the claims/ directory is empty. So a library
  project is never claimed.'
- 'Live, 109: /root/.openhands-canvas/hooks-state/session.json was last written Sep 27 and lists 3 tool_skills.
  canvas-workspace/skill-on-tool.py:117 keys by event["conversation_id"], which the payload does not carry, so every
  room shares that one file. Those skills have not been injected into any room since Sep 27.'
- 'Goal records: there are 102 save_goal callers and 15 update_goal callers. save_goal reads outside goal_lock
  (records.py:592-619). bridge.py:5329-5345 reads the row, starts a reviewer (a canvas call), then saves its stale
  copy. write_row is called with no lock at records.py:75, 83, 109, 694, 720, 736 and dispatch.py:610. Live:
  64 goal.json files sit next to 222 goal.json.lock files that are never removed.'
- 'room-audit.json: room-outcome-audit:1174 loads the file once, then saves the whole dict 24 times in a pass of up
  to 900 s (TimeoutStartSec=900, every 15 min). review-server:2877 clear_audit_mark does an unlocked
  read-modify-write of the same file. lane-pause.json is written in place by canvas-lane-follow:526,553, and its
  readers (rig-autodispatch:908, review-server:4037) read a parse error as "no pause".'
- 'Live orphans: /var/lib/review-server/settings.json, /opt/stacks/oh-telegram/data/panel-settings.json and 104
  /var/lib/rig-notify/panel-settings.json are md5-identical, were last written Oct 4, and have no reader in code since
  the settings registry. Live corruption traces: state.json.broken-extra-data (Aug 22) and
  /etc/litellm/model-catalog.json.corrupt (Aug 17, truncated).'
acceptance: 'One stdlib-only helper module (atomic write, path lock, read with status, locked update, locked
  append/trim, env-file read/write) exists in one source file and is deployed byte-identical to 109, 104, 105 and the
  sandbox hooks dir (deploy_parity shows equal md5). Every store in the inventory table has exactly one owner module
  named in docs/research/2026-10-07-store-inventory.md, and every writer and reader of that store goes through it.
  A static guard test in rig/run-tests tier 1 fails on any new direct write (os.replace/os.rename, open(...,"w"|"a"|"x")
  to a persisted path, json.dump/yaml.safe_dump to a file, fcntl.flock, mkstemp, shell `>`/`sed -i` onto /etc or
  /var/lib) outside the owner allowlist. Its ratchet baseline reaches zero by the last step. Each step below ends
  with the replaced private code deleted (grep shows 0 hits) and its own live check passing.'
generated_by: measurement
proposed_on: 2026-10-07
estimate_h: 16
triage: "`rigcore/common/filestore.py`, tests/test_store_entry_and_exit.py, 8a3b12c0 (archive: «stores wave 2: one state merge, settings accessors, mailbox…») (stores wave 2), 21f97fc0 (archive: «fix: a mailbox claim renames under the lock post_note holds, so a…») (mailbox), ratchets persisted-writes/reads. Left: steps 6-11 (gateway stores, task files, env, sandbox, panel reads, strict gua... (2026-10-13)"
---

# Every store gets one entry and one exit point

## Why
The owner asked for this on 2026-10-07: "every piece of persisted data needs one central entry point and one exit
point, not a separate implementation in every place". Today only a handful of stores have one. Most files the rig
keeps are written by their own copy of "tmp + replace". About a third of those copies use a fixed tmp name, have no
fsync, take no lock or write in place. Each file is read by its own `json.load` with its own default on error.

These measured faults all come from writers and readers that do not share code:

- **A library project is never claimed.** This happens live, on every dispatch to `components/*` or `libs/*`.
- **The skill hook shares one state file across all rooms.** It has been dead since Sep 27.
- **Goal records lose fields.** A stale read sits outside the lock in 102 call sites.
- **The owner's audit "clear" can be undone.** A 15-minute timer overwrites it.
- **Dispatch can read "no pause" while lanes are down.** The pause file is written in place.
- **The live hosts hold debris:** three identical settings copies, a truncated catalog, a mixed bridge state file,
  and 158 orphan lock files.

The full inventory, with every writer and reader and its file:line, is in
`docs/research/2026-10-07-store-inventory.md`.

The gateway's `config.yaml` and `providers.yaml` are **in progress** in a separate change (`gateway_store`). They
appear in the inventory only; this task does not design them.

## Ranked risks (top 10, evidence in the appendix)
1. **Goal-record lost update.**
   - `save_goal` reads outside `goal_lock`. There are 102 callers, and `bridge.py:5329-5345` is a concrete stale
     write-back.
   - `write_row` is called with no lock at 7 sites.
   - `recall_goal` (`records.py:697-722`) writes a tags-only record over the file after any read error.
2. **Library projects are never claimed** (`rigcore/git.py:546`; live ENOENT in the logs). Two rooms can work the
   same library.
3. **`room-audit.json` lost update** (`room-outcome-audit:1174` / `:243` against `review-server:2877`). The owner's
   clear is undone, and rig-autodispatch keeps refusing the task.
4. **`lane-pause.json` torn read** (`canvas-lane-follow:526`, `:553`; readers `rig-autodispatch:908`,
   `review-server:4037`). Dispatch runs into dead lanes.
5. **The skill hook keys by the wrong field** (`skill-on-tool.py:117`). All rooms share one state file, which has
   been frozen since Sep 27.
6. **Gateway state with two writers and no common lock** (in each case, the last writer silently drops the other's
   learned value):
   - `quota-state.json`: `quota_state.record_kind:435` in the proxy against `quota-watch:824`.
   - `model-limits.json`: `quota_gate.py:723` against `model-plan:2003`.
   - `bench-big.json`: `nim-triage:126` bypasses `tool_probe.update_store`.
   - `probe-spend.json`: three copies of `record_probe_spend`, which truncate in place.
   - `model-catalog.json`: `provider-discover` read-modify-write against the `model-catalog` rebuild.
7. **App host routes and ports.**
   - `sk-traefik-route.py:56-64` does an unlocked read-modify-write and an in-place write, against the per-minute
     expire sweep.
   - `sk-run:679-690` picks a demo port that is written only at `:812`, after the build. `slotenv.port_alloc` already
     solves this.
8. **Task front matter has 12 parsers and 4 severity vocabularies.**
   - `review-server:5076` allows moderate and important; `rig-autodispatch:327`/`:1594` refuses both.
   - `review-server:5217` writes `acceptance:` unquoted, which breaks the YAML readers.
9. **Review mailbox.** `<cid>.json` has two writers that write in place: `review-server:8721` and `rigcore/room.py:356`.
   `decision.json` and `confirm.json` are also written in place. Only `.reviewer.json` and `.ask.json` use `.part`.
10. **Secrets and config files.**
    - `.env` and `panel-token` are written before their chmod: `review-server:7096`, `:6892`, `provider-apply:171`.
    - About 40 `.env` value parsers disagree on quotes.
    - `/etc/rig.conf` has about 25 parsers: first-wins in `rigconf`, last-wins in bash.
    - `rig_conf_write` accepts values with spaces, which breaks every `. /etc/rig.conf`.

Lower risk:
- About 30 state files have no fsync, and their readers return `{}` on a torn read (see the `crash-truncation`
  memory).
- Fixed tmp names.
- Stores that are never pruned: `hooks-state` (255 files), `sk-raw`, `ai-usage`, goal locks.
- Mixed card modes: 229 files at 0600, 227 at 0644.
- The dead `pilot-*.json` writer.
- 5 spellings of a conversation id, and 3 rules for reading `usage_to_metrics`.

## Target
**One generic primitive, one source file.**
- `devtools-stacks/rig-core/rigcore/common/filestore.py`, standard library only, with no import-time side effects.
- It needs its own file because `state.py` loads the bridge state when imported (`STATE = load_state()`), and
  `rigconf.py` exists only on 109.
- It is extracted from the proven `state.save_state` / `records.write_row` / `goal_lock` / `settings._save`. Those
  four become its callers, and their private bodies are deleted.
- Its functions:
  - `atomic_write(path, data, mode)`: mkstemp in the same directory, fsync, chmod before the replace, cleanup in
    `finally`.
  - `locked(path, wait)`: flock on `path + ".lock"`, re-entrant per thread. A timeout raises; it never proceeds
    unlocked.
  - `read_json(path, default)`, returning `(value, status)` with status one of missing / corrupt / unreadable, so
    "unreadable" can no longer pass for "absent".
  - `update_json(path, fn, default)`: lock, read, apply, atomic write. This is the only read-modify-write.
  - `append_jsonl(path, row, keep)`: the append and the trim under one lock.
  - `env_read(path)` / `env_write(path, changes, mode=0o600)`: one quoting rule, with the mode set at creation.
  - `write_in_place(path, data)`: for single-file bind mounts. It writes under the lock and validates before the
    copy.
- The same file is shipped to:
  - 109, as part of the rigcore release;
  - 104 `/usr/local/lib/free-llm/`, which already holds the gateway's shared libs;
  - 105, next to `slotenv.py`;
  - the canvas hooks directory, mounted like `obs_trim.py` is today.

  `rig-ops deploy_parity` compares the md5s. There is one implementation, not one per host.

**One owner per store.** The rule is to grow the module that already half-owns the store:

| store | owner |
|---|---|
| goal records, cards | `rigcore.records`. `save_goal` takes the lock around the read; host scripts use a new `records.iter_goals()` and a read-only recall |
| bridge state | `rigcore.common.state`. Merge every section by key; delete `bridge.refresh_state`'s second merge |
| settings | `rigcore.common.settings`, plus `quiet_window()` and `notice_enabled()` accessors for `notify.py` and `rig-notify` |
| review mailbox | `rigcore.panel.decisions` (`post_*`, and `take` claims the file by renaming it) |
| claims | `rigcore.git` |
| topics, parks | as they are |
| audit, pause and lane-follow files, autodispatch state | one small module each, or the script that owns them, through `filestore` |
| task files | `rigcore.panel.taskfile` and `rigcore.common.checkplan`, merged into one parser and writer. One severity enum; writes go through `split.commit_files` |
| `/etc/rig.conf` | `rigconf.py`, backed by `filestore.env_read` |
| `.env` files | `filestore.env_write` |
| hook state | `hooks-dispatch.py`: load once per tool call, save once |
| gateway stores (once `gateway_store` lands) | `quota_state`, `plan_limits`, `tool_probe` (bench-big and probe-spend), `provider_map` (registry), and `gateway_store` (catalog, `probe.json`) |
| app host | `sk-traefik-route.py` (under a lock), `slotenv.port_alloc` (demo ports), `sk-worktree lease-take` |

No owner may branch on a provider, model or project name.

## Migration order (each step deletes what it replaces)
0. **Guard test, ratchet mode.** `rig/run-tests` tier 1 counts the direct persistence calls per file outside the
   owner allowlist and fails if any count rises. It uses the Python AST for `.py` files and a regex for shell. It
   covers `devtools-stacks/**`, `rig/mcp/**`, and every `rig/*.py` patch script dated after this task. Path literals
   under `/var/lib`, `/etc/litellm` and `/opt/stacks/*/data` may appear only in their owner module. Each later step
   lowers the baseline.
1. **Add `filestore.py`.** Port `save_state`, `write_row`/`goal_lock`, `settings._save` and `card_update` onto it,
   then delete their private bodies. Add `card_update`'s chmod 644.
2. **Fix the live faults, cheap and independent:**
   - claims create the nested directory and take a lock;
   - `skill-on-tool` keys by `session_id`;
   - `lane-pause.json` is written through `atomic_write`;
   - `room-audit.json`'s timer and the panel's clear both go through one `update_json`.
3. **Goal records.**
   - `save_goal` reads under the lock.
   - The 7 unlocked `write_row` callers move to `update_goal`.
   - The tags fallback no longer writes over a file that exists but cannot be read.
   - The host scripts' private readers move to `records.iter_goals()`. That covers review-server (6), rig-autodispatch,
     model-outcomes, room-failures, rig-stale-holds and task-forge, and deletes about 25 copies of the `listdir`
     idiom.
   - `_outofsteps_card_write` and the panel card readers use `card_update` / `card_load`.
   - Lock files are removed along with their record.
4. **Bridge state and settings.**
   - Merge every section by key, and delete the second merge in `bridge.refresh_state`.
   - The panel and host readers use one read-only loader.
   - `notify.py` and `rig-notify` read settings through the accessors; delete the duplicated quiet-hours defaults.
   - The `rig/owner-projects-level` style patch writes go through `settings.write`.
   - Delete the three orphan `panel-settings.json` copies and the two `project-policy.json` copies on the hosts.
5. **Review mailbox and bridge counters.**
   - All 5 panel writers and `room.deliver_review` go through `rigcore.panel.decisions`.
   - The automerge and arbiter daily counters, `notices-read`, `outofsteps-told`, `room-burn` and `gate_flush` go
     through `update_json` / `append_jsonl`.
6. **Gateway stores other than config and policy**, after `gateway_store` lands:
   - `quota-state` and `model-limits` writers share a lock;
   - `nim-triage` uses `tool_probe.update_store`;
   - one `record_probe_spend` replaces the other two;
   - the 13 direct registry reads use `provider_map`;
   - catalog and `probe.json` writes go through their owner;
   - `rig-notify` state goes through `filestore`.
   - Delete the four `_atomic_write` copies and the remaining private sites.
7. **Task files.** One parser and writer and one severity enum; quote on write. Move onto it rig-autodispatch,
   review-server (5 parsers plus `add_task_write` and `move_task_file_committed`), ladder, `brief.acceptance_of`,
   `rig_ops`, task-forge and the rig-overseer drafts.
8. **Config and env.**
   - `rigconf.get` reads through `env_read`.
   - `rig_conf_write`, review-server `env_set`, `rig-stack-env`, `provider-apply env_set_many` and
     `model-setup save_key` write through `env_write`.
   - Delete about 17 gateway `key()`/`env_value()` copies and about 14 inline `rigconf` fallbacks.
9. **Sandbox and app host.**
   - `hooks-dispatch` owns hook state; delete the 4 private load/save copies.
   - `obs_trim.save_raw` creates files with `O_EXCL`.
   - `ai_command.count_use` takes a lock.
   - `sk-traefik-route` holds a flock around its cycle.
   - `sk-run` gets its demo ports from `slotenv.port_alloc`.
   - Add an `sk-worktree lease-take` command.
   - Page the roster, and give it a pid tmp name.
   - Prune `hooks-state`, `sk-raw` and `ai-usage`.
   - Delete the `pilot-*.json` writer.
10. **The panel reads through the owners, and a derived value is computed once.** Owner, 2026-10-07: «зчитування
    даних для панелі ж також є в нас на виправлення в одне місце?»
    - `review-server` holds about 130 direct reads (`open(`, `json.load`, `yaml.safe_load`, ssh/HTTP to 104). Each goes
      through the store's owner module (or the gateway's API for 104 data); none parses a store itself.
    - Values derived from several stores have one function each, used by the bridge, the dispatcher and the panel
      alike. Known duplicates:
      - "merge ready": `parked.waits_for_merge:249`, `bridge.merge_allowed`, `auto_merge_pass` (`bridge:4970`), and
        the panel;
      - room state and stage;
      - provider state and spent/needs-owner;
      - lane heads and pause.
      The panel shows what the bridge decides, never a re-derivation that can disagree with it.
    - The guard test also counts direct reads in `review-server` and `rigcore/panel/*` outside owner modules (ratchet,
      then strict).
11. **Make the guard strict.** The baseline is 0, and the allowlist holds the owner modules only.

## Acceptance
- `filestore.py` exists once in the repo and is md5-equal on 109, 104, 105 and in the hooks mount
  (`rig-ops deploy_parity`).
- Each step's live check:
  - **Step 2:**
    - a dispatch to a `components/*` project logs no `claim: [Errno 2]` and leaves a claim file;
    - two rooms in a row each get their own `hooks-state/<session_id>.json` with their own `tool_skills`;
    - a panel clear on `room-audit.json` survives the next `room-outcome-audit` pass.
  - **Step 3:** `grep -c` finds no `write_row(` outside `records.py`/`filestore.py`; no host script opens
    `.goal.json` itself; the number of lock files equals the number of goal records.
  - **Step 6:** `grep -rn "def _atomic_write" devtools-stacks/litellm` returns nothing.
  - **Step 7:** a task created from the panel with each severity in the one enum is accepted by rig-autodispatch;
    an `acceptance:` holding `: ` and `#` round-trips through every reader.
  - **Step 10:** the panel shows the bridge's own merge-ready, room-state and provider-state values (one function each); `review-server` has no direct store read outside owner modules.
  - **Step 11:** the guard test is strict with an empty baseline, and adding `os.replace(` to any non-owner file
    fails tier 1.
- The inventory appendix is updated at each step: each store's owner, and its writers and readers reduced to that
  owner.
- No owner module contains a provider, model or project name in a conditional.

## Out of scope
- How `/etc/litellm/config.yaml` and `providers.yaml` get their single writer (`gateway_store`, in progress). Step 6
  waits for it and builds on it.
- Moving stores between hosts, and changing any file format beyond what one owner needs.

## Depends on
- `gateway_store` (config.yaml and providers.yaml), for step 6 only.

## Progress (2026-11-10)

Moved onto filestore: the panel's notices-read state (`panel.notices`), the bridge users file (`panel.settings`), the demo state
(`panel.mcp_demos`), rig-autodispatch's last decision and state (write and read). `tests/persisted-writes-ratchet.json` lowered by 12
(those four files leave it). Still open: steps 6-11 as listed (258 sites, most in core, the app host and the hypervisor scripts).

## Progress (2026-11-10, batch 2)

`tests/persisted-writes-ratchet.json` 258 -> 177 (the installed tree scanned 266: rig-baseline-follow and rig-opencode had come in unbaselined).
89 rig sites now go through filestore: every tmp + replace JSON state of the 109/serv1/105 host scripts (canvas-watch, mega-revert-watch,
model-watch-notify, rig-gateway-watch, rig-idle-alarm, shared-checkout-write-watch, site-watch, rig-apphost-guard, rig-baseline-follow,
rig-host-memory, rig-inventory-local x2, rig-opencode, rig-overseer state and key file (0600 from the temp file on), rig-vhost-nfs-guard,
rig-worktree-gc, shared-perms-guard x2, sk-worktree-rooms, pilot-room-flag, project-brief, project-map, project-notes-publish,
project-shapes, oh-hooks-apply, oh-topology-skill), the app host's projects-root-watch, sk-demo.py, sk-mem and slotenv's slot meta, the hook
state of big-read-guard / dedupe-reads / obs-cap-guard and git-guard's hook files (filestore.py now ships beside the hooks: rig-ship target,
the stale Oct 7 copy there is replaced), oh-model-bench's result, and the panel's provider request, task-close outcome and worktree `.git`
pointer. Every file still counted has its reason in the ratchet's `why` (120 rig sites: streams and journals, create-only `x` opens, the slot
engine's own locks, the notifiers that must work without the shared libs, the hypervisor's self-contained backup/self-update, sandbox and
container code with no filestore, installers; 57 core sites point at `free-llm-core-2026-11-10-the-core-tools-write-through-filestore`).
Not done: step 7 (task files: one parser/writer), step 8 (env/rig.conf writers), step 10 (panel reads), step 11 (strict, baseline 0).

## Progress (2026-11-10, batch 3: steps 7, 8, 10, 11)

- **Step 7 (task files): done.** `rigcore.common.taskfile` was already the one parser and writer with one severity enum (rig-autodispatch
  reads through `dispatcher.taskstate.front_matter = taskfile.read_flat`, rig_ops through `taskfile.parse`/`set_fields`). The last hand
  copies of "where a front matter ends" went: `panel.taskedit._fence` is `taskfile.fence`, the brief's skill reader and the gate's title use
  `taskfile.split`. `tests/test_taskfile_one_owner.py::test_no_module_finds_a_front_matter_fence_by_hand` fails on a new one; the two kept
  are not task files and cannot import rigcore (oh-hooks-apply: sub-agent definitions; skill-on-tool.py: the sandbox hook).
  `taskdone`'s shell `sed` stays: it reads `status:` of a file on the base branch through git, the shell form of `taskfile.place_of`.
- **Step 8 (env and rig.conf): done for the rig.** Writers were already `envfile.set_values` / `rigconf.set_values` (rig_conf_write,
  review-server env_set, rig-stack-env). Readers moved onto `envfile`: room-preview-gc and project-shapes (SK_SSH_HOST), canvas-llm-profiles,
  oh-model-bench, projects-root-watch (its private rig.conf parser deleted); the dead sk-run `PROJECTS=` fallback (it read the literal
  `${SK_CANON:-$(...)}`) deleted from projects-root-watch and app-vendor-guard. `tests/test_config_files_have_one_reader_and_one_writer.py::
  test_env_values_are_parsed_by_envfile_outside_the_named_exceptions` names the 7 kept parsers with their reason (notifiers and the
  hypervisor's self-update/backup/pull must run without the shared libraries; split.py runs in the bridge container). The core's ~17
  `key()`/`env_value()` copies belong to `free-llm-core-2026-11-10-the-core-tools-write-through-filestore`.
- **Step 10 (panel reads): done.** `tests/persisted-reads-ratchet.json` is at 1 (review-server's `json.load(response)`, an HTTP body, not a
  store); lane pause, lane heads and merge-ready have one function each (`tests/test_panel_reads_through_owners.py`); provider state has one
  rule (`panel.provider_state.provider_view`); room statuses one table (`common.places`, the five disagreements wait for the owner:
  `rig-core-2026-11-10-the-owner-decides-what-each-room-status-means`).
- **Step 11 (strict guard): partial.** `tests/test_persisted_writes_ratchet.py::test_strict_every_counted_site_is_an_exception_with_its_reason`:
  a direct write is allowed only in filestore or in a file the baseline names with a reason; a regenerated baseline keeps the reasons; a
  core site names the core task. Ratchet 153 after the core filestore ship of the same day (120 rig sites, every one a named exception:
  streams, create-only opens, the slot engine's locks, tools that must run without the shared libs, sandbox code; 33 core sites in 6 files,
  model-plan-replay 18 of them, each naming the core task or the core's copy of the installer). The baseline reaches 0 only if those
  exceptions are given up, which this task does not ask; what is left is the core's 33.
