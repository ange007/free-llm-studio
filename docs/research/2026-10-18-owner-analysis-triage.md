# Owner analysis (models, cache, context, agent), triaged against the installed line (2026-10-18)

The owner pasted an analysis (Ukrainian, another agent) with a phased plan. Most of its agent section is the 2026-10-13
`docs/research/2026-10-13-independent-improvement-audit.md` top 10, and most of that shipped on 2026-10-13..18. Each claim below was
checked against the `installed` line (repo, 230 commits since 2026-10-17) and, where a number was needed, read-only against CT 109 and
LXC 104 on 2026-10-18. Nothing live was changed.

Result: 31 items. **10 done, 7 partly, 14 open.** 1 new task filed
(`docs/TASKS/proposed/rig-model-2026-10-18-prompt-cache-share-differs-by-model-from-zero-to-93-percent.md`); 8 existing task triage lines
updated with facts verified today. Every open item that is not new already has a task file.

Evidence conventions: `file:line` is on `installed`; "live" is a read-only check on 2026-10-18; spend-log figures are from `LiteLLM_SpendLogs` on 104.

## Table

### Models

| # | claim | status | evidence | task |
|---|---|---|---|---|
| M1 | `lane_served`, `demote_non_serving_head`, `lane_degraded`, `pick_lane(served=)` exist only on branch f115e7eb | open | f115e7eb (2026-10-03) is only on `worktree-agent-a761307a1165b08cc`; `rigcore/common/ladder.py:109 pick_lane(ladder, failures, failed_total, usable)` has no `served`; no hit for the three names outside docs. Live 3 days: code lane 77% nemotron-3-super (54% NIM, 23% openrouter :free, 7,325 calls) | rig-model-2026-10-03-lanes-serve-their-weakest-model (P1, 6 h) |
| M2 | variants `<role>-vN` only on ab3c94ad / a624d66f | open | no `variant_model` anywhere in `devtools-stacks`; the commits are on `worktree-agent-a3320c10f76cc9813` only | rig-model-2026-10-04-a-lane-is-a-role-and-a-variant-is-a-model (P1, 8 h) |
| M3 | model-outcomes feeds the planner only as admission evidence | open | `modelplan/lane_rules.py:117` outcomes_evidence; `tests/test_model_outcomes.py` covers the reader only | rig-model-2026-09-29-the-rig-does-not-rate-models-by-what-their-rooms-achieve (P1, 5 h) |
| M4 | measured_rating: planner use (shadow was turned off today; space-bunny placed as audition) | partly | live: `providers.yaml:863 measured_rating_shadow: false` on 104; store entry `opencode-go|space-bunny` passed, 7/7 checks, 11/12 review items, lanes lead/review/plan; `config.yaml` places it as `lead-fb2`, `review-fb4`, `plan-fb7` (late links, as designed: `modelplan/chain.py:548`). Open: `docs/OPERATOR.md:118` still says "shadow first, default true" and does not record the flip; no normalised scale or public-vs-measured flag | rig-model-2026-10-05-a-model-with-no-rating-is-measured-on-our-own-stages (P1, 12 h) - triage updated |
| M5 | escalation to `strong` re-serves the same model | partly | code unchanged (no served-model check in `pick_lane`). By data it is no longer true: live 3 days, `strong` is 33% step-5-preview, then openrouter/free, glm-5.3, nemotron-3-ultra; nemotron-3-super is not in its top 8 while `code` is 77% nemotron-3-super. The planner fixed it by luck of the lane mix, not by a rule | lanes-serve-their-weakest-model (carries the rejected "escalation has no stronger model" source); rig-bridge-2026-10-04-escalation-to-strong-never-fires-and-would-not-help (P2) - triage updated |
| M6 | Cerebras key answers 402 | open | covered by the existing row; not re-probed today (no key use from this pass) | rig-model-04-more-free-capacity (P1, 3 h) |
| M7 | `STANDBY_WEIGHT = 1` | open | `modelplan/settings.py:248`, used `modelplan/writer.py:478` | rig-model-2026-10-03-a-room-talks-to-three-models (P1, 8 h) |
| M8 | `served_models` record and `<lane>@n` pins missing | open | goal record has `model_switches` (`rigcore/lanes.py:325`) but no served model per round; no pins | same task. Cost measured today: 898 NIM calls over 20k tokens, 34.7M tokens in 7 days, had zero cache right after a room's model switched - added to the task's triage |

