---
severity: moderate
priority: P1
estimate_h: 12
triage: "Sub-agent defs carry ServerKit tools and bill the parent room (e105138b (archive: «canvas: trimmed test output for every room, sub-agents that can run…»), 1e21d063 (archive: «fix: a sub-agent's LLM calls bill the parent room's key, not the…»), test_subagents_run_what_they_can); no capability classes, no runner lane in modelplan/, one-call test_run/install/build only a plan (2026-10-18)"
---

# Models get roles by capability class, and sub-agents get a runner lane

Owner, 2026-10-06: «чому ми не зробимо для тестів субагенти з потрібними інструментами? Просто зробити лінію з моделей в яких вистачає контексту для цього? … в нас є моделі з супер малим контекстом, і з середнім (які для коду все одно не годяться), тобто їх варто розмежувати і давати задачі згідно з розумом та розміром контексту».

Why sub-agents fail today (independent review, 2026-10-06; data from the conversation store on 109):
- They run on the `bulk` lane, which is picked for volume (mostly nemotron-120b on NIM), not for tool reliability.
- The bash-runner definition has only `terminal`. The deny-npm-install hook points it at `sk-run`, which is not on its PATH. 0 of 65 install requests succeeded, and 35 of 119 sub-agents hit the 30-iteration limit.
- Their calls carry no room in the spend metadata.

## Acceptance
- **Capability classes are derived from data**, never from names. The data is the catalogue context, the measured tool-call verdict (`model-limits.json`, capability_carry), the quality index and measured latency. There are three classes:
  - **small:** a short context, or no reliable tool calls;
  - **medium:** reliable tool calls and a context that fits a worker-profile prefix plus tool outputs, but below the code floor;
  - **strong:** what room lanes need today.
  The class thresholds are policy data with defaults.
- **Lanes declare the classes they accept**, as policy data:
  - `condense` / `fast` / ai_command: small or medium, no tools needed.
  - A new **`runner`** lane for tool-running sub-agents: medium (or strong only as overflow); tools required; context >= the measured runner prefix plus output headroom; ordered by speed and allowance headroom.
  - Room lanes: strong only, as today's floor.
  A small-context model never lands in runner or room lanes, and a strong model is not spent on condense while a medium or small one with headroom exists.
- **The sub-agent profile** uses the `runner` lane and has the tools its jobs need: ServerKit `run_tests`, `run_npm_script` and install (via the sub-agent definition's MCP or tool list), plus terminal and file view. Its calls carry the parent room in `x-litellm-spend-logs-metadata`.
- **Measured before and after** on sub-agent jobs: success rate, iteration-limit hits, whether the parent redid the work, and tokens. Baseline from the 2026-10-06 review: 25% useful before the changes, and 0 of 65 install requests.
- **No provider or model names in code.** Tests cover class derivation from fixtures and lane admission per class.

## Owner refinement, 2026-10-06: one-call tools instead of sub-agents for running things
«чи є сенс давати ServerKit інструменти якщо ми можемо давати щось типу одної команди test_run(тест) і він буде сам в залежності від проекту, його параметрів і т. д. запускати тест? … субагент потім лише робить підсумок».

This replaces the runner sub-agent for tests, installs and builds. Rooms get three one-call tools: `test_run(scope)`, `install()` and `build()`.
- **The tool resolves how to run** from the room's project and tree: the sk-run verbs per project, the container and the parameters. The scout's runnable-check validation already does this.
- **It trims the output with code**: the counts line, the failing test names, the first error with file:line, and the exit code. The raw log goes to disk and its path is returned.
- **Only when the trimmed result is still long**, it adds one small-model call through ai_command (single shot, its own lane). That call writes a 3–5 line "what broke, where, likely cause".
- **It never runs a sub-agent loop.** The baseline it replaces: up to 30 iterations and 300–800k prompt tokens per job, 0 of 65 installs, and the parent redoing the run itself.

The runner lane and its sub-agents stay only for multi-step jobs that need their own context: a wide code exploration that returns a map, and an independent reviewer.

## Audit 2026-10-26 (REAL)

Still open: no capability classes or runner lane in modelplan; sub-agent defs carry ServerKit tools (e105138b, test_subagents_run_what_they_can) but that is the earlier slice.
