---
id: rig-host-2026-10-03-revoked-room-keys-are-used-by-reading-finished-rooms-again-every-hour
project: free-llm
source: measurement
severity: moderate
evidence:
  - "Gateway 104 `journalctl -u litellm`, 2026-10-03: 6192 `Invalid proxy server token` ERROR lines, 3096 requests, every one a `GET /v1/model/info` -> 401 from 192.168.1.232 (LXC 109). None is a chat call. Gateway time is EEST (UTC+3)."
  - "Two patterns. Bursts of 53-79 at 12:02, 12:17, 12:32, 12:47 EEST = 09:02, 09:17, 09:32, 09:48 UTC = the canvas-watch restart times (task rig-host-2026-10-03-canvas-watch-restarts-an-idle-canvas-every-15-minutes). And a steady 33-44 an hour at :21:57 EEST (04:21:57 UTC) = 109 `room-failures.service` start 04:21:56 (hourly timer)."
  - "The sender is not a timer or script holding keys: it is agent-canvas. `canvas_ui_tool.py` patches the OpenHands SDK `_get_model_info_from_litellm_proxy`, which the SDK calls when it builds the LLM of a stored conversation, with the key stored in that conversation. 109 holds 87 conversations, each with a Fernet `agent.llm.api_key` and `agent.condenser.llm.api_key` in base_state.json; the gateway has 28 keys (room_keys.by_room) and 28 `roomkey-*` profiles, all for live rooms. The other 59 conversations carry a revoked key (the 54 revoked keys of the analysis). Loading one costs one 401."
  - "On a canvas start the SDK loads all of them (53 refused per burst). The hourly one is room-failures: `run_pass` re-evaluates a settled room whenever its `seen` mark differs, and `fetch_events` GETs `/api/conversations/<id>/events/search`, which loads the conversation. Live 2026-10-03 19:50: 44 of 81 settled candidates had `seen != fingerprint`; the stored mark said `gone`, the current one `finished`. room-outcome-audit hands room-failures its own `limit=30` list every 15 minutes (`record_settled(rooms)`), where an older room is absent and so `gone`; room-failures' own hourly pass sees the full canvas list, `finished`. The two overwrite each other's mark, so ~44 rooms are re-read every hour (`88 room(s) looked at, 0 record(s) written`)."
  - "`model-refusals` groups the spend log by model; the refused rows have an empty model and print as `(no model recorded)`."
acceptance: "(1) room-failures' mark is the same for `gone` and `finished`, so a settled room is read once, not hourly; (2) model-refusals ignores spend rows with no model; (3) tests/test_revoked_keys_are_not_hit_every_hour.py passes on 109; installed files md5-equal to the repo; after install the 401 count in the hour after a room-failures pass drops from 33-44 to near 0 (a one-time re-read of every room on the first pass is expected)."
generated_by: claude (host-fixes agent)
proposed_on: 2026-10-03
---

## Why

A stored conversation keeps the key it was created with after the room's key is revoked. Anything that makes the
canvas load such a conversation costs a 401 at the gateway and a noise row in the refusal sweep.

## What changed

- `devtools-stacks/host-scripts/room-failures`: `fingerprint()` treats `gone` and `finished` as one status.
- `devtools-stacks/litellm/model-refusals`: `AND coalesce(model, '') <> ''` in the spend-log query.
- The restart-driven bursts end with the canvas-watch fix.

## Out of scope

Dropping the stored key of a finished conversation, or making the SDK shim skip a known-revoked key, needs a canvas
restart and a change to the canvas tool: filed as
`docs/TASKS/proposed/rig-canvas-2026-10-03-a-finished-conversation-keeps-a-revoked-key-and-every-load-asks-the-gateway-with-it.md`.

## Outcome

Installed 2026-10-03 on 109 (room-failures a7b79acec1bf415dade9a0fcafda364f, was f14b1ce9f86fc2ff0ca6e57ec59ae7a5 = origin/main)
and 104 (model-refusals ef696afbc3ace3d05d8d45b8a13c3531, was e9296f4d9094a63b243055bb1f279de7 = origin/main). Backups
`*.bak-revoked-keys-read-once` and `*.bak-no-model-rows-are-not-a-model`. Tier 1 on 109 PASS. The hourly effect is
not yet measured live (VM 105 / the NFS share went down during the install, see the report); the next room-failures
pass will show it.
