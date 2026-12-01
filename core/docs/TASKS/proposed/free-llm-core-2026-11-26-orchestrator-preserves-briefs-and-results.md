---
id: free-llm-core-2026-11-26-orchestrator-preserves-briefs-and-results
project: free-llm-core
source: incident
severity: major
estimate_h: 6
depends_on: []
files: agent-tools/opencode/fl-orchestrate/runner.js, agent-tools/opencode/fl-orchestrate/handoffs.js, agent-tools/opencode/fl-orchestrate/guards.js, agent-tools/opencode/fl-orchestrate/contracts.js, agent-tools/opencode/fl-orchestrate/v2-adapter.js, agent-tools/opencode/fl-orchestrate/stage-gates.js, agent-tools/opencode/fl-orchestrate/lifecycle.js, agent-tools/opencode/fl-orchestrate/tests/test-orchestration-boundaries.js
check: node agent-tools/opencode/fl-orchestrate/tests/test-orchestration-boundaries.js
evidence:
  - "handoffs.js and guards.js take only the first 1200 characters. An offline fixture puts the action after character 1200 and reproduces its disappearance from the stage prompt."
  - "runner.js starts a new run from envelope.task alone; while awaiting input it treats plain text as the answer. A bare continuation after a failed run reached a child without the previous objective."
  - "contracts.js accepts a nested evidence object from a truncated outer result, then the schema reports missing stageId, status and summary. Reproduced offline; the exact payload behind the live error is unknown."
  - "stage-gates.js shares the critical-review gate between reviewer and debugger. An offline read-only debugger fixture with status pass, evidence and a critical finding returns ok false and revisable true."
  - "lifecycle.js times the whole child prompt, including tools and host retries. Two route attempts each expired after 600000 ms; that is not evidence of how long a single provider request took."
acceptance: "The offline boundary check covers long briefs, bare follow-ups, truncated versus complete results, read-only critical diagnosis versus mandatory review, and slow active versus stalled attempts. It requires no gateway, paid calls or live changes."
generated_by: agent
proposed_on: 2026-11-26
---

# Preserve task intent and distinguish stage results from infrastructure failures

1. Use the same bounded task representation for main and side stages. Preserve the actionable tail and constraints; if the brief cannot be represented, say so before dispatch instead of silently cutting it. For an ambiguous bare follow-up, offer an explicit continuation or ask for the missing action; do not classify it as an unrelated standalone task or replay writes automatically.
2. Test the OpenCode adapter with interim, terminal and late messages. Validate only the current turn's complete terminal result; never accept nested JSON from a truncated result. Distinguish invalid JSON from turn completion not confirmed, and never accept a late result from a stopped or superseded attempt. A child transcript alone does not prove which payload the parser saw.
3. Preserve valid read-only diagnostic reports and their severity. A critical diagnosis is a finding, not a failed diagnosis. A critical mandatory review must still block promotion and request revision when applicable.
4. Separate the hard attempt deadline from provider retries and active native tools in diagnostics. Cover a progressing tool, a stalled attempt and bounded fallback with fake clocks. Keep cancellation and write-lock safety. Do not raise gateway or stage timeouts globally as a substitute.

Keep these fixtures offline. Also run the existing question, stage timeout, adapter and run-manager tests before shipping a fix.
