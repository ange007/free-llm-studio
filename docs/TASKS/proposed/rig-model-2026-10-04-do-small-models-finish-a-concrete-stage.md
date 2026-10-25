---
id: rig-model-2026-10-04-do-small-models-finish-a-concrete-stage
project: free-llm-studio
source: owner
severity: important
evidence:
  - "Owner, 2026-10-04: after the instruction fixes, re-check sub-agents with small models."
  - "Earlier sub-agent work (room-delegation-02/04, rig-canvas-2026-09-22/23/24) was mostly about making sub-agents run
    at all (definitions, cipher shim, pre-tool-use guard, php tests); no measured success rate of a small model on a
    concrete, bounded stage exists."
  - "Since then, the main reasons rooms failed were the rig's own: fix rounds without the task text, texts ordering
    refused git writes, uncheckable DONE WHEN, a 41-46k fixed prefix, no fallbacks on room lanes (2026-10-04 audit,
    reviews). After those fixes land, small-model results become meaningful for the first time."
  - "The 2026-10-04 design review recommends stages as separate rooms, not sub-agents; this measures it instead of
    assuming it."
depends_on:
  - the seven rig-prompts-2026-10-04-* tasks (installed)
  - rig-model-2026-10-04-room-lanes-collapsed-to-one-deployment (installed)
acceptance: "A bounded experiment, run once the dependencies are live: (1) pick 6 stages that each have a check: and
  <=3 files (e.g. pie-js-24-s15-s1..s3 on `future`, vicus-prod-47-s1..s2 on master, one foundation-test); (2) run
  each stage three ways on a fresh base: A) a room on the room lane as today, B) a room pinned to a small fast model
  (gemini-3.5-flash-lite or the best fast free one) with the scout/stage brief, C) a sub-agent with the same brief
  started from a parent room; (3) record per run: check green yes/no, rounds, calls, prompt tokens, wall time, review
  verdict, failure class; (4) report a table and a recommendation: which path for which stage size, and whether
  sub-agents are worth keeping; (5) no merges from the experiment without the normal gate; experiment branches are
  kept, not deleted."
generated_by: owner
proposed_on: 2026-10-04
priority: P2
estimate_h: 6
triage: "Pure measurement task, no results (unverified) (2026-10-13)"
---

# Do small models finish a concrete stage?

Measure it, after the instruction fixes: the same bounded stages run as today's room, as a room on a small fast model
with a concrete brief, and as a sub-agent - so the choice between sub-agents and separate rooms rests on numbers.
