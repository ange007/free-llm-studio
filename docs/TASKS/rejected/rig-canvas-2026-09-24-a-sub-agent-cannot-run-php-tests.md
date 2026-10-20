---
id: rig-canvas-2026-09-24-a-sub-agent-cannot-run-php-tests
project: free-llm
source: measurement
severity: minor
depends_on: [rig-canvas-2026-09-24-a-subtask-with-a-fresh-context-and-its-own-test-loop]
evidence:
  - "The `implementer` sub-agent's terminal is the agent-canvas container (a delegated sub-conversation runs in
    the parent's working directory inside the same agent-server). Measured 2026-09-23 by the coordinating agent:
    node 24 / npm / npx are present and `npx vitest run packages/core` in components/pie-js passes from there
    (182 tests, 4.3 s); `php` and `composer` are not installed, so no kontrl or vicus backend test can run from a
    sub-agent."
  - "A room reaches PHP tests only through the serverkit MCP tools (`run_tests(app, filter)` and the rest, see
    DISPATCH_NOTES in review-server), which run on the application host. The sub-agent definitions carry no
    `mcp_config`, so a sub-agent has none of them."
  - "The pilot of the sub-agent was therefore run on JS/TS jobs only (components/pie-js)."
acceptance: "either an `implementer` run on a kontrl or vicus job makes a named PHPUnit/Pest test pass by itself,
  with the first-request size of the sub-agent measured with whatever tool it needs to run it (e.g. the serverkit
  MCP `run_tests` tool in the definition's `mcp_config`) and compared with the ~6.7k it measured without; or a
  measurement showing that the added schema pushes it past what the small-limit lane accepts."
generated_by: measurement
proposed_on: 2026-09-24
owner_decision: "2026-09-28: deferred with the sub-agent re-pilot"
---

# A sub-agent cannot run PHP tests

The delegation contract is "the main model supplies one command, the sub-agent makes it pass". For kontrl and
vicus there is no such command a sub-agent can run: its shell has no PHP, and the serverkit tools the room
uses are not in its tool list. Two ways out, each with a cost to measure: give the definition the serverkit
MCP server (its schemas ride on every sub-agent step, and the whole point of the sub-agent is a first request
small enough for groq/mistral/llm7), or install a PHP CLI into the canvas image (a bigger image, and a
second PHP runtime next to the application host's that can drift from it).

## Closed 2026-10-13 (triage): obsolete

Reason: oh-subagents/test_runner.md carries mcp_servers: serverkit and calls run_tests/run_phpunit

Replaced by / see: done room-delegation-02/04