### Cache and context

| # | claim | status | evidence | task |
|---|---|---|---|---|
| C1 | obs-cap-guard ~75% false positives (`VERBOSE_RE` matches `vitest.config.ts`) | done | `ed1fdef5` (2026-10-13): `canvas-workspace/obs-cap-guard.py:38-109` matches a runner only as the command of a pipeline segment (after npx / npm run / wrappers); `tests/test_hook_false_positives.py` with a 151-command live fixture. Live 4 days: obs-cap-guard refusals 18 | done twin: rig-hooks-2026-10-13-hook-false-positives-refuse-8-percent-of-actions |
| C2 | the pilot flag was never set | done | `obs-cap-guard.py:10`: on for every room (`rooms.trim_terminal_output`, default on); `e105138b` (2026-10-06) | rig-canvas-2026-09-29-a-room-resends-sixteen-million-tokens-per-fix-round (mechanism part) |
| C3 | recursive-grep refusal false positives | done | `ed1fdef5`: `deny-generated-reads.py` refuses only over a directory that holds `vendor/` or `node_modules/` with no `--include`/`--exclude-dir`; same test file | same done twin |
| C4 | token comparison of pilot rooms against the 3 baselines never measured | open | no pilot rooms remain (trim is on for all). The acceptance cannot be run as written; the triage now says to compare per merged stage before/after 2026-10-06 from the spend log | rig-canvas-2026-09-29-a-room-resends-sixteen-million-tokens-per-fix-round (P1, 3 h) - triage updated |
| C5 | prefix 14-18k of 31-34k fixed; trim committed (ac77da0a) but NOT installed | partly | the claim is stale: installed on CT 109 on 2026-10-14 (live: `01-workspace.md.tmpl` md5 9d953f8d = repo; eight sub-agent and canvas agent definitions equal the repo apart from the hooks lines). The effect is invisible: first-call prompt tokens per room p50 8,969 (145 rooms before) vs 9,453 (133 after); agent-lane p50 rose 35.9k to 42.5k for the same model (nemotron-3-super NIM), driven by pie-js-32 rooms at p50 62k, at the 70k condenser trigger. The room system prompt template (-5.2k chars) is not installed (no `prompts/<profile>.j2` on CT 109). Open: REPO_CONTEXT index, unused-tool drop | rig-room-2026-10-13-shrink-the-fixed-prompt-prefix (P1, 4 h), rig-room-2026-10-13-a-room-system-prompt-without-the-sections-no-room-uses (P1, 4 h) - both updated |
| C6 | repo-context block ~19.6% of prompt tokens | open | measurement `docs/research/2026-10-13-repo-context-by-source.md`; on-demand pointer mechanism exists (`26e4afb9`, `on_demand_sections.py`); project files not marked, workspace skill not trimmed | rig-room-2026-10-13-the-repo-context-block-is-a-fifth-of-every-prompt (P1, 4 h); project-kontrl / project-libs / project-vicus "mark rarely used sections" drafts |
| C7 | SDK `max_message_chars` 30000 truncates from the head; obs-cap's tail trim not applied to it | partly | the trim (`obs_trim.py`) runs for runner commands through the guard. Residue measured live, 4 days: 10 of 3,614 terminal observations hit the 30,000 cap (9 rooms; `find /workspace`, `git status`, `ls -la`, `curl`; none were test output). Not worth its own task | noted in the sixteen-million triage |
| C8 | condenser quality check (task id, check command, open plan items; verbatim task) | open | condense lane exists (`canvas_ui_tool.py:448`, `34f42cd8`, `test_condense_lane`); `goal_after_condense` (`supervise/nudges.py:592`) checks nothing about the summary | rig-canvas-2026-10-04-the-weakest-model-decides-what-the-room-remembers (P1, 4 h) |
| C9 | gate-lint for source files over 600 lines | open | no such check in `rigcore/gate` (the only "600" there are timeouts) | rig-canvas-2026-09-29-a-room-reads-whole-large-files-into-a-small-models-context (P1, 2 h) |
| C10 | per-attempt call budget (rooms over 100 calls: 83% of calls) | done | `rigcore/common/callceiling.py` (6 x median of merged chains, floor 200, constant `SECOND_CEILING_CALLS` 600 until 8 merged stamps), `handover.py:213-251`, cut hands over and moves the ladder; `tests/test_call_ceiling_from_merged.py`; live: 528d0de5 `ceiling_cut: true`. The room is not told (see A9) | done twin: rig-room-2026-10-13-a-per-attempt-call-budget-derived-from-merged-rooms |
| C11 | tools on demand (`need_tools`, `_find`/`_call`) | open | `TOOL_PROFILES` fixed at create (`rigcore/dispatch.py:45,398`); no proxy | rig-canvas-2026-10-06-tools-on-demand-a-room-asks-for-a-tool-set-and-rare-tools-sit-behind-one-proxy (P1, 10 h) |
| C12 | prompt cache for non-Mistral providers unmeasured | partly | measured by provider on 2026-10-03 (NIM 85%, OpenRouter 87%, Gemini 93%, Mistral 32%, fixed by `f793579c`). Not measured by model until today: the spread is 0-93% | **new**: rig-model-2026-10-18-prompt-cache-share-differs-by-model-from-zero-to-93-percent (P2, 3 h) |

