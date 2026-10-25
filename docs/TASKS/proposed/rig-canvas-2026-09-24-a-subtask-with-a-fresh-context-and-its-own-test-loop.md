---
id: rig-canvas-2026-09-24-a-subtask-with-a-fresh-context-and-its-own-test-loop
project: free-llm-studio
source: owner
severity: minor
status: piloted 2026-09-23/24, not enabled - the sub-agent is built, small (~7k first request) and guarded, but
  0 of 9 runs finished; see measurements/subagent-lane-pilot-2026-09-24.md
depends_on:
  - rig-model-2026-09-23-small-jobs-go-to-small-providers
evidence:
  - "The owner is testing, on a laptop with Roo Code custom modes, a Manager mode that reads SPEC.md and
    delegates coding to a Code mode on a smaller model. As first written it used `switch_mode`, which
    keeps the whole conversation. So the small model inherits the manager's full history plus Roo's
    ~10k+ token system prompt, and gets the heaviest part of the job. Roo's `new_task` (the
    Orchestrator / 'Boomerang' pattern) instead creates a subtask with a fresh context that holds only
    the manager's message. Only a summary comes back when it ends."
  - "The rig's pilot `write_code` (the depends_on task) is the lighter version of the same idea: one bare
    completion with no tools and no agent prompt, sized to fit 6-8k tokens, so providers with small
    per-request limits can serve it. It cannot run the tests itself. The main model verifies."
  - "The rig's existing sub-agents (devtools-stacks/oh-subagents/*.md) are full OpenHands agents. Their
    own system prompt and tool list put even a trivial job above what the small-limit providers accept.
    Room requests measured 2026-09-23: p10 27,327 prompt tokens, and only 4% under 6,144."
acceptance: "a sub-agent profile whose first request (system prompt + tools + the delegated spec) is
  measured at or under a stated size (target ~15-20k tokens), which can edit a file and run a given test
  command on its own, served by a lane that includes at least one provider that cannot carry a full
  room; plus a measured comparison against `write_code` on the same 3-5 tasks: main-lane requests and
  tokens, test pass rate, wall time."
generated_by: owner
proposed_on: 2026-09-24
owner_decision: "2026-09-28: re-pilot only after output trimming is measured in ordinary rooms"
priority: P2
estimate_h: 4
triage: "piloted, 0 of 9 finished; owner 2026-09-28 defers re-pilot until trimming measured; trim now default (settings.py ~137), no re-pilot (2026-10-13)"
---

# A subtask with a fresh context and its own test loop

This is the next step after `write_code`, and it should wait for that pilot's numbers. If a bare
"write this function" saves nothing, a heavier sub-agent is unlikely to either. If it does help, the
limiting factor becomes the worker's inability to run and fix its own tests. A trimmed sub-agent removes
exactly that limit.

The owner's laptop setup is the model for it. A manager holds the context and writes the task, a worker
starts clean with only that task, and a summary comes back. What the rig has to add is keeping the
worker's own prompt small enough for the providers that currently sit idle.

## Pilot, 2026-09-23/24 (measurements/subagent-lane-pilot-2026-09-24.md)

Built: `implementer` and `implementer-writes-tests` (`devtools-stacks/oh-subagents/`), terminal + file_editor,
`model: snippet`, no condenser, step caps 15 / 20, a `STATUS / FILES / TEST / NOTES` report, the room's guard
generated into them by `oh-hooks-apply`; the skill `devtools-stacks/openhands-canvas/skills-optional/
delegate-a-self-contained-change` (self-containment criterion, the room supplies the failing test, trust the
report and confirm with one run); the `snippet` chain reordered for a multi-step loop with a 20k context cap
(`rig/.snippet-lane-config.py`).

Measured against the acceptance line:

- first request **6,874-7,138** tokens (9 runs) - under the 8k target, far under the 15-20k this file stated;
- it edits and runs a test by itself (probe baef2130: `STATUS: done`, test `PASS`);
- served by a lane of providers that cannot carry a room: 50 calls mistral codestral-2508, 2 llm7, none nim or
  openrouter-free;
- the comparison, same four jobs, one room each: A no sub-agent 154 main-lane requests / 6.91M prompt tokens /
  3 of 4 hidden tests; D offered via skill 161 / 7.18M / 2 of 4, **0 delegations**; E named in the brief
  212 / 9.97M / 1 of 4, 10 delegations, **0 of 9 sub-agent runs finished** (7 context cap, 1 stuck, 1 llm7
  refusal). `write_code` yesterday, arm C: 158 steps / 6.69M / 3 of 4.

Not enabled: the definitions and the skill are in the repo only; the live agents directory, the `snippet` canvas
LLM profile and the `pilot-subagent` agent profile were removed after the pilot. Next step:
`rig-canvas-2026-09-24-the-implementer-fills-its-context-in-five-calls`.
