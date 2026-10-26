---
severity: moderate
priority: P1
estimate_h: 10
triage: "built on branch feat/tools-on-demand 2026-10-19, not installed: need_tools_v1 + find_tool/call_tool exist and are tested; first-call tokens and live failure rates unproven until the first rooms after the install (2026-10-19)"
---

# Tools on demand: a room asks for a tool set, and rare tools sit behind one proxy

Owner, 2026-10-06: what about loading tools only when needed?

Measured 2026-10-06 (room-floor work, 4308911 (archive: «fix: pie-js fix rounds paid 40k before step one and condensed every…»)):
- A full-profile room carries 67 tool schemas: 69.6k chars, about 16.5k tokens, in every call. A worker profile carries 14.
- A room's tool set is fixed when its conversation is created. The OpenHands SDK cannot add tools to a live conversation.
- A task can ask for a bigger set up front (`tools: site` in its file). A room that finds out mid-run that it needs, say, the browser has no way to get it.
- Skills are already loaded on demand: they are keyword-triggered.

## Acceptance
1. **A room asks for tools.** A tiny client tool `need_tools(set, why)`, with `set` one of the named sets the profiles already define (site/browser, serverkit-full, ...):
   - The bridge hands the room over to an heir with the profile that includes that set, through the existing handover path (one branch, same task). The heir's brief says why.
   - At most one upgrade per task.
   - The card notes it.
   - The tool's schema is a few hundred bytes.
2. **Rare tools behind a proxy.** Rarely used tool families sit behind two proxy tools, `<family>_find(query)` and `<family>_call(name, args)`:
   - Candidates: ServerKit beyond the worker subset, browser actions.
   - `_find` returns the matching tools with their full schemas, so they enter the context only when needed.
   - `_call` validates `args` against the real schema on our side and returns a precise error.
   - Measure tool-call success per model on the proxy against direct schemas in a pilot before making it the default. Weaker models may misuse an untyped call.
3. **No SDK patch.** Follow the client-tool versioning rule: a changed schema gets a new tool name.
4. **Measured.**
   - Before and after: the first-call prompt tokens per profile, and tool-call failure rates per model on the proxied families.
   - Target: a full-profile room's fixed floor drops by at least 5k tokens with no rise in failed tool calls.

## Status 2026-10-18 - first slice: measured per-profile usage and the trims it justifies (items 1 and 2 not started)

Measured on CT 109, read-only, from `/root/.openhands-canvas/agent-canvas/conversations/*/events`: 86 retained conversations
(2026-09-24 .. 2026-10-18; 72 of them in the last 14 days), 58,050 events. Offered = the `SystemPromptEvent` tools; called =
`ActionEvent.tool_name`; room kind = the `agentprofile` tag (no tag = built from the settings by `canvas_agent_settings`).

| room kind | rooms (14 d) | events | tools offered | never called (of those offered) |
|---|---|---|---|---|
| worker-lib | 36 (one stray room offered 105 tools, left out) | 22,239 | 13-15 | none of the 8 ServerKit tools; only the SDK's `inspect_image_with_vision` (offered in 25 rooms) |
| worker-app | 18 | 8,966 | 18-20 | `app_logs`, `migrate_test`, `migration_status`, `run_unit_spec` (and `inspect_image_with_vision`) |
| reviewer | 5 | 1,085 | 7-8 | `finish`, `submit_review_v2` (the verdict tool), `inspect_image_with_vision` |
| settings-built, `full` | 11 | 18,095 | 68-69 | `workflow`, websearch x3, browser x13 of 14, 29 of 36 ServerKit tools (no context7 was up in these rooms) |
| settings-built, `frontend` | 2 (+4 in Sep) | 791 (+795) | 34 (27-28) | `workflow`, websearch x3, context7 x2, browser x14, conversation x5 |
| `default` (Sep 24-30, outside 14 d) | 10 | 6,079 | 54-59 | same families, bare ServerKit names |

No `dev` or `dev+browser` room is in the window; their entries apply the `full` rooms' per-tool counts (same ServerKit tools).

Across all 86 rooms: `workflow` 0 calls, websearch_* 0, context7_* 0, conversation_* 0, browser_* 4 (one room).

