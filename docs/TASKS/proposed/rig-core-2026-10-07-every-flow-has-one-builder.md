---
id: rig-core-2026-10-07-every-flow-has-one-builder
severity: critical
priority: P0
project: free-llm-studio
source: measurement
evidence:
- 'Audit of origin/main 3fef7ca (archive «file - every persisted store gets one entry and one exit point») plus read-only ls/grep/md5sum/systemctl/journalctl on 109 (2026-10-07). Full
  inventory in docs/research/2026-10-07-flow-inventory.md. There are two builders for a room create request:
  rigcore/dispatch.py:434 start_conversation (Telegram, queue, heirs, fix rounds, reviewers, resolvers) and
  review-server:6079 dispatch_task (the panel button and rig-autodispatch, which POSTs to it,
  rig-autodispatch:600). They differ in profile choice, standing instruction, lane, key, spend header,
  working_dir, max_iterations, goal and brief.'
- 'Live, 109 /var/lib/review-server/actions.log: "agent profile NOT applied" 4 times (2026-09-23 and three times on
  2026-10-06). Each time the panel chose worker-lib, then dropped it because a standing instruction is set, and
  the room was built from the global settings (review-server:6264-6278). On 2026-10-06 21:15 room 4e08d1e3 ran
  that way. The bridge sends the same instruction next to agent_profile_id through agent_launch_additions
  (rigcore/dispatch.py:539-546), so the canvas does accept both together.'
- 'Live, 109: journalctl -u rig-autodispatch over 3 days has 7 lines saying "SK_MCP_URL не заданий" (last at
  2026-10-06 22:12). rigcore/common/config.py:394 reads env only; the rig-autodispatch unit has an empty
  Environment= and no EnvironmentFile; /etc/rig.conf holds the value. The live review-server unit has drifted
  from devtools-stacks/systemd/review-server.service: it has no EnvironmentFile=-/etc/rig.conf and carries
  PROJECTS_ROOT and LITELLM_URL as literals.'
- 'Lane: rig-autodispatch:1169 dispatch_lane prices the lane of the canvas active profile ("lanes are not chosen
  per task on this rig"). But the panel picks a worker profile (review-server:5692) and then a first-rung lane
  (review-server:1961, applied with a regex at :6345). actions.log has 63 "first rung" lines, some routed to
  fast or strong. The size-ceiling heir (rigcore/handover.py:582) passes no heir_lane, and start_conversation
  never calls first_rung, so the heir drops back to its profile lane.'
- 'Keys: only the panel path mints a room key (review-server:6319). An heir, fix round, reviewer or resolver
  runs on the shared key (dispatch.py:164 room_key_for(<new cid>) finds no roomkey profile). The spend header
  is built two ways: rigcore/gateway.py:13 (caller bridge-room, task = title[:60], project) and
  room_keys.py:576 (caller room, task = slug, no project). room-outcome-audit:1395 hands room_keys.reap a
  30-room list, although reap (room_keys.py:536) requires the whole list; the canvas store on 109 holds 97
  conversations.'
- 'Sub-agents: the repo has two identical sets (oh-subagents/, openhands/oh-subagents/), and they are deployed
  to /root/oh-subagents, which nothing reads. The canvas reads /root/.openhands-canvas/agents, which rig/ patch
  scripts edit in place (9 .bak-* files). 0 of 8 live files match the repo by md5, and implementer.md is
  missing live.'
acceptance: 'One room-spec builder in rigcore (a RoomSpec built from a role and a task, then one create
  function) is called by every entry: panel, rig-autodispatch, Telegram, queue, heir, fix round, findings
  room, reviewer and resolver. review-server dispatch_task keeps only its HTTP/preflight shell and calls it.
  Its private payload, first_rung_lane, dispatch_agent_settings, agent_profile_for/LIBRARY_TREES and
  OUTCOME-tool wiring are deleted. One resolver each owns profile choice, initial and escalation lane,
  key/spend header, brief and config lookup. A config resolver reads env, then /etc/rig.conf through
  rigconf, with the same precedence on 109, 104, 105 and in containers. A static guard in rig/run-tests
  tier 1 fails on a second create body, a second spend-header builder, a lane literal outside the lane
  owner, or an os.environ read of a rig.conf key outside the resolver. Live checks: a panel dispatch with
  a standing instruction runs on the chosen worker profile; rig-autodispatch logs no "SK_MCP_URL не
  заданий" for 7 days; an heir starts on its predecessor''s lane and spends under a key or header naming
  the same task slug; deploy_parity shows the live sub-agent files equal to the repo.'
