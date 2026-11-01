---
id: rig-bridge-2026-11-01-an-owners-fix-round-waits-for-a-lane-behind-the-rigs-own-rooms
project: free-llm-studio
status: done
resolved_on: 2026-11-01
outcome: "an owner's fix note refused for a full rig joins the owner-start queue (for: fix), served before the dispatcher's own picks and ahead of the rig's own resumes; the worker waits for a lane-free signal or 60 s and counts its log from the last put-back; the card says 'fix accepted - waiting for a lane (N ahead of it)'. Branch fix/owner-fix-first, tests/test_an_owners_fix_note_goes_first_2026_11_01.py"
priority: P1
evidence:
  - "2026-10-31 22:06-22:09 (CT 109 clock): bridge log 'presses: 67e5b99d-....json taken after 2334..2481 s', '9dd48d20-....json taken after 2389..2506 s' - the presses worker (bc25a4a0) takes each fix note every ~20 s, finds no lane, puts it back; 40 min of that while the cards (changes_returned: 67e5b99d, 9dd48d20, 91e32427, a4a59a89) look idle to the owner"
  - "All 4 room lanes busy for hours: the live rooms run on lane strong, whose head (step-5-preview) answered p50 62 s, p90 275 s over the last 6 h (spend log); a core fix for the slow strong head is in progress"
  - "Owner, 2026-11-01: 'what about review asked for changes but the room is no longer working?'"
acceptance: "(1) an owner's fix note waiting for a lane goes FIRST to the next free lane, before the dispatcher's own picks - the same owner-first queue as the owner's starts (rig-panel-2026-10-31-an-approved-mergeable-attempt-is-a-merge-card-and-owner-starts-queue); (2) a note waiting for a lane is not re-taken every 20 s: it waits for a lane-free signal (or a 60 s recheck) and the 'taken after N s' log counts from the last put-back, not from the file time; (3) the card says 'fix accepted - waiting for a lane (N ahead of it)' with the live position; tests: an owner fix note jumps the dispatcher's queue, the card shows its position"
---

# An owner's fix round waits for a lane behind the rig's own rooms

The owner's fix is taken at once now, but its fix round needs a room lane; with all lanes busy it waits behind the dispatcher's own
picks, and the presses worker re-takes and puts it back every 20 s while the card looks idle. An owner's fix goes first to the next free
lane, waits quietly, and the card says where it stands.
