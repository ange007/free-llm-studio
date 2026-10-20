---
id: rig-review-2026-10-04-dedupe-reads-does-not-reset-after-a-condensation
project: free-llm
source: measurement
severity: low
evidence:
  - "Hook refusals (`UserRejectObservation`) per room: 6f0a390a 122, 0877cd56 76, 030c6e08 35, c262813d 32, 50ab0d53 27, 92ef9061 26. Typical text: `unchanged since step 63 (91 lines); re-read with force ...`. Each refusal is a model call."
  - "`devtools-stacks/canvas-workspace/dedupe-reads.py` refuses the third unchanged read; the module docstring itself says compaction drops file contents and makes the agent read again. The room has 17-30 `Condensation` events and re-reads after each. c262813d: 450 actions, 233 `file_editor view`."
acceptance: "The per-path read count resets when a Condensation event is newer than the last read; reads after a condensation are never refused. Measured on a replay of c262813d's events the hook refuses at most a handful. Refusals per room are reported in the panel room row."
generated_by: rig-triage
proposed_on: 2026-10-04
---

# dedupe-reads does not reset after a condensation

After compaction the old copy is gone from the context, so a re-read is legitimate, yet the hook counts it as a
third read and refuses it. The agent then retries with a range. This is an amplifier of the 999/1781/2245-call
rooms, not their root cause.

## Closed 2026-10-13 (triage): done

Evidence: canvas-workspace/dedupe-reads.py:105 `condensed_after`, used at :230
