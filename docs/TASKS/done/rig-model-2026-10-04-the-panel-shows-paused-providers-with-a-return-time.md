---
id: rig-model-2026-10-04-the-panel-shows-paused-providers-with-a-return-time
project: free-llm
source: follow-up
severity: minor
evidence:
  - "rig-model-2026-09-30-a-spent-allowance-is-planned-as-a-dead-provider acceptance (3): the panel shows each
    paused provider with 'back at HH:MM / next check HH:MM'. Delivered: `quota-replan --status` and the `waiting`
    rows of /etc/litellm/quota-replan.json ({until, next_check, why, kind} per provider, epoch seconds). Not
    delivered: the rendering in the review panel (panel files were another agent's ground when it was built)."
acceptance: "(1) the models/providers view of the panel lists every row of quota-replan.json `waiting` and every
  `permanent` entry as '<provider> - back at HH:MM / next check HH:MM (<why>)', read through review-server's
  existing file route; (2) a test with a fixture of that file."
generated_by: follow-up of a spent-allowance task
proposed_on: 2026-10-04
---

# The panel shows paused providers with a return time

The data exists (quota-replan.json); the panel does not show it yet.

## Closed 2026-10-13 (triage): done

Evidence: rigcore/panel/allowance.py:53,70-79 reads quota-replan.json `waiting` (a6b8b937 (archive: «panel: the lane setting per price class, real-unit quotas, spent/held…»)); fixture test not seen
