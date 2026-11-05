---
id: free-llm-2026-11-04-a-reviewer-lane-is-picked-by-its-chains-readers
project: free-llm-studio
status: done
priority: P3
severity: minor
source: measurement
estimate_h: 3
files: devtools-stacks/rig-core/rigcore/review/independence.py, tests/test_reviewer_room_reads_at_the_bar_2026_11_04.py
check: rig/slot-test <slot> tests/test_reviewer_room_reads_at_the_bar_2026_11_04.py tests/test_reviewer_independence.py
evidence:
  - "Replay of 671 judged review rounds (core tests/reader-bar.py, merge-gate step 6): after the reader filter 18 stay weak; 8 of them had no at-bar non-author reader on the chain of the lane they were sent to while another reviewer lane's chain held one that answered then (`pool_alive`)."
  - "`choose_reviewer_lane` ranks lanes by their HEAD (`meets`: the head's overall at the bar, not the author); with the gateway's `reader_bar` the head no longer decides who answers - any route of the chain that reads does."
acceptance: "choose_reviewer_lane prefers, among lanes whose head does not meet the bar, a lane whose chain (tiers rows of the lane and its -fbN links, `readers_at_bar`) holds a reader at the bar that is not the author; the replay's 'reader on another reviewer lane' count goes 8 -> 0 without moving a strong round; a test pins both."
---

# A reviewer lane is picked by its chain's readers, not by its head

Merge-gate step 6 lets the gateway walk only the readers of a reviewer room's lane chain. The rig still picks the lane by its head, so a
round sent to a lane whose chain holds no reader fails open while another reviewer lane held one (evidence 1). Pick the lane whose chain
reads when no head does (evidence 2); the step-7 deletion of the weak-round machinery is not part of this.

## Outcome (2026-11-05)

`choose_reviewer_lane` asks `readers_at_bar(..., only=lane)` for each lane whose head is under the bar (the author's models out, as `reader_ask` leaves them out) and, with no
head at the bar, picks from the lanes whose chain holds a reader (`chain_reader`, `reader_overall` on the pick; reason `CHAIN_READER`, `same_model` False when that reader answers);
`reviewstrength.assess` rates such a round by the reader. A head at the bar still decides, so a strong round does not move. Pinned in
`tests/test_reviewer_lane_is_picked_by_its_chains_readers_2026_11_05.py`. Not replayed over the 671 rounds: core `tests/reader-bar.py` and the goal records are not in this checkout or
on CT 109 under the rig's goal dir; the 8-round pattern is the test's fixture.
