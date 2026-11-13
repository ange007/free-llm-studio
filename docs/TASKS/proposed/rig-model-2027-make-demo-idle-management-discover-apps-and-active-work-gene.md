---
id: rig-model-2027-make-demo-idle-management-discover-apps-and-active-work-gene
project: free-llm-studio
source: owner-report
severity: major
evidence:
  - "The installed idle controller contains a two-entry project-to-ServerKit-ID map; its five-minute loop considers only those entries."
  - "The current server MCP exposes Docker state but not active canvas conversations or linked task states, leaving no safe way to distinguish idle GUI from ongoing Telegram/background work."
acceptance: "The focused check `rig/slot-test demo-idle tests/test_demo_idle.py` passes. tests/test_demo_idle.py verifies generic app discovery, active-room/task keep-awake behavior, idle sleep after the grace period, pins/holds, and fail-safe handling of unknown activity; the MCP status test returns identifiers and states without conversation content or secrets. The focused tests fail before and pass after the change."
generated_by: agent
proposed_on: 2026-11-13
estimate_h: 4
files:
  - "devtools-stacks/host-scripts/oh-provision"
  - "devtools-stacks/serverkit-mcp/server.py"
  - "devtools-stacks/conversation-mcp/server.py"
  - "tests/test_demo_idle.py"
---

# Make demo idle management discover apps and active work generically

The installed demo idle controller knows only two project-to-ServerKit IDs, so other demo applications never sleep or wake based on task activity. Add a repository-owned host script at devtools-stacks/host-scripts/demo-idle and install it through oh-provision. Discover ServerKit apps and project relations from existing rig data rather than a user-project allowlist. Add a read-only MCP status tool for concise active canvas conversations and linked active tasks; return no prompts or conversation contents. Use authoritative activity for idle decisions so Telegram and non-GUI room work keeps its app awake. Unknown activity or mapping must never trigger sleep. Keep the configured idle grace period and operator pins/holds.
