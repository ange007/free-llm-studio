---
id: rig-bridge-2026-10-04-the-mcp-check-warns-about-servers-a-room-was-never-given
project: free-llm-studio
source: measurement
severity: minor
depends_on: []
evidence:
  - "rigcore/dispatch.py mcp_tools_missing() compares the room's tools against every server enabled in the
    canvas settings (settings_mcp_servers()), not against the servers the room's tool profile asked for."
  - "Run over the 12 newest rooms on 109 (2026-10-03): every bridge `dev+browser` room (e1b893a8, d26bb8f8,
    afc2c36c) is reported as missing `context7`, which that profile never includes; every panel room is
    reported as missing all four servers, because panel rooms with one MCP server get unprefixed tool names
    (`run_tests`, not `serverkit_run_tests`) and the check matches on the `<server>_` prefix."
  - "rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window adds three more settings entries
    (serverkit-lib, serverkit-app, serverkit-site) that no bridge profile uses, so after its install the
    Telegram warning on /new will also name those three."
acceptance: "For a bridge room created on the dev+browser profile, mcp_tools_missing() returns [] when every
  server in that profile contributed tools, and names a server only when it is in the profile and absent
  from the room (tier-1 test with a recorded SystemPromptEvent)."
generated_by: rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window
proposed_on: 2026-10-04
priority: P2
estimate_h: 1.5
triage: "rigcore/dispatch.py:419 mcp_tools_missing still compares all settings servers; warning sent bridge.py:7660,8626 (2026-10-13)"
---

# The MCP check warns about servers a room was never given

## Why

The bridge tells the owner in Telegram that a new conversation was "created without tools" whenever
`mcp_tools_missing()` returns a name. Today it returns `context7` for every dev room, and after the worker
profiles land it will also return the three narrowed serverkit entries. A warning that is always on is
read as noise, and the one real case (a server that was down at creation) is lost in it.

## What changes

- Compare against the servers in the room's own tool profile (the `mcp` list `canvas_agent_settings()`
  used), not against everything in the settings.
- Match a server's tools by its prefixed names when the room has more than one MCP server, and by the
  server's own tool list (`/api/mcp/test`) when it has one.

## Out of scope

The panel's worker rooms: they are not bound to a Telegram topic at creation and are not checked here.
