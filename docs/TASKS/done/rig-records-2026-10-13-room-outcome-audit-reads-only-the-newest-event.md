---
status: done
project: free-llm
area: room-outcome-audit
filed: 2026-10-13
priority: P0
estimate_h: 1.5
triage: "Done by 04cc31df (archive: «fix: one reader of a room's last meaningful event, shared by the…») (2026-10-13): rigcore/common/lastevent.py is the one reader; room-outcome-audit, infra_fault and review-server use it; verified live on CT 109 2026-10-17. Second half, 2026-10-18 (branch fix/audit-reads-all-errors): the audit read only the room's END, so the errors along the way (five rejected tool calls before a step limit) were never recorded. rigcore.common.roomerrors groups every AgentErrorEvent/ConversationErrorEvent of the whole room by event kind, tool and message prefix, counts them, classifies with scrub.fail_kind (moved to rigcore.common.scrub: audit and panel are one layer and may not import each other) and keeps the 'Tool X not found' tool list; canvasapi.room_errors reads the log paged (the canvas ignores kind__eq), judge.record_errors puts it on the task's mark (`errors`), `room-outcome-audit --room-errors CID...` prints it read-only. lastevent is unchanged (the panel's cause of death). Found on the way: report_rooms_without_test_tools asked kind__eq=AgentErrorEvent&limit=5, which the canvas ignores, so it read the first five events of any kind and could never fire; it now reads the first five pages through room_errors."
---

# room-outcome-audit reads only the newest event

`room-outcome-audit`'s `last_error_event` has the defect fixed in review-server's `room_fail` and in `infra_fault` (commit 4bc0d6bb (archive: «fix: a room an outage stopped is resumed first, one the rig stopped…»)). It reads only the newest event, but the canvas writes a `goal` state update right after an error event, so a room that ended on an error looks like it ended on nothing.

Fix: use the same reader. Take the newest event that is neither a state update nor a hook event, and stop at a later `running` update. One shared function, not a third copy.

Acceptance: a test with an error followed by a `goal` update reports the error.