### Agent

| # | claim | status | evidence | task |
|---|---|---|---|---|
| A1 | only a working room holds the project (59% of idle-tick locks by non-running rooms; a 0-call heir held vicus 30.5 h; `places.admit` counts paused + heir; `paused_is_stale` and a private `project_locks`) | done | one rule: `rigcore/common/places.py:217 stale` (HOLD_SILENT_MIN 6 h, heir 1 h, rig tag writes are not activity `is_activity` :178, a rig step in flight holds); `rig-autodispatch:2447 project_locks` calls `places.stale`, no `paused_is_stale` left; reviewers hold no place (`85608a06`, `places.py:343`); a transient error holds 20 min (`stale.py:24`, `96cfed09`); stale-room sweep (`74035b83`); a park pauses its rooms (`d2990a32`). Tests `test_only_a_working_room_holds_its_project`, `test_stale_rules`, `test_reviewers_hold_no_project_place_2026_10_15`. Live rig-autodispatch journal, last 3 h: 59 "paused rooms not holding their project", 58 "dead rooms not holding" and 59 "errored rooms not holding" lines, each naming the released rooms | done twin: rig-dispatch-2026-10-13-only-a-working-room-holds-its-project (24 h live count of the idle-tick holds was never recorded) |
| A2 | stop-hook false positives: 454 refusals = 7.8% of actions | done | live 4 days: 365 refusals of 8,521 actions = 4.3%; largest are the NFS vitest refusal (89, which names the exact `run_unit_spec` call; 39 of the next actions use it), skill-on-tool (46, by design) and dedupe-reads | done twin (A1/C1 hook task) |
| A3 | transient LLM error: the room gets its lane back first (196 "lanes are full" refusals) | done | `rigcore/common/stale.py` `transient_waiting`; `rig-autodispatch:2805-2826` resumes one such room before any new dispatch; `error_hold_left_h` bounds the hold; tests `test_stale_rules`, `test_autodispatch_error_hold`, `test_restart_killed_rooms_are_resumed` | done twin: rig-dispatch-2026-10-13-a-room-after-a-transient-llm-error-gets-its-lane-back-first |
| A4 | model-health judges each route over its own window | done | `litellm/model-health` per-route widening, day tally for yield 0; `tests/test_model_health_own_window.py` (4 tests) | done twin: rig-model-2026-10-13-model-health-judges-each-route-over-its-own-window |
| A5 | split before the first dispatch by default (whole 1/21 merged vs staged 9/24) | open (claim refuted) | the audit's own follow-up (2026-10-13) counted merges from git: whole 5/9 against split 3/10, Fisher p = 0.37; the 1/21 was a record artefact (`merged` flag misses merges outside the rig). Default rejected; the narrow rule (split when no runnable check, stage 0 first, split after about 600 calls with no candidate) is partly there: stage-0 measurement (`f620c9e0`), ceiling hand-over moves the ladder, `attempts` decides escalate, split or park (`9d20f8d3`, `050bc96c`) | rig-dispatch-2026-10-13-split-before-the-first-dispatch-by-default (P2, 6 h) |
| A6 | no LLM review while the task check is red (12% of rounds) | done | `rigcore/gate/check.py:502 red_at_head` (stage 0 excluded, two red rounds then review anyway via `red_heads_need_review`); `review_refused` is the one door; `tests/test_no_review_while_check_is_red.py` | done twin: rig-review-2026-10-13-no-llm-review-while-the-tasks-own-check-is-red |
| A7 | rate author routes by first-round review verdicts | open | the follow-up rejects ranking (only nemotron-super is distinguishable, n = 14, confounded by task difficulty) and asks for a guard after attribution is fixed; `author_model` is the lane head label (right in 7 of 27 rounds) | rig-model-2026-10-13-rate-author-routes-by-first-round-review-verdicts (P2, 3 h) after rig-review-2026-10-13-author-model-label-is-wrong-in-20-of-27-rounds (P1, 5 h) |
| A8 | sub-agents billed under the parent room's key and rules | done | `e105138b`: sub-agent LLM calls carry the parent room in spend metadata and use its key; `tests/test_subagents_run_what_they_can.py:122` | done twin: rig-room-2026-10-13-subagents-bill-to-their-room |
| A9 | a room cannot see its remaining budget | open | no step-count injection in `canvas-workspace` hooks or `supervise/nudges.py`; `room_iterations` only sets the cap at create (`rigcore/dispatch.py:576`) | rig-canvas-2026-09-22-a-room-cannot-see-how-much-budget-it-has-left (P1, 4 h) |
| A10 | reviewer independence s3 (escalate after two upholds, family check by served model, 15-room measurement) | partly | s1 and s2 done (`ca83461c`, `964c80cb`, `tests/test_reviewer_independence.py`); the arbiter runs once per head (`3df83a75`); no escalation after two upholds, family check is by label | rig-bridge-2026-10-03-the-reviewer-is-the-authors-model (P1, 3 h) |
| A11 | heir inheritance leftovers (ladder_state, model_failures, chain calls ceiling carried, handover.py:1050) | partly | the verdict, counts and park are fixed (`050bc96c`, `common/attempts.py:69-81`, `tests/test_attempts_split_or_park.py`). `CARRY_KEYS` (`handover.py:1131`, line moved) still carries `model_ladder`, `model_failures`, `ladder_state`. The chain calls count is carried on purpose (`callceiling.chain_total`) | rig-review-2026-10-18-an-heir-inherits-a-changes-verdict-it-never-earned (P1, 1.5 h) - triage updated |

