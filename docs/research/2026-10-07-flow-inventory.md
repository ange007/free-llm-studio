# Every flow and resolver that decides the same thing twice (2026-10-07)

This is the appendix to `docs/TASKS/proposed/rig-core-2026-10-07-every-flow-has-one-builder.md`. It does not
repeat the persisted-store audit; see `docs/research/2026-10-07-store-inventory.md`.

**How it was made.** Read-only audit of `origin/main` 3fef7ca (archive: «file: every persisted store gets one entry and one exit point»), plus `ls`/`grep`/`md5sum`/`systemctl`/
`journalctl`/`docker inspect` on 109. Nothing was run locally and nothing was changed. Area sweeps were done
by four sub-agents. Every row marked **V** was re-checked by hand. Line numbers are from 3fef7ca.

**Prefixes.**
- `RC/` = `devtools-stacks/rig-core/rigcore/`
- `HS/` = `devtools-stacks/host-scripts/`
- `RS` = `HS/review-server`
- `RA` = `HS/rig-autodispatch`
- `CM` = `devtools-stacks/conversation-mcp/server.py`
- `bridge` = `devtools-stacks/oh-telegram/bridge.py`

**Risk codes.**
- **LW** = live-wrong now.
- **LT** = latent: the paths agree today and break when one side changes.
- **C** = cosmetic.

## 1. Room creation

### Entries

| entry | calls | builder |
|---|---|---|
| Panel "dispatch" button | `RS:6079 dispatch_task` | **B2** (review-server payload `RS:6200-6230`) |
| rig-autodispatch | `RA:600 dispatch()` POSTs `/api/dash/task` | B2 |
| Telegram `/new` | `bridge:7762` | **B1** `RC/dispatch.py:434 start_conversation`, settings-built, `pick_profile` |
| Telegram `/next` (handoff) | `bridge:2951` | B1, settings-built, no `inherit_from`, no profile |
| Telegram new project | `bridge:8752` | B1 |
| Queue drain | `oh-telegram/goal-watch.py:112` | B1, `force=True`, `tier` from the queue file |
| Size-ceiling / clean-round heir | `RC/handover.py:621 _hand_over` (callers `:582`, `:1031`) | B1, `agent_profile=heir_profile(cid)`, `tier=None` |
| Fix-round heir | `RC/handover.py:1031` with `heir_lane=worker` | B1 |
| Findings room | `RC/review/reviewer.py:173` | B1, `heir_profile` |
| Reviewer | `RC/review/reviewer.py:404` | B1, profile `reviewer`, `tools_profile="review"`, `tier=lane` |
| Conflict resolver | `RC/merge/conflicts.py:171` | B1, profile `resolver`, `tools_profile="lite"`, `tier="reasoning"` (literal) |
| Smoke test | `HS/rig-update:1243` | its own minimal body (fine: a probe, not a room) |

Scout and splitter (`RC/scout.py`, `RC/split.py`) create no rooms. They write stage task files, which then go
through B2.

### Where B1 and B2 differ (V)