Applied (data, `rooms` in `worker-tool-profiles.json`, read by the new `rigcore.dispatch.room_profile`; `canvas-worker-profiles`
is not needed for it): `full` loses `workflow_tool_set`, websearch and 19 ServerKit tools (-26.5k characters measured, about
6.3k tokens per call at the task's own 4.2 characters per token, a third of the 79k-character listing; context7, dropped too,
adds 8.6k characters / ~2k tokens whenever that server is up); `dev` loses websearch and the 19 (-22.6k, ~5.4k);
`dev+browser` -26.5k (~6.3k); `frontend` -15.9k (~3.8k); worker-app loses `app_logs` (-449, ~107). Kept on
purpose: `terminal`, `file_editor`, `finish`, `think`, the outcome and ask tools; every runner a task `check:` maps to
(`run_npm_script`, `run_unit_spec`, `run_tests`, `run_e2e`) and `validate_code`, `lint_code`, `install_deps`; the migration
tools `migrate_test`, `migration_status` and `run_phpunit`, `run_php`; `list_apps`, `compose_*`, `start_app`, `stop_app`
(called in older rooms); the conversation MCP (named by the 00-defaults and model-tiering skills); the browser set (14 schemas,
4 calls: the biggest remaining candidate, it needs `need_tools`, not a trim); `research` and `review` untouched. Sizes are the
serialised tool definitions, so a built-in tool set's size is understated (its parameter schema is not in the record).
Tests: `tests/test_room_profile_trims.py`. Not proven: the first-call prompt tokens of a real room before and after, and
tool-call failure rates (acceptance item 4) - re-measure from the first `full` room started after the install.

## Status 2026-10-19 - items 1, 2 and 3 built (branch `feat/tools-on-demand`, not installed); item 4 measured on paper, baseline taken

Design, in the words of what a client tool can and cannot do: a canvas client tool answers only "Tool call dispatched to client." (read
from a live `submit_task_outcome_v2` observation), so a tool that must return a result cannot be one. The two halves therefore differ:

- **Item 2 - the proxy is an MCP tool pair inside serverkit-mcp**, named `find_tool` / `call_tool` (a room sees `serverkit_find_tool`). A room's
  MCP URL carries `tools=` (the listing) and now `proxy=1`; with both, `tools/list` adds the pair and nothing else changes. `find_tool(query)`:
  the hidden tools matching the words (name hit 3, description hit 1), the best 4 with full schema (pydantic `title` noise removed), the
  rest named; no words: every hidden name with one line. `call_tool(name, args)`: the name resolves bare or prefixed (a miss says what
  was meant), `args` may be an object or a JSON text, and are checked against the real input schema on our side (required, unknown, type,
  enum, array items, unions) - the error names the argument and carries the schema. The checked call is handed back to the same handler under
  the real name, so the library guard (`?profile=lib`, run_e2e, projects that are not the room's own) applies to a proxied call exactly as to
  a direct one. Without `tools=` AND `proxy=1` the pair is neither listed nor answered. It needs no schema bump: an MCP tool's schema is read
  when a conversation starts. Proven against the pinned mcp 2.3.0 in a throwaway container on CT 109 (`--network none`): listing with and
  without the flag, find, a bad arg, an unknown name, a good call, a prefixed name with JSON-text args, "not offered", and a lib room's
  `run_e2e` through the proxy refused with the lib answer.
  Applied as data: `rooms.full|dev|dev+browser` list 8 ServerKit tools (every runner a `check:` maps to - run_npm_script, run_unit_spec,
  run_tests, run_e2e, run_phpunit - plus validate_code, lint_code, install_deps) and `proxy: true`; list_apps, compose_status/up/restart,
  start_app, stop_app, run_php, migrate_test, migration_status and the 19 others sit behind the pair. Worker profiles and the reviewer
  are untouched: 8-13 tools cost less than the pair (`canvas-worker-profiles` passes a profile's own `proxy` key on if one is ever wanted).
- **Item 1 - `need_tools_v1(set, why)` is a client tool** (507 characters on the wire), registered only for rooms whose canvas agent profile is in
  `need_tools.offered_to` (worker-lib, worker-app). `rigcore.supervise.needtools.serve` (loop, any status, on fresh events) reads the call and
  hands the task over through `handover._hand_over` (new `agent_profile=`): heir created and confirmed first, predecessor stopped, work
  committed, tree released, heir on the same branch; first message = task block + one line (what was asked, why) + branch state + open
  findings; the card notes it (`needtools.card`), the chat gets `needtools.notice`. Sets are data (`need_tools.sets`: browser -> worker-site,
  serverkit -> worker-app, all -> default); the schema is static (no enum), so a new set needs no rename. One upgrade per task: the heir's
  record carries `tools_upgrade` (in `CARRY_KEYS`), `heir_profile` keeps the upgraded profile for every later heir, and a second ask, an
  unknown set, a set the room already has and a profile the canvas does not offer each get one message back (model catalogue
  `needtools_refused_*`) and no room. A failed handover is not marked served and rides the existing `handover_hold` retry rules.
- **Item 3 - no SDK patch, no `rig-tools` change, no canvas restart.** The new client tool name is `need_tools_v1` and is registered by the
  canvas on its first use; the MCP side changes only in serverkit-mcp (rebuild). New rooms see both at once.

Measured (CT 109, live `tools/list` of serverkit-mcp with the exact URLs; characters of the serialised definitions as the model is sent
them, tokens at the task's 4.2 characters per token; `room-tool-block --listing URL`):

| ServerKit listing | tools | characters | tokens |
|---|---|---|---|
| untrimmed (a settings-built room before 2026-10-18) | 36 | 19,963 | ~4,750 |
| 2026-10-18 trim (installed) | 17 | 9,589 | ~2,280 |
| this change: 8 listed + `find_tool`/`call_tool` (668 + 2 prefixes) | 8 + 2 | ~6,730 | ~1,600 |

So `full`, `dev` and `dev+browser` lose a further ~2,860 characters (~680 tokens) per call; with the 10-18 trim (-26.5k) the `full` room's
listing is ~29.4k characters (~7.0k tokens) under the 79k it had, past the 5k-token target on the definition measure. `frontend` has no
ServerKit tools and does not change. The cost side: `need_tools_v1` adds 507 characters (~120 tokens) to every worker-lib and worker-app
room (worker-lib median block 15.9k characters), which buys the room a way out of "I need the browser" that today ends in `blocked`.
Not measured: the first-call prompt tokens of a real room (no `full` room has started on the new lists), and tool-call failures with the
pair in use.

Baseline for item 4's "no rise in failed calls", `room-tool-block --since 2026-09-24` over 80 retained rooms (failed = `AgentErrorEvent` or an
observation with `is_error`, per call): ServerKit tools in settings-built rooms 3 failed of 267 calls (1.1%: run_unit_spec 2/194,
validate_code 1/48); worker-app 6 of ~372 (1.6%); worker-lib about 14 of ~460 (3%), 8 of them one mistake - a model writing the MCP prefix
itself (`serverkit_lib_run_unit_spec` 4/4 failed, `serverkit_lib_install_deps` 3/3, `serverkit-install_deps` 1/1) - the weak spot a
`serverkit_call_tool` name can also hit. All rooms: 3.8% (settings), 5.6% (worker-app), 4.5% (worker-lib), 9.3% (`default`), nearly all of it
`file_editor` (67-166 per kind) and `task`; ServerKit is not where calls fail. In the settings-built rooms the tools moved behind the pair were
called 3 times in 80 rooms (list_apps 2, compose_status 1), so the pair will be called rarely and its failure rate is a small-sample number.
Re-measure: `room-tool-block --since <install date> --kind settings --tools` (the pair is reported on its own line); a rise in the
`serverkit_*`/pair failure rate, or any room that reports `blocked` for a hidden tool, is the signal to delete `proxy` from `rooms.*`.

Deploy set (nothing installed from this room): `rig-core/install --ref <sha>` (dispatch, needtools, supervise.needtools, loop, handover,
common.i18n, i18n catalogues; restarts oh-telegram) - `/etc/openhands/worker-tool-profiles.json` to 109 by md5 (read per room start) -
serverkit-mcp image rebuilt (`baked-files sync`, then `docker exec serverkit-mcp md5sum /app/server.py`) - `rig-ship` for `skill-on-tool.py`
(hook, read per call), `canvas-worker-profiles` (idempotent, no profile changes) and the new `room-tool-block`. Order: serverkit-mcp first
(a URL with `proxy=1` is harmless to the old server: it ignores it, the 8-tool list then has no pair), then the table, then rig-core.
Roll back: delete `proxy` from `rooms.*` and restore the 17-tool lists (data, no restart), set `need_tools.offered_to` to `[]`.
Tests: `tests/test_serverkit_tool_proxy.py`, `tests/test_need_tools.py`, `tests/test_tools_on_demand_data.py`, `tests/test_room_profile_trims.py`.
Follow-up filed: docs/TASKS/proposed/rig-canvas-2026-10-19-the-browser-set-and-the-conversation-tools-are-the-biggest-tool-block-left.md.

## Review fixes 2026-10-19 (the same branch; they replace the data shapes and the deploy order above)

An independent review found four faults before any install. All four are fixed in code and covered by tests.

1. **Rollout safety.** The first cut cut `full`/`dev`/`dev+browser` to 8 tools in the table and relied on `proxy` - with an older serverkit-mcp image
   (server.py is COPY'd, a restart does not update it) or an older rig-core a room lost list_apps, compose_*, start/stop_app, run_php and the
   migration tools with no `find_tool` to reach them. Now `serverkit` is the LONG list (17, what the 2026-10-18 trim installed) and
   `proxy_serverkit` the short one (8). `rigcore.dispatch.serverkit_proxy_listed(url, names)` asks the live server for `tools/list` of the
   short-list URL with `proxy=1` (3 s timeout, cached 2 min) and the short list is used only when `find_tool` is in the answer; an old image,
   a dead server or nonsense keep the long list (an entry with no long list lists everything). An old rig-core reads `serverkit` only, so the
   new table is harmless to it. The order of installs decides only when the saving starts.
2. **Library escape.** `worker-lib` was offered `serverkit -> worker-app` and `all -> default`, neither carries the `lib` guard, and `heir_profile`
   returned the upgraded profile before the library rule: a pie-js room asking for `all` got an heir that could `run_e2e` on a consumer's canonical
   checkout and call remove_app/host_reclaim. Now `need_tools.sets` maps per offering profile (`browser`: worker-lib -> `worker-lib-site`,
   worker-app -> `worker-site`; `all`: worker-lib -> `worker-lib-site`, worker-app -> `default`; no `serverkit` set), and `worker-lib-site` is a
   new profile row (`guard: lib`: `canvas-worker-profiles` writes its serverkit-mcp URL with `profile=lib`, so lib_refusal answers it as a
   library room). The code enforces it too: the pass refuses a target without the lib guard for a library task (`needtools.lib_guarded`), and
   `heir_profile` returns the library profile for a record that names an unguarded one. The set schema description lost "serverkit".
3. **Offered once.** `create_body` no longer gives `need_tools_v1` to the heir of a room whose record carries `tools_upgrade` (a ceiling heir, a
   clean round of the upgraded room).
4. **Unreadable profile.** `supervise.needtools._current_profile` returns None on a canvas error (`""` stays "a room with no profile tag"); the
   pass then does nothing - nothing said, nothing marked - and reads the call again on the next pass instead of refusing it for a reason that
   is not true. With a per-profile table a room with no sets is "unknown", and an upgraded room's second ask is "used" (checked first).

Behavioural tests added (the real `_ProfiledServer` sliced over a fake MCPServer base, `tests/test_serverkit_proxy_behaviour.py`): `call_tool(run_e2e)`
under `profile=lib&proxy=1` is refused with the lib answer and the tool never runs (bare and prefixed spelling); JSON-text `args` reach the guard
as a dict (a project that is not the room's own is refused; the room's own reaches the tool with a dict); a room that is not a library room
reaches run_e2e through the pair under the real name; a mistake in `args` is one sentence with the schema and no call; the pair is refused where
the entry did not ask for it. `tests/test_tools_on_demand_data.py`: both listing answers (found / old / dead / nonsense / SSE / plain JSON),
caching, the long list as the safe default, every `check:`-mapped runner in both lists, the lib guard reaching the `canvas-worker-profiles` URL.
`tests/test_need_tools.py`: per-profile sets, the library escape (every unguarded target for both library trees), the not-offered-again heir,
None from the canvas. The numbers above do not change (the short list is what a room gets once the new image is up).

## Measurement 2026-10-27 (full tables: rig-room-2026-10-13-shrink-the-fixed-prompt-prefix)

78 rooms since 2026-10-19 (events on 109). Worker profiles carry 15-18 tool schemas, 23.5k chars (about 6.2k tokens, 42% of the fixed prefix): the worker
profiles do not use the proxy (`proxy` is unset in `profiles`; only the bridge-built `rooms` entries have `proxy_serverkit`), and no room called
find_tool or call_tool in the period, so there is no failure rate to compare. need_tools_v1 is offered to 72 rooms and was called 0 times.
Offered / rooms that called it (calls): task 74/26 (63), run_e2e 74/3 (15), run_tests 78/5 (23), run_phpunit 74/2 (4), lint_code 74/11 (19),
install_deps 74/7 (12), run_suite 32/1 (4), list_suites 32/1 (9), inspect_image_with_vision 56/1 (1), run_npm_script 74/36, validate_code 78/52,
run_unit_spec 78/55. Behind the proxy, run_e2e, run_tests, run_phpunit, lint_code and install_deps (5.9k chars, about 1.4k tokens; the proxy pair
costs about 0.5k) would save about 900 tokens a call: simulated -2.2M of 105M uncached tokens on the reported routes (-2.1%), up to -8.2M more on
routes that report nothing. Not done: the acceptance wants the failure rate per model on the proxy first, and a runner a task's `check:` maps to must
stay direct. The cheaper first step is the stack split: PHP runners (run_tests, run_phpunit) reach JS libraries that never call them; run_suite and
list_suites reach every project though only declarative packs use them (570 tokens). Stays open.

## Audit 2026-10-26 (PARTLY)

Code is on installed since the 2026-10-20 squash (need_tools_v1 and find_tool/call_tool in rigcore/needtools.py, supervise/needtools.py, dispatch.py, host-scripts/canvas-worker-profiles, room-tool-block). Remains acceptance 4: the first-call prompt tokens per profile and the tool-call failure rate per model on the proxied families, before and after (target: full-profile floor down 5k tokens with no rise in failed calls); not measured.
