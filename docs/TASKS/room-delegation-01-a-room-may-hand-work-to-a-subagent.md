---
id: room-delegation-01-a-room-may-hand-work-to-a-subagent
project: free-llm-studio
source: owner-request
severity: major
depends_on:
  - room-delegation-02-the-bridge-ships-subagent-definitions-that-cannot-run
evidence:
  - "The platform already has an **in-conversation** subagent mechanism, and this rig already turns it on.
    Measured 2026-09-21 against the live canvas OpenAPI: `TaskAction` (`description`, `prompt`,
    `subagent_type`, `resume`) and `TaskObservation` (`task_id`, `subagent`, `status`, `content`,
    `is_error`) are a **tool the agent calls inside its own conversation** - no second conversation is
    created. `task_tool_set` is already in the `default`, `backend` and `frontend` room profiles and all
    four carry `enable_sub_agents: true`."
  - "Proven live, not inferred. A disposable conversation created 2026-09-21 21:55 on the `default` profile
    emitted `ActionEvent | action=TaskAction | src=agent` followed by
    `ObservationEvent | observation=TaskObservation | src=environment`, three times, then `FinishAction`.
    The round trip works: the room chose `subagent_type: code-explorer`, wrote its own brief, and the
    observation came back into the same conversation."
  - "The subagent definitions were already written and sitting in a directory nothing reads. Eight `.md`
    files (not seven - `web_researcher.md` was overlooked) in `devtools-stacks/oh-subagents/`, duplicated
    byte-for-byte at `devtools-stacks/openhands/oh-subagents/`. The SDK loader
    (`openhands/sdk/subagent/load.py`) reads only `.agents/agents` and `.openhands/agents` at project and
    user level; `oh-subagents` is none of them. `POST /api/sub-agents` answered `{\"agents\":[]}`."
  - "`model:` in a definition is an **LLM profile name**, not a gateway model id - `registry.py` resolves it
    against `LLMProfileStore` (`/home/openhands/.openhands/profiles/*.json`) and raises when absent. Six of
    the eight named `litellm_proxy/<alias>`, which is the model *inside* the profile. Measured cost of that
    confusion: room `902c23b8` called a subagent at 21:39 and got
    `Failed to execute task: Profile litellm_proxy/bulk not found in profile store` with `is_error: true`.
    Rooms have been reaching for subagents and getting an error every time."
  - "`max_budget_per_run` is inert on this rig and must not be relied on. Every candidate model on the
    gateway carries `input_cost_per_token: 0` / `output_cost_per_token: 0` (`/etc/litellm/config.yaml`,
    checked 2026-09-21 for `bulk`, `review`, `plan`, `code`, `fast`, `reasoning`), so accrued cost is always
    `0.0` - confirmed in the proof run's own stats event: `accumulated_cost: 0.0`. The bound that actually
    bites is `max_iteration_per_run`."
  - "The parent-side cost of an unsplit task is real and measured: `rig-model-02` recorded the pie-js phase-1
    run spending **679 steps and hitting MaxIterationsReached** - one context accumulating everything until
    it ran out of room, on work that was plainly several separable pieces."
  - "`DelegateAction` (`spawn`/`delegate`, with `parent_conversation_id` and `sub_conversation_ids` on
    `ConversationInfo`) is a separate and heavier mechanism. It is **not** this task, and `fork` is not this
    mechanism either: `POST /api/conversations/{id}/fork` deep-copies the parent's history, which is the
    opposite of the reason to delegate."
acceptance: "a room working a plainly-separable task hands one bounded piece to a subagent via `TaskAction`,
  the subagent runs on its own profile under its own `max_iteration_per_run`, and a non-error
  `TaskObservation` carrying the answer returns into the same conversation - proven on one real multi-part
  task against a control run of the same task without delegation, comparing total parent-context tokens and
  wall-clock rather than asserting the saving."
generated_by: owner-request
proposed_on: 2026-09-13
rewritten_on: 2026-09-21
owner_decision: "2026-09-28: deferred with room-delegation-00"
priority: P1
estimate_h: 6
triage: "Round trip proven on disposable runs (done twins room-delegation-02/04; 1671d34c (archive: «sub-agents work, and a room is now told it can use them»), 229999ea (archive: «In-room sub-agents carry the rig's role contracts: scope, stage 0 red…»)). Missing: the real multi-part task vs no-delegation control (parent tokens, wall-clock); owner deferred 2026-09-28 (2026-10-18)"
---

# A room does not need a second room to delegate

The first draft of this task assumed that giving a room a helper meant **spawning another conversation** -
another room, another seat, another key, another entry in the room list. That assumption was wrong, and it
was carrying most of the draft's complexity. The platform has had an in-conversation subagent mechanism all
along, and this rig already has it switched on.

`TaskAction` is a tool the agent calls **inside its own conversation**. The subagent is a nested agent with
its own system prompt, its own tool list, its own LLM profile and its own iteration cap. It has no
conversation of its own, takes no seat, needs no key, and never appears in the room list. Everything the
old draft designed - spawn, return, identity, spend roll-up, isolation - is either already handled or no
longer a question.

## What was actually wrong, and it was not the design

The definitions existed. Eight of them, written between 2026-08-21 and 2026-09-07, sitting in
`devtools-stacks/oh-subagents/` - a directory the SDK loader has never read. Three separate defects kept
them from working, and all three are now fixed in the repo copies:

