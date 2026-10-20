# ai_command: one call to a small model, without a room or a sub-agent

Owner, 2026-10-06: «зробити інструмент який би просто відправляв напряму запит до провайдера на певні задачі (щоб не треба було обов'язково створювати кімнату, субагента чи ще щось)? Типу ai_command('зіжми', '*контекст*') чи ai_command('згенеруй зображення', '*опис*')».

What exists today:
- `gen-image`: a CLI in the room containers, mounted from `devtools-stacks/canvas-workspace/gen-image`. It is paid, through OpenRouter, because we have no free image model.
- `conversation-mcp`: the room's own tools (`list_models`, `switch_model`, `context_size`, `clear_context`). None of them sends a prompt.
- The gateway: it already accepts a direct request on any lane alias. The new `condense` lane (2026-10-06) is planned for short prompts.

## Acceptance
- **One action, two doors.**
  - A room tool `ai_command(task, input, files=None)` in `conversation-mcp`.
  - A CLI `ai <task> [input | -]` for rig scripts and the owner.
  - Both share one module.
- **Tasks are data.** Each task names its gateway lane, a short system prompt, an input size cap and an output kind (text / json / file). Starting tasks: `condense`/«стиснути», `summarize`/«підсумувати», `translate`/«перекласти», `classify`, `extract`, `image`/«згенерувати зображення».
  - The tasks live in one file, the settings registry or a JSON next to it.
  - A user adds a task with one entry and no code.
  - Ukrainian aliases are data too.
- **Quotas and money.**
  - Every call goes through the gateway, so quota_gate, holds and pacing apply.
  - A task whose lane only has priced models answers "paid use is off" unless the owner switched paid use on.
  - Calls carry the room's id in `x-litellm-spend-logs-metadata`, so they count against the room that made them.
  - A per-room daily cap on ai_command calls is a setting.
- **One way to make an image.** `image` replaces `gen-image`: the CLI keeps working as a thin alias, or is removed and its callers moved. A replacement deletes what it replaces.
- **Failure is explicit.**
  - Input over the cap is refused with the cap.
  - A lane that is spent or held answers when it comes back.
  - The tool never silently falls back to a room lane.
- **Client-tool versioning.** Adding a tool to `conversation-mcp` follows the rule: a changed schema gets a new tool name.
- **Tests.** Each task routes to its lane. A cap is refused. A paid-only lane with paid use off is refused. Spend metadata is carried. `gen-image` behaves the same as before.

## Where the small models earn their keep (owner, 2026-10-06: «треба подумати де і коли ми можемо це використовувати, щоб наші малі моделі не лежали без діла»)
Ranked by expected merges per token. Each is a user of `ai_command`, not a new mechanism.
1. **Shrink big tool output before it enters a room.** npm, test or build logs of 5–20k tokens go into the room's context and ride along in every later call. A hook or wrapper keeps the failing test names, the first error and file:line, and the raw log stays on disk with its path given. Measured 2026-10-06: 26% of room actions were repeat reads, the average prompt was 38.5k tokens, and pie-js rooms condensed every 8–15 actions.
2. **Draft `check:` lines for tasks that have none.** 20 of the 25 tasks routed to the scout on 2026-10-06 lack one. A small model proposes a check from the task text and the project's test layout, and the scout or the owner confirms it. Stage 0 "make the check" was the only merge from work in that 48 h window.
3. **Pre-review filter.** A cheap pass over the diff for junk, hardcoded absolute paths (the `/workspace/kontrl` case), commented-out blocks and `.backup` files, before the expensive reviewer reads it.
4. **Classify failures.** A regex first, a small model only for what the regex cannot place: transient, infra, task defect or owner step. Today's misreadings were "slow" read as "refuses" and "needs a card" read as "quota spent".
5. **Texts for the owner.** A Ukrainian room summary for the card, commit messages, and a daily digest instead of a stream of notices.
6. **Translation.** Owner tasks and notes into English for the rooms, and summaries back into Ukrainian.
7. **Duplicate detection in the backlog**, plus near-identical tasks.
8. **Measure unrated models on our small stages** (see the task "a model with no rating is measured on our own stages").

## Independent review, 2026-10-06 (Opus, measured) - this supersedes the ranking above
Base rates over 58 conversations and 12,262 room calls since 09-22:
- The average prompt is 43.8k tokens.
- 1,159 of 12,155 observations are over 6,000 characters (771 file views, 329 terminal, 123 test/build).
- Capping test/build output would save about 0.5% of tokens; capping all terminal output, about 1.6%.

Sub-agents (`task` tool):
- **Before 18:00 UTC:** 30 of 119 answered usefully (25%). 35 hit the 30-iteration limit, and 0 of 65 install requests succeeded: the bash-runner has only `terminal`, and the deny-npm-install hook points it at `sk-run`, which is not on its PATH.
- **After:** 18 of 28, but only 2 rooms over 2 hours, mostly one-line `rg` searches. That is not enough data.
- **Accounting:** sub-agent calls carry no room in the spend metadata.

Verdicts:
- **#1** as plain code. `obs-cap.py` already trims and keeps the raw log, but it is pilot-only (20 of 6,422 commands). Make it the default and trim the rig's own run_tests/run_npm output. No model: the logs do not fit the lane anyway.
- **#2** already exists. The scout proposes and validates a check, and stage 0 makes it.
- **#3** already exists (hygiene, prereview, lint).
- **#4** already fixed in code (c7ee288 (archive: «gateway: head hysteresis, slow is not refusal, 402 owner step…»)).
- **#5, #6** later.
- **#7** plain code first: a cap on rooms per task and an id/title overlap check.
- **#8** do, through ai_command.

ai_command gets its OWN lane alias, not `condense`, which the room condenser uses. It is built small, first for #8.

Sub-agents:
- never send them install or test jobs (or give them ServerKit);
- tag their calls with the room.

## Closed 2026-10-11

Built by e105138b (archive: «canvas: trimmed test output for every room, sub-agents that can run…»): devtools-stacks/canvas-workspace/ai_command.py is the one module, ai-tasks.json holds the tasks as data (condense, summarize, translate, classify, extract, measure, image), the room tool is in devtools-stacks/conversation-mcp/server.py (line ~192, module and tasks mounted read-only), the CLI is canvas-workspace/ai (installed as /usr/local/bin/ai on 109, 2026-10-07 16:19), and gen-image is a thin alias of `ai image`; per-room daily cap and the paid refusal are settings; tests/test_ai_command.py and tests/test_obs_cap_and_ai_command_install.py.