generated_by: measurement
proposed_on: 2026-10-07
estimate_h: 6
triage: "steps 6-8 open: worker_brief still review-server:4049, two oh-subagents dirs, flow-builders-ratchet.json not strict (4+2+1 create sites) (2026-10-13)"
---

# Every flow has one builder

## Why
The owner asked on 2026-10-07 whether room creation, task handover and sub-agents share code. He also asked
whether keys and paths always come through one entry point, so they stay current. They do not. The persisted
stores are covered by `rig-core-2026-10-07-every-store-gets-one-entry-and-exit-point`. This task covers the
**decisions and runtime data** that more than one code path produces.

The biggest split is the room itself. Two builders make a canvas create request:
- `rigcore/dispatch.py:434` `start_conversation`. Every bridge entry uses it: Telegram `/new`, `/next` and
  new-project, the goal-watch queue, the handover heir, the fix round, the findings room, the reviewer and the
  conflict resolver.
- `review-server:6079` `dispatch_task`. The panel button uses it, and so does rig-autodispatch, which POSTs to
  it.

Each builder decides on its own the profile, the standing instruction, the lane, the key, the spend header,
the working directory, the step limit, the goal and the brief. Some of these differences are breaking things
live today:

1. **The panel drops the chosen worker profile whenever a standing instruction is set.** This happened 4 times
   live, the last three on 2026-10-06. The bridge does not have this problem.
2. **The on-base ServerKit check never runs on the host.** `rigcore.common.config` reads `SK_MCP_URL` from the
   environment only, and the host units do not get it. There are 7 log lines about it in 3 days.
3. **The autodispatch budget gate prices a lane the room will not run on.** It reads the active profile's
   lane, while the panel switches the room to a worker profile and then to a first-rung lane.
4. **Lane, key and spend attribution are lost at the first heir.**
   - The heir starts on its profile's lane, not its predecessor's.
   - It spends on the shared key.
   - Its spend rows name the task by title, while the panel's name it by slug.
5. **The room-key reaper is given a 30-room list.** Its own contract asks for the whole list. A keyed room older
   than the newest 30 would lose its key while it runs.
6. **The sub-agents the canvas runs are not the ones in the repo.** The repo copies are deployed to a
   directory that nothing reads.

Other duplicates have not failed yet, but are only waiting for one side to change:
- three profile vocabularies;
- three escalation ladders, plus a fourth lane list in conversation-mcp;
- six brief builders, which hold three different parses of the task file;
- about six private `/etc/rig.conf` parsers next to an env-only core;
- two names for the canvas URL and three for its session key;
- the gateway key copied by hand into three stack `.env` files and baked into eight canvas profiles.

The evidence for each, with file:line, is in `docs/research/2026-10-07-flow-inventory.md`.

## Ranked risks (top 10)
1. **Panel profile vs standing instruction.** `review-server:6264-6278` pops `agent_profile_id` and sends the
   global settings. `rigcore/dispatch.py:539-546` sends `agent_launch_additions` with the profile. Live:
   4× "agent profile NOT applied"; room 4e08d1e3 ran with the full 40-43k prefix instead of `worker-lib`.
   **Live-wrong.**
2. **Host-side rigcore has no rig.conf.** `config.py:394` and `serverkit.py:42` are env-only, and the
   rig-autodispatch unit has an empty `Environment=`. Live: 7× "SK_MCP_URL не заданий", so
   `onbase.dispatch_verdict` cannot measure a check. The live review-server unit has also lost its
   `EnvironmentFile`. **Live-wrong.**
3. **Budget gate vs real lane.** `rig-autodispatch:1169` reads the active profile, while the room runs on the
   lane chosen by `review-server:5692` and `:1961`/`:6345` (63 first-rung lines, routed to fast or strong).
   **Live-wrong** (it gates on lane A while the room runs on lane B).
4. **The initial lane exists on one path only, and is lost at the heir.**
   - `first_rung` is called only from review-server. `handover.py:582` passes no `heir_lane`, and calls with
     `tier=None`.
   - The lane is mapped to a model two ways: by regex on the last path segment (`review-server:6347`), and as
     `"litellm_proxy/" + tier` with `-fbN` stripped (`dispatch.py:161`).
   - **Live-wrong** for scout-routed tasks that hand over.
