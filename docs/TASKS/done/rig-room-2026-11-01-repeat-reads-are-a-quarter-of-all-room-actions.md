---
id: rig-room-2026-11-01-repeat-reads-are-a-quarter-of-all-room-actions
project: free-llm-studio
status: superseded
superseded_by: "docs/research/2026-11-03-room-efficiency-plan.md step 5 (file-view range cap + dedupe after simulating observation bytes)"
priority: P3
severity: moderate
source: measurement
estimate_h: 4
evidence:
  - "docs/research/2026-11-01-calls-per-merge.md section 7: in 134 canvas rooms, merged rooms spend 63.1 % of actions on reads and 34.8 % of reads repeat a file already viewed; unmerged rooms 70.8 % and 41.4 %; e.g. 5c91621b 340 reads (191 repeats) and 9 edits"
  - "same doc cause 7: the prompt sits at 33-35 k tokens per call for 280 of 300 calls"
  - "memory of an earlier trial: masking old observations cut cached tokens and raised uncached ones (prompt cache ~59-62 % of room tokens) - any change must be simulated on uncached tokens first"
acceptance: "A research note docs/research/<date>-repeat-reads.md simulates, on the recorded events of at least 20 rooms, a read ledger (a repeated view of an unchanged file answers with a short 'unchanged since step N' instead of the content) and reports uncached input tokens before and after; the task closes with a go/no-go and, on go, a follow-up task with a check."
---

# Repeat reads are a quarter of all room actions

Rooms re-read files they already read, more so in rooms that never merge (evidence 1). A read ledger could answer a repeat of an
unchanged file briefly, but the prompt cache makes the saving uncertain (evidence 3), so this is measured before anything is built.

## What changes

1. Replay recorded events of 20+ rooms (CT 109 canvas events) through a ledger model; count uncached tokens with and without.
2. Write the note with numbers and the decision.

## Out of scope

Building the ledger; the agent's prompt.
