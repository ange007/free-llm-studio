---
id: free-llm-2026-11-01-lanes-whose-bound-is-their-own-cut-read-a-per-lane-first-token-p95
project: free-llm
status: proposed
priority: P3
severity: moderate
source: analysis
estimate_h: 4
files: litellm/model-reliability, litellm/modelplan/ordering.py, tests/per-lane-first-token-bound.py
check: python3 tests/per-lane-first-token-bound.py
evidence:
  - "interactive's bound is its head timeout (25 s), and the gateway cuts there only while no content has arrived (stream_deadline); the bound is compared with a whole-call p95 measured across all lanes, where room prompts run to 70k tokens against interactive's 25k"
  - "nim nvidia/nemotron-3.5-super-vl-120b, 2026-10-31: whole-call p95 28.0 s, first-token p95 17.6 s - its real cut share is under 5 % while the bound reads it 12 % over"
  - "model-reliability already records ttft (p50, p95, max) per route, not per lane; core 0c60bac made ordering.read_p95 the one reading of a route's speed for a lane"
  - "docs/research/2026-11-01-soft-time-bounds-design.md (Q3) and its independent review recommend this as the principled fix for the owner's '28 s vs 25 s' case"
acceptance: "tests/per-lane-first-token-bound.py: a route over interactive's bound on whole-call p95 but inside it on that lane's own first-token p95 (with LATENCY_MIN_CALLS own calls) may lead it, and the same route on a lane whose bound is not its own cut is still read by the whole-call p95; it fails before the change and passes after it, the rest of the core tests stay green, and a read-only model-plan --check replay on the gateway lists which interactive admissions change."
---

# Lanes whose bound is their own cut read a per-lane first-token p95

A lane whose head bound is its own first-content cut compares that bound with the wrong number: a whole-call p95 across every lane's
prompt sizes (evidence 1, 2). Read the lane's own first-token p95 there, through the one speed reading (evidence 3).

## What changes

1. `litellm/model-reliability`: also write a per-lane ttft p95 for lanes that hurry (bound = own cut).
2. `litellm/modelplan/ordering.py` `read_p95`: for such a lane with `LATENCY_MIN_CALLS` own calls, return that value; otherwise the
   whole-call p95 as today. It stays the one reading.
3. `tests/per-lane-first-token-bound.py` (new).

## Out of scope

The tolerance band, the time-box, other lanes' bounds.
