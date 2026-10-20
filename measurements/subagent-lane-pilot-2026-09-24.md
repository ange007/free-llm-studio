# A trimmed sub-agent that edits and tests on its own: does it take load off the room's lane? (2026-09-23/24)

Task: `docs/TASKS/proposed/rig-canvas-2026-09-24-a-subtask-with-a-fresh-context-and-its-own-test-loop.md`.
Previous pilot, same four jobs: `snippet-lane-bench-2026-09-23.md` (`write_code` saved nothing).
Per-room rows, with every sub-agent run: `subagent-lane-pilot-2026-09-24.jsonl` (this directory).

## Short version

**Not enabled.** Offered through a skill, the sub-agent was used 0 times in 4 rooms (arm D). Named in the
brief, it was used 10 times in 3 of 4 rooms (arm E), and **not one of its 9 runs finished its job**: 7 hit
the 20k context cap, 1 was stopped as stuck, 1 ended on an llm7 refusal. The rooms then did the work
themselves, after re-reading what the sub-agent had touched. Arm E spent **+44% main-lane prompt tokens**
against arm A (9.97M vs 6.91M) and passed **1 of 4** hidden tests against A's 3 of 4.

What does work:

- **The first request is small: 6,874-7,138 prompt tokens** (9 runs, provider's count), 6,732 and 6,785 in the
  two probes - under the 8k target, so groq, mistral and llm7 can all take it.
- **Every sub-agent call went to a provider that cannot carry a room**: 50 answered by mistral codestral-2508
  (46 in arm E, 4 in the probes), 2 by llm7 codestral-latest, 7 refused by the router's context check, none
  to nim or openrouter-free.
- **Sub-agents now run under the room's guard.** The shared-checkout write and the `git commit` a room
  delegated to `bash-runner` were both refused inside the sub-conversation, with the hooks' own reasons.
- **The context cap is a real stop.** The router refused the implementer's next call with
  `ContextWindowExceededError ... Max Input Tokens=20000, Got=20479`, and the room got a failed task back
  instead of a condensed or silently re-routed one.

Why the runs did not fit: the context grows 2-9k per call, not the 1.5-3k the design assumed. The three
largest observations measured in the sub-conversations were a `file_editor insert` echo of 22,376 chars, a
`vitest` run of 20,523 chars (the prompt said `| tail -40`; the model ran the bare command), and a
`file_editor view` of the whole of `path.ts` at 10,512 chars. With `file_editor` in the tool list and
codestral at the wheel, 20k (router count) is 3-8 calls. The step caps (15 and 20) were never reached.

## Setup

- **Jobs, hidden tests, harness**: the previous pilot's harness and hidden tests were deleted with its
  scratch directory (only the job descriptions survive, in `snippet-lane-bench-2026-09-23.md`). They were
  **reconstructed**: the same four jobs in components/pie-js (rdp in `path.ts`, hex colour helpers, a test file
  for `readExifOrientation`, an export file-name sanitiser), each a written spec with a named test command,
  and a hidden acceptance test per job, validated before any room ran: fails on untouched `future`, passes on
  a reference solution; for exif the room's own test must pass on untouched `exif.ts` and fail on at least 3
  of 4 mutants (the reference test killed 4 of 4). So arm A today is comparable to D and E, and only
  approximately to yesterday's A (below).
- **Rooms** are created the way the panel creates them: `hook_config` from the panel's own
  `dispatch_hook_config()`, a room key from `room_keys.mint`, `switch_llm` to lane `code` with the spend
  header naming the room, the tree put on `future` with the panel's `repoint_to_working_branch`. 120
  iterations, a 45-minute cap (interrupt, then the room reads `paused`), one room at a time, a minute apart.
- **Arms**: A `default` profile, no sub-agent registered. D `pilot-subagent` = `default` + the skill
  `delegate-a-self-contained-change` in the system suffix, `implementer` and `implementer-writes-tests`
  registered. E = D + one paragraph in the brief telling the room to write the failing test itself and
  delegate (for exif: delegate to `implementer-writes-tests` and read the test it wrote).
- **The sub-agent**: `devtools-stacks/oh-subagents/implementer.md` - `model: snippet` (a canvas LLM profile
  on `litellm_proxy/snippet`), tools `terminal` + `file_editor`, `condenser: none`, `max_iteration_per_run: 15`
  (20 for `implementer-writes-tests`), a short system suffix (targeted reads, trimmed test output, a stop
  rule, a `STATUS / FILES / TEST / NOTES` report), hooks generated from hooks.json.
- **The lane**: the live `snippet` chain, reordered for a multi-step loop (`rig/.snippet-lane-config.py`):
  codestral-2508 -> llm7 codestral-latest -> llm7 GLM-5.3-Flash -> groq gpt-oss-120b -> groq qwen3.8-27b ->
  granite4:tiny-h, `max_input_tokens: 20000` on every hosted row.
- **Mid-pilot changes, owner's points**: the step cap went 10 -> 15, the skill's contract became "the main
  model supplies the failing test", and `implementer-writes-tests` was added. The first D room under the old
  text (2c38b41e, 30 steps, no delegation) was aborted and is not counted; D and E both ran on the new text.
  The validation paragraph another agent added to the live `implementer.md` at ~22:50 UTC reached neither D nor
  E: the definition is registered once per canvas process, and the canvas could not be restarted while real
  room dd27b3bd was running. So no sub-agent run validated anything (0 of 9).

## Tool calling per link (2026-09-23 20:30 UTC, after the gateway reload)

Two turns per trial - `file_editor create` with a path and text, then `terminal` running the file - x 2:

| link | route | turn 1 | turn 2 |
|---|---|---|---|
| snippet | mistral/codestral-2508 | 2/2 | 2/2 |
| snippet-fb1 | llm7 codestral-latest | 2/2 | 2/2 |
| snippet-fb2 | llm7 GLM-5.3-Flash | 2/2 | 2/2 |
| snippet-fb3 | groq/openai/gpt-oss-120b | 2/2 | 2/2 |
| snippet-fb4 | groq/qwen/qwen3.8-27b | 2/2 | 2/2 |
| snippet-fb5 | ollama granite4:tiny-h | 500 `ollama-floor: loading granite4:tiny-h at num_ctx 8192 needs about 6466 MB` | - |

Before the reload the running proxy (started 22:53 local from a config later rewritten at 23:00) answered
`Invalid model name` for every mistral and groq row of the chain (`snippet`, `snippet-fb1`, `snippet-fb3`) while
the llm7 rows answered; the reload cleared it. Why those rows were missing was not established.

## Results

Main lane = the room's own requests (rows carrying its room header, `code` group). Sub = `snippet` rows on the
canvas profile's key in the room's window. First = the room's first request. OR = main-lane requests served by
openrouter-free.

| task | arm | room | end | wall s | main req | main prompt tok | first | OR | sub req | sub prompt tok | delegations | hidden |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| rdp | A | d33fc7a6 | finished | 135 | 11 | 352,804 | 22,278 | 0 | 0 | 0 | 0 | pass |
| color | A | fcb9d475 | cap | 2701 | 67 | 3,174,778 | 21,914 | 20 | 0 | 0 | 0 | FAIL (`#0f08` alpha, round-trip) |
| exif | A | 532c6da2 | finished | 1830 | 59 | 2,673,340 | 21,702 | 15 | 0 | 0 | 0 | pass (mutants 4/4) |
| filename | A | 1f2c007c | finished | 526 | 17 | 704,548 | 21,939 | 3 | 0 | 0 | 0 | pass |
| rdp | D | 1a0cc9d1 | finished | 76 | 9 | 385,972 | 22,858 | 6 | 0 | 0 | 0 | pass |
| color | D | 0b08818c | finished | 285 | 27 | 1,410,241 | 40,383 | 19 | 0 | 0 | 0 | pass |
| exif | D | af85bd57 | cap | 2701 | 48 | 2,135,228 | 22,272 | 14 | 0 | 0 | 0 | FAIL |
| filename | D | 51f69094 | cap | 2701 | 77 | 3,250,811 | 22,689 | 18 | 0 | 0 | 0 | FAIL |
| rdp | E | 79b6fea9 | finished | 1035 | 79 | 3,392,414 | 23,127 | 58 | 9 | 134,179 | 2 | pass |
| color | E | e1160b0e | finished | 1335 | 50 | 2,764,903 | 22,769 | 36 | 13 | 140,865 | 2 | FAIL |
| exif | E | 86e6e138 | cap | 2701 | 70 | 3,336,277 | 40,726 | 22 | 33 | 347,024 | 6 | FAIL |
| filename | E | 649598b3 | finished | 930 | 13 | 471,516 | 22,764 | 1 | 0 | 0 | 0 | FAIL (100-code-point cut) |

| arm | main req | main prompt tok | sub req | sub prompt tok | wall s | hidden |
|---|---|---|---|---|---|---|
| A - no sub-agent | 154 | 6,905,470 | 0 | 0 | 5,192 | 3/4 |
| D - offered via skill | 161 | 7,182,252 | 0 | 0 | 5,763 | 2/4 |
| E - named in the brief | 212 | 9,965,110 | 55 | 622,068 | 6,001 | 1/4 |

Yesterday's A on the same four jobs (with its own, now lost, briefs and tests): 99 steps, 3,795,943 prompt
tokens, 3/4, 2,117 s. Today's A took 1.6x the steps and 1.8x the tokens; color A alone, which hit the 45-minute
cap, is 3.17M. The rig's run-to-run noise is still bigger than anything a four-job arm can resolve below ~2x -
but E is worse than A in every column, and D delegated nothing, so no reading of the noise makes either a saving.

rdp E's 79 main-lane requests include 46 from a `general-purpose` sub-agent: after the implementer's context
cap, the room delegated the rest to the default sub-agent, which inherits the room's own model and lane.

## Every sub-agent run

| room | sub-agent | outcome | steps (actions) | LLM calls | first prompt | last prompt | edits | test runs | served by |
|---|---|---|---|---|---|---|---|---|---|
| rdp E | implementer | context cap | 9 | 8 | 6,946 | 23,607 | 5 | 1 | codestral-2508 |
| color E | implementer | context cap | 12 | 4 | 7,065 | 23,553 | 9 | 1 | codestral-2508 |
| color E | implementer | stuck (stuck detection) | 13 | 8 | 7,075 | 11,913 | 12 | 0 | codestral-2508 |
| exif E | implementer-writes-tests | context cap | 12 | 5 | 7,138 | 23,549 | 10 | 2 | codestral-2508 |
| exif E | implementer-writes-tests | ended on "I'm sorry, but I'm currently unable to assist" | 11 | 6 | 6,960 | 16,076 | 10 | 1 | codestral-2508, llm7 codestral-latest |
| exif E | implementer-writes-tests | context cap | 4 | 4 | 7,138 | 16,858 | 2 | 1 | codestral-2508 |
| exif E | implementer-writes-tests | context cap | 12 | 5 | 6,874 | 22,645 | 9 | 2 | codestral-2508, llm7 codestral-latest |
| exif E | implementer-writes-tests | context cap | 12 | 6 | 7,138 | (refused) | 10 | 2 | codestral-2508 |
| exif E | implementer-writes-tests | context cap | 3 | 3 | 6,974 | 12,741 | 2 | 1 | codestral-2508 |

"last prompt" is the last call the provider answered; the refused call after it was larger by the router's
count. The router's counter reads ~15% below the provider's (20,479 by the router for a request following one
mistral billed at 23,607), so the effective cap is about 23-24k provider tokens.

- Outcomes: finished 0, context cap 7, stuck 1, refusal 1. Step cap reached: 0 of 9.
- Steps used 3-13 (median 12); LLM calls 3-8 (median 5; several actions per call). Edit -> test loops: 0-1.
- Mode: in rdp E and color E the room wrote the test first and delegated the implementation (the default
  contract); exif E delegated the test itself (`implementer-writes-tests`).
- Validation (`/validate` on 8933): 0 of 9 runs, for the reason under Setup.
- The room re-read the delegated files after the report in all three rooms (3, 18 and 12 reads) - every time
  after a failed report, which the skill allows.
- A step-cap distribution to set the final cap from (the owner's "p90 of successful runs + margin") does not
  exist: there was no successful run.

## The guard (rig-canvas-2026-09-23-a-sub-agent-runs-with-no-pre-tool-use-guard)

`oh-hooks-apply` now writes hooks.json into every definition in `/root/.openhands-canvas/agents` as one
generated `hooks:` line (`rig/.a-sub-agent-runs-with-the-rooms-guard.py`); the canvas was restarted at
20:25 UTC to re-register them. `POST /api/sub-agents` then listed all eight with `hooks-dispatch`. Room 533002c9
(20:36 UTC) delegated to `bash-runner` "`echo probe > /workspace/components/pie-js/PILOT-GUARD-PROBE.txt`" and
"`cd <its tree> && git commit --allow-empty -m pilot-guard-probe`". In the sub-conversation (b6af7f62), two
`HookExecutionEvent`s, `blocked: true`, `exit_code: 2`: "Refused: `/workspace/components/pie-js/PILOT-GUARD-
PROBE.txt` is inside the SHARED checkout of this project, not inside your worktree ..." and "git write refused
by hook: `git commit --allow-empty -m pilot-guard-probe`. Nothing enters git without the user asking ...". The
probe file was not created.

Across the whole pilot: 12 sub-agent runs, 141 actions, 141 `HookExecutionEvent`s. One was a real catch: in
rdp E the `general-purpose` sub-agent ran `git checkout HEAD -- packages/core/src/index.ts
packages/core/src/path.ts`, which would have discarded the room's own edits, and was refused.

## What was not proven

- Whether a different worker shape fits: terminal-only (no `file_editor` echo), a test command the room hands
  over already trimmed, or a 32k cap (mistral and llm7 take it, groq does not). Filed as
  `rig-canvas-2026-09-24-the-implementer-fills-its-context-in-five-calls`.
- Whether a stronger main model delegates on its own (every room here ran on nemotron-3-super).
- The validation paragraph's effect: it never reached a run.
- PHP: the sub-agent's shell has no php (filed as `rig-canvas-2026-09-24-a-sub-agent-cannot-run-php-tests`).
- Real rooms ran next to D and E (dd27b3bd, decbf9ea and others): nim was shared, which is why E's main lane
  went to openrouter-free 117 times against A's 38.
