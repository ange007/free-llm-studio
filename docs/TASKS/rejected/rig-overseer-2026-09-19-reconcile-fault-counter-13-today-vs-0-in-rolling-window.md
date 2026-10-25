---
id: rig-overseer-2026-09-19-reconcile-fault-counter-13-today-vs-0-in-rolling-window
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "FAULTS THAT NEVER LEFT THE PROXY: 13 today, 0 in the window"
  - "health.json written 9m ago (rolling 24h window)"
acceptance: "Fault counter for the rolling 24h window equals or exceeds the calendar-day counter at any given timestamp."
generated_by: rig-overseer
proposed_on: 2026-09-19
priority: P2
estimate_h: 1
triage: "cause found 2026-10-18: client_faults.day is 24 h rolling and .window the widest fast step (360 min), the digest printed them as today and in the window (litellm/model-health:100-102,563-581,593), so the counters are consistent and only the labels misled. 2026-10-19: the digest now labels the 24 h window (overseer_facts.py, installed with merge ff0bc1c8 (archive: «Merge branch 'fix/overseer-drafts' into ship/ov»)); the width of the second window waits on the core change in rig-model-2026-10-19-client-faults-name-the-window-they-count and the first two nightly passes; fix tracked in rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults"
---

# Reconcile fault counter: 13 today vs 0 in rolling window

At 20:40 UTC the calendar day (00:00–20:40) is a strict subset of the rolling 24h window (20:40 yesterday – 20:40 today). 13 faults today cannot yield 0 in the window unless the counter reset, the window definition drifted, or faults are being dropped before the proxy logs them.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-09-19; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

## Folded in on 2026-09-21: 1 earlier drafts of the same fault

`rig-overseer` reported two fault counters disagree on 2 separate nightly passes and, because its dedupe keyed on the title it had just written, filed a new file each time. Those files are merged here; their evidence follows so nothing is lost with them.

**rig-overseer-2026-09-17-reconcile-proxy-fault-counters** - Reconcile proxy fault counters
  - FAULTS THAT NEVER LEFT THE PROXY: 14 today, 0 in the window

> Merged by hand 2026-09-21. The dedupe itself is fixed in `rig-overseer` as of the same
> day: the prompt now carries what is already filed and a recurrence appends a dated line
> instead of a new file.

> Seen again on 2026-09-26 - this is pass 1 that has reported the same fault.

> Seen again on 2026-10-09 - this is pass 2 that has reported the same fault.
