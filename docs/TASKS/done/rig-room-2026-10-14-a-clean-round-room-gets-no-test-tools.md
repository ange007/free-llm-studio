---
id: rig-room-2026-10-14-a-clean-round-room-gets-no-test-tools
project: free-llm
source: measurement
severity: critical
status: done
resolved_on: 2026-10-14
outcome: "one profile choice (rigcore.dispatch.profile_for) that never answers empty for a worker room, and create_room refuses any room that is not a person's chat room when no profile can be determined; room-outcome-audit raises an urgent notice for a worker room whose test tool is not found"
evidence:
  - "Panel dispatch (origin panel-dispatch) gives a worker the profile tools terminal, file_editor, task, submit_task_outcome_v2, finish, think, inspect_image_with_vision, run_tests, run_phpunit, run_npm_script, run_unit_spec, install_deps, validate_code, lint_code."
  - "Rooms ba8ed6fb and 391e548c (libs/@foundation, foundation-test-15, created 2026-10-13 21:27-21:32 by the bridge as clean rounds) carry no agentprofile tag, no agent_profile_id and no launched_agent_profile; their agent state is the canvas default (task_tracker, browser_tool_set, workflow_tool_set, ask_user_v2, mcp context7/websearch/conversation, no serverkit). Their brief says call run_npm_script and they got `Tool 'run_npm_script' not found`; ba8ed6fb spent 407 calls and 22.7M prompt tokens with no way to run a test."
  - "Cause: `heir_profile` read `tags.project`, which an heir does not carry (it carries `projects`), so a library heir was not recognised as a library; and `profile_for('heir')` answered an empty profile for any application heir and for a predecessor tagged `default`. An empty profile means `agent_settings` from the global settings, i.e. the canvas default tool set."
  - "Room 65c6e7df (foundation-test-13) was created 2026-10-07 01:49 UTC, not 10-13, by panel dispatch (tags source panel-dispatch, agentprofile worker-lib, keyed `no: HTTP Error 500`). Its agent state at creation is the global settings (tools terminal, file_editor, task_tracker, browser_tool_set, task_tool_set; mcp serverkit with the full admin set, serverkit-app, serverkit-lib, serverkit-site, serverkit-resolve, context7, websearch, conversation; llm usage_id default). It predates commit 4a43fca8 (archive: «rooms: one builder, one lane owner, one key and one spend header for…») (2026-10-07 06:45 +0300, one builder for every room), when review-server still built its own body with `dispatch_agent_settings`, which carried agent_settings beside the profile tag. The model there invented serverkit_lib_run_unit_spec among the admin tools."
  - "Every creation path ends in `create_room`: panel dispatch (review-server -> room_spec role task), bridge hand-over heir and clean round (handover._hand_over, lanes -> hooks.request_clean_round), findings room (reviewer.findings_task, role heir), reviewer (reviewer.start_reviewer, role reviewer), conflict resolver (conflicts.dispatch_conflict_resolver, role resolver), goal-watch queue and a person's /new and /next (start_conversation, role chat)."
acceptance: "(1) a heir of a worker room, whether its tags carry project or only projects, and whatever the predecessor's agentprofile tag, gets a worker profile; only the heir of a room a person talked to is built from the settings. (2) create_room refuses (RoomNotBuilt, one log line) any room of role task, heir, reviewer or resolver whose profile cannot be determined or is not offered; a reviewer or resolver never degrades to another profile; a worker whose profile is gone degrades to default, never to the settings. (3) room-outcome-audit raises one urgent notice per room for a running worker room with an AgentErrorEvent `Tool 'run_tests|run_npm_script|run_unit_spec|run_phpunit' not found`. Tests: tests/test_every_room_path_gets_its_profile.py."
---

# What was wrong

The bridge made clean-round and hand-over rooms from the global settings whenever it could not read the predecessor's project or
profile from its tags, so a worker room started with no test runner while its brief told it to run one.

# What changed

- `dispatch.profile_for("heir", ...)` no longer answers an empty profile for a worker room: a `worker-*` tag is kept, a library
  gets the library worker profile, another profile tag is kept, and with no tag the room is chosen for like the panel's own.
- `dispatch.heir_profile` reads `project`, else the first of `projects`, and treats a `task`, `agentprofile` or `source` tag as a worker room.
- `dispatch.create_room` is the one gate: no profile, no room (`RoomNotBuilt`); a missing worker profile degrades to `default`, a
  missing role profile refuses.
- `room-outcome-audit` reads a running worker room's first errors and raises an urgent notice (catalogue key `room.no_test_tools`).

# Not done

- The `default` profile still references the admin `serverkit` MCP server; panel rooms for ServerKit-served applications and sites
  choose it on purpose. Narrowing it is a profile change, not a creation-path change.
- A person's chat room is still built from the settings, which carry the admin set.
