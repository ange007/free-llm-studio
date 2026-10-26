---
id: rig-bridge-2026-09-30-a-room-paused-with-no-recorded-reason-stays-paused
project: free-llm-studio
source: owner
severity: important
evidence:
  - "Room cef83df6 (kontrl-ts-16e) got an InterruptEvent at 2026-09-30 17:13:56Z after 612 events, 196 calls and 9.5M
    prompt tokens in 23 min. It stayed paused about 1.5 h until the operator resumed it by hand. No journal line on 109
    (goal-watch, oh-telegram, review-server, rig-autodispatch) names a pause or a resume in that minute."
  - "rig-autodispatch kept counting the paused room as 'working there (limit 1)' and skipped 3 kontrl tasks."
  - "Auto-resume exists for a canvas restart and for infra errors; a bridge restart at 18:5x left both running rooms
    running. A pause from an unknown caller has no path back."
  - "Owner, 2026-09-30: is there recovery after a bridge restart?"
acceptance: "(1) every pause the rig itself makes writes one line with its caller and reason (goal record `paused_by`,
  `paused_why`, and the journal); (2) a room paused with no such record for 15 min is resumed once, and one info notice
  says 'resumed a room paused by an unknown caller'; a second unexplained pause of the same room within an hour is
  left paused and raises a warn notice instead; (3) a paused room with an explained pause shows the reason on the card;
  (4) find and name the caller of cef83df6's pause if the canvas logs still hold it; (5) tests: unexplained pause ->
  one resume; explained pause -> left alone; repeat -> warn, no loop."
generated_by: owner
proposed_on: 2026-09-30
priority: P1
estimate_h: 3
triage: "2026-10-19: code on installed (merge f8f4cf43 (archive: «Merge branch 'fix/paused-room-reason' into ship/pr»), fix/paused-room-reason): acceptance 1 (paused_by {at,by,why} at every pause site), 3 (the card says why or no recorded reason) and 5 (tests/test_a_room_paused_with_no_recorded_reason_2026_10_19.py) done; 4: cef83df6's own pause is not recoverable from the canvas events. Open: acceptance 2 is not live, the sweep (rigcore.unexplained, last pass of room-superseded-close) ships DRY (PAUSE_SWEEP_DRY_RUN defaults to 1 and is not set in /etc/rig.conf on 2026-10-19). Awaiting live proof: read the dry-run list in the journal, set PAUSE_SWEEP_DRY_RUN=0, then see one unexplained pause resumed after 15 min with the info notice and a repeat within an hour left paused with the warn"
status: done
resolved_on: 2026-10-26
---

# A room paused with no recorded reason stays paused

Nobody owns a pause that nobody recorded, so the room waits for a person and blocks its project.

## Done (audit 2026-10-26)

Acceptance 1, 3, 5 on installed (merge f8f4cf43, tests/test_a_room_paused_with_no_recorded_reason_2026_10_19.py). Acceptance 2 is live: /etc/rig.conf on CT 109 line 76 sets PAUSE_SWEEP_DRY_RUN=0 and room-superseded-close runs hourly ("handled 0 room(s) paused by an unknown caller" at 15:44, 16:44, 17:45, 18:45 on 2026-10-26); all 25 paused rooms in /api/dash/rooms carry a pause_why, so there is no unexplained pause for the sweep to resume. Acceptance 4 (name the caller of cef83df6's pause) is not recoverable from the canvas events (2026-10-19) and is dropped.