| field | B1 `start_conversation` | B2 `dispatch_task` | risk |
|---|---|---|---|
| agent profile | `agent_profile` argument (heir/role) or none, in which case it is settings-built with `TOOL_PROFILES` + `pick_profile` (`RC/dispatch.py:32`, `:189`) | `dispatch_agent_profile` (`RS:5692`), which uses `worker_tool_profile`, then `agent_profile_for` (`RS:5663`), then `PROFILE_FALLBACK` | LT: three vocabularies. `LIBRARY_TREES` is defined twice (`RC/dispatch.py:112`, `RS:5646`). Libraries map to `worker-lib` (heir) or `frontend` (panel fallback) |
| standing instruction | `agent_launch_additions.system_message_suffix_append` next to `agent_profile_id` (`RC/dispatch.py:543-545`), or appended into the settings suffix (`:296-300`) | `dispatch_agent_settings` (`RS:5522`) **removes `agent_profile_id`** and sends the global settings (`RS:6264-6278`) | **LW (V).** `actions.log` has 4× "agent profile NOT applied": 2026-09-23, and 2026-10-06 21:15, 21:19 and 22:12. On 21:15 room 4e08d1e3 was chosen `worker-lib` and ran on the settings |
| working_dir | `CANVAS_PROJECT_ROOT + "/" + project` (`RC/dispatch.py:357`). The code default is `/projects`; live it is `/workspace` from `.env` | the literal `"/workspace/" + project` (`RS:6202`, 5 `"/workspace/" +` sites, about 15 `/workspace` sites in all) | LT. The canvas mounts `/mnt/mega` at both `/projects` and `/workspace` (V) |
| lane | `tier` argument, then `profile_room_llm` (`:146`) or `switch_profile` (`:920`): `"litellm_proxy/" + tier`, with `-fbN` stripped | `first_rung_lane` (`RS:1961`), applied by `re.sub(r"[^/]+$", rung, model)` (`RS:6347`), checked against `/model/info` | LW, see §7 |
| room key | none. `room_key_for(new cid)` falls back to the shared `LITELLM_KEY` (`:164`, `:328-335`) | `room_keys.mint` → `switch_llm` → `remember` (`RS:6319-6400`); `LITELLM_API_KEY` secret | LW (accounting), see §4 |
| spend header | `gateway.spend_metadata("bridge-room", room, task=title[:60], project)` (`RC/gateway.py:13`, `RC/dispatch.py:473`) | `room_keys.caller_header("room", task=<slug>, room)` (`HS/room_keys.py:576`), no `project` | LW: one task's rows appear under two task names and two caller names |
| client tools | `ASK_TOOL_SPEC` (chat rooms only) + extras + `OUTCOME_TOOL_SPEC` (`:555-559`) | `[OUTCOME_TOOL_SPEC]` (`RS:6229`), imported from rigcore | C |
| secrets | `AUTOMATION_API_KEY` = the canvas session key (`:358-380`) | `LITELLM_API_KEY` = the room key (`RS:6377`) | C |
| hooks | `HOOKS_PATH=/hooks.json` (`RC/common/config.py:124`), refused when empty | `HOOKS_SOURCE=/root/canvas-workspace/hooks.json` (`RS:4428`), plus a stored-guard read-back (`room_guard_stored`) | C: the same file through a mount. Only B2 reads the guard back |
| create retry | none | `CREATE_ATTEMPTS=3`, plus a worktree sweep (`RS:5798`, `:6278-6300`) | LT: B1 rooms fail on the 30 s worktree timeout that B2 retries |
| max_iterations | server default, `REVIEW_ITERATIONS=80`, or `CONFLICT_ITERATIONS=100` | literal `300` (`RS:6209`) | C |
| goal | `records.set_goal` with `GOAL_ITERATIONS=200` (`RC/dispatch.py:701`), so redrive applies | no goal: the brief is POSTed as an event, then `/run` (`RS:~6555-6572`) | LT: panel rooms are never redriven, but their heirs are |
| claim / admission | `admission.may_start` + `git.claim_projects` | `dispatch_project_guard` + `room_preflight` + `rig_origin.check_and_fix` | LT: two admission paths (only partly the same rule, `common.places.admit`) |
| tags | `tags_mirror` via `save_goal` (`projects` plural); `agentprofile`, `lineage` | `source`, `task`, `project`, `projects`, `agentprofile` (`RS:6215`, `:6427`) | LT: `handover.py:~700` re-derives the singular `project` from the parent's tags |

## 2. Task handover: the brief and the goal

| builder | used by | DONE WHEN | steps / ASSUMPTIONS / stage-0 red notice | skills, RULES, language | plan file | source of the task text |
|---|---|---|---|---|---|---|
| `worker_brief` (`RS:4205`) + `brief_language` | panel, rig-autodispatch | yes (`prompts.done_when`) | yes | yes | no | `task_front` (`RS:4130`, YAML), read fresh |
| `prompts.task_block` (`RC/common/prompts.py:77`) via `check.task_block_for` | heir (`handover.py:562`), fix round (`reviewer.py:113`), clean round (`common/handover_note.py`) | yes | **no** | FINISH line only | yes | `task_facts` (`RC/gate/check.py:102`), read from the base branch once and cached in `row["task_facts"]` |
| `review/brief.build` | reviewer | acceptance + check, worded differently | n/a | own | n/a | `acceptance_of` (`RC/review/brief.py:48`, regex) + `checkplan.field` |
| `CONFLICT_BRIEF` | resolver | no | n/a | n/a | n/a | `task_objective(row)`, cut to 1200 chars |
| findings literal (`reviewer.py:~150-170`) | findings room | no | no | no | no | open findings only |
| free text | Telegram `/new`, `/next`, new project, queue | no | no | no | no | the user's text |

**Divergences.**
- **The stage-0 heir (LW for stage-0 tasks).** A task with `check_expect: runs` that hands over loses the
  "red is expected" notice, so the heir may "fix" the check.
