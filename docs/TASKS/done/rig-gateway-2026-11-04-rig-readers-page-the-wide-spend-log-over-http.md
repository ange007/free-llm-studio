---
id: rig-gateway-2026-11-04-rig-readers-page-the-wide-spend-log-over-http
project: free-llm-studio
status: done
resolved_on: 2026-11-04
outcome: "room-failures and model-outcomes read the spend log through core lib/spend_window.py (model-outcomes in one read for every room, its private spend cache deleted); rig-api serves POST /spend-window; rig-ship places /etc/free-llm/spend-window.{url,token} on CT 109 every ship. litellm-usage-push never read the log (it carries files) and independence.py stays on /spend/logs/v2 (the bridge container has no /etc/free-llm)."
priority: P2
severity: moderate
source: measurement
estimate_h: 4
depends_on: free-llm-2026-11-04-twenty-two-readers-scan-the-wide-spend-table
files: devtools-stacks/rig-core/rigcore/review/independence.py, devtools-stacks/host-scripts/room-failures, devtools-stacks/host-scripts/model-outcomes, devtools-stacks/host-scripts/litellm-usage-push, tests/test_rig_spend_readers_narrow_2026_11_04.py
check: rig/slot-test <slot> tests/test_rig_spend_readers_narrow_2026_11_04.py
evidence:
  - "2026-11-04: rigcore/review/independence.py:446 and host-scripts/room-failures:264 page LiteLLM's `/spend/logs/v2` (page_size 1000, per key alias); model-outcomes keeps its own cached_spend_fetch; litellm-usage-push reads `/spend/logs` with the master key. Each answer carries the wide rows of \"LiteLLM_SpendLogs\" (914 MB table, 451 MB of it metadata JSON) for a few columns the rig uses."
  - "The core task free-llm-2026-11-04-twenty-two-readers-scan-the-wide-spend-table builds one narrow spend window for the gateway's own readers."
acceptance: "tests/test_rig_spend_readers_narrow_2026_11_04.py: independence.py, room-failures, model-outcomes and litellm-usage-push import the one spend library core/lib/spend_window.py (installed on CT 109 as /usr/local/lib/free-llm/, like identity.py) instead of paging /spend/logs; their outputs on a recorded window are identical before and after; model-outcomes' private spend cache is deleted."
---

# The rig's readers page the wide spend log over HTTP

After the core's narrow spend window exists, the rig's four spend readers move onto it so no reader pages the wide table any more, and
model-outcomes' own cache (a second copy of the same rows) goes.
