---
id: free-llm-2026-11-08-a-shut-merge-gate-always-says-why
project: free-llm-studio
status: proposed
priority: P2
severity: major
source: measurement
estimate_h: 4
files: devtools-stacks/rig-core/rigcore/merge/policy.py, devtools-stacks/rig-core/rigcore/review/claim.py, tests/test_a_shut_gate_says_why_2026_11_08.py
check: rig/slot-test <slot> tests/test_a_shut_gate_says_why_2026_11_08.py
evidence:
  - "2026-11-06..08: 10 finished rooms (1190 calls) have merge_ok false and no merge_why (e.g. pie-js 2f35e978 273 calls, vbb c788017c 307 calls); 4 more (370 calls, e.g. vbb f342a56e, 6bd5df53) were refused because the acceptance quote was not in the room's own tool outputs, although the bridge's own measured run on the same head was green."
acceptance: "tests/test_a_shut_gate_says_why_2026_11_08.py: every path of merge_allowed that returns False writes a non-empty merge_why and merge_code; a room's done whose acceptance quote matches the bridge's own measured run line on the same head is accepted as quoted; fails before the change and passes after it."
---

# A shut merge gate always says why, and the bridge's own run counts as the quote

Ten rooms ended with a shut gate and no reason; four good `done`s were refused only because the quote came from the bridge's run, not the room's.
