---
id: free-llm-panel-2026-10-20-the-models-table-follow-ups
project: free-llm
source: measurement
severity: low
generated_by: the agent that built the /providers models table (feat/panel-all-models)
---

# The /providers models table: three things it still lacks

The table (`GET /api/dash/models`, `rigcore/panel/allmodels.py`) replaced the per-card fold. Measured on a copy of the live mirror
(2026-10-20: 2512 models, 25 providers, 42 of them under a gateway name): the default answer is 241 KB (25 groups of 10 rows), and every
filter change fetches it again.

1. **Rows only for the groups that are open.** A collapsed group needs its header and counts, not its ten rows. Ask the server for the
   headers first and fetch a group's rows when it is opened (the `provider` + `offset` + `limit` query already does this for «show more»).
   Expected: the first answer drops to the size of the open group plus 25 headers (about 25 KB).
2. **A client snippet.** The "connect from an IDE" box names the gateway address and the lane names but not how to paste them into Roo / Zoo
   Code (base URL, model, "OpenAI compatible"). One copyable block per lane, never carrying a key.
3. **Tool-call verdicts older than a month.** `bench-big.json` rows keep `tools_when`; the table shows the date on tap but still counts a
   verdict of any age as "OK" for the "take now" box. Decide whether an old one should demote to "claimed" (the planner's own rule for a stale
   probe is `provider_state.LIMIT_AGE_D`).

Acceptance: 1 - the first `/api/dash/models` answer on the live mirror is under 40 KB and opening a group asks for its rows; the tier-3 test
`tests/tier3/test_all_models_page.py` still holds (lazy fetch, chunked rows, 44 px targets, no sideways scroll).
