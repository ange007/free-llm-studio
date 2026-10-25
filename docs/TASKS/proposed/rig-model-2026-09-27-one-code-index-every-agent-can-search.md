---
id: rig-model-2026-09-27-one-code-index-every-agent-can-search
project: free-llm-studio
source: owner-request
severity: low
depends_on: []
blocked_on: "owner decision on scope (see Open questions)."
evidence:
  - "Owner request 2026-09-27: consider semantic code indexing at the free-llm level, provided it is not
    tied to LM Studio and is fast."
  - "Zoo Code 3.84 codebase indexing (read from its extension bundle): embedder providers `openai`,
    `ollama`, `openai-compatible`, `gemini`, `mistral`, `vercel-ai-gateway`, `bedrock`, `openrouter`,
    `semble`; the only vector store is **Qdrant** (`codebaseIndexQdrantUrl`, optional API key). So any
    OpenAI-compatible embeddings endpoint works, which includes this rig's LiteLLM gateway."
  - "Measured 2026-09-27 on the owner's laptop (RTX 5070 Ti, LM Studio): `nomic-embed-text-v1.5`
    (84 MB, 768 dims, 2048-token context) embeds 83 chunks of ~1.5k chars in 2.85 s = **29 chunks/s**;
    a 10k-chunk repository would take ~6 min for the first index, later only changed files re-embed."
  - "This rig's Ollama (CT 110 llm-local, `http://192.168.1.112:11434/api/tags`) currently has no
    embedding model: `granite4:tiny-h`, `qwen3:4b`. Nothing was installed or changed for this task."
priority: P2
estimate_h: 6
triage: "open and waiting for the owner (blocked_on scope). Symbol lookup for rooms exists (done/rig-tools-2026-09-22-nothing-can-answer-where-is-this-class: host-scripts/code-index, ctags, built at room start) but no embedding model, embed alias or Qdrant exists: no embed route in litellm/config.yaml, CT 110 has only chat models. Owner-requested: do not reject without asking (2026-10-18)"
---

# One code index every agent can search

## Idea

The rig provides the two shared pieces, clients bring their own indexer:

1. **Embeddings as a gateway model.** A LiteLLM alias (e.g. `embed-code`) backed by an embedding model
   on llm-local (`nomic-embed-text` via Ollama is the obvious first candidate). Every client uses the
   same OpenAI-compatible `/v1/embeddings` URL; swapping the model later is a gateway change. Index and
   query must use the same model, so the alias is part of the index's identity.
2. **Qdrant as a stack.** One instance with an API key, reachable from the owner's machine and from
   rooms. Zoo Code points `codebaseIndexQdrantUrl` + `openai-compatible` embedder at it.

Rooms (OpenHands) have no built-in indexer. For them a small MCP tool `codebase_search(query, repo)`
over the same Qdrant collections would expose what Zoo Code indexed, or rooms index their own workspace
with the same embedder.

## Open questions for the owner

- Is llm-local's GPU fast enough for embeddings next to its chat models (measure chunks/s there;
  the laptop figure above is the bar), or should embeddings stay on the owner's machine?
- Shared collections between Zoo Code (Windows paths) and rooms (container paths): worth mapping,
  or one index per client?
- Where Qdrant lives (VM 105 with the other stacks, or next to the gateway) and its disk budget.

## Acceptance

With the alias and Qdrant configured, Zoo Code indexes this repository through the gateway, and a
`codebase_search` for "where does the rig decide which lane a task goes to" returns the right file in
its top 3. Measured chunks/s on the chosen embedding host is recorded here.
