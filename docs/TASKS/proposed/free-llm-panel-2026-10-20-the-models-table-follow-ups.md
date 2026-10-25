---
id: free-llm-panel-2026-10-20-the-models-table-follow-ups
project: free-llm-studio
source: measurement
severity: low
generated_by: the agent that built the /providers models table (feat/panel-all-models)
---

# The /providers models table: two things it still lacks

The table (`GET /api/dash/models`, `rigcore/panel/allmodels.py`) replaced the per-card fold. It was first drawn grouped by provider; on a copy of
the live mirror (2026-10-20: 2512 models, 25 providers, 42 of them under a gateway name) that answer was 241 KB and every filter change fetched it
again. The owner asked for one row per MODEL instead (`feat/models-table-by-model`), which closed item 1 of the first version of this file.

1. **Closed - the table is fetched once per open.** The answer is the compact rows of 1026 models (the 2512 provider rows merged by the planner's
   own rating identity, a chip per provider), 235 KB plain and 23 KB gzipped on the wire (`review-server` packs a JSON answer over 16 KB for a
   client that accepts gzip). It is good for a minute: filters, sorts and the URL fragment act on it in the page and ask the server for nothing;
   a chip's popover is fetched per model, the first time one of its chips is looked at (12 KB for the widest model, 14 providers). The tier-3 test
   `tests/tier3/test_all_models_page.py` holds it (one table request, one popover request per model, 44 px targets on a phone, no sideways scroll).
2. **A client snippet.** The "connect from an IDE" box names the gateway address and the lane names but not how to paste them into Roo / Zoo
   Code (base URL, model, "OpenAI compatible"). One copyable block per lane, never carrying a key.
3. **Tool-call verdicts older than a month.** `bench-big.json` rows keep `tools_when`; the table shows the date in a popover but still counts a
   verdict of any age as "OK" for the "take now" box and the tools filter. Decide whether an old one should demote to "claimed" (the planner's own
   rule for a stale probe is `provider_state.LIMIT_AGE_D`).

Acceptance: 2 - the box gives one copy-paste block per lane with the address and the lane name and no key (a tier-3 assertion on the text);
3 - a verdict older than the planner's limit age shows as "claimed" with its date, and does not enter "take now".
