---
id: rig-bridge-2026-11-01-a-resumed-room-gets-a-fresh-300-and-the-chain-ceiling-does-not-hold
project: free-llm-studio
status: proposed
priority: P2
severity: moderate
source: measurement
estimate_h: 3
files: devtools-stacks/rig-core/rigcore/handover.py, devtools-stacks/rig-core/rigcore/common/callceiling.py, tests/test_chain_ceiling_holds_across_resumes_2026_11_01.py
evidence:
  - "docs/research/2026-11-01-calls-per-merge.md section 9: 8 task sessions made more than 301 calls in 7 days: 5c3003c4 940, dad32c47 794, 298a753b 684, 9dd48d20 362, e953d752 324; max_iterations (300) is OpenHands' per-/run limit and every resume starts a fresh 300 (rigcore/audit/hold.py comment); 65 of 134 canvas rooms had more than one run"
  - "handover.py:275-308: the chain ceiling SECOND_CEILING_CALLS (600, or the data-derived callceiling) did not stop 940, 794 and 684"
acceptance: "tests/test_chain_ceiling_holds_across_resumes_2026_11_01.py: a room whose calls summed over all its runs (and its handover predecessors) reach the chain ceiling is not resumed again and is handed to the owner's card, whatever the per-run count; it fails before the change and passes after it, and the existing handover tests stay green."
---

# A resumed room gets a fresh 300 calls and the chain ceiling does not hold

Every resume gives a room another 300 calls, and the chain ceiling meant to bound a task's room chain let three chains reach 684-940
calls (evidence 1, 2).

## What changes

1. Find where the ceiling is checked (`handover.py:275-308`, `common/callceiling.py`) and every path that resumes a room
   (continue, nofinish resume, fix rounds, stall retries) and list them.
2. Check the ceiling on the summed calls of the room and its predecessors before any resume; at the ceiling, no resume, the card asks
   the owner.

## How to verify

`rig/slot-test <slot> tests/test_chain_ceiling_holds_across_resumes_2026_11_01.py` plus `grep -l handover tests/`.

## Out of scope

The ceiling's value and derivation; OpenHands' max_iterations.
