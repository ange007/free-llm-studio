---
id: rig-panel-2026-10-27-a-resume-with-the-gateway-down-drops-the-connection
project: free-llm-studio
status: done
resolved_on: 2026-10-27
outcome: "rekey_before_resume answers a refusal (409, code key, the gateway is not answering) when the key list raises; tier-2 test test_a_resume_with_the_gateway_down_is_refused_with_the_reason_not_dropped passes on CT 109 (branch test-bugs-1027)"
source: measurement
severity: minor
depends_on: []
evidence:
  - "2026-10-27 test-suite health run, CT 109 (no gateway on 127.0.0.1): `tests/tier2/test_inbox_api.py::test_a_finished_room_that_gave_up_is_continued_and_a_running_one_is_refused` got `http.client.RemoteDisconnected` from `POST /api/dash/room {action: continue}`. The server's stderr: `review-server do_POST line 2714 rekey_before_resume -> rigcore/panel/dispatching.py:673 room_keys.by_room() -> room_keys.listing() -> RoomKeyError: GET /key/list ... Connection refused`, uncaught, so the handler thread dies and the browser sees a closed connection, not an answer."
acceptance: "`rekey_before_resume` (rigcore/panel/dispatching.py) treats a gateway that cannot list keys like any other refusal the caller already handles: `POST /api/dash/room` with action run or continue answers a JSON 409/503 that says the gateway is not answering, never drops the connection. One tier-2 test: `room_keys.by_room` raising RoomKeyError gives that answer."
generated_by: operator
priority: P3
estimate_h: 1
proposed_on: 2026-10-27
---

# A resume with the gateway down drops the connection

`rekey_before_resume` calls the gateway's key list with no guard. While the gateway restarts, "continue" and "run" on a room make the panel close the connection instead of saying why.
The test that found it now stands in for the key list so it does not depend on a gateway being there.
