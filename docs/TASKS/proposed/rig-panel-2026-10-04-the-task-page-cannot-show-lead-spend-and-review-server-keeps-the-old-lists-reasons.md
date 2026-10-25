---
id: rig-panel-2026-10-04-the-task-page-cannot-show-lead-spend-and-review-server-keeps-the-old-lists-reasons
project: free-llm-studio
source: analysis
severity: minor
generated_by: claude-opus-5.5
proposed_on: 2026-10-04
acceptance: "the task page shows lead spend (split, scout, review on the lead lane) per task when it is non-zero, from a record that names the task; review-server no longer carries working_reason()/reason_of() and the reason_key/reason_params fields that only the deleted /review list read, and tests/test_review_server_folding.py's working_reason checks go with them"
priority: P2
estimate_h: 2
triage: "model-usage-json lead_section (465-515) groups by kind/provider, no task (2026-10-13)"
---

# The task page cannot show lead spend, and review-server keeps the deleted list's reason words

Found while building the task page (slice 4 of the panel redesign).

1. Design section 5 (owner answer 10) asks for spend "lead / last-chance, only when non-zero or paid". Last-chance is per room
   (`last_chance_usd` in `/api/dash/rooms`). Lead spend is in `usage.json` `lead` by caller kind and provider only
   (`model-usage-json` `lead_section`): no task or room. So the page shows last-chance and nothing for lead.
   Fix: `gateway_complete(task=...)` already sends the task; record it in the usage snapshot's `lead` rows, then add `lead`
   to `rigcore.panel.taskpage` `spend`.
2. `/review` is a redirect now. `working_reason()`, `reason_of()` and the `reason_key`/`reason_params` they put on every
   `/api/tasks` card were worded only by that page's dictionary. They stay for now because `/api/tasks` is read by the bridge's
   sweeps and `tests/test_review_server_folding.py` pins them; remove them once nothing reads those two fields.
