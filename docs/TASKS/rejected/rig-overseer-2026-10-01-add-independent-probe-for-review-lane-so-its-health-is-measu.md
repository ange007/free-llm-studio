---
id: rig-overseer-2026-10-01-add-independent-probe-for-review-lane-so-its-health-is-measu
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "review     ok         4.4s  nvidia_nim/nvidia/nemotron-3-super-120b-a12b   same head+params as code - not re-probed this lap: tool call"
acceptance: "Review lane runs its own probe cycle and reports independent latency/ok status in the LANES block."
generated_by: rig-overseer
proposed_on: 2026-10-01
status: rejected
closed_on: 2026-10-18
triage: "By design, same as rig-overseer-2026-09-25-make-plan-lane-probe-its-own-deployment-instead-of-copying-c. review now has its own evidence (guard.json of 2026-10-18: 13 live calls, 0 failed, evidence 'traffic'); reasoning shares review's head and params and answers_by review. The wording that makes it read as a gap: rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults (2026-10-18)"
---

# Add independent probe for review lane so its health is measured, not inherited

Review lane shows 'same head+params as code - not re-probed this lap', meaning its ok/latency signal is copied from code lane. If code lane degrades or changes, review lane's status becomes stale without detection.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-10-01; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

> Seen again on 2026-10-02 - this is pass 1 that has reported the same fault.

> Seen again on 2026-10-03 - this is pass 2 that has reported the same fault.

> Seen again on 2026-10-04 - this is pass 3 that has reported the same fault (severity raised to major).

> Seen again on 2026-10-08 - this is pass 4 that has reported the same fault.

> Seen again on 2026-10-09 - this is pass 5 that has reported the same fault.

> Seen again on 2026-10-11 - this is pass 6 that has reported the same fault.

> Seen again on 2026-10-13 - this is pass 7 that has reported the same fault.

> Seen again on 2026-10-14 - this is pass 8 that has reported the same fault.

## Closed 2026-10-18 (triage): by design: one probe answers lanes with an identical request

By design, same as rig-overseer-2026-09-25-make-plan-lane-probe-its-own-deployment-instead-of-copying-c. review now has its own evidence (guard.json of 2026-10-18: 13 live calls, 0 failed, evidence 'traffic'); reasoning shares review's head and params and answers_by review. The wording that makes it read as a gap: rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults
