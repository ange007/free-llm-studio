---
id: rig-model-2026-10-17-opencode-go-moved-to-a-new-inference-endpoint
project: free-llm
source: operator-audit
severity: major
depends_on: []
evidence:
  - "https://opencode.ai/v2/docs/console/go/ (read 2026-10-17): Go's base URLs are now https://opencode.ai/inference/go/openai/v1/chat/completions (also /responses, /anthropic/v1/messages, /google/v1beta/models/<model>), and the model list is https://opencode.ai/inference/go/v1/models. A client must send a stable `x-opencode-session` per conversation and identify itself with its own User-Agent."
  - "The gateway config on LXC 104 still uses api_base https://opencode.ai/zen/go/v1 for every opencode-go model and sends `x-opencode-session` in extra_headers, but no User-Agent of its own."
  - "The old key answered 401 api_key_expired. A new key (2026-10-17 22:51, length 51) lists the 37 Go models on the new endpoint but answers 403 'This API key can't call models' on every model, both old and new endpoint. The Go subscription in the key's workspace is likely not active; that is the owner's to fix in the Console."
  - "Free models in Go: longcat-2.5-preview-free (unlimited, limited time) and beam-free (regional). Zen's free tier refuses API use outright: 403 FreeTierError 'can only be used from within OpenCode'."
acceptance: "(1) The opencode-go provider definition (the registry, not hand-edited config) uses the new inference base and model-list URLs and sends a rig User-Agent plus the per-conversation x-opencode-session. (2) With a key the owner has activated, a 5-token call on longcat-2.5-preview-free through the gateway returns 200 and is billed as free. (3) model-plan probes the Go models from the new list, and the free ones enter lanes only through the planner. (4) The catalog refresh reads the new model-list URL, so new Go models appear on their own."
generated_by: operator-audit
---

OpenCode changed how Go is called. The rig still uses the old endpoint and has no current working key.
