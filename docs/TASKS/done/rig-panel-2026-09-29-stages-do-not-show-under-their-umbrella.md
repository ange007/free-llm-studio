---
id: rig-panel-2026-09-29-stages-do-not-show-under-their-umbrella
project: free-llm
source: measurement
severity: moderate
evidence:
  - "2026-09-29: pie-js-12 and pie-js-15 were split into stages (6dec8ea on components/pie-js future): pie-js-12-s1..s5 and pie-js-15-s1..s3, with depends_on chains and umbrellas marked blocked_on. On /tasks they appear as unrelated flat rows."
acceptance: "on /tasks (and the task page) stages are grouped under their umbrella, in depends_on order, each with its state, and the umbrella shows 'N of M stages done' and closes itself when the last stage merges (or says why not); proven by a tier-3 test on a fixture and by pie-js-12's group on the live page."
generated_by: measurement
proposed_on: 2026-09-29
---

# Stages do not show under their umbrella

Part of docs/research/2026-09-29-panel-information-architecture.md.

## Closed 2026-10-11

Built by de5b944b (archive) ('umbrellas by their stages'): rigcore/panel/taskpage.py stages_of() groups stages under their umbrella in depends_on order with each state, and merge_line_of() says what an umbrella waits for; tests/test_panel_live_review_3.py.
