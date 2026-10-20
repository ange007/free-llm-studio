# Where a canvas room's context tokens go, and which of three levers saves most

Date: 2026-10-13. Read-only measurement on CT 109 (agent-canvas events) and the gateway (SpendLogs). Nothing was changed.
Covers four tasks: `rig-canvas-2026-10-04-mask-old-observations-instead-of-summarising-them`,
`rig-canvas-2026-10-04-the-weakest-model-decides-what-the-room-remembers`,
`rig-canvas-2026-10-06-tools-on-demand-a-room-asks-for-a-tool-set-and-rare-tools-sit-behind-one-proxy`, and the
older measurement `rig-canvas-2026-09-29-a-room-resends-sixteen-million-tokens-per-fix-round`
(its numbers are in `2026-09-29-room-context-budget.md`; this note re-measures on the last 7 days).

## Summary

| | |
|---|---|
| Rooms / calls / prompt tokens, last 7 days | 70 rooms, 11,905 model calls, about 500M prompt tokens (event reconstruction); gateway ledger 167 room keys, 9,463 calls, 287.8M (attribution is partial) |
| Fixed prefix (system prompt + repo context + tool schemas) | **54%** of all prompt tokens (full profile 65%, mid 54%, worker 42%) |
| Old observations (older than the last 5) | **19.1%**; older than the last 10: 13.4% |
| Live history (messages, actions, last 5 observations) | 25.7% |
| Condensed summary | 1.2% (median 590 tokens) |
| Condensations | 386 in 7 days, one per 31 actions; the summariser's own call adds about 20M tokens (4.0%) |
| Schemas of tools the room never called | 74.8M of 121M schema tokens: **14.9%** of all tokens |
| Merged work | 6 merged rooms in the listing cost 8.1M (1.35M each); 97% of the week's tokens went into rooms that did not merge |

Recommended first lever: **mask old observations** (net ceiling 18.5% of all tokens for N=5, about 93M a week).
Second: a tool-profile trim, then tools-on-demand (ceiling 14.9%, realistic 8%). Third: the condenser-model task is mostly done
already; finish it with the missing summary check, expect about 0% token saving and a quality gain.

Money is not the driver. `rig/condenser-lives-on-the-agent-profile.py` measured 725M input tokens for $0.37 a week, and
`cache_prompt` is false everywhere. What tokens cost here is rate limit, latency and "context exhausted" failures.

## Method and how far to trust it

- Source: `/root/.openhands-canvas/agent-canvas/conversations/<cid>/events/*.json` for the 70 rooms touched in the last 7 days
  (38k events). The events carry no token counts, so each model call's prompt was rebuilt: system prompt text +
  `dynamic_context` + the JSON of `tools` from the room's `SystemPromptEvent`, plus every event still in the view (a
  `Condensation` removes `forgotten_event_ids` and adds its `summary`). Tokens = characters / 3.6.
- Calibration against the gateway per-room key (`LiteLLM_SpendLogs`, `metadata.spend_logs_metadata.room`): where the call counts match
  the estimate is within -16% to +21% (0c453112 33.1M vs 32.4M, 97e405ab 22.2M vs 23.5M, 995bacdd 7.1M vs 7.2M, 705f4e9a
  7.1M vs 7.8M, c3c6cc32 1.07M vs 0.92M). Where the gateway saw fewer calls than the events (65c6e7df, 69368c1b, 95f97f28) the
  gateway attribution is incomplete and the estimate is the better number. Shares and ratios are more reliable than
  absolute totals.
- Gateway view of the same week: p50 prompt 29.9k, p90 47.7k tokens per call.
- Scripts were run from `/tmp/rcc/` on CT 109 (scratch, read only on the data); not committed.

## 1. Prompt size per turn, by part

Token-weighted over all 11,905 calls:

| Part | Share | Notes |
|---|---:|---|
| Fixed prefix | 54.0% | see split below |
| Live history (last 5 observations, all actions, messages, rejects) | 25.7% | |
| Old observations (older than 5 observations) | 19.1% | 13.4% if "old" means older than 10 |
| Condensed summary | 1.2% | |

