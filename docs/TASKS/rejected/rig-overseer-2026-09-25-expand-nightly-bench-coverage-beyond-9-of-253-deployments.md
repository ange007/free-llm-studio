---
id: rig-overseer-2026-09-25-expand-nightly-bench-coverage-beyond-9-of-253-deployments
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "NIGHTLY BENCH: 253 deployments, 9 measured today (8 tool-call, 8 big-context), 45 unrouted"
acceptance: "Nightly bench measures at least 50 deployments in a single run"
generated_by: rig-overseer
proposed_on: 2026-09-25
status: rejected
closed_on: 2026-10-18
triage: "Stale. Live bench-big.json on 2026-10-18 holds about 337 entries, 205 carry a tool-call verdict, 26 were tool-measured and 37 checked today (9 on 2026-09-25). The nightly volume is gated on purpose by budget_gate against each provider's allowance (model-context-bench: the owner's rule, part 2), so a fixed target of 50 per run would spend quota the rig chose not to spend. Choosing which unrated models to measure is owned by rig-model-2026-10-05-a-model-with-no-rating-is-measured-on-our-own-stages and rig-model-2026-10-07-models-are-allocated-by-measured-need-and-supply; the stamp counting was fixed in done/rig-overseer-29-the-nightly-bench-is-counted-by-the-wrong-stamp (2026-10-18)"
---

# Expand nightly bench coverage beyond 9 of 253 deployments

Only 3.5% of deployments are validated for tool-call and big-context capability each night; 45 deployments are unrouted and cannot be benchmarked at all. Most of the fleet runs without recent capability verification.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-09-25; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

> Seen again on 2026-09-28 - this is pass 1 that has reported the same fault.

> Seen again on 2026-09-30 - this is pass 2 that has reported the same fault.

> Seen again on 2026-10-01 - this is pass 3 that has reported the same fault.

> Seen again on 2026-10-03 - this is pass 4 that has reported the same fault.

> Seen again on 2026-10-14 - this is pass 5 that has reported the same fault.

## Closed 2026-10-18 (triage): stale premise: bench coverage is no longer 9 of 253

Stale. Live bench-big.json on 2026-10-18 holds about 337 entries, 205 carry a tool-call verdict, 26 were tool-measured and 37 checked today (9 on 2026-09-25). The nightly volume is gated on purpose by budget_gate against each provider's allowance (model-context-bench: the owner's rule, part 2), so a fixed target of 50 per run would spend quota the rig chose not to spend. Choosing which unrated models to measure is owned by rig-model-2026-10-05-a-model-with-no-rating-is-measured-on-our-own-stages and rig-model-2026-10-07-models-are-allocated-by-measured-need-and-supply; the stamp counting was fixed in done/rig-overseer-29-the-nightly-bench-is-counted-by-the-wrong-stamp
