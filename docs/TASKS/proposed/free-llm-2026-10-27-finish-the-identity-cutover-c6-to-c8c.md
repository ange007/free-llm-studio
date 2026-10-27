---
id: free-llm-2026-10-27-finish-the-identity-cutover-c6-to-c8c
project: free-llm
status: proposed
priority: P1
evidence:
  - "2026-10-27 identity-shadow --days 3 on 104: provider 126+178 rows, 10+12 diffs, all 'new names a provider the old missed' (opencode_go, cloudflare); price_class: last_chance.entry_is_free differs 13/126, row_is_free 49/2576 (29 github_copilot old free / new included), model_info.free 35/126 (gemma old no / new free), provider_of:885 6/126; last-chance membership 0 diffs; panel chips 2380 -> 2575 (181 merges); host/host_owner spend rows 0"
  - "Design docs/research/2026-10-20-one-identity-layer-design.md (C1..C11): C1-C5 live on 104; C6, C7, C8a/c, C9-C11 not done and never filed (model-usage-json:340 'Until C6'; model-daily-cap:1922 route.split('/')[0]; last_chance.py:136/149 and quota_gate marker_free/provider_of:885 keep their own free rules; GENERIC_PREFIX literal in provider_map.py:43)"
  - "2026-10-26 core 7846609: a route string matched a live link of one provider to another provider's row (two providers sharing openai/) - the class of bug C6/C7 removes"
acceptance: "(1) each string reader of design C6 calls the identity function for its subject; an identity-shadow run before the commit shows only intended differences; (2) last_chance.row_is_free/entry_is_free and quota_gate marker_free/provider_of call identity.price_class; the copilot (included vs free) and gemma (model_info.free vs price) differences are decided by the owner and recorded in the core CHANGELOG; model-plan --dry-run identical before and after; (3) route-keyed outcomes/latency/cache stores read basket|product first and the legacy key second, and the writer emits the new key in one install; (4) a test bans route.split('/')[0] and GENERIC_PREFIX literals outside identity; (5) identity-shadow is re-run after each step and its result recorded in this file."
---

# Finish the identity cutover: string readers, route-keyed pools, gateway price rules

Owner rule (2026-10-21): provider and model identification live in ONE core layer used by the gateway, the planner and the panel. Steps C1-C5
are live; the rest stopped without a task. Order: C6 per file (model-usage-json, model-daily-cap, quota_gate, model-watch, model-outcomes,
laneread, now.fallbacks, the panel's allmodels/models._pick), then C8c (gateway free rules -> identity.price_class; a quiet hour, the money guard
stays fail-closed), then C7/C10 (route-keyed pools and stores, dual read, one-install writer, a legacy aging window), then R4/R5 (modelident a
thin call, accept the 181 chip merges), then C11 (remove the literals). One commit per file; identity-shadow before and after each step - a
manual gate, never a timer (docs/OPERATOR.md section 8). Effort about 5 days.