- **A stale DONE WHEN (LT).** `task_facts` is cached from the base branch. Edits to `check:` or `acceptance:`
  after the first gate read never reach heirs, fix rounds or redrives. When the task file is not on base yet,
  `task_facts` returns `{}` and DONE WHEN is dropped.
- **Three parses of the same front matter (LT).**
  - The three: YAML `task_front`, line-based `checkplan.field` (`RC/common/checkplan.py:31`), and regex
    `acceptance_of`.
  - `field()` keeps a `>-`/`|` prefix that YAML folds. 0 of 53 acceptance fields and 0 of 24 check fields on
    109 use one today.
  - Other parsers: `RA:1431 front_matter`, `RS:2533` (a copy of it), `RC/common/text.py:15`, and
    `RC/panel/taskfile.py:23`.
- **Two goal pushers and two redrive loops (LT).**
  - The goal pushers are `records.set_goal` (`RC/records.py:420`) and `room.push_goal` (`RC/room.py:378`), with
    different busy semantics.
  - The redrive loop runs twice: `bridge:6997` and `goal-watch.py:825`.
- **Evidence paths (C).** No brief names `evidence:`; it is read only for overlap checks (`RS:723`).

## 3. Sub-agents

| item | evidence | risk |
|---|---|---|
| Repo copies | `devtools-stacks/oh-subagents/*.md` and `devtools-stacks/openhands/oh-subagents/*.md`, 10 files each with the same md5 | C (a duplicate) |
| Deploy | `HS/oh-provision:238` copies to `/root/oh-subagents`, which is mounted into the bridge as `/subagents` (`oh-telegram/compose.yaml`, `RC/common/config.py:120`). Only the retired `canvas_agent_definitions` (`RC/dispatch.py:215`) reads it | LW: the deploy goes nowhere |
| What the canvas loads | `/root/.openhands-canvas/agents` (`RC/dispatch.py:575-579`). Live (V): 8 `.md` files and 9 `.bak-*` files written by `rig/*.py` patches, such as `.bak-subagents-inherit-the-rooms-key-until-the-profile-path-decrypts`. **0 of 8 match the repo by md5. `implementer.md` and `implementer_writes_tests.md` are absent live** | LW (drift) |
| Hooks line | `HS/oh-hooks-apply:102-130` writes a generated `hooks:` line into the live files | LT (a second writer of the same files) |
| Model and key | `model:` names a canvas LLM profile (`bulk`, `plan`, `review`). Those profiles carry the shared key and `usage_id: default`. `default.md` inherits the parent's LLM, so it gets the room key | LW (accounting): sub-agent spend escapes the room's key budget and rpm cap |
| Spend header | `canvas-workspace/rig-tools/canvas_ui_tool.py:56-190` copies the parent's header as `caller: subagent` + `parent_caller`. The repo and `/root/canvas-workspace/rig-tools` share md5 49419c52; which copy the canvas loads was not confirmed | unverified |

## 4. Keys and secrets

| secret | readers and names | divergence | risk |
|---|---|---|---|
| Per-room gateway key | minted only at `RS:6319`. Revoked at `RS:3023`, `:5948`, `:6126`, `:6367`, `:8539` and `HS/room-outcome-audit:144`; swept by `room_keys.reap` (`:528`) and `sweep_profiles` (`:769`). Read back by `RC/dispatch.py:834 room_key_for` and `CM:145` | Heirs, fix rounds, findings rooms and reviewers get none (`RC/handover.py:710-722`, `reviewer.py:451-456`). The `roomkey-` profile-name rule is written 3 times (`room_keys.py:625`, `RC/dispatch.py:829`, `CM:145`) | LW (accounting) |
| Reaper input | `room-outcome-audit:1395` uses `search?limit=30`; `room_keys.reap` docstring (`:536`) says "must be the *whole* list"; `room_keys.live_rooms` pages (`:737-766`) | The canvas store holds 97 conversations (V) | LT → LW: a keyed room outside the newest 30 is revoked while it runs |
| Shared gateway key `LITELLM_KEY` | oh-telegram, conversation-mcp and snippet-mcp `.env` (md5 identical live); 8 canvas profiles (baked by `canvas-llm-profiles:272-296`); `.env` read directly by `RS:1745`, `HS/canvas-llm-profiles:158`, `HS/ai:38`, `RA:163` | Copied by hand (`rig-stack-env:313`). `RS:1744` says "there is no second copy to keep in step" | LT (a rotation leaves stale copies) |
| Canvas session key | `LOCAL_BACKEND_API_KEY`/`SESSION_API_KEY` read by `RS:1845`, `canvas-lane-follow:106`, `canvas-verify:45`, `canvas-mcp-servers:211`, `canvas-llm-profiles:203` and `rig-update:1049`; `CANVAS_SESSION_KEY` read by `RC/common/config.py:23`, `CM:31` and `snippet-mcp/server.py:29`; handed to rooms as `AUTOMATION_API_KEY` (`RC/dispatch.py:377`) | Three names. Live: set in oh-telegram (matches the canvas), **empty** in conversation-mcp and snippet-mcp. It works only while the canvas does not enforce it | LT |
| Webhook token | `WEBHOOK_TOKEN` (`RC/common/config.py:512`), but `X-Bridge-Token` is hardcoded in `agent-canvas/compose.yaml:45` and scraped by `rig-stack-env:194` | Two places hold the value; md5 equal live | C |
| Master key | about 12 private parsers of `/etc/litellm/.env` (listed in the store inventory) | quote handling differs | C (see the store task, step 8) |
| Panel token | the path `/var/lib/review-server/panel-token` is literal in 5 scripts; `RA:155` builds it from its own state dir | — | C |