## What the analysis got wrong or stale

- "ac77da0a is NOT installed": installed 2026-10-14 (md5-checked live). The claim was copied from the 2026-10-13 install note of the task.
- "Whole tasks merged 1 of 21": a record artefact; counted from git it is 5 of 9 (audit follow-up). "Split by default" must not be built as stated.
- "Prompt cache for non-Mistral providers unmeasured": measured by provider on 2026-10-03 (`rig-model-2026-09-30-more-capacity...` outcome 1).
- "The pilot flag was never set": the pilot is gone; the guard is on for every room since 2026-10-06.
- "Escalation re-serves the same model": true in code, false in the live lane mix today (see M5).

## Measurements taken today (all read-only)

- Refusals, CT 109 events, 4 days: 365 of 8,521 actions (4.3%); 10 observations at the SDK 30,000-char cap of 3,614 terminal observations.
- Prompt tokens, agent lanes (code, strong, review, reasoning) successful calls: p50 29-36k on 10-10..13, 42-47k on 10-14..18; same model nemotron-3-super NIM 35.9k to 42.5k.
  Share of tokens: the pie-js-32 rooms are 27% of the agent-lane prompt tokens since 10-14 (528d0de5 76.4M, f54db5b3 37.5M, 22514e8d 36.4M, 760d5651 31.9M; p50 57-63k).