Fixed prefix split, medians per room (tokens at 3.6 chars/token):

| Profile (tools in prompt) | rooms | system prompt | `dynamic_context` (repo context) | tool schemas | total |
|---|---:|---:|---:|---:|---:|
| worker (12-14) | 28 | 4.5k | 3.3k | 5.9k | 13.7k |
| mid (18-30) | 19 | 4.5k | 11.2k | 7.1k | 22.8k |
| full (54-58, one room had 102-105) | 22 | 4.7k | 14.0k | 16.1k | 34.8k |

So the "fixed prefix about 15k" holds for a worker profile only; a full-profile room pays about 35k before it has done
anything, and the condenser trigger is 45k (`max_tokens`, plus `FULL_PREFIX_EXTRA_TOKENS` for full profiles in
`canvas-agent-profiles`). Median first call over all rooms: 19.9k; median per-room p50 call: 38k; median room maximum: 54k.

`dynamic_context` is an unlisted fourth cost. Over all calls it is about 98M tokens (19.6%); the full profile carries 14.0k
against the worker's 3.3k. It is the repo's AGENTS.md / skill context, sent on every call. Slimming full rooms to the worker figure is
about 58M tokens (11.6%) and needs no new mechanism (a profile/suffix change). It is not one of the three tasks; file it.

By room length: 26 rooms with 150+ calls carry 85.3% of the tokens (9,907 calls); 32 rooms under 60 calls carry 6.5%. Per-room
p50 grows only from 33.6k to 40.2k, so the cost is the number of calls, not the size of one. The old-observation share is 14.5% in
short rooms and 19.5% in long rooms.

Old-observation size, to judge what a stub replaces: 11,198 observations, median 876 characters, p90 6.7k, mean 2.25k. 44 are
the SDK's 30,000-character cap (5.2% of all observation characters).

### How often old observations are read again

Of 12,096 actions: terminal 6,492 (54%), file_editor view 3,121 (26%), edits 854 (7%).
- A `view` of a path already viewed earlier in the room: 2,332 of 3,121 (75%). The identical path and range again: 1,254 (10.4% of
  all actions). Whole-file views (no range): 1,657.
- An identical terminal command again: 771 (6.4% of actions); some are legitimate test re-runs.
- Of 1,887 re-requests of an earlier view/command, 448 (24%) find the first copy still in the view; 76% come after it was
  forgotten or is far back. 92% target an observation more than 5 observations old (age histogram: 0-4: 149; 5-9: 189; 10-14: 320;
  50+: 630).
- Cost of a redundant step is a full prompt resend, about 33-38k tokens. About 2,000 repeated steps is roughly 70M tokens (14%) as an
  upper bound; the re-read observations themselves are small (about 1M tokens).

## 2. Condensation

- Fires: 386 condensations (2 `CondensationRequest`) in 51 of 70 rooms; median 2 per room, mean 5.5, max 46. One per 31 actions,
  3.2 per 100 calls (worker 3.1, mid 3.9, full 3.1). Rooms of 150+ calls: 3.5 per 100 calls.
- The trigger is token based: log lines `Condenser token limit exceeded: total_tokens=45670 max_tokens=45000`. The median prompt
  before a condensation is 48.4k, after it 26.3k. A condensation buys about 22k tokens of room, and a full-profile room uses
  that up again in a few dozen actions because 35k of the window is prefix.
- Summary: median 2.1k characters (590 tokens), p90 3.25k. Forgotten events per condensation: median 54. The summariser's own call
  carries the whole window: 20M tokens over the week (4.0% of all tokens).
- Which model writes it: `RIG_CONDENSER_LANE=condense` is set in `/opt/stacks/agent-canvas/compose.yaml` (changed 2026-10-06 20:31)
  and `canvas_ui_tool.py` `_apply_condenser_lane` moves the condenser's LLM to that gateway lane (with
  `_apply_condenser_fallback` to the room's model after one failed try). So the task "the weakest model decides what the room remembers"
  is **stale on its first point**: its triage line "no own llm" was true on 10-04, not now. Since 2026-10-08 the summaries also carry
  FILES_READ and COMMANDS_RUN (`_apply_condenser_digest`): 98% of summaries from 10-08 on contain them, none before.