## 5. Paths and addresses

| datum | resolvers | divergence | live | risk |
|---|---|---|---|---|
| `SK_MCP_URL` | `RC/common/config.py:394` (env, then derived from other env URLs); `canvas-mcp-servers:169` and `model-score:74` (rigconf); `oh-verify-infra:16` (bash env, localhost) | Host-side rigcore (rig-autodispatch, review-server) has neither env nor rigconf | **V:** 7× "SK_MCP_URL не заданий" in `journalctl -u rig-autodispatch` over 3 days (last 2026-10-06 22:12). The unit has `Environment=` empty and no EnvironmentFile. `/etc/rig.conf` and the bridge container have the value | **LW**: `onbase.dispatch_verdict` cannot run its ServerKit check on the host |
| review-server unit | repo `devtools-stacks/systemd/review-server.service` has `EnvironmentFile=-/etc/rig.conf` | **V:** the live unit has no EnvironmentFile, plus literals `PROJECTS_ROOT=/mnt/mega` and `LITELLM_URL=http://…:4000` | drift | LT |
| `LITELLM_URL` | `config.py:246` (env only); `RS:1743` (rigconf, default 127.0.0.1); `RA:1727 _rig_conf` (private parser); `rig-overseer:128`, `canvas-llm-profiles:153`, `room_keys:107` (rigconf, derived); `model-watch:106`, `model-prune:81` (own env, localhost); `ai:35` (`_from_file`) | four resolvers, three fallbacks | values equal today | LT |
| canvas URL | `CANVAS_BASE_URL` (bridge, CM, snippet-mcp; default `http://agent-canvas:8000`); `CANVAS_URL` (`RS:1736`, `RA:190`, `canvas-watch:34`; localhost or 127.0.0.1) | two names; `rigcore.canvas` imported on a host would dial `agent-canvas` | — | LT |
| panel URL | `PANEL_BASE_URL` (`config.py:455`), `PANEL_URL` (`RA:153`), `REVIEW_URL`/`REVIEW_PORT` (`config.py:332`, `RS:64`); 8099 is a literal in 3 places | two names for one datum | — | C |
| `PROJECTS_ROOT` | `RS:57` (env only); `RS:1749` (rigconf); `RA:172` (env only) | the same file uses two precedences | equal today | LT |
| `CANVAS_PROJECT_ROOT` | code default `/projects` (`config.py:31`); compose default `/workspace` | B2 ignores it (§1) | `.env` = `/workspace` | LT |
| `SNAP_DIR` | `RUN_SNAP_DIR` (core, beside `STATE_PATH=/data/state.json`); `SNAP_DIR` (`RS:58`, `/opt/stacks/oh-telegram/data/run-snapshots`); `AUTODISPATCH_GOAL_DIR` (`RA:536`) | three names. A host call into `rigcore.records` without `snap_dir=` reads `/data/run-snapshots` | review-server passes `snap_dir=` (`RS:1993`) | LT |
| hooks file | `HOOKS_PATH` (bridge) / `HOOKS_SOURCE` (`RS`) | two names, one file through a mount | — | C |
| conversation store | `CANVAS_STORE` (`canvas-watch:35`) / `CANVAS_CONVERSATIONS` (`RS:5878`) | two names, same literal | — | C |
| private rig.conf parsers | review-server's fallback class, `RA:1727`, `ai`, `sk-traefik-route`, `slotenv.py`, `sk-run` (bash `.`); `rigconf.py` is installed on 109 only | precedence differs (first-wins vs last-wins; see the store inventory) | 104 has `/etc/rig.conf` but no rigconf; 105 has rig.conf with no URLs | LT |

