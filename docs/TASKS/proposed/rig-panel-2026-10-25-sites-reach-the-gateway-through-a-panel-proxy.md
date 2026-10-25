---
id: rig-panel-2026-10-25-sites-reach-the-gateway-through-a-panel-proxy
project: free-llm-studio
source: owner
severity: minor
priority: P3
estimate_h: 4
depends_on: []
evidence:
  - "2026-10-25: pie-js has an AI assistant (@pie-js/plugin-ai, OpenAI-compatible). For the owner's own trials the IDE key (rigcore.panel.idekey: virtual key `rig-ide`, daily budget, 30 rpm) is enough - the gateway answers CORS `*` - and the demo got a development key field. A key in a public page can be taken by any visitor, so sites (kontrl, vicus) need the key to stay on the server."
  - "An agent started this on 2026-10-25 and was stopped by the owner's choice ('IDE key now, proxy later'); its partial work is on branch worktree-agent-ab2b12426ef38650c (not merged)."
acceptance: "A panel route /api/ai/v1/{chat/completions,models} forwards to the gateway with a server-held scoped virtual key (reuse the idekey/room_keys key path, no second key system); callers authenticate with the panel session or a per-site token (name, allowed origins with CORS preflight, allowed lanes, per-minute/day caps, max body and tokens, revocable, usage shown); streaming passes through; no key in any response or log; paid lanes only with `ai.allow_paid`; tests for auth, CORS, caps, lanes, streaming and no-key-leak."
generated_by: owner
proposed_on: 2026-10-25
---

# Sites reach the gateway through a panel proxy

Do this when AI is put on a public site. Until then the IDE key in the demo's development field is the owner's way to try it.
