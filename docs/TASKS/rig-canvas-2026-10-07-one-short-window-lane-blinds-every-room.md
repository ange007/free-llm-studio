---
severity: major
priority: P1
estimate_h: 3
triage: "canvas_min_window in planner done (modelplan/settings.py:226, lane_rules.py:150, test_code_lane_rules); missing: health check for search 500, dispatcher still deletes a room when the canvas will not answer (review-server:6732), live re-plan (2026-10-18)"
---

# One short-window lane blinds every room

## Why
Measured on 109 and 104, 2026-10-06/07:
- model-repair pinned `plan` to `cloud-fast` and `review` to `gemma26`. The pinned routes have request caps of 7,000 and 6,000 tokens. Both pins bypassed the lane's admission (fixed in 312bc37 (archive: «fix: a pin passes the gates of the lane it leads, and a pin that…»): a pin passes the gates of the lane it leads).
- The canvas SDK refuses an LLM whose window is under 16,384 tokens (`LLMContextWindowTooSmallError`). It read `plan`'s window as 7,000 from the proxy's `/v1/model/info`.
- Every live conversation on `plan` kept that window in memory. The value stayed after the lane was re-planned onto a 1M-token model, because the disk copy holds `max_input_tokens: None` and only a restart re-reads it.
- `GET /api/conversations/search` validates every conversation's LLM, so one such conversation fails the whole search with 500. The canvas logged 2,628 errors from 20:32 UTC.
- Effects:
  - the bridge could not list rooms;
  - `rig-autodispatch` refused to start rooms ("the canvas would not say (HTTP Error 500)"), deleted each new room and backed the project off for 60 min.
- Fixed at 22:33 UTC by removing the pins and restarting `agent-canvas`.

## Acceptance
- **The planner never gives a lane the canvas uses a window under the canvas minimum.** The minimum is one number in the policy, with the SDK's 16,384 as the default. The check covers the head, every fallback, pins, twins and the standby. It reads the same request cap that `request_caps_on_deployments` writes as `max_input_tokens`.
- **A health check notices a canvas that answers `/conversations/search` with 500**, names the error class, and tells the owner within one bridge poll. The bridge does not treat it as "no rooms", and the dispatcher does not delete a fresh room for it.
- **A re-planned lane reaches live conversations without a canvas restart**, or the restart is part of the re-plan when a lane's window changed across the canvas minimum. Whichever is lighter; measure first.
- **No provider or model names in code.**

## Triage note (2026-10-13)

Narrowed scope (triage 2026-10-13): canvas_min_window done (modelplan/settings.py:219, lane_rules.py:150); missing: health check for /conversations/search 500, live re-plan

## Audit 2026-10-26 (PARTLY)

Met: canvas_min_window in the planner (modelplan/settings.py, lane_rules.py, test_code_lane_rules). Remains: the health check for a canvas answering /conversations/search with 500, the dispatcher still deleting a fresh room when the canvas does not answer (panel/dispatching.py drop_unguarded_room callers at 257, 344, 497), and the re-plan reaching live conversations.
