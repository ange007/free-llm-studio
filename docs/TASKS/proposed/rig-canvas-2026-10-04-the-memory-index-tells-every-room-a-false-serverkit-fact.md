---
id: rig-canvas-2026-10-04-the-memory-index-tells-every-room-a-false-serverkit-fact
project: free-llm-studio
source: measurement
severity: moderate
depends_on: []
evidence:
  - "/root/.openhands-canvas/memory/MEMORY.md (mounted as the user memory) is injected into every room's
    dynamic_context as <MEMORY_CONTEXT>: 2,211 chars, 522 o200k tokens, in rooms 3c1bfa24 and d096a1a4
    (rig/prefix-measure.py, 2026-10-03)."
  - "Its 'ServerKit quirks' line says run_tests/run_phpunit/run_npm_script 'have NO worktree field and always
    execute the canonical directory'. devtools-stacks/serverkit-mcp/server.py gives all three a `worktree`
    parameter, and the workspace skill (rule 16) tells rooms to pass it."
  - "The memory is global (agent_context.load_memory in the canvas settings): an agent profile cannot turn it
    off, so the worker profiles of rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window still
    carry it."
acceptance: "No line of the injected MEMORY.md contradicts the workspace skill or a tool schema (checked by
  reading the <MEMORY_CONTEXT> block of the next worker room's SystemPromptEvent), and the index is at most
  1,000 chars."
generated_by: rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window
proposed_on: 2026-10-04
priority: P2
estimate_h: 1
triage: "live MEMORY.md 1,779 chars (cap 1,000); the \"NO worktree field\" line is softened, not gone (2026-10-13)"
---

# The memory index tells every room a false ServerKit fact

## Why

Agent-written memory is injected into every room before it has done anything. One of its lines is now
false, and it contradicts the workspace skill on the one field that decides whether a test run measures the
room's branch. A weak model given two contradicting facts picks one at random.

## What changes

- Remove or correct the stale `run_tests` line. Keep the index to machine quirks that are still true.
- Decide whether worker rooms need the user memory at all. If not, find a per-room switch (or set
  `load_memory: false` and give GUI conversations the file another way).

## Out of scope

Project memory under `<project>/.openhands/memory/`: none of the measured rooms had one.
