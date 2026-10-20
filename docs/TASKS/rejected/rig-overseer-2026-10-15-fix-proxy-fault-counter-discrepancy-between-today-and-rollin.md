---
id: rig-overseer-2026-10-15-fix-proxy-fault-counter-discrepancy-between-today-and-rollin
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "FAULTS THAT NEVER LEFT THE PROXY: 2 today, 0 in the window"
acceptance: "The proxy's 'today' and 'rolling 24h' counters for faults that never left the proxy agree when the calendar day falls within the rolling window."
generated_by: rig-overseer
proposed_on: 2026-10-15
status: rejected
closed_on: 2026-10-18
triage: "Duplicate of rig-overseer-2026-09-19-reconcile-fault-counter-13-today-vs-0-in-rolling-window (open). Cause found: model-health writes client_faults.day over 24 h rolling and .window over the widest fast step (360 min), the digest prints them as 'today' and 'in the window', so '2 today, 0 in the window' is consistent (2 in 24 h, none in the last 6 h). Label fix: rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults (2026-10-18)"
---

# Fix proxy fault counter discrepancy between today and rolling window

The digest reports 'FAULTS THAT NEVER LEFT THE PROXY: 2 today, 0 in the window' but the calendar day (20h40m at 20:40 UTC) is fully contained within the rolling 24h window, so the counts cannot both be correct.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-10-15; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

## Closed 2026-10-18 (triage): duplicate of rig-overseer-2026-09-19-reconcile-fault-counter-13-today-vs-0-in-rolling-window

Duplicate of rig-overseer-2026-09-19-reconcile-fault-counter-13-today-vs-0-in-rolling-window (open). Cause found: model-health writes client_faults.day over 24 h rolling and .window over the widest fast step (360 min), the digest prints them as 'today' and 'in the window', so '2 today, 0 in the window' is consistent (2 in 24 h, none in the last 6 h). Label fix: rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults
