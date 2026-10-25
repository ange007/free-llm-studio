---
id: rig-canvas-2026-09-22-nothing-notices-if-the-subagent-cipher-shim-stops-loading
project: free-llm-studio
source: measurement
severity: minor
depends_on: [room-delegation-04-the-subagent-runs-and-gets-the-encrypted-key]
evidence:
  - "room-delegation-04 installed a runtime patch that makes a sub-agent's named LLM profile decrypt:
    `/root/canvas-workspace/rig-tools/canvas_ui_tool.py`, reached because
    `devtools-stacks/agent-canvas/compose.yaml` mounts it at `/opt/rig-tools` and sets
    `OH_EXTRA_PYTHON_PATH=/opt/agent-canvas/tools:/opt/rig-tools`. Both halves are compose-level, so a
    `docker compose up -d` re-applies them and an image pull does not drop them."
  - "But the patch is wrapped in `try/except` so it can never stop the server booting. If it ever fails
    — an SDK that renames `_get_profile_store`, an `OH_SECRET_KEY` that is unset — the only signal is one
    WARNING line in `docker logs agent-canvas`: `[rig] sub-agent profile cipher patch failed; continuing
    unpatched`, or `OH_SECRET_KEY is unset - sub-agent profile loads left as they were`. Nothing reads
    those logs. The first anyone would know is a room's delegation returning `is_error: true` with
    `Received=gAAA****-Xk=`, which is exactly the failure that took a full session to localise."
  - "Measured 2026-09-22: the healthy line is `[rig] sub-agent profile cipher: patched
    openhands.sdk.subagent.registry._get_profile_store`, emitted once at agent-server start, before
    `Imported module: canvas_ui_tool`. `docker exec agent-canvas curl -s
    http://127.0.0.1:18000/server_info` still lists `canvas_ui` among `usable_tools` when the shim's
    hand-off to the image's real module worked, so both halves are observable without creating a room."
acceptance: "a scheduled check on the canvas host asserts, without creating a conversation, that the
  agent-server logged the `patched openhands.sdk.subagent.registry._get_profile_store` line since its
  current start and that `/server_info` still lists `canvas_ui`; a failure of either raises the same way
  the rig's other canvas checks do, quoting the line it did or did not find."
generated_by: measurement
proposed_on: 2026-09-22
priority: P2
estimate_h: 2
triage: "no shim-load check in host-scripts; shim is canvas-workspace/rig-tools/canvas_ui_tool.py (2026-10-13)"
---

# The sub-agent cipher patch fails silently by design, and nothing looks

The shim that makes profile-named sub-agents work is deliberately non-fatal: it must never be the
reason `agent-canvas` will not start. The cost of that choice is that its failure is indistinguishable,
from outside, from the bug it fixes — delegations start 401'ing again and the cause is a WARNING nobody
reads.

Two facts make a check cheap. The patch logs a single, exact line at start-up, and the hand-off to the
image's own module is visible in `/server_info` (`canvas_ui` present). Neither needs a conversation, a
model call or a key.

Where it belongs is a judgement for whoever picks this up: `canvas-verify` is shaped as a legacy-versus-
canvas diff and does not fit, `oh-verify-infra` and the `site-watch` family are closer. What matters is
that it runs after every container recreate, because that is the only moment the patch is applied.
