---
severity: low
priority: P3
estimate_h: 3
triage: "New (2026-10-19), follow-up of the capability re-check: a capability deny lifted by the tool-call bench stays in agent_unfit for good"
---

# A lifted capability deny is never promoted to a lane head

`model-daily-cap`'s capability re-check (core `fix/capability-deny-counted`) lifts a deny whose model calls a tool
at the lanes' size into `agent_unfit`: a fallback, never a head. For a structural lift the probation ends by
re-measuring the spend log and removing the `agent_unfit` note. For a capability lift `check_relapse` deliberately
does not do that: the log cannot see what the ban was about (it counts prose as a success), so the entry stays a
fallback and prints "probation over, and it stays a fallback" on every half-hourly pass.

Nothing else removes the note. A model that earned its way back and is now a good head candidate stays a tail
position for ever.

What it wants: at the end of the probation, one bench at the head bar (`min_tool_rate`, at the lanes' size, through
`model-context-bench --tools-at` and the same `capability_verdict` with the head floor), and on a pass the
`agent_unfit` note is dropped and the record is confirmed; on a refusal the probation is extended and the line
is printed once, not every pass.

Acceptance: a lifted capability entry whose bench passes at `min_tool_rate` is confirmed and leaves `agent_unfit`;
one that does not stays; the half-hourly pass spends nothing.
