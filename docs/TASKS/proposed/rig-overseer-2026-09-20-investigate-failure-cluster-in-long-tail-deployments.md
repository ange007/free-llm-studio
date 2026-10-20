---
id: rig-overseer-2026-09-20-investigate-failure-cluster-in-long-tail-deployments
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "Block B top 8: 233 req, 0 failed"
  - "Block B +39 more: 162 req, 24 failed"
acceptance: "Failure rate in the long-tail group drops to match the top-8 baseline (≈0 %) after the root cause is fixed."
generated_by: rig-overseer
proposed_on: 2026-09-20
priority: P2
estimate_h: 1
triage: "one-off 09-20 digest; needs fresh gateway stats before it counts (2026-10-13)"
---

# Investigate failure cluster in long-tail deployments

All 24 failures today occurred in the 39 least-used deployments (14.8 % failure rate) while the top 8 deployments had zero failures. The pattern suggests a systemic issue (quota, version, or routing rule) affecting the tail.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-09-20; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

## Folded in on 2026-09-21: 1 earlier drafts of the same fault

`rig-overseer` reported failures cluster in the least-used deployments, which the nightly bench barely reaches on 2 separate nightly passes and, because its dedupe keyed on the title it had just written, filed a new file each time. Those files are merged here and raised to major; their evidence follows so nothing is lost with them.

**rig-overseer-2026-09-18-improve-nightly-bench-deployment-coverage** - Improve nightly bench deployment coverage
  - NIGHTLY BENCH: 208 deployments, 14 measured today (2 tool-call, 1 big-context), 5 unrouted

> Merged by hand 2026-09-21. The dedupe itself is fixed in `rig-overseer` as of the same
> day: the prompt now carries what is already filed and a recurrence appends a dated line
> instead of a new file.

> Seen again on 2026-09-30 - this is pass 1 that has reported the same fault.

> Seen again on 2026-10-05 - this is pass 2 that has reported the same fault.

> Seen again on 2026-10-06 - this is pass 3 that has reported the same fault.
