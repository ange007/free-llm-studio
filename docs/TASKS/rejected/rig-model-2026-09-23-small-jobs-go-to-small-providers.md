---
id: rig-model-2026-09-23-small-jobs-go-to-small-providers
project: free-llm
source: measurement
severity: major
status: piloted, acceptance not met - the lane is live, the tool and the skill are not enabled
depends_on: [rig-model-2026-09-23-only-two-providers-can-lead-an-agent-lane]
evidence:
  - "Room requests, LiteLLM_SpendLogs, 3 days, 4,937 calls from devtools: p10 27,327 prompt tokens, p50
    47,922; only 4% fit 6,144. So only nim and openrouter-free can carry a lane. usage.json, 2026-09-23:
    nim 1,248 calls, google 503, openrouter-free 322 - and groq 16 (of 1,000), mistral 15 (of 2,000), llm7
    2 (of 1,200)."
  - "A sub-agent is smaller than assumed and still carries OpenHands. `code-explorer` (terminal only, lane
    `bulk`) doing one `ls -1 /workspace` job in the proof rooms of room-delegation-04 (2026-09-22
    00:29-00:36 UTC): 5,692 / 5,864 and 5,684 / 5,787 prompt tokens - two calls of ~5.7k for a one-line
    answer, all on nim. Not the ~20k the brief assumed, but ~5.7k of system prompt and tool schema before
    the job's first word, and at least two calls."
  - "The lane, measured (measurements/snippet-lane-bench-2026-09-23.md): the five local-bench code tasks x
    2 through the gateway with the tool's own prompt. codestral-2508 10/10 at 0.9 s, groq gpt-oss-120b
    10/10 at 1.0 s, groq qwen3.8-27b 10/10 at 0.3 s, llm7 codestral-latest 8/10, llm7 GLM-5.3-Flash 7/10
    (p50 15.7 s), granite4:tiny-h 4/10. gemini-3.1-flash-lite answered only 503s, devstral only 429s, gemma
    2/10."
  - "The pilot (same file, measurements/snippet-lane-pilot-2026-09-23.jsonl): four pie-js jobs, one room
    each per arm, lane `code`, hidden acceptance tests. A (no tool) 99 agent steps / 3.80M prompt tokens /
    3 of 4 pass. B (tool and skill offered) 0 worker calls in 4 rooms, 191 steps / 8.14M / 4 of 4. C (tool
    directed in the brief) 6 worker calls, all served by mistral codestral-2508 (6,459 prompt tokens in
    total), 158 steps / 6.69M / 3 of 4. Offering the tool adds ~350 tokens to every step (first agent step
    19,366-19,485 in A, 19,701-19,876 in B and C)."
