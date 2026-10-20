---
id: rig-model-2026-10-20-one-session-id-for-every-room
project: free-llm
source: operator
severity: minor
priority: P2
estimate_h: 2
depends_on: []
evidence:
  - "OpenCode Go's docs (https://opencode.ai/docs/go/, read 2026-10-20): clients should send 'a stable session ID in x-opencode-session for each conversation' and identify themselves with their own user agent, not a generic SDK name. Go uses the session for routing and prompt caching, and it monitors traffic for abuse."
  - "Live config.yaml on 104: every opencode-go deployment carries one fixed header, extra_headers x-opencode-session: rig-<one uuid>. All rooms and lanes share that one session. A call with no header gets HTTP 400 MissingSessionID."
  - "The same page says free models (LongCat 2.5 Preview Free, Beam Free, MiniMax M3.1 Flash Free) have an 'Unlimited' monthly limit for a limited time and stay usable after the usage limit is reached. No rate limit is published, and /inference/go/v1/models returns ids only, with no limit metadata."
acceptance: "(1) A call to a provider whose registry entry asks for a per-conversation session header carries a session derived from the caller's own stable conversation key: the room key room-<cid> (room_sticky already reads it), else the request's own key, so one room keeps one session across its calls and two rooms never share one. (2) The header name and the need for it are registry data (e.g. adapter.session_header), never a provider name in code. The fixed per-deployment value becomes the fallback for callers with no conversation key. (3) The rig's own user agent is sent where the registry asks for one. (4) Tests: two rooms get two sessions, one room keeps its session, and a caller with no key gets the fallback. (5) A live read after a day: the Go prompt-cache share per room, from the spend log's cached-token fields, against the day before."
generated_by: operator
proposed_on: 2026-10-20
---

# One session id for every room

OpenCode Go asks for one session id per conversation. The gateway sends one id for all of them, which costs Go's routing and prompt cache and does not look like the coding-agent traffic Go is meant for.
