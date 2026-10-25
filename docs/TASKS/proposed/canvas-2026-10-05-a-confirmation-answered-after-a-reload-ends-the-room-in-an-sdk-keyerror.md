---
id: canvas-2026-10-05-a-confirmation-answered-after-a-reload-ends-the-room-in-an-sdk-keyerror
project: free-llm-studio
source: measurement
severity: moderate
evidence:
- room d26bb8f8 (conversation d26bb8f8fd3b46eca07fbfa77dbd619e) reached goal `complete` on 2026-10-05 00:11 with an
  ActionEvent (`rm -rf test-results/.playwright-artifacts-4`, tool_call_id call-fbeec847-...) in `waiting_for_confirmation`.
  It sat idle 10.8 h; one panel confirm at 11:00:57 loaded the conversation from disk, the pending action ran (its
  ObservationEvent is event 01332) and the very next step failed with `ConversationRunError ... KeyError 'call-fbeec847-...'`.
- traceback (agent-canvas, SDK 1.49.3): agent.py:893 `_astep` -> llm_summarizing_condenser.py:306 `_get_forgotten_events` ->
  view/view.py:49 `manipulation_indices` -> view/properties/tool_call_matching.py:93 `pending_tool_call_ids.remove(...)`.
- mechanism, reproduced offline with the room's own events inside the container: `View.from_events` on load enforces
  ToolCallMatchingProperty and drops the ActionEvent that has no observation yet ("1 events dropped"); the pending action
  is then executed from `active_branch()` and its ObservationEvent is appended to the cached view incrementally
  (`state.py` ~370-385, `append_event`) with no enforcement; the next `manipulation_indices` finds an observation whose
  action is not in the view and `.remove()` raises.
- not ours: no Condensation event in the last 30 events; the id on the ActionEvent and the ObservationEvent is identical on
  disk; exactly one respond_to_confirmation (the panel's); strip_thinking works on LLM requests in the proxy and never edits
  stored events; the bridge was not restarted.
acceptance: Either the canvas image carries an SDK where answering a confirmation that survived a reload leaves the room
  running (reproduce with the same recipe: load the events up to a pending ActionEvent, append its ObservationEvent,
  call `view.manipulation_indices`, no KeyError), or an upstream issue is filed with the evidence above and the rig has a
  stated workaround. Rooms no longer reach this state often: `rooms.auto_confirm_up_to` answers the in-tree low-risk actions
  that used to wait for hours.
generated_by: measurement
proposed_on: 2026-10-05
priority: P2
estimate_h: 3
triage: "SDK 1.49.3 still in canvas container; no workaround in repo; rare thanks to auto_confirm_up_to (2026-10-13)"
---

# An answered confirmation after a reload ends the room in an SDK KeyError

The fault is in the OpenHands SDK (software-agent-sdk 1.49.3), not in the bridge, the panel or our proxy.

Upstream wording: when a conversation is resumed from disk with a pending confirmation (an action with no observation),
the cold `View.from_events` drops the action; the pending action is then executed from the raw branch and its
observation is appended to the cached view incrementally, without re-enforcing. The next
`ToolCallMatchingProperty.manipulation_indices` raises `KeyError` on `pending_tool_call_ids.remove()`. Possible fixes:
rebuild the view after executing pending actions; make `manipulation_indices` tolerate an orphan observation; do not
enforce-drop an action that is still pending.

Not tested: whether a reload of the conversation clears the stale view after the error. A hand-off check for whoever takes it.
