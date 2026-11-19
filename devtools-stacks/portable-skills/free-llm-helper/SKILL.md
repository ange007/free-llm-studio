---
name: free-llm-helper
description: >
  Use free-llm (fast/bulk/code routes) for bounded, verifiable subtasks: summaries,
  extraction, classification, small code drafts. Single-shot, no tool access, result
  must be verified locally. Use when offloading small tasks to save tokens.
triggers: [free-llm, offload, summarize, extract, classify, draft code, bulk, fast, code route]
---

# Free-LLM helper

## When to use

- Bounded summaries of pre-filtered content.
- Structured extraction from selected text.
- Classification or grouping of items.
- Small code drafts (functions, regex, SQL, small components).
- Tolerant bulk work on non-sensitive data.

## When NOT to use

- Tasks requiring architectural decisions.
- Security-sensitive or transactional logic.
- Hardware control or timing-critical code.
- Material containing secrets or confidential data.
- When local rg/parse is cheaper than preparing context.

## How to call

1. Select the route: `fast` for short summaries/extraction, `bulk` for many items, `code` for code drafts.
2. Prepare a minimal sanitized context (paste signatures, not whole files).
3. Call the helper script with a clear spec.
4. Read the JSON result.
5. Verify locally: run tests, check types, confirm facts.

## Rules

- The result is a draft, never trusted automatically.
- No file access, no command execution by the helper.
- On failure or timeout: stop offloading, do not retry across routes.
- Report which parts were offloaded and that they were verified.
