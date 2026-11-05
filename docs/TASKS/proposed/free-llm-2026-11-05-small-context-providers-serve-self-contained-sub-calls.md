---
id: free-llm-2026-11-05-small-context-providers-serve-self-contained-sub-calls
project: free-llm-studio
status: proposed
priority: P3
severity: moderate
source: owner-request
estimate_h: 4
files: docs/research/2026-11-05-small-context-sub-calls.md
check: test -s docs/research/2026-11-05-small-context-sub-calls.md
evidence:
  - "2026-11-05: Groq (8K TPM, ~6-7 k tokens per request), Cloudflare (provider_request_cap 6000, 10,000 neurons/day) and similar small-context free providers serve ~0 room calls, because a room call is ~30-35 k input tokens (efficiency review)."
  - "Owner asked whether an 'advisor'-like split could use them; Claude Code's advisor is the opposite pattern (a stronger model reads the FULL conversation, Anthropic API only), so it does not apply; the inverse - the room's model hands small self-contained sub-calls to small-context models - would."
  - "Existing doors: snippet-mcp write_code (a code snippet from a brief), conversation-mcp; need_tools_v1 was called 0 times in 14 days, so a tool a room may call is not proof it will be called."
acceptance: "docs/research/2026-11-05-small-context-sub-calls.md measures on >= 40 recent rooms' events: how many actions are self-contained sub-calls a 6 k-token model could serve (write one function from a spec, summarise one file or one test output, classify a failure), how often rooms call write_code today and on which lane, and the uncached-token and provider-capacity effect of routing those to small-context providers; it ends with go/no-go and, if go, the smallest change (lane/route for snippet-mcp and a summarise tool) with its own check."
---

# Small-context providers could serve self-contained sub-calls

Free small-context providers sit idle because room calls are too big for them. Measure whether the room's model could hand them small,
self-contained sub-calls (a snippet, a summary, a classification), and only then route those calls there.
