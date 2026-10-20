---
id: rig-overseer-2026-10-07-investigate-why-error-state-rooms-show-zero-refusals
project: free-llm
source: rig-overseer
severity: minor
evidence:
  - "65c6e7df error ... refusals 0"
  - "bcc10516 error ... refusals 0"
  - "1575f99c error ... refusals 0"
  - "bafb38f0 error ... refusals 0"
  - "a1f3492c error ... refusals 0"
  - "516288e7 error ... refusals 0"
  - "4eafa5e6 error ... refusals 0"
  - "4e08d1e3 error ... refusals 2"
  - "dc780017 error ... refusals 1"
  - "3df30a86 error ... refusals 0"
acceptance: "Root cause identified: either refusal counter fixed, error-state trigger documented, or digest updated to show correct refusal counts."
generated_by: rig-overseer
proposed_on: 2026-10-07
status: rejected
closed_on: 2026-10-18
triage: "Duplicate of done/rig-overseer-2026-09-14-determine-why-two-error-rooms-have-zero-refusals (closed 2026-09-15): a room ends in error from a lane-availability dead end or as a reviewer room invisible to room-outcome-audit, not from model refusals, so refusals=0 on an error room is expected; the reviewer-room gap has its own task. Nothing in the 10-07 digest line contradicts that (2026-10-18)"
---

# Investigate why error-state rooms show zero refusals

Nine rooms are in error state but all show refusals=0 in the digest. Rooms typically enter error after refusal accumulation; zero refusals suggests either the refusal counter is not incrementing, the error state is being set by a different mechanism, or the digest is not capturing the refusal events.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-10-07; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

> Seen again on 2026-10-13 - this is pass 1 that has reported the same fault.

## Closed 2026-10-18 (triage): duplicate of done/rig-overseer-2026-09-14-determine-why-two-error-rooms-have-zero-refusals

Duplicate of done/rig-overseer-2026-09-14-determine-why-two-error-rooms-have-zero-refusals (closed 2026-09-15): a room ends in error from a lane-availability dead end or as a reviewer room invisible to room-outcome-audit, not from model refusals, so refusals=0 on an error room is expected; the reviewer-room gap has its own task. Nothing in the 10-07 digest line contradicts that
