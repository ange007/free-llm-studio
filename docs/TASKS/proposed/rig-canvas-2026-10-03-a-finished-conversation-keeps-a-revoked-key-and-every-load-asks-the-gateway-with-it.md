---
id: rig-canvas-2026-10-03-a-finished-conversation-keeps-a-revoked-key-and-every-load-asks-the-gateway-with-it
project: free-llm-studio
source: measurement
severity: minor
evidence:
  - "59 of the 87 conversations on 109 carry a Fernet api_key (agent.llm and agent.condenser.llm) for a room key the gateway has revoked; 28 live rooms have a live key (room_keys.by_room = 28 keys = 28 roomkey-* profiles)."
  - "Each load of such a conversation makes the SDK call `GET /v1/model/info` on the gateway with the dead key: 401, a traceback in the litellm journal, a row with no model in the spend log. 6192 error lines on 2026-10-03."
  - "Host-side fixes (canvas-watch no longer restarting, room-failures reading a room once) cut the frequency, not the cause."
acceptance: "After a canvas start the gateway logs no `Invalid proxy server token` for a finished room; proven by counting them in the litellm journal across one canvas restart."
generated_by: claude (host-fixes agent)
proposed_on: 2026-10-03
priority: P2
estimate_h: 2
triage: "no revoked-key denylist in room_keys.py/canvas_ui_tool.py; done sibling fixed only the hourly reads (2026-10-13)"
---

## Why

`room_keys.revoke()` deletes the gateway key and the `roomkey-*` profile but not the key copy inside the finished
conversation's base_state.json. The SDK uses that copy whenever it builds the LLM.

## Options

1. In `canvas_ui_tool._apply_model_info_cipher`, skip the round trip for a key whose hash is in a denylist file
   that `room_keys.revoke()` appends to (no gateway call for a known-dead key; same shape as the existing
   no-credential skip). Needs a canvas restart to load.
2. Retire finished conversations (the disabled `conv-retire.timer` does this; enabling it is the owner's call).
3. Rewrite the stored key of a finished conversation to empty (touches canvas state files; crash-recovery risk).

Option 1 is the smallest. Not done here because it changes the canvas tool and needs a canvas restart.