- Cache by model over 7 days: see the new task.
- Not filed, on purpose: the SDK head-cap residue (10 events in 4 days), the NFS-vitest refusal (it names the exact replacement and works), a "pie-js-32 burns tokens" task
  (those are stage rooms of one split task, not one task re-rooming; the ceiling cut 528d0de5 at 806 successful calls).

## Recommended top 10 next (value / effort)

Not on this list because it is already running: the core migration, file slimming, the autodispatch slim-down, the stranger-blocker work.
Per-turn figures: agent-lane prompt p50 47k tokens, about 3,000 agent-lane calls a day, 113M prompt tokens a day (10-18).

| # | task | effort | why now |
|---|---|---|---|
| 1 | rig-model-2026-10-03-lanes-serve-their-weakest-model: re-land s1 (served share per lane) and s3 (`pick_lane(served=)`) from f115e7eb on the installed line; defer s2 | about 4 h of 6 | the largest lever on merges (the code lane is 65% of agent-lane successful calls over 3 days, 77% of it one model); the code exists and is tested on a branch; M5 shows the escalation only works by luck |
| 2 | rig-canvas-2026-09-22-a-room-cannot-see-how-much-budget-it-has-left: tell the room its step and call share at fixed points | 4 h | 806-call rooms are cut at the ceiling with no warning; the room cannot submit what it has; also the missing half of C10 |
| 3 | rig-room-2026-10-13-the-repo-context-block-is-a-fifth-of-every-prompt: mark rarely used project sections on demand (the mechanism is built) and trim the workspace skill | 4 h | about 19.6% of a turn, about 9k tokens of the 47k median; cheap because `on_demand_sections.py` exists |
| 4 | rig-room-2026-10-13-a-room-system-prompt-without-the-sections-no-room-uses: install the built template for one profile and run `rig/room-prompt-ab.sh` | about 2 h of 4 | -5.2k chars (about 1.3k tokens, 3% of a turn) already written and tested; nothing installed |
| 5 | rig-canvas-2026-10-04-the-weakest-model-decides-what-the-room-remembers: summary check after condensation (task id, check command, open plan items), verbatim task | 4 h | rooms at p50 62k sit at the condenser trigger and condense often; a lossy summary is the likely cause of rooms that restart their plan (5 review rounds on 528d0de5) |
| 6 | rig-model-2026-10-03-a-room-talks-to-three-models, first slice: `served_models` record in the goal record, `STANDBY_WEIGHT` decision | about 3 h of 8 | 898 calls and 34.7M tokens of cold cache right after model switches (7 days, NIM only); measures what a sticky route would save before building pins |
| 7 | rig-review-2026-10-13-author-model-label-is-wrong-in-20-of-27-rounds, then rig-model-2026-10-13-rate-author-routes-by-first-round-review-verdicts as a guard | 5 h + 3 h | the label is right in 7 of 27 rounds; every outcome-based planner step (M3, A7) rests on it |
| 8 | rig-model-2026-10-18-prompt-cache-share-differs-by-model-from-zero-to-93-percent (new) | 3 h | up to 191M tokens a week reprocessed on six routes; the reader also feeds task 6 |
| 9 | rig-canvas-2026-09-29-a-room-reads-whole-large-files-into-a-small-models-context: gate lint warning for source files over 600 lines | 2 h | the pie-js-32 rooms edit `packages/core/src/document.ts` (a large file; 27% of agent-lane tokens, 62k per call); cheap and it steers new code |
| 10 | rig-canvas-2026-10-06-tools-on-demand, first slice: drop the tools a profile never calls (no proxy yet) | about 3 h of 10 | tools are 21-25k chars (about 6k tokens, 13% of a turn); the full proxy is a 10 h job, the profile cut is not |

Also worth a minute, not a task: `docs/OPERATOR.md:118` should record that the measured rating is out of shadow since 2026-10-18 (rules live in the repo).