5. **Keys and spend attribution.**
   - Only `review-server:6319` mints a key. Heirs, fix rounds and reviewers fall back to the shared key
     (`dispatch.py:164`).
   - There are two header builders that disagree:
     - `gateway.py:13`: `caller=bridge-room`, `task` is the title, includes `project`.
     - `room_keys.py:576`: `caller=room`, `task` is the slug, no `project`.
   - A task's budget and rpm cap end at its first heir, and its spend rows split across two task names.
     **Live-wrong (accounting).**
6. **The reaper's live list is 30 rooms.** `room-outcome-audit:1395` uses `search?limit=30`, against
   `room_keys.py:536` ("must be the whole list") and `room_keys.live_rooms`, which pages. The canvas store holds
   97 conversations. **Latent live-wrong** (it would revoke a running room's key).
7. **Sub-agent definitions drift.**
   - The repo holds two identical copies, deployed to `/root/oh-subagents`, which only the retired
     `canvas_agent_definitions` (`dispatch.py:215`) reads.
   - The canvas loads `/root/.openhands-canvas/agents`, which `rig/*.py` patches edit in place. 0 of 8 files
     match by md5, and `implementer.md` is missing live.
   - Sub-agents on `model: bulk|plan|review` run on profiles that carry the shared key and `usage_id: default`.
   - **Live-wrong (drift).**
8. **Three escalation ladders and a fourth lane list.**
   - `lanes.py:23` `stronger_tier` is `code, plan, reasoning, review, plan-paid`, with no `strong`.
   - `reviewer.py:943` `ESCALATION_LANES` is `strong, reasoning, plan-paid`.
   - `lanes.py:385` `rotate_worker` uses `ladder.build_ladder`.
   - `conversation-mcp/server.py:121-122` keeps its own `TIERS`/`PAID` with no `strong` and no `last-chance`. Its
     `switch_model` sends no `sdk_llm_patience` and is not recorded in `model_switches`.
   - `LAST_CHANCE_LANE` is defined twice (`dispatch.py:881`, `ladder.py:20`).
   - **Latent.** The same room can be escalated to different lanes, and paid lanes are reached without the
     price-class setting.
9. **Brief builders.**
   - There are six: `worker_brief` (`review-server:4205`), `prompts.task_block` (`prompts.py:77`) used by
     heirs, fix rounds and clean rounds, `review/brief.build`, `CONFLICT_BRIEF`, the findings-room literal
     (`reviewer.py:~150-170`), and Telegram free text.
   - Heirs and fix rounds lose `steps:`, `ASSUMPTIONS` and the stage-0 "red is expected" notice.
   - `task_facts` (`gate/check.py:102`) caches the task file from the base branch, so a later edit to
     `check:`/`acceptance:` never reaches the next round.
   - The task file is parsed three ways on this path: `task_front` with YAML (`review-server:4130`),
     `checkplan.field` line by line, and `brief.acceptance_of` by regex. They disagree on folded scalars
     (0 of 53 live files are affected today).
   - Panel rooms get no goal (no redrive) and `max_iterations: 300` as a literal. Bridge rooms get a goal with
     `GOAL_ITERATIONS=200`.
   - **Live-wrong** for stage-0 heirs; the rest is latent.
10. **Config and address resolution.**
    - There are about six private `/etc/rig.conf` parsers (`review-server`, `rig-autodispatch:1727`, `ai`,
      `sk-traefik-route`, `slotenv.py`, `sk-run`), next to the env-only rigcore.
    - `review-server:57` reads `PROJECTS_ROOT` from env only, while `:1749` reads it through rigconf.
    - The canvas URL has two names: `CANVAS_URL` and `CANVAS_BASE_URL`.
    - The working directory is built two ways. `"/workspace/" + project` is a literal in review-server, while
      the bridge uses `CANVAS_PROJECT_ROOT`, whose code default is `/projects` and compose default is
      `/workspace`.
    - The canvas session key has three names. It is empty in conversation-mcp and snippet-mcp, which only
      works because the canvas does not enforce it.
    - The gateway key is copied into three stack `.env` files and eight canvas profiles. `review-server:1744`
      says there is "no second copy".
    - **Latent stale:** the values agree today.

## Target
One owner per decision or runtime datum. Grow existing modules; no new framework.

| decision / datum | owner | replaces |
|---|---|---|
| the create request | `rigcore.dispatch`: `room_spec(role, projects, task=None, parent=None, …) -> RoomSpec` and `create_room(spec)`. Roles: `task`, `chat`, `heir`, `fix`, `findings`, `reviewer`, `resolver` | the review-server payload (`:6200-6420`); the settings and profile branches inside `start_conversation` |
| agent profile | `rigcore.dispatch.profile_for(role, project, task_meta, parent)`: data from `worker-tool-profiles.json` plus `project-shapes.json` (`.serverkit` included) | `pick_profile`/`TOOL_PROFILES` for task rooms; `agent_profile_for`, `worker_tool_profile`, `dispatch_agent_profile`, both `LIBRARY_TREES`, `heir_profile` |
| standing instruction | `create_room`: always `agent_launch_additions` | `dispatch_agent_settings` (review-server) |
| lane: first, heir, escalation | `rigcore.common.ladder`: `first_lane(task_text, gateway_lanes)`, `heir_lane(row)`, `next_lane(row, reason)`; one lane-to-model mapper; lane names from the gateway's lane policy only | `first_rung_lane` (review-server), `stronger_tier`, `ESCALATION_LANES`, conversation-mcp `TIERS`/`PAID`, the duplicate `LAST_CHANCE_LANE`, the hardcoded `tier="reasoning"` for the resolver |
| the lane a dispatch will use | the `RoomSpec` itself; rig-autodispatch asks the panel for the spec's lane (`/api/dash/task?dry=1`) | `rig-autodispatch dispatch_lane` |
| key and spend header | `room_keys` owns mint, remember, revoke and reap, and is reached over the panel's local API from the bridge. `rigcore.gateway.spend_metadata` is the one header builder (`caller`, `room`, `task` slug, `project`, `parent`, `rung`) | `room_keys.caller_header`, the conversation-mcp, ai_command and snippet-mcp inline headers; heirs on the shared key; `limit=30` in room-outcome-audit |
| brief | `rigcore.common.prompts`: `brief(role, facts, tree, branch)` over one task parse (`rigcore.panel.taskfile`, the store task's step 7), read fresh at each round | `worker_brief`, the findings literal, the `task_facts` base-branch cache as the source of DONE WHEN |
| goal and step limit | `create_room`: one goal/iteration rule per role | `max_iterations: 300` literal; panel rooms with no goal |
| config and addresses | `rigconf` shipped inside rigcore (`rigcore.common.config.get(name)`: env, then `/etc/rig.conf`, then a default only if it is safe), installed on 109, 104 and 105 and passed into containers by `rig-stack-env` | env-only constants in `config.py`, the six private parsers, `CANVAS_URL`/`CANVAS_BASE_URL`, `PANEL_URL`/`PANEL_BASE_URL`, `HOOKS_SOURCE`/`HOOKS_PATH`, `"/workspace/" + project` |
| secrets | one name per secret (`CANVAS_SESSION_KEY`, `LITELLM_KEY`), written by `rig-stack-env` from one source; canvas profiles re-synced by `canvas-llm-profiles` on change | the 3 session-key names, the hand copies |
| sub-agents | one repo directory, deployed to `/root/.openhands-canvas/agents` by one installer (with the hooks line `oh-hooks-apply` adds) and checked by `deploy_parity` | `openhands/oh-subagents/`, `/root/oh-subagents`, the bridge `/subagents` mount, `canvas_agent_definitions`, in-place `rig/*.py` edits |

No owner may branch on a provider, model or project name. Lanes, profiles and trees come from data
(lane policy, `worker-tool-profiles.json`, `project-shapes.json`).

## Migration order (each step deletes what it replaces)
0. **Guard test, ratchet mode.** `rig/run-tests` tier 1 counts the following per file and fails if any
   count rises:
   - `"/conversations"` POST bodies, and `switch_llm` bodies;
   - `x-litellm-spend-logs-metadata` literals;
   - lane-name literals outside `ladder.py` and the lane policy;
   - `os.environ.get` of any key listed in `rig.conf.example` outside `rigcore/common/config.py`;
   - private `rig.conf` opens.
1. **Config resolver** (cheapest, fixes risk 2).
   - `rigcore.common.config.get()` reads env, then `/etc/rig.conf`, and is shipped with rigcore to 104 and 105.
   - `SK_MCP_URL`, `LITELLM_URL`, `PROJECTS_ROOT`, `CANVAS_*` and `PANEL_*` go through it.
   - Delete the six private parsers and the duplicate names.
   - Reinstall the review-server unit from the repo, and give rig-autodispatch `EnvironmentFile=-/etc/rig.conf`.
2. **Standing instruction.** The panel sends `agent_launch_additions` next to `agent_profile_id`. Delete
   `dispatch_agent_settings`. This fixes risk 1, and the change is one function.
3. **The room spec.**
   - Move the panel payload, the profile choice, the hook check, the create retry, the guard read-back and the
     key mint behind `room_spec`/`create_room`.
   - review-server `dispatch_task` calls it.
   - Delete the review-server payload, `agent_profile_for`, `worker_tool_profile`, both `LIBRARY_TREES` and
     `TOOL_PROFILES` for task rooms.
4. **Lanes.**
   - Use `ladder.first_lane`, `heir_lane` and `next_lane` everywhere. conversation-mcp asks the ladder over the
     panel API.
   - rig-autodispatch reads the spec's lane.
   - Delete `first_rung_lane`, `stronger_tier`, `ESCALATION_LANES`, the MCP `TIERS`/`PAID` and the second
     `LAST_CHANCE_LANE`.
5. **Keys and spend.**
   - Every role that spends (task, heir, fix, findings) gets a key from `room_keys` through `create_room`.
   - Fix the reaper's list.
   - Use one header builder, with `parent` added for sub-agents.
   - Delete `caller_header` and the inline header copies.
6. **Brief and goal.**
   - Use one `prompts.brief(role, …)` over one fresh task parse.
   - Heirs and fix rounds carry `steps`, `ASSUMPTIONS` and the stage-0 notice.
   - Use one goal rule.
   - Delete `worker_brief` and the findings literal.
7. **Sub-agents.**
   - Use one repo directory and one installer to the canvas path.
   - Give the profiles a `usage_id` per lane.
   - Delete the second copy, the legacy mount and `canvas_agent_definitions`.
8. **Strict guard.** The baseline is 0.

## Acceptance
- One `create_room` reaches `POST /api/conversations` (grep: 1 production site outside `rig-update`'s smoke
  test). review-server and rig-autodispatch call it through the panel's own handler.
- Live, after step 2: a panel dispatch with a standing instruction set logs "agent profile chosen
  worker-…". The room's `agentprofile` tag equals it, and `actions.log` has no new "agent profile NOT
  applied".
- Live, after step 1: `journalctl -u rig-autodispatch --since -7d | grep -c "SK_MCP_URL не заданий"` is 0, and
  `systemctl cat review-server` equals the repo unit.
- Live, after steps 4 and 5: an heir made by the size ceiling has the same lane as its predecessor. Its spend
  rows carry the same `task` slug, and a key alias or `parent`. The room-key reaper is passed the paged list.
- Live, after step 7: `deploy_parity` shows `/root/.openhands-canvas/agents/*.md` equal to the repo, and
  `/root/oh-subagents` is gone.
- The guard test is strict with an empty baseline. Adding a second spend-header literal or an
  `os.environ.get("SK_MCP_URL")` anywhere else fails tier 1.
- No owner contains a provider, model or project name in a conditional.

## Out of scope
- Persisted stores and their atomic write and locking (`rig-core-2026-10-07-every-store-gets-one-entry-and-exit-point`).
- The declarative canvas configuration (`rig-canvas-2026-10-05-canvas-configuration-is-one-file`); step 7 and
  the profile part of step 3 should land inside it if it goes first.
- Guest ids and LAN literals in host scripts (`rig-setup-2026-10-05-scripts-still-hard-code-one-rigs-guest-ids-and-addresses`).
- The "merge ready" decision (`parked.waits_for_merge`, `bridge.merge_allowed`, `auto_merge_pass`, panel), which
  is a known duplicate and needs its own owner in `rigcore.merge.policy`. It is named here only so that this
  task is not mistaken for covering it.

## Depends on
- Step 6 uses the one task-file parser from the store task's step 7.

## Progress (wave 3, branch `flows-wave3`)
Steps 0-5 are in code; 6 (brief and goal), 7 (sub-agents) and 8 (strict guard, baseline 0) are not started.
- 0: `tests/test_flow_builders_ratchet.py` + `tests/flow-builders-ratchet.json` (create bodies, spend headers, lane model strings, rig.conf
  reads and opens; a count may only fall).
- 1: `config.rig_setting` / `canvas_session_key`, `rigconf.canvas_session_key`; `CANVAS_URL` and `CANVAS_SESSION_KEY` are the one name each.
  The private parsers still standing are on hosts that have no `rigconf` yet (hypervisor: `rig-update`, `rig-hv-pull`, `rig-backup`; app host:
  `projects-root-watch`, `sk-traefik-route.py`, `slotenv.py`); they go when `rigconf.py` + `envfile.py` are installed there.
- 2-3: `rigcore.dispatch.room_spec` / `create_body` / `create_room` / `provision_room` / `profile_for`; the panel's `dispatch_task` calls them.
  Still the panel's own: admission, preflight, the worktree sweep, the branch continuation and the brief (step 6).
- 4: `ladder.lane_model` / `first_lane` / `heir_lane` / `next_lane`; `lanes.next_rung`, `reviewer.escalation_lane`, `conversation-mcp` and
  rig-autodispatch's gate read the one ladder (`GET /api/dash/lanes`, `/api/dash/lane`, `POST /api/dash/room-switch`).
- 5: every non-chat room asks the panel for its own key (`POST /api/dash/room-key`); `gateway.spend_metadata` is the one header builder
  inside rigcore and the panel (`room_keys.caller_header` is gone); the reaper reads `room_keys.live_rooms()`.

## Triage note (2026-10-13)

Scope narrowed by the verifier (2026-10-13): steps 1-5 are done (4a43fca8 (archive: «rooms: one builder, one lane owner, one key and one spend header for…»), 21c72db1 (archive: «config: one resolver, one name per setting…»), ede8175d (archive: «tests: flow-builders ratchet guard (create bodies, spend headers…»)). Steps 6-8 were never started: `worker_brief` is still in review-server:4049 (step 6); both `devtools-stacks/oh-subagents/` and `devtools-stacks/openhands/oh-subagents/` exist (step 7); tests/flow-builders-ratchet.json still counts 4 create sites in dispatch.py, 2 in canvas.py and 1 in lanes.py, so the guard is not strict with baseline 0 (step 8). Acceptance '1 production create site' is unmet.

## Progress (2026-11-10)

`dispatch.switch_llm(cid, llm, post)` is the one switch_llm request; `provision_room` and both branches of `switch_profile` build their LLM
object and post it there (`flow-builders-ratchet.json` dispatch.py 4 -> 2: the one create body and that one switch). The one production
create site already holds (`dispatch.py`; `canvas.py`'s two hits are the sandbox GET/POST helpers, `lanes.py` a docstring, `rig-update` the
smoke test). Still open: step 6 (`panel.brief.worker_brief` beside `prompts`), step 7 (`openhands/oh-subagents/` is written by
`stacks-backup` from the live `/root/oh-subagents` and read by `oh-provision`, so dropping the twin needs the direction of that flow
decided first), step 8 (strict guard).

## Progress (2026-11-10, batch 2)

- Step 6: the worker's steps, the default slice rule and the ASSUMPTIONS line are `rigcore.common.prompts` texts (`worker_steps`,
  `assumptions_line`, `text_list`); `panel.brief.worker_brief` gathers the facts and renders through them, and `prompts.task_block` (heir, fix
  round, clean round) now carries the task's ASSUMPTIONS and STEPS too (`gate.check.task_facts` reads both; a record cached without them is
  read again once). The findings-room literal and one goal rule are still open.
- Step 7, decided by the operator under the owner's rule "everything on a host is installed from the repo": live `/root/oh-subagents` was
  md5-equal to the repo on all ten files, so the direction switched with nothing to bring back. `devtools-stacks/oh-subagents/` is the one
  source (rig-ship installs it, oh-hooks-apply renders the canvas's agents from it), `stacks-backup` no longer copies the live directory into
  the repo, `oh-provision` lays the same source, and the twin `openhands/oh-subagents/` is deleted (tests/test_subagents_have_one_source_2026_11_10.py).
- Step 8: `tests/test_flow_builders_ratchet.py` is strict: an owner list per category with a reason per file, no baseline file; comments and
  docstrings do not count. The spend header has one builder, `rigcore.common.spendmeta` (level 0, so the splitter and the host scripts reach
  it; `gateway.spend_metadata` is the same function); rig-overseer, the splitter and the dispatcher's read-back use it; canvas-llm-profiles
  maps a lane through `ladder.lane_model`; rig-overseer, shared-checkout-write-watch and `ai` read their settings through rigconf.
