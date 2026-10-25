---
id: rig-panel-2026-10-03-the-panel-shows-which-model-serves-each-lane
project: free-llm-studio
source: measurement
severity: moderate
evidence:
  - "usage.json now carries `served.day` and `served.week` per room lane (model-usage-json, lane_served.py) and
    guard.json carries `served` and `degraded` (model-plan --write). Checked on LXC 104: week figures strong
    nemotron-3-super 96% of 1,466, reasoning 59%, review 56%, code 46%; nothing on the panel reads them."
  - "rig-model-2026-10-03-lanes-serve-their-weakest-model acceptance (a) asks for the figure on the panel."
acceptance: "The panel's lanes view shows, for each room lane, the model that served most of its successful calls
  in 24 h and 7 days with its share, and a `degraded` badge with the reason from guard.json; proven with
  rig/panel-smoke against the live panel and one screenshot in docs/TASKS/evidence/<id>/."
generated_by: measurement
proposed_on: 2026-10-03
priority: P2
estimate_h: 1.5
triage: "narrowed: dash.html:903 shows one model name; no 24h/7d top-model share and no guard.json `degraded` badge (2026-10-13)"
---

# The panel shows which model serves each lane

The figures exist on the gateway and in the mirror; the dashboard page and `panel.js` do not render them. Read
`served` from usage.json and `degraded` from guard.json (both already mirrored), add a column and a badge to the
lanes view. Out of scope: any routing change.

## Triage note (2026-10-13)

Scope narrowed by the verifier (2026-10-13): dash.html:903 shows only `modelCell(row.served)`. Open: the 24 h and 7 d top model with its share, and a `degraded` badge with the reason from guard.json. (The 'guard degraded' in providers.html is the provider failure ratio, provider_state:346, not guard.json's lane `degraded`.)
