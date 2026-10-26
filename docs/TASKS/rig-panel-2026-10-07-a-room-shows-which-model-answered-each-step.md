---
severity: moderate
priority: P1
estimate_h: 4
triage: "Room tag partly done: gateway.spend_metadata (rigcore/gateway.py:14, 4a43fca8 (archive: «rooms: one builder, one lane owner, one key and one spend header for…»)) carries room/parent. Missing: step number in metadata, per-room model timeline reader in panel/review-server, deleted-room history, no test (2026-10-18)"
---

# A room shows which model answered each step

Owner, 2026-10-07: «в нас не ведеться запис по кімнатах (до їх видалення) - які моделі працювали в який час і з якими повідомленнями? (номер повідомлення чи щось таке)».

## Why
The data is already recorded, but nobody can see it and part of it is missing. Measured on 104, 2026-10-07:
- `LiteLLM_SpendLogs` holds 168,461 rows since 2026-08-03. Deleting a room does not delete them.
- Every row holds the time, the lane (`model_group`), the deployment that answered (`model`), the tokens and the status.
- The room comes in `spend_logs_metadata` through a header: `{via, room, task, project, caller}`.
- In the last day, 1,390 of 7,340 calls (19%) carried no room. Among them:
  - the gateway's own probes;
  - the bridge's single-shot callers;
  - sub-agents before `usage_id` "agent-<name>".
- No call carries the conversation step. A model cannot be matched to the canvas event it produced, so "this step was a wrong edit, which model wrote it" has no answer.
- The panel and the room card show only a cost sum per room. Lane-head problems (pins on `code` and `plan` that bypassed admission, 2026-10-06/07) were found from journal lines, not from the room.

## Acceptance
- **Every model call a room causes carries the room**, including sub-agents, the condenser and the bridge's single-shot calls about that room (review, arbiter, scout). Untagged calls are only those with no room: probes and the planner's own checks.
- **A room's calls carry a step number**: the conversation event index (or the agent step count) when the call was made. It goes into the same `spend_logs_metadata`, through the existing header.
- **The room page has a model timeline** read from the spend log:
  - one row per step with the time, lane, model that answered, fallbacks walked, tokens, latency and status;
  - grouped runs of the same model, so a head change mid-room is one visible line;
  - it stays readable after the room is deleted, by room id.
- **One reader** of the spend log for this view and the existing cost sums. No second query layer.
- **No provider or model names in code.**

## Audit 2026-10-26 (PARTLY)

Room tag in spend metadata done (rigcore/gateway.py:14, 4a43fca8); /api/dash/rooms now returns served_models per room (panel/dash_rooms.py). Missing: step number in metadata, a per-room model timeline on the room page, history for deleted rooms, no test.
