---
id: rig-panel-2026-10-04-room-rows-carry-this-runs-steps-and-the-last-action
project: free-llm-studio
source: follow-up
severity: minor
evidence:
  - "Live review 1 (docs/research/panel-redesign-2026-10-04/live-review-1.md, N2 and 'designed but missing'): the Now page's
    ring read 'step 4121/300' because `/api/dash/rooms` gives `events`, the room's whole life, and the design's ring is the
    steps of THIS run of 300. The fix on the page side (rigcore.panel.now.run_ring) draws a ring only when a room row carries
    `run_steps`; no row does yet, so no ring is drawn and the card says 'подій: N' (events) instead."
  - "The design's 'what the room is doing now' line (last action) has no source either: review-server's room row has no last
    event. `.doing` shows only a pending permission today."
acceptance: "(1) review-server's `/api/dash/rooms` row carries `run_steps`: the actions of the current run, counted from the
  event after the last goal start or continue message (the canvas events list already holds both), never the lifetime
  `events` count; (2) it carries `doing`: one short line from the last action event (the command, or the file edited), cut at
  a word, run through rigcore.panel.scrub.scrub; (3) now.py passes `doing` through scrub and now.html draws it in `.doing`
  next to the ring; a test with a room that has been continued twice (lifetime events 4121, run_steps 75 -> ring 25)."
generated_by: follow-up of the live-review-1 fixes
proposed_on: 2026-10-04
priority: P2
estimate_h: 1.5
triage: "now.py reads `row.run_steps`; review-server room row never emits `run_steps` or `last_action`, so the ring is empty (2026-10-13)"
---

# Room rows need this run's steps and the last action

The ring and the 'what it does now' line are built on the page side and wait for two fields from review-server's room row.
Kept out of the live-review-1 fix because review-server is being changed by the task-page work at the same time.
