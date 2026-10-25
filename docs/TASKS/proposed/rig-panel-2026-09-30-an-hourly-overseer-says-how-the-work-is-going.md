---
id: rig-panel-2026-09-30-an-hourly-overseer-says-how-the-work-is-going
project: free-llm-studio
source: owner
severity: important
evidence:
  - "Owner, 2026-09-30: 'add a task for an overseer, maybe one of the small models, once an hour, that looks
    at the tasks' status and describes how progress is going — only if there are open tasks, and without
    repeating the same thing if I haven't reacted. Maybe advice too, like you give.'"
  - "What the operator actually did by hand on 2026-09-28/29 to answer 'how is it going?': read /api/tasks,
    /api/dash/rooms and /api/dash/tasks; journalctl -u rig-autodispatch for the pool, breaker and lane pause;
    run automerge_conditions() for why-not-merged; read goal records for review findings and models; check
    backups, disk and gateway memory. Each question took 5-20 tool calls."
  - "Findings the operator surfaced that nobody had flagged: the breaker tripped (twice); rooms paused for
    6 h after a canvas recreate; the usage snapshot frozen for 2 h 20 min; 109's disk at 100%; backups
    failing for two days; empty branches shown as merged; three free-model rooms quitting within minutes."
acceptance: "(1) a timer (hourly) runs only when some project has open tasks, rooms or merges pending; (2) a
  deterministic collector gathers facts with sources: per project, tasks open/held/eligible with the pool's own
  reasons, rooms running/stuck/gave-up with lane and model, merges and closes in the last hour and day,
  review outcomes, breaker, lane pause, gateway health, usage snapshot age, backups and disk levels, and the
  deltas since the last digest; (3) a small model on a free lane (fast/bulk; never the paid lane) writes a
  digest of at most ~12 lines: progress, what is blocked and why, and at most 3 advice items, each derived
  from a rule-detected issue (breaker tripped, a task failed N times on free models so suggest escalation or a
  split, a stuck room, a paused project, a stale snapshot, disk or backup trouble) and each citing its fact;
  the model may not state anything absent from the facts, validated against the collected JSON; (4) no
  repetition: a digest is posted only when the set of salient facts changed since the last one, or at most
  every 6 h while the owner has not reacted (no panel visit, no action, the notice unread); an unchanged
  state reposts only a one-line 'no change since HH:MM' at most daily; (5) the digest is a panel notice (its
  own category, info unless an issue is action-worthy) and a '/dash' card with the latest digest, plus
  Telegram only if enabled; (6) proven by tests for the collector, the dedup rule and the fact-check, and by
  a day of live digests the owner can read."
generated_by: owner
proposed_on: 2026-09-30
priority: P2
estimate_h: 6
triage: "rig-overseer is a daily 20:40 audit, no hourly fact-set digest or dedupe; Now page covers part (2026-10-13)"
---

# An hourly overseer says how the work is going

The rig produces the facts, but a person has to dig them out. The overseer collects them the same way
the operator does, finds the issues by rule, and uses a small model only to write them up briefly. It
stays quiet when nothing has changed.

## Design notes
- The rules find issues, and the model only phrases them. This keeps a small model from inventing
  advice.
- The dedup key is a hash of the salient fact set: states, counts per state, the issue list. "The owner
  reacted" means the notice was read, the panel was visited after the digest, or an action was logged in
  actions.log.
- Build it on the rig-core modules (records, dispatch, notify) after the refactor lands. Do not add
  another reader of the monoliths.

## Out of scope
- The overseer never acts: no dispatch, no merge, no reset.