1. **Wrong directory.** The loader reads `.agents/agents` and `.openhands/agents` at project and user level.
   They are installed now at `/root/.openhands-canvas/agents` on the devtools host, which the canvas mounts
   as `/home/openhands/.openhands/agents` - so they survive a container recreation.
   `~/.agents/agents` was rejected deliberately: `/home/openhands/.agents` is **not** mounted and would
   vanish on the next `--force-recreate`.
2. **`model:` is a profile name, not a model id.** Six of eight said `litellm_proxy/bulk` or
   `litellm_proxy/review`. That string is the model *inside* the profile; the field wants `bulk` / `review`.
   Anything else raises at factory time, which is exactly the error rooms have been getting.
3. **`reviewer.md` was not valid YAML and never had been.** Its `description:` was a plain scalar containing
   `reported: it returns`, and a `": "` inside a plain scalar is a mapping separator. The loader logged a
   warning and skipped the file. That is why the set looked like seven.

Two more, found while checking the rest: `test-runner`'s prompt instructs it to call `run_tests()` and
`run_phpunit()`, but a subagent inherits **none** of the room's MCP servers - the factory passes
`agent_def.mcp_config or {}` and nothing else - so it now declares `serverkit` itself. And
`web-researcher` shipped a `tavily` MCP server keyed on `${TAVILY_API_KEY}`, which is unset everywhere in
the container; that server is removed rather than left to fail on every call.

## What is still broken, and why it is a separate task

Installing the files is not sufficient, and the honest state today is: **`/api/sub-agents` lists eight, and
a room still cannot run one.** Those are different claims and only the first is true.

The bridge ships its own copies. `canvas_agent_definitions()` reads `/root/oh-subagents/*.md` (mounted into
`oh-telegram` as `/subagents`) and puts them in `agent_definitions` on every room creation, on the stated
grounds that *"Nothing can be mounted into the Canvas container, so the definitions travel with each
request."* That is no longer true - `/root/.openhands-canvas` **is** mounted, which is what makes the fix
above work at all. Worse, the bridge rewrites any alias without a `/` into `litellm_proxy/<alias>`, so no
value in that directory can ever produce a valid profile name.

And the registry is process-global and first-registration-wins: `_register_agent_definitions` and
`register_file_agents` both call `register_agent_if_absent`, so whichever source registers a name first owns
it for the life of the agent-server process. Room `902c23b8` was created at 21:32 - **after** the corrected
files were installed at 21:31 - shipped an empty `agent_definitions` list, and still resolved
`code-explorer` to the poisoned `litellm_proxy/bulk` at 21:39. Correcting the files cannot displace it.

That fix is one line of judgement in `bridge.py`, which is owned elsewhere, so it is filed separately as
`room-delegation-02` and listed as this task's only dependency.

## When delegation actually pays

Unchanged from the first draft, because the argument did not depend on the mechanism: delegation earns its
overhead when the piece is **large enough** that the subagent's own setup is small by comparison,
**independent enough** that it does not need the parent's accumulated history, and ideally **parallel** with
its siblings. The pie-js run that burned 679 steps into `MaxIterationsReached` is the shape that qualifies.

What the new mechanism changes is the price of being wrong. A subagent that turns out not to have been worth
it costs a nested agent's iterations, not a room, a seat and a key. The trigger can therefore be looser than
the first draft assumed - and it no longer has to be taught in prose, because `TaskAction` is a named tool
the model already sees in its schema.

## Risks, revised

1. **Recursion.** A subagent whose `tools` include the task tool can delegate again. None of the eight
   declares it, so this is closed by construction today - but it is closed by the definitions, not by the
   platform, and a future definition could reopen it.
2. **Budget is not a guard here.** `max_budget_per_run` is set on all eight and enforces nothing while every
   model is priced at zero. `max_iteration_per_run` is the real cap and is set on all eight. Anyone reading
   a budget number in these files should not believe it.
3. **One diff, still.** A subagent runs in the parent conversation's working directory - it cannot choose
   another. So there remains exactly one branch, one diff, one review and one merge decision, and
   `merge_allowed`'s gate is untouched. This was the first draft's hardest open question and the mechanism
   answers it for free.
4. **A failed subagent returns, it does not hang.** `TaskObservation` carries `is_error` and `status`, and
   the proof run exercised exactly that path - the parent read the error and reported it rather than
   stalling.

## Staged

1. `room-delegation-02` - stop the bridge overwriting the definitions. Nothing below works without it.
2. One hand-picked multi-part task, run twice: once delegating, once not. Compare parent-context tokens and
   wall-clock. If it does not clearly win on a task chosen to favour it, stop - that is a real answer.
3. Only then, general availability.

> Rewritten 2026-09-21 against the live platform after the premise of the 2026-09-13 draft was measured and
> found wrong. The measured evidence of the original (the 679-step room) is kept; the room-per-subagent
> design it implied is dropped.

## Triage note (2026-10-13)

Narrowed scope (triage 2026-10-13): 1671d34c (archive: «sub-agents work, and a room is now told it can use them») enabled task_tool_set and oh-subagents definitions; acceptance (measured delegated run vs control) has no done twin

## Audit 2026-10-26 (PARTLY)

Round trip proven on disposable runs (done twins room-delegation-02/04). Remains the real multi-part task against a no-delegation control (parent tokens, wall-clock); owner deferred 2026-09-28.