acceptance: "In a pilot of at least four real small tasks run with and without the tool on the same lane,
  the rooms with the tool use fewer main-lane requests or fewer main-lane prompt tokens in total, their
  hidden acceptance tests pass at least as often, and the worker calls are served by providers other than
  nim and openrouter-free. NOT MET on 2026-09-23: worker calls went to mistral as designed, but main-lane
  load did not fall (C 158 steps against A's 99) and a room offered the tool never used it."
generated_by: measurement
proposed_on: 2026-09-23
---

# Small, self-contained coding jobs go to the providers that cannot carry a room

## What was built

1. **The `snippet` lane on the gateway** (live, `rig/.snippet-lane-config.py`). codestral-2508 head
   (weight 20, gpt-oss-120b standby), then gpt-oss-120b, llm7 codestral-latest, groq qwen3.8-27b, llm7
   GLM-5.3-Flash, granite4:tiny-h last - ordered by measured pass rate, latency and per-minute ceiling;
   `num_retries: 0` on every row because a Groq 429 was retried 31-73 s inside one link. Hand-written, not
   a `tiers:` entry: the planner's gates are for tool-calling agent steps (`midchain_unsafe: google`, the
   agentic and 30k evidence, tool verdicts, and codestral's missing rating fails any floor >= 40). The
   rows carry `model_info.hand_lane: snippet`, which `model-plan`'s `share_account_rates` now reads
   (`rig/.snippet-lane-model-plan.py`) so the chain is not rationed to 1 rpm per link; the chain is outside
   `plan`, so the planner keeps it, and denies scoped to agent tiers do not touch it.
2. **`snippet_write_code(spec, language, context_snippets, tests, signature)`** in a new, one-tool MCP
   server, `devtools-stacks/snippet-mcp` (port 8939). One bare completion, no OpenHands prompt, no tool
   list, `max_tokens` 2048; the prompt is counted by the gateway's `/utils/token_counter` and refused above
   6,000 tokens with its size, never cut (21,189-token test: refused, nothing sent). A server of its own
   because a server's schemas ride on every step of every room that mounts it; an MCP tool rather than a
   canvas client tool because a client tool's schema change needs a name bump or every new conversation
   fails. Worker calls carry `x-litellm-spend-logs-metadata` `{caller: mcp-write-code, room: <cid>}`.
3. **The skill** `devtools-stacks/snippet-mcp/skill/small-code-jobs/SKILL.md` (11 triggers, passes
   `oh-skills-lint`'s checks): when to delegate, when not, and that the output is never trusted.
   Deliberately **not** under `openhands-canvas/skills/`, which `oh-provision` copies to every canvas.

## What the pilot decided

Not enabled. The mechanics work - every worker call went to mistral, none to nim or openrouter-free,
the size refusal works - and the load they were meant to take away does not move:

- A room offered the tool does not use it (0 of 4).
- A room told to use it still spends its steps reading, pasting the returned code into `file_editor`,
  running tests and fixing. The worker replaces a few hundred output tokens in one step; a step costs
  20-80k prompt tokens. Arm C took more steps than A, not fewer.
- The per-step cost of offering it (~350 tokens) is certain; the saving is not measurable.
- The rig's run-to-run noise (B took 1.9x A's steps doing the same thing) is bigger than anything this
  could save, so four tasks a side decide "no measurable reduction" and nothing finer.

## Current state

- Gateway: the lane is live and harmless - nothing routes to it unless it is named. LXC 104
  `config.yaml` carries `snippet` + `snippet-fb1..5`; `model-plan` md5 9039299e (repo = host).
- devtools: `/opt/stacks/snippet-mcp` holds the stack and its `.env` (0600, the same two lines as
  conversation-mcp's); the container is **stopped**, it is **not** in the canvas's `mcp_config`, and no
  agent profile names it. The pilot profile `pilot-snippet` was deleted.
- All twelve pilot rooms, their worktrees and `openhands/<cid>` branches in components/pie-js are deleted.

## To enable it anyway, or to try again

`docker compose up -d --build` in `/opt/stacks/snippet-mcp`; `POST /api/settings/mcp/snippet
{"url": "http://snippet-mcp:8939/mcp", "transport": "http", "enabled": true}`; add `snippet` to a
profile's `mcp_server_refs`; copy the skill into `openhands-canvas/skills/`. `rig-stack-env` does not yet
know the stack's `.env` - that is the one missing provisioning step. A version worth piloting next would
take the job off the main lane rather than the typing: write the file and run the tests inside the tool,
so the room spends one step instead of three. That is what
`rig-canvas-2026-09-24-a-subtask-with-a-fresh-context-and-its-own-test-loop` proposes, and its own
condition applies: the bare write saved nothing here, so a heavier worker only helps if it removes the
room's read-paste-test-fix steps. One number for it from this task: a terminal-only sub-agent measured at
~5.7k prompt tokens a call, well under that task's 15-20k target.

## What was not proven

- Whether a stronger main model than nemotron-3-super delegates on its own.
- Whether the one failing C room's bug came from the worker or from the room's own edit afterwards.
- Google's flash-lite on this lane, and Google's real daily allowances (filed separately).

## Closed 2026-10-13 (triage): obsolete

Reason: Pilot failed acceptance; hand-written lane (config.yaml:286-313 `hand_lane: snippet`) breaks universal-logic rule
