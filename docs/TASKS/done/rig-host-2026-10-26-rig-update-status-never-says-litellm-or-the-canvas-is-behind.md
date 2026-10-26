---
id: rig-host-2026-10-26-rig-update-status-never-says-litellm-or-the-canvas-is-behind
project: free-llm-studio
source: operator
severity: major
status: done
depends_on: []
evidence:
  - "Design docs/design/2026-10-26-third-party-updates-litellm-openhands.md (found 2026-10-26): `rig-update status` reports a component behind only when the newest upstream release is at least 14 days old. LiteLLM published 38 final releases in 30 days and the canvas 14, so the newest is never 14 days old and status never says behind - while the rig runs LiteLLM 1.99.0 (latest 1.106.4) and canvas 1.21.0 (latest 1.33.0)."
acceptance: "status names the newest SETTLED release (the design's settle rule: a release at least N days old, N a setting, newest patch of the newest settled minor line) and reports behind when installed is older than it; a fixture test with a daily release feed; `rig-update status --json` on serv1 then reports litellm and canvas behind."
generated_by: operator
proposed_on: 2026-10-26
priority: P2
estimate_h: 1
---

# rig-update status never says LiteLLM or the canvas is behind

Its "behind" rule waits for the newest release to age 14 days, and with daily upstream releases that never happens.