## 6. Project identity and settings

| decision | resolvers | divergence | risk |
|---|---|---|---|
| project list | `RC/git.py:177 _discover_projects` (canvas API, skips `project`); `RS:3525`, `:6792`, `:7365` (three copies of a two-level `listdir`, only one checks `isdir`); `oh-hooks-apply:34` (skips `shadow-git`, `devtools`, `project`, `backup`); `project-shapes:217`; `project-map:417` (manifest-based); `canvas-worker-profiles` `PROJECT_TREES` | the exclusion lists differ | C today |
| level / policy | one store, `/var/lib/rig/settings.json`. `settings.dispatch_level` defaults to `off` (`RC/common/settings.py:332`); `records.project_policy` defaults to `auto-review` (`RC/records.py:982`) | deliberate (it is documented) | none |
| shape | one generator, `project-shapes`. Read by the bridge (`RC/canvas.py:147`, union over projects, ignores `.serverkit`, never refreshes) and by `RS:5575` (one project, `.serverkit` too, refreshed on each dispatch, `RS:5645`) | bridge rooms use a shape that can be stale | LT |
| toolchain / test command | `RC/scout.py:135 project_test_command` and `:531 project_kind`; the `project-shapes` `.rig/toolchain` | a second detector | LT |
| tool profile | see §1. A php+served project's heir with no `agentprofile` tag falls to `pick_profile` and gets `dev+browser`, not `worker-app` | LT (tool set and cost) |

## 7. Lane and model

| decision | resolvers | divergence | risk |
|---|---|---|---|
| first lane | `RS:1961 first_rung_lane` (`ladder.first_rung`: the scout's `lane:`, then size, then file count). Bridge chat rooms use `DEFAULT_WORK_TIER="code"` (`RC/lanes.py:458`). The resolver uses literal `reasoning` (`conflicts.py`) | only the panel uses the task-based lane | LW (see heirs) |
| lane to model | `re.sub(r"[^/]+$", lane, model)` (`RS:6347`); `"litellm_proxy/" + re.sub("-fb\d+$", "", tier)` (`RC/dispatch.py:161`); `switch_profile` (`:920`); `CM:187 switch_model` (own) | three mappers | LT |
| heir lane | `handover.py:582` passes no `heir_lane` and uses `tier=None`, so the heir is on its profile lane; `handover.py:1031` passes `worker=conversation_model(parent)` | the size-ceiling heir loses a scout-routed or first-rung lane | **LW** |
| dispatch budget gate | `RA:1169 dispatch_lane` reads the canvas active profile's `llm_profile_ref` ("lanes are not chosen per task on this rig") | false since worker profiles and first rung exist. The gate prices lane A while the room runs on lane B. Live: 63 "first rung" lines, routed to `fast`/`strong` | **LW** |
| escalation | `RC/lanes.py:23 stronger_tier` (`code, plan, reasoning, review, plan-paid`, no `strong`); `RC/review/reviewer.py:943 ESCALATION_LANES` (`strong, reasoning, plan-paid`); `RC/lanes.py:385 rotate_worker` (`ladder.build_ladder`); `CM:121-122` `TIERS`/`PAID` (no `strong`, no `last-chance`) | four ladders. `LAST_CHANCE_LANE` is defined at `RC/dispatch.py:881` and `RC/common/ladder.py:20` | LT |
| MCP switch | `CM:187` sends no `sdk_llm_patience`, does no read-back, and does not record into `model_switches` | a self-switched room loses its retry settings and escapes the fail accounting | LT |
| reviewer lane | `review/independence.pick_for_task`. It reads the author's model from spend rows by key alias, so for keyless heirs and bridge rooms it uses the lane head, not the model that answered. `review/static.py:155 next_review_lane` is dead code | the independence check is approximate | LT |
| ai_command | `canvas-workspace/ai_command.py` + `ai-tasks.json`: a fixed lane per task, from data | none found | — |

## 8. What could not be verified
- Which `canvas_ui_tool.py` the running canvas loads.
- Whether the reaper has already revoked a live room's key.
- Whether the canvas will start enforcing the session key.
- How often a task file's `check:` changes after the first gate read.
- The shape file's age on the bridge mount.

**A credential appeared in an audit transcript.** One sub-agent's `docker inspect agent-canvas | grep ^OH_`
printed `OH_SECRET_KEY` and the bridge webhook token into its own transcript. Neither value is in this file.
The owner decides whether to rotate them.