- Quality of the summary, by whether the task id from the brief survives in it (briefs that contain an id):
  before the lane (09-24 to 10-06): 76 of 115 = 66%; lane + digest (10-08 on): 113 of 129 = 88%.
  Weakest by the room's model: `review` 65%, `reasoning` 63% (before and after mixed), `strong`/`code` 80%, `plan` 90%.
  A "DONE WHEN" line appears in only 21 of 385 summaries; the check command is the item most likely lost.
- After a condensation, the room does redo work. In the 15 actions after a condensation 27.8% of actions repeat an earlier view or
  command, against 20.3% in the 15 actions before (lane + digest, n=216/229); before the lane 22.8% vs 13.9%. The FILES_READ digest did
  not shrink the excess (about +8 points either way). Roughly 1.2 extra repeated steps per condensation, 460 steps over 7 days,
  about 15M tokens (3%) plus the time.
- No sign of losing the task outright in the events; the visible harm is repeated reading. Condensation errors
  (`NoCondensationAvailableException`, a 6k-window lane) were fixed on 10-07 and 10-11 by the fallback patch.

## 3. Tools

Calls by tool, 7 days (12,096 actions): `terminal` 6,486; `file_editor` 4,013 (view 3,121, str_replace 756, create 77, insert 21);
`run_tests` 218; `run_npm_script` 201; `think` 188; `run_unit_spec` 123; `run_phpunit` 121; `validate_code` 94; `finish` 91;
`install_deps` 87; `task` 85; `submit_task_outcome_v2` 74; `task_tracker` 62; `run_e2e` 52; `submit_task_outcome_v1` 27; `run_php` 22;
`search` 17; `invoke_skill` 11; everything else 6 or fewer. Browser actions: 1-2 calls in total, from rooms that carried
27 browser tools.

Schemas that are paid for and not used (tokens per tool, rooms that carried it / rooms that called it):
- `task` 1.5k (67/20), `task_tracker` 1.5k (27/13): 3k per call on every room, used by a fifth to half of them.
- `context7_resolve-library-id` 1.5k and `context7_query-docs` 0.9k (6/0); `workflow` 1.1k (3/0).
- 27 `browser_*` tools about 4.6k (27/0-1).
- ServerKit beyond the worker subset: `host_reclaim` 0.57k, `serve_for` 0.56k, `host_memory` 0.37k, `create_demo`, `create_app`,
  `remove_room_tree`, `init_demo`, `rollback_test`, `run_seeder`, `migrate_test`, the compose/app lifecycle family: 18-32 rooms, 0 calls.
- `inspect_image_with_vision` 0.31k (45/0), `lint_code` 0.38k (51/1), `conversation_*` (4/0).
- Weight: tool schemas are 121M of the week's tokens (24%); in each room, the schemas of tools that room never called are 74.8M, 14.9%
  of all prompt tokens (62% of schema tokens).

## 4. Tokens per merged task, and the three levers

From the `rooms` listing (40 rooms): merged verdicts are 6 rooms (kontrl-e2e-61 s0, pie-js-29 s0 and s1, pie-js-25 s0, vicus-settings-59,
pf-04). Their gateway prompt tokens: 1.35M, 1.76M, 1.33M, 1.14M, 1.99M, 0.51M, total 8.1M, 45-77 calls each. The rooms that did not
merge (review asked for corrections, a red run, MaxIterationsReached) are the 97%: 0c453112 32M, 97e405ab 23M, c951260b 18M,
7bdf6009 15M, c574456b 12.5M, 95f97f28 12M. Spread over the 6 merged stages the week's gateway ledger is about 48M tokens per merged stage.
The levers do not change that ratio by themselves; they cut the cost of the long rooms, which are where the tokens are.

| Lever | What it removes | Ceiling (share of 7-day tokens) | Realistic | Quality risk |
|---|---|---:|---:|---|
| A. Mask old observations | observations older than N | N=3 21.1%, N=5 18.5%, N=10 12.9% (net of same-key re-reads) | 10-15% at N=5, plus a smaller condenser load (up to 2%) | medium: more re-reads |
| B. Tool profile trim, then tools on demand | schemas never called | 14.9% | 8% (full profile -10k, mid -4k) | low for trim, medium for a proxy |
| C. Condenser on its own model | nothing (summary is 1.2%, call is 4%) | about 0 | 0 | positive: task id kept 66% to 88% already |
| (not a task) slim full-profile `dynamic_context` | 14k to 3.3k | 11.6% | 8-10% | low if the skill suffix keeps the rules |

The masking figure uses a 25-token stub per masked observation and counts a re-read of the same path/command as an added full copy
(2M tokens). It does not model the agent reading a different range because the stub told it to.

## Design

### Lever A: mask old observations

Smallest change: one new condenser class, wrapped around the existing summariser.

- Where: `devtools-stacks/canvas-workspace/rig-tools/canvas_ui_tool.py`, next to `_apply_condenser_lane`. The same file already
  patches `LLMSummarizingCondenserSettings.build_condenser(llm)`; add `_apply_observation_mask()` that wraps the result in
  `PipelineCondenser(condensers=[ObservationMaskCondenser(keep=N), <the summariser>])`. SDK 1.49.3 in agent-canvas has
  `CondenserBase`, `PipelinableCondenserBase`, `RollingCondenser`, `LLMSummarizingCondenser` (llm, max_size, max_tokens,
  keep_first, minimum_progress, hard_context_reset_*), `NoOpCondenser` and `PipelineCondenser`; there is no masking condenser in the SDK, so
  the class is ours. `CondenserBase.condense(view, agent_llm)` returns a View or a Condensation and must not mutate the input
  (cache): return `View(events=[...])`, replacing each old `ObservationEvent` by `ev.model_copy(update={"observation": ...})` whose
  content is a stub (tool name, path or command, original size, "re-read with a line range or outline.py"). The event count and the
  `tool_call_id` pairing stay the same, so `manipulation_indices` is unaffected. Do not touch `ActionEvent`s or the first
  `keep_first` events.
- Step zero, as the task says: confirm in the pinned SDK that a TerminalObservation / FileEditorObservation `content` can be
  replaced by `model_copy`; if not, stop and report.
- N and the stub are `rig.conf` values, N=5 to start. The summariser's `max_tokens` is evaluated on the masked view, so condensations
  become rarer on their own; the profile's trigger (`canvas-agent-profiles`, `condenser.max_tokens` + `FULL_PREFIX_EXTRA_TOKENS`)
  needs no change at first.
- Absorbs: `dedupe-reads.py`, `obs-cap-guard.py` / `obs_trim.py` and `condense_for_new_task` per the task's acceptance (5), but only after
  the measurement, since dedupe-reads still blocks 9-19% of views in the long rooms.
- Expected saving: 10-15% of all prompt tokens (ceiling 18.5%), larger in the 150+ call rooms (19.5% old-observation share).
- Risks to quality: (1) a masked observation the room needs again costs one targeted re-read; the stub must say how to get it
  cheaply. The excess re-read rate is already +8 points after condensation, so this can grow; watch repeated-view share. (2) Terminal output
  with a failing assertion must not be masked while it is the only record; keep error observations (exit_code not 0) unmasked
  for longer (N x 2). (3) Provider prefix caches (none used now) would be broken by a sliding mask; mask in steps of K observations if
  caching is ever turned on. (4) Run the pairing test with an unpaired tool call (the `bridge.py:2640` KeyError) in a 109/105 slot, not locally.

### Lever B: tools on demand

Smallest change first, no schema change at all: shrink the profiles.
- Where: `devtools-stacks/host-scripts/canvas-worker-profiles` and `canvas-agent-profiles` (the profile bodies carry `tools`,
  `mcp_server_refs`, `disabled_skills`, `system_message_suffix`). Drop from the full profile the 27 browser tools, the ServerKit tools beyond
  the worker subset, `context7_*`, `workflow`, `inspect_image_with_vision`, `lint_code`, and keep them only on the task's
  explicit `tools: site` (the existing named sets). About 10k tokens a call on full rooms, 4k on mid. Expected saving about 6-8% of all
  tokens. This is the work of the existing sets, not a new tool.
- Then `need_tools(set, why)` and the proxy pair `<family>_find(query)` / `<family>_call(name, args)` as the task describes. Where: client tools are
  registered in `canvas_ui_tool.py` and the bridge (handover path in `bridge.py`); `_find` returns real schemas, `_call` validates on our side.
  A schema enters the history only when asked for, which then makes it an observation that lever A will mask: do not mask `_find`
  results (stub rule: keep tool schemas).
- **Rule on this rig: a client tool's schema change needs a tool rename.** A changed schema under the same name leaves existing conversations on the old
  schema and no new conversation can be created. The names in use show the pattern (`submit_task_outcome_v1` and `_v2`, `submit_review_v2`,
  `ask_user_v2`). So every proxy or `need_tools` schema edit means `_v2`, `_v3`, and the profile lists are updated in the same change;
  the old name is deleted once no live room carries it.
- Risks: a weak model may misuse an untyped `_call`; the task asks to measure tool-call success per model before it becomes the default. A room that cannot ask for
  a tool mid-run is stuck unless `need_tools` exists; one upgrade per task bounds the handover cost (a new room restarts the context,
  prefix 14-35k).
- `task` and `task_tracker` (3k tokens a call, used by 29% and 48% of rooms that carry them) are the best single candidates for a
  proxy or for the worker-profile removal.

### Lever C: the condenser model, what is left

Already done in the repo and live: `RIG_CONDENSER_LANE=condense` (compose.yaml, 2026-10-06), `_apply_condenser_lane`,
`_follow_switches`, `_apply_condenser_fallback`, `CONDENSER_DIGEST`. The task file should be updated, not implemented again.
What remains:
- Acceptance (2): after each condensation check the summary for the task id, the stage's `check:` command and the open plan items, re-inject what
  is missing in one message (extend `goal_after_condense`, `bridge.py` around line 3016). 12% of summaries still lack the task id and
  95% carry no "DONE WHEN".
- Acceptance (3): the summary template asks to keep the task statement verbatim. Plug into `CONDENSER_DIGEST` in `canvas_ui_tool.py`
  (one more required section, TASK: copy verbatim from the first user message).
- Acceptance (4): the offline comparison is partly answered by the date split above (66% to 88%).
- Expected token saving about 0. It is a quality item and cheap (about 2 hours of the 6 estimated).

### Fixing the post-condensation re-read, whichever lever goes first

The FILES_READ digest did not remove the +8 point excess. Masking attacks the cause (the room forgets what it read) differently:
the stub keeps a pointer that survives, and a masked room condenses less often. Measure both together with the same script.

## Recommended order

1. Lever A step zero (SDK check), then the masking condenser behind a per-room pilot flag, measured on 6 stage rooms against
   the 6 most recent comparable ones (calls per room, prompt tokens per call, condensations per room, repeated-view share). Biggest saving,
   one class and one patch function, no new client tool.
2. In parallel, since it touches different files: the profile trim for full and mid rooms (lever B, step one), which also lowers the
   floor that makes full rooms condense. File the `dynamic_context` slimming as a task the same turn.
3. The `goal_after_condense` check and the verbatim TASK section (lever C remainder). Update the stale triage lines in the two
   task files.
4. `need_tools` / proxies last, after the trim shows how much schema is left to remove; it needs the pilot on tool-call success per model
   and the rename rule above.

Record: after each step re-run the same event reconstruction (7-day window) and the gateway per-room sums; the per-call p50 (38k) and
the 150+ call rooms' token share (85%) are the numbers to move.
