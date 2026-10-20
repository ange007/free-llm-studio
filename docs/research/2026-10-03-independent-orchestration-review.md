# Independent review of the free-llm orchestration, 2026-10-03

The reviewer had no earlier part in this rig. The review was read-only:
- the code was read at `origin/main` (`c85a382` (archive: «docs: FreeInference header rules and the real-user-agent requirement…»));
- live state was read on LXC 104 and LXC 109 through `pct exec`.

Nothing live was changed. Earlier design notes and task files were treated as claims to check, not as facts.

Paths are relative to `devtools-stacks/` unless they start with `docs/`, `rig/` or `/`.

## The short version

**What the rig is built to do.** Nearly all of its effort goes into one goal: keep weak free models working on long agentic sessions. It has:
- 11 hooks;
- a 4,700-word always-on skill and a 1,700-word brief;
- about 140 env knobs in the bridge;
- 37 timers on 109 and 30 on 104;
- a 5,237-line planner.

**What the measurements say.** Four facts dominate them:

1. **The rooms run on the weakest model in the catalogue, whatever the planner intends.**
   - In the last 7 days, `nemotron-3-super-120b` served 60% of all successful calls on the worker and review lanes (12,543 of 20,947). Its published agentic score is 11.2/100.
   - `gpt-oss-20b` served another 19%.
   - The `strong` lane, which the escalation ladder climbs to, was served by nemotron-3-super 96% of the time (1,412 of 1,465). Its intended head, kimi-k3 (agentic 80), answered 31 of 72 calls, with a mean latency of 105 s.
   - So escalation mostly hands a failed room back to the model it failed on.
2. **A room has about 5-15k tokens of working memory.**
   - The fixed prefix is about 45-59k tokens: 56 tool schemas, 9 keyword-triggered skills, `dynamic_context`, the skill and the brief. The first agent call measured 53-67k prompt tokens in every recent room sampled.
   - The condenser fires at 70k, so it rewrites history every few dozen steps (median 3.5 condensations per room, max 43).
   - "Context exhausted" is the top failure class (21 of 71 failed rooms). This explains much of it.
3. **The review loop almost never converges.**
   - 66% of review rounds reject (81 of 122).
   - Only 6% of rejections are followed by an `ok` (5 of 81).
   - 0 of the 39 rooms that were rejected even once went on to merge.
   - Review rounds reach a p90 of 11 and a max of 17, against `AUTO_FIX_ROUNDS_MAX=2`. The budget is not enforced, and §3 shows why.
4. **Nothing upstream makes the task small and checkable.**
   - Tasks reach rooms whole: a median of 622 words, with prose acceptance.
   - "Done" is in practice "the turn ended". A room with no `PLAN*.md` reads as having a closed plan.
   - Splitting is left to the room's own model, through one paragraph of the skill.

**Where the leverage is.** The big gains are not in more guards. They are in:
- using the strongest model that is actually reachable, and keeping it for the whole room;
- cutting the fixed prefix to under 25k tokens;
- having a strong model cut each task into stages, each with a file list and an executable `check:`, before dispatch;
- deciding "done" and "approved" by that check rather than by the worker's or reviewer's prose.

## How this was measured

| source | what |
|---|---|
| LiteLLM spend log on 104, last 7 days | served model per lane, success and failure, latency (`LiteLLM_SpendLogs`, grouped by `split_part(model_group,'-fb',1)` and `model`) |
| `/etc/litellm/config.yaml`, `model-catalog.json` on 104 | live lane heads, weights, fallbacks, catalogue ratings |
| 109 `run-snapshots/*.goal.json`, `cards/`, `reviews/`, `room-failures.jsonl`, canvas `events/`, `base_state.json` | room outcomes (104 rooms since 09-16), steps, condensations, review rounds, prompt tokens per call |
| 109 `state.json` `commit_guard` | which rooms the no-commit guard stopped |
| 109 and 104 `systemctl list-timers`, journal line counts, notices files | the overseer inventory |
| code at origin/main | file:line below |

**Caveat on the outcome numbers.** Only about half the history survives (361 `.goal.json.gone` stubs were purged on 09-28), so the outcome numbers are a survivor sample. The owner's own figures (nemotron ~7%, gpt-oss-20b ~0.3%, flash-lite ~30%) and this sample (merged or review-ok: nemotron 9/38, gpt-oss-20b 7/28, flash-lite 4/10, `openrouter/free` 4/9) agree on the ordering. The samples are too small to rank beyond that.

**An incident in this pass.** One measurement helper accidentally piped an old local patch script (`/tmp/p2.py` from 09-27, the "unstarted task reads queued" patch) to `python3 -` on 109.
- I read the script. On `panel.js` it returned at "already installed" before any write.
- On `review-server` it called `sys.exit("anchor miss…")` inside the anchor loop, which comes before the backup and the atomic write.
- Nothing was written. It is recorded here only so the owner knows.

---

## 1. Architecture and boundaries

**What it is.** There are five runtime parts:
- the gateway (104);
- the canvas (109, the `agent-canvas` container);
- the orchestrator: `bridge.py` (10,511 lines) plus `rigcore` (~17k lines) plus `goal-watch.py` (815 lines), run every 5 min by `docker exec`;
- the panel: `review-server` (8,678 lines);
- the dispatcher: `rig-autodispatch` (2,073 lines).

On top of these sit about 67 rig timers.

**Findings.**

- **Room state has at least four writers and no owner.**
  - `run-snapshots/<cid>.goal.json` is written by the bridge process (`rigcore/records.py:510` `save_goal`) and by `goal-watch.py`.
  - `goal-watch.py` writes it in two ways: through `b.save_goal`, and through its own non-atomic `save_row` (`oh-telegram/goal-watch.py:23-29`).
  - `state.json` is written by the bridge and by goal-watch. It needed a tombstone/merge layer (`rigcore/common/state.py`) and has eleven `.bak-*`/`.broken*` siblings on disk.
  - Decisions travel through files that each side deletes for the other (`review-server:8572-8589`, `bridge.py:5194`).
  - This is the root of the "two components disagree about a state" class the architecture skill itself names. §3 shows a concrete lost-update bug that comes out of it.
- **Two verdict consumers.**
  - `goal-watch.py:600-700` re-implements the bridge's `collect_reviewer_verdicts`/`land_review_round` (`bridge.py:9978`).
  - The two differ on the round limit (a hard-coded 2 against `AUTO_FIX_ROUNDS_MAX`), the arbiter and `review_models`.
- **The orchestrator is a polling loop split across a long-running process and a 5-minute cron-like exec.** The exec reloads `bridge.py` by path (`goal-watch.py` via `SourceFileLoader`).
  - Every rule about "once per head" or "once per pass" therefore has to live in the record. Nothing can live in memory.
  - Several bugs were exactly this, e.g. the `retire_gone_record` comment in `rigcore/records.py`.
- **The canvas follows lanes through a file carried every 15 min.** `canvas-lane-follow` reads `guard.json` carried from 104 by `litellm-usage-push` on serv1. The canvas can therefore be up to about 25 min behind the gateway.
- **There are single points of failure:**
  - the NFS tree from VM 105 (documented);
  - the `oh-telegram` container: one process runs `hook_server`, `events_loop` and `telegram_loop` as threads (`bridge.py:10466-10493`);
  - `litellm-usage-push` on serv1, which feeds both autodispatch and lane-follow.
- **The bridge→rigcore move is about half done.**
  - `bridge.py` went from 23,069 to 10,511 lines (`docs/research/2026-09-29-rig-core-module-design.md:31`).
  - It still binds back through `_legacy.bind(globals())` (`bridge.py:55`) and a `moves.json` forwarding shim (`bridge.py:56-110`).
  - `review-server` and `rig-autodispatch` still carry copies: `_path_overlaps`, `branch_changed_files`, `task_evidence_paths`, `crlf_only_dirt` (`review-server:5040` against `rigcore/merge/policy.py:432`), and git wrappers (`review-server:72-105`).

**A better shape.**

1. **One supervisor process owns room state.** Make the bridge's event loop the only writer of goal records. goal-watch's ending pass becomes a function the loop calls every 5 min, not a second process. This removes `save_row`, the second verdict consumer and the lock at `/tmp/goal-watch.lock`.
2. **The panel and timers only read records and send commands.** Every mutation goes through one command queue to the supervisor. This is the pattern `reviews/*.decision.json` already uses, but done once, for everything.
3. **Telegram is an adapter, not a runtime dependency.** The 09-24 critical task (`rig-bridge-2026-09-24-the-bridge-does-no-room-work-without-a-bot-token`) shows the cost when it is not.
4. **On the gateway, one policy loop owns `providers.yaml`** (see §5).

Tasks:
- `rig-bridge-2026-10-03-goal-watch-writes-back-a-stale-record` (the correctness part, new);
- the existing `rig-core-2026-09-29-step-18-the-events-loop-moves-and-bridge-py-becomes-an-entry-point` covers the move.

## 2. Model selection

**How it works** (`litellm/model-plan`):
1. Hard filters, `eligible()` at 1936-2069. They cover the deny list, tool-call capability, context of at least the lane's `request_tokens` (70k on agent lanes), a quality floor of 60 on code, review, reasoning and plan, and 70 on strong.
2. Pool min-max normalisation (942).
3. A weighted score (1023). For quality lanes the weights are rating 1.0, reliability 0.4, capacity 0.3, price 0.2 and speed 0.05.
4. Health factor.
5. Quality class.
6. Strict floor.
7. Tool-verdict promotion.
8. Provider round-robin.
9. Bench veto.
10. Capacity, tokens-per-minute and tool-rate demotions.
11. `head_order` with a `lead_penalty` (2261-2478).

Ratings come from `quality-index-build`: BenchLM as the base, Artificial Analysis averaged in where both exist (`merge_aa`, 562), and LMArena as gap-fill (`merge_arena`, 819).

**Findings.**

- **What the planner writes and what the rooms get are different things.**
  - Live heads: `code`, `review` and `reasoning` are all `openrouter/openrouter/free` at weight 20, plus a standby copy of fb1 (`nvidia_nim/nemotron-3-super`) at weight 1. Fallbacks run nemotron-3-super, then apodex-1.1-mini, then ling-3.0-flash-sante (live `config.yaml:503-511`, `:677-685`).
  - `openrouter/free` is OpenRouter's rotating free router and is unrated in the catalogue. Its free daily allowance runs out, so the chain falls through.
  - Served over 7 days (successful calls):

    | lane | nemotron-3-super | gpt-oss-20b | intended head |
    |---|---:|---:|---|
    | code | 48% | 28% | `openrouter/free`: 20% |
    | reasoning | 61% | 26% | |
    | review | 57% | 12% | |
    | strong | 96% | | kimi-k3: 31 ok of 72 calls, mean 104.6 s |

  - Catalogue ratings: nemotron-3-super is agentic 11.2 and coding 40.9, against a floor of 60. kimi-k3 on NIM is agentic 80 and coding 69.2.
  - nemotron-3-super gets in through `measured_agentic` (capped at 50), the "proven at our size" bypass, and the free-capacity `quality_relief` (`model-plan:570`, `2040-2056`).
  - So the ranking's careful ordering decides little. Availability decides, and the one reliably available provider (NIM) serves the weakest model.
- **Escalation is mostly cosmetic.**
  - `rotate_worker` (`rigcore/lanes.py:363`, `rigcore/common/ladder.py`) moves own lane, then `strong`, then `plan-paid`/`last-chance`. It judges a rung by its **lane name**.
  - The same model sits on every rung, so "a lane that failed the task twice is skipped" (`MODEL_FAIL_LIMIT=2`) does not stop the same model being retried.
  - `plan-paid`'s only fallback is the local `qwen3:4b` (live config). A paid last rung that falls back to a 4B local model is not a last chance.
- **The chain is per request, not per room.**
  - LiteLLM picks a deployment per request (`simple-shuffle`, weights 20:1) and falls back per request.
  - Spend log, 96 rooms: median **3** distinct served models per room, p90 5. The non-primary share of calls has a median of 28% and a p90 of 53%.
  - This breaks prompt-cache reuse (room `479478ed`: 78.9% cache hit, 77 of 768 calls with zero cache read, three upstream id styles). It also breaks behavioural consistency mid-task, and it makes per-model outcome attribution unreliable.
- **No signal measures what rooms need.**
  - `model-probe` sends "Say one word: ready" with max_tokens 32 (`model-probe:173-260`).
  - `tool_probe.py` is one `edit_file` call, 3 tries.
  - `model-context-bench` counts separator lines in 30k tokens.
  - Nothing measures a multi-step edit, test, fix loop. `model-plan:905-908` says so itself.
  - Meanwhile the one direct measure of what matters, room outcomes per served model, is not an input. It is proposed as a bounded ±15% term in `rig-model-2026-09-30-nobody-draws-conclusions-from-the-failure-data`.
- **429 and refusal handling are sound in their parts but stacked.** In LiteLLM: `num_retries 2`, `allowed_fails 4`, `cooldown_time 60`, per-deployment timeouts mostly 120 s. On top of that sit our own callbacks:
  - `cooldown_bound` (caps a provider's retry-after at 900 s);
  - `chain_deadline` (240 s for the whole walk);
  - `rpm_gate`;
  - `model-refusals` (6+ calls, 60%+ failed, 15k+ tokens leads to a deny, lifted by a probe after 6 h);
  - `model-daily-cap`;
  - `model-guard`;
  - `model-repair`.

  Every piece has a measured reason. Together they make a lane's membership change many times a day with no single owner (§5).
- **The complexity is out of proportion to the decision.** In practice the output is "which 2-4 free deployments are up, best first". The 5,237-line planner has about 11 ordering passes that override one another. Weights are pool-normalised and then mostly overruled by `quality_class`, `TIE_WINDOW` and `lead_penalty`.

**Right model for the right job.**
- A room is one long tool-using conversation. It needs **one** strong agentic model, held for the whole room, and a fallback only on hard failure, recorded as a room event.
- The cheap models are useful for short, bounded, single-shot jobs:
  - condensation summaries (already on `plan`, 3-8k prompts);
  - the handover note;
  - commit messages;
  - log summarisation;
  - static pre-review checks;
  - the file-level `check:` the planner writes.
- Reviewers should be a **different, stronger** model than the worker, judged by served model.

**Recommended ranking, simpler.**
1. Hard filters (keep them).
2. The order is: our measured room-outcome rate per served model, where n is at least 10; then the external agentic rating; then measured tool rate.
3. Capacity is a filter (can it carry about 2 rooms × 3 rpm × 65k tokens), not a weighted score.
4. One head per lane, which must have served at least 50% of the lane's calls over the last 24 h. Otherwise re-plan, and say so.

Tasks:
- `rig-model-2026-10-03-lanes-serve-their-weakest-model` (new);
- `rig-model-2026-10-03-a-room-talks-to-three-models` (new);
- outcome-weighted rating: the existing `rig-model-2026-09-30-nobody-draws-conclusions-from-the-failure-data`. I recommend raising its bound from ±15% once n ≥ 20;
- the kimi-k3 proxy hang: the existing `rig-model-2026-09-29-escalation-has-no-model-stronger-than-the-one-that-failed`.

## 3. Protections

**What is there.**
- `merge_allowed` (`rigcore/merge/policy.py:280-356`). It checks, in order:
  - outcome;
  - `review_ok`;
  - validate;
  - a source change;
  - a green test run that is current for the head, not partial, with hygiene and overlap checked;
  - otherwise "unknown is not green".
- s1 `round_regression_check` (`rigcore/gate/rounds.py:313`).
- s2 `pre_review_gate` (`:386`).
- Hygiene (`rigcore/gate/hygiene.py`).
- Validate and lint (`rigcore/gate/validate.py`).
- Eleven canvas hooks: `deny-git-writes`, `git-guard`, `deny-db-reset`, `deny-npm-install`, `deny-canonical-tree-writes`, `deny-shared-checkout-writes`, `deny-generated-reads`, `big-read-guard`, `dedupe-reads`, `obs-cap`, `obs-cap-guard`.

**These are good and should stay.**
- The test gate is measured by the bridge itself and is head-bound (`gate/tests.py:118`, `:289`).
- "Unknown is not green" for tests.
- The git-write guard in two layers.
- Hygiene.
- s2's "deleted test or unlocked dependency never reaches a reviewer".
- The no-ff merge in a scratch worktree.

**Gaps and defects, in order of harm.**

1. **The goal record is lost on write, so the round budget and the validate gate do not hold.**
   - `goal-watch.py:488` loads `row`.
   - Then `hygiene_auto_fix`, `autofix_gate_run`, `validate_gate_run` (which saves `validate_ok`, `rigcore/gate/validate.py:168,200`) and `pre_review_gate` all save the record through `rigcore`.
   - Then goal-watch writes its stale `row` back with `save_row` at `:563`, `:573` and `:596` (reviewer start), then at `:617-691` (verdict landing). That is a plain, non-atomic `open(...,"w")` (`goal-watch.py:23-29`).
   - Consequences:
     - `validate_ok` can revert to `None`, and `validate_gate` **fails open** on `None` (`validate.py:221`);
     - `auto_fix_rounds` increments can be undone, which fits review rounds reaching p90 11 and max 17 against a budget of 2;
     - `hygiene_fix_head` can be lost, so the same hygiene note is re-sent.
2. **Approval is not head-bound.**
   - `review_ok` is set at `rigcore/review/reviewer.py:950` and by two owner overrules. It is never cleared when new commits land.
   - Only `review_head` on `changes` is recorded (`:964`).
   - A branch approved, then changed, merges on the old approval.
   - Tests are head-bound; reviews should be too.
3. **"Done" is the end of a turn.**
   - `plan_names` only matches `PLAN*` filenames (`rigcore/records.py:656`), and `open_plan_items` returns None when there is no plan.
   - goal-watch treats None as "nothing left" (`goal-watch.py:394`).
   - So any room without a `PLAN*.md` that stops talking goes to commit, gate and review.
   - `submit_task_outcome_v1` is optional (`policy.py:238`). `acceptance_quote` is stored but never checked (`rigcore/outcome.py:63-69`).
   - `gave_up_early` fires only when all of these hold: the room claimed `blocked`/`partial`, made 30 or fewer calls, and has 0 commits (`rigcore/review/sweeps.py:224`).
   - That matches the 13 gave-up-early and 12 misreport rooms.
4. **The no-commit guard demands what a hook forbids.**
   - `commit_progress_recover` (`bridge.py:3588-3652`) sends "Commit what you have now" at 50 calls (`rigcore/common/i18n.py:231-235`), condenses at 100, and **stops the room** at 150.
   - It does this whenever `branch_is_empty`. But the agent cannot commit (`canvas-workspace/deny-git-writes.py:48-52`), and the bridge commits only at an ending (`goal-watch.py:212`, `:440`).
   - Live `state.json` `commit_guard`: **10 rooms were stopped at rung 3** (`af4b7d15`, `566f9185`, `3420c6ab`, `cef83df6`, `69f6fdf6`, `de9f914d`, `dc8598cc`, `6f0a390a`, `0877cd56`, `94b176d9`), plus 2 at rung 2 and 1 at rung 1.
   - Two of them (`de9f914d`, `dc8598cc`) are the paused rooms `rig-stale-holds` has been flagging as 68 h old.
5. **The reviewer is often the author's model.**
   - `next_review_lane` (`rigcore/review/static.py:153-181`) compares lane families by a leading-letters regex, skips the check when either side is unknown, and relaxes it when lanes run out.
   - Live, `review` and `code`/`reasoning` are the same chain, so a second-round reviewer is nemotron-3-super judging nemotron-3-super.
   - The first-round reviewer is `review-static` (68 of 122 rounds), headed by `poolside/laguna-xs-2.1`, an **unrated "xs" model**. A weak reviewer produces confident false findings, and a weak worker cannot refute them. That fits 66% rejection and 6% recovery.
6. **The review→fix budget is shared and spent by rule gates.**
   - s1, s2, hygiene, `reject_done_over_bad_run` and review all draw from `AUTO_FIX_ROUNDS_MAX=2` (`rigcore/common/config.py:440`).
   - With rounds exhausted, s2 returns True forever for that head (`rounds.py:414`). There is no reviewer, no message and no merge question: a silent dead end.
7. **s1 false positives.**
   - A needed file outside "files the best round touched plus paths named in the task" makes the round "worse", even when tests improved (`rounds.py:116-134`). The branch is then `git reset --hard`.
   - Measured improvement (fewer failed tests) has no credit against it.
8. **A partial validate.** Only `projects[0]` and the first 40 files are validated (`bridge.py:6213`). A red validate with an `ok` review has no automatic fix path.
9. **Stale tests.** A test run stays "valid" when `test_head` is missing (`gate/tests.py:289`), and s1 clears `test_head` after a reset (`rounds.py:353`). Only `CODE_EXT` edits invalidate a green run (`tests.py:315`).

**What is missing.** The thing that would make most of the above unnecessary is an **executable acceptance**. Each task or stage would carry a `check:` (a test filter, an npm script, a validate set) that the gate runs, and that the room is told is its definition of done. Then:
- "false done" becomes impossible;
- the reviewer reviews the diff against a check result rather than inventing findings;
- s1's "worse" becomes "check went from green to red", with no scope heuristics.

Tasks:
- `rig-bridge-2026-10-03-goal-watch-writes-back-a-stale-record`;
- `rig-bridge-2026-10-03-a-stage-is-done-when-its-check-passes`;
- `rig-bridge-2026-10-03-the-reviewer-is-the-authors-model`;
- `rig-bridge-2026-10-03-the-no-commit-guard-asks-for-a-forbidden-commit`.

## 4. Context and tools

**Measured.**
- First agent call: room `3c1bfa24` 59,028 tokens; `8e3e47c9` 58,693; `6cd89d63` 66,661; `d096a1a4` 71,399 (all `base_state.json` `usage_to_metrics`).
- Composition, from room `3c1bfa24`'s events:

  | part | chars |
  |---|---:|
  | system prompt | 16,795 |
  | 56 tool schemas | 58,074 |
  | `dynamic_context` | 52,581 |
  | first message (brief) | 11,526 |
  | keyword-triggered skill text in that message (`extended_content`, 9 skills) | 38,545 |
  | **total** | **about 178k (about 45k tokens)** |

- Live condenser: `LLMSummarizingCondenser`, `max_size 320`, `max_tokens 70000`, `keep_first 6`. Its LLM is `litellm_proxy/plan`.
  - This contradicts `docs/research/2026-09-29-room-context-budget.md`, which says it has "no separate LLM".
- In-room sub-agents (`task:task_0000000N`) start at about **6.2k** tokens. That is the same SDK with a lean prefix. The main agent's prefix is roughly 9× fatter than it needs to be.
- Result: between condensations the agent has about 5-15k tokens of its own history. "Context exhausted" (21 rooms) and re-reading are what this predicts.

**Tools.**
- 56 tools: `terminal`, `file_editor`, `task_tracker` (5.5k chars of schema), 14 browser tools, `task`, `submit_task_outcome_v1`, `finish`, `think`, `invoke_skill`, and 34 ServerKit tools.
- A pie-js TypeScript task does not need browser tools, `compose_up`, `host_reclaim`, `init_demo`, PHP tools or demos.
- Tool misuse (20 rooms) is concentrated on the four tools whose fields the skill lists verbatim (skill lines 96-103). That shows prose does not fix it.

**Prompt caching.** `caching_prompt: True` and 24 h retention are set, and the prefix is stable within a room (the datetime is fixed at creation). The cache is broken by per-request model switching (§2), not by the prefix.

**Clean rounds and handover.** These are good ideas, well executed:
- the note is capped at 2,000 tokens (`rigcore/common/handover_note.py:17-19`);
- it is built from the record, with model-added `tried`/`do_not` lines filtered against the branch (`rigcore/handover.py:855-862`).

Two gaps:
- the ceiling handover never fires for a plan-less room with an unmeasured or green run (`rigcore/handover.py:461`: `if not left and test_green is not False: return None`);
- a fresh clean-round room pays the same 45-59k prefix again.

**A better design.**
- Per-project tool profiles (a TS library, a Laravel app, a site), and the browser only when the task names a page.
- No keyword-triggered skills in worker rooms. Inject the one or two the dispatcher selects from the task file, capped at 4k chars total.
- `dynamic_context` trimmed to project paths and the map pointer.
- A workspace skill under 1,000 words (§7).
- Target: a first call at or below 25k tokens. That roughly triples working memory at the same 70k condenser threshold.
- Make obs-cap the default rather than a per-room pilot flag (24 flags live), since it is the trim-at-source the 09-24 pilot asked for.

Tasks:
- `rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window` (new);
- `rig-bridge-2026-10-03-a-room-without-a-plan-file-never-hands-over` (new);
- existing `rig-canvas-2026-09-27-pilot-trim-observations-and-cache-reads` for obs-cap rollout.

## 5. Overseers and watchers

**Inventory.** There are 37 timers on 109 and 30 on 104, including stock ones, plus 24 on serv1. The table below lists only the overseers that change state.

| writer | host | interval | changes |
|---|---|---|---|
| model-guard | 104 | 45 min | `providers.yaml` deny, `config.yaml`, reload |
| model-repair | 104 | 2 h | `providers.yaml` pin, restores `config.yaml` from a snapshot |
| model-refusals | 104 | 30 min | `providers.yaml` deny, re-plan |
| model-daily-cap | 104 | 30 min | `providers.yaml` deny and lift |
| litellm-unpin | 104 | daily | `providers.yaml`, `config.yaml` |
| model-prune | 104 | daily | `config.yaml` |
| model-autoroute-apply | 104 | weekly | `config.yaml` and rollback |
| canvas-lane-follow | 109 | 10 min | canvas agent profiles, resumes paused rooms |
| room-outcome-audit | 109 | 15 min | deletes rooms, re-dispatches |
| rig-autodispatch | 109 | 3 min | dispatches |
| goal-watch | 109 | 5 min | the whole ending pipeline |
| canvas-watch | 109 | 15 min | restarts the canvas |

**Findings.**

- **`providers.yaml` has 5 writers and no shared lock.**
  - Each writer takes its own lock: `model-guard:115`, `model-repair:59`, `model-refusals:59`.
  - `model-daily-cap` and `litellm-unpin` take none.
  - `PLAN_LOCK` (`model-plan:4148`) was introduced because "three guards held three different ones", but only `model-plan` and `last-chance-scrub:46` take it.
  - Every writer does a read, a text edit, then a non-atomic `io.open(POLICY,"w").write(...)`: `model-guard:395,434`, `model-repair:495,531`, `model-refusals:288,305`, `model-daily-cap:1631`, `litellm-unpin:155`.
  - `model-repair:948` restores `config.yaml` with a non-atomic `shutil.copy2`, which undoes any concurrent change.
- **Overlap.** model-guard's own header says it supersedes model-repair's probe. Both are live.
- **Self-healing loops.**
  - Deny, lift, deny cycles exist between guard, refusals, daily-cap and deny-recheck. Each is bounded only by its own window.
  - goal-watch's queue starter (`goal-watch.py:60`), autodispatch and room-outcome-audit all start rooms with no common lock. The panel path is the only one that checks `MAX_ACTIVE`.
- **Silent failure.**
  - 109 has **no** `OnFailure=` hook on any unit, while 104 has 23 unit files with one.
  - `rig-stale-holds` exits 1 by design whenever it reports, so its red state means nothing.
  - `model-autoroute-apply` has been failed since 09-27.
- **Noise.**
  - Journal lines over 3 days: goal-watch 59k, rig-autodispatch 39k, model-health 22k, provider-request-carry 40k.
  - Notices are better controlled. Only rooms and reviews reach Telegram: 93 sent in 3 days. But the two notice gates (`litellm/rig-notify` and `rigcore/notify.py`) each implement dedup, quiet hours and digest separately.
- **Dead units in the repo.** `oh-conversation-monitor`, `oh-pending-flush`, `oh-sandbox-reap`, `mega-revert-watch` and `shared-perms-guard` are not installed on any host. This is INFERRED from `list-timers`; check before deleting.

**A better design.**
- **On 104:** one `model-policy` loop that runs the guard, refusals, daily-cap, deny-recheck and unpin stages in sequence under `PLAN_LOCK`. It writes `providers.yaml` once, atomically, then plans once. Delete model-repair.
- **On 109:** the room-state supervisor of §1. room-outcome-audit and room-failures become read-only reports.
- **Everywhere:** OnFailure on every rig unit, and "report" jobs exit 0.

Tasks:
- `rig-model-2026-10-03-five-policy-writers-share-no-lock` (new);
- `rig-host-2026-10-03-a-failed-unit-on-devtools-tells-nobody` (new).

## 6. Sub-agents and decomposition

**What exists.**
- **Stage files.** `<id>-sN`, `depends_on:`; dispatched one file at a time (`rig-autodispatch:404-410`).
- **No size check before dispatch.** `judge_task()` (`rig-autodispatch:1375-1498`) checks `blocked_on`, `acceptance` and whether a `depends_on` file still exists.
- **A splitting rule in the room skill** (`oh-skills/01-workspace.md.tmpl:168-186`). It asks the room's own model to size the task and write stage files before coding. The automatic estimator and planner (parts 2-4 of `rig-bridge-2026-09-29-a-task-too-big-for-one-room-is-split-before-work-starts`) are deferred.
- **In-room OpenHands sub-agents** (`oh-subagents/`: `planner`, `implementer`, `code_explorer`, `test_runner`…) are used. Room `b0e6559b` ran 9 `task:` sub-agents at about 6.2k-token prefixes. They are capped at 30 to 40 steps.
- **Earlier pilots.** Both failed to save anything: `write_code` took 158 steps against 99, and the `implementer` finished 0 of 9 because untrimmed observations blew a 20k cap (`docs/research/2026-09-27-small-models-in-rooms.md`).
- **Measured.** Merged rooms had a median diff of 95 lines; unmerged rooms 1,866. Tasks of 800+ words reached review-ok 12% of the time, against about 35% for 300-799 words. Every room runs a median of 125 agent steps (p90 452).

**Assessment.** Decomposition is in the wrong place. The weakest link, the worker model with 5-15k tokens of working memory, is asked to do the hardest judgement: sizing and splitting a 600-word task. Free models are worst at long-horizon planning and best at short, concrete, verifiable edits. The rig should spend its one strong call where the leverage is: **before** the room.

**Proposed pipeline.** It reuses existing pieces.

1. **Plan.** It runs once per task, outside any room. One completion on the strongest reachable model (kimi-k3 on `strong`, or `plan-paid` within budget) with the task file, `PROJECT-MAP.md` and the outline of the files the task names. It writes `<id>-sN.md` stage files, each with:
   - `files:` (at most 3 paths it may change);
   - `check:` (an executable command through ServerKit: `run_tests filter=…`, `run_npm_script test -- <spec>`, or `validate_code [files]`);
   - `steps:` (at most 5 imperative lines);
   - `depends_on:`.

   The planner rejects its own split if a stage has no `check:` or touches more than 3 files.
2. **Verify the plan mechanically.** Every `files:` path exists, or is marked new under an existing directory. The `check:` must run red or "not yet" on base, so it is a real test. Base must build.
3. **Execute.** One room per stage, with a brief that is the stage file itself plus about 150 words of rules. The room's tools are limited to the stage's profile. Model: the best available worker. Small, cheap models fit here only if the stage is truly small; that is measurable once stages exist.
4. **Verify.**
   - The gate runs `check:` (head-bound), validate on `files:`, and hygiene.
   - If the check is green, the review asks one question: does the diff do what the stage says without collateral? A different, stronger model answers, with at most 5 findings.
   - If the check is red after 2 rounds, the stage goes back to the planner with the failure. It is not given another round on the same model.
5. **Integrate.** Stage N merges to the working branch, and stage N+1 is cut from it. This is the "one branch per task" owner rule, applied per stage.

**Expected effect.** Rooms shrink from about 125 steps to about 20-40. The context problem largely disappears. "Done" becomes a check. Review becomes a narrow question. This is the single largest structural change and should be staged.

Tasks:
- the existing `rig-bridge-2026-09-29-a-task-too-big-for-one-room-is-split-before-work-starts` covers steps 1 and 3. Its parts 2-4 should be un-deferred; this review's evidence is the argument for doing so;
- the new `rig-bridge-2026-10-03-a-stage-is-done-when-its-check-passes` adds the `check:` contract (steps 2 and 4), which the splitter then writes.

## 7. Instructions to models

**The workspace skill.**
- Size: `oh-skills/01-workspace.md.tmpl` is 444 lines, 4,739 words, about 6.9k tokens. The live copy is 4,856 words.
- About half of it is incident narrative: "On 08-21…", "Measured 2026-09-29: `pie-js-12`…", "One overnight conversation…".
- It holds factual errors and contradictions a weak model cannot resolve:
  - line 123: "`rg` is not installed". It is (`agent-canvas/compose.yaml:87`), and the brief says to use `rg`;
  - lines 307-308, 339 and 397: `serverkit_run_tests` and `serverkit_run_php`. The live tools are `run_tests` and `run_php`;
  - lines 346-363 against 365-386: two incompatible plan-mark schemes (`[-]`/`[@]` against `(person)`/`Deferred:`);
  - lines 12-13 and 28 ("stop and ask", "ask which project") against lines 251-258 ("do not ask") and the brief ("Nobody is going to answer you", `review-server:4015`, `:4069`);
  - line 262 says commits are forbidden; the bridge nudge says "Commit what you have now" (§3.4);
  - it covers the outbox, Telegram, demos, http-vs-https dev sites and the Laravel scheduler, all on every request of a TypeScript library room.

**The brief.** `DISPATCH_BRIEF` plus `DISPATCH_NOTES` (`review-server:3970-4109`) come to 1,730 words. It is an essay, with two anecdotes and a 30-step budget rule written as a paragraph.

**The review brief.** `REVIEWER_BRIEF` (`bridge.py:6347`) is about 885 words with 10 checks. The reviewer sees the dispatch text truncated to 1,500 chars, not the acceptance line (`reviewer.py:292`).

**Hints.** Mid-run hints (`bridge.py:2494-3652`, text in `rigcore/common/i18n.py`) are sensible in content. But they are appended as user turns in Ukrainian or English, and the batch hint tells the room to `cat` several files, which `big-read-guard` then refuses for files over 400 lines.

**What works for weak models.** Short, imperative, numbered rules; one definition of done; no history; nothing they cannot act on. Rules that a tool can enforce should be enforced and deleted from the prose: git writes, big reads, the field vocabulary, validate before done.

**A concrete rewrite of the worker brief.** It replaces `DISPATCH_BRIEF` and most of the skill for stage rooms:

```
TASK  {id}: {one-line goal}
FILES you may change: {files}            (anything else: write it in the report, do not edit)
DONE WHEN: `{check}` passes.             (the rig runs it after you stop; nothing else counts)
STEPS:
  1. {step}
  2. {step}
RULES
  - Read a file over 400 lines with outline.py, then view_range. Never cat it.
  - Run `{check}` yourself before you stop. Red: fix it or report why.
  - Do not commit, push, install packages or touch files outside FILES. The rig does git.
  - Same command twice with the same result: change approach.
  - Stuck after 2 different attempts: call submit_task_outcome_v1 with state=blocked and the exact error.
FINISH: call submit_task_outcome_v1 once (done | partial | blocked) with the last `{check}` output.
```

That is about 150 words against about 6,500 today.

**Reviewer rewrite, essentials.**

```
You review branch {branch} for stage {id}. The rig already ran `{check}`: {result}.
Answer one question: does the diff do what STEPS say, without changing anything else?
Read `git diff {base}...HEAD` and only the files it touches.
Report at most 5 findings, each `blocker|major|minor | file:line | what is wrong -> exact fix`.
A finding must name a line in the diff. Style, naming and "could be better" are not findings.
Then call submit_review_v1 (ok | changes).
```

Task: `rig-skills-2026-10-03-the-workspace-skill-and-brief-are-essays` (new).

## 8. Ranked recommendations

The effects are estimates from the measurements above. "Cost" is engineering effort, not money.

| # | change | expected effect | cost | task |
|---|---|---|---|---|
| 1 | Put the strongest model that is actually reachable on the worker's first rung, and make the ladder judge rungs by **served** model. Fix or replace kimi-k3 through the proxy; stop letting nemotron-3-super serve `strong`. | The largest single lever. Today about 79% of calls go to the two worst-rated models. Even flash-lite's ~30% against nemotron's ~7% suggests a 2-4× success gain. | M | `rig-model-2026-10-03-lanes-serve-their-weakest-model`, plus the existing escalation task |
| 2 | Cut the fixed prefix from about 59k to 25k tokens or less: tool profiles, no keyword skills in workers, a lean `dynamic_context`. | About 3× working memory before each condensation. Fewer context-exhausted (21) and re-read failures. Cheaper steps. | M | `rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window` |
| 3 | Make "done" an executable `check:` per task and stage, run by the gate, required by `merge_allowed`. | Ends false-done (12) and much gave-up-early (13). Gives reviewers and s1 an objective signal. | M | `rig-bridge-2026-10-03-a-stage-is-done-when-its-check-passes` |
| 4 | A strong model splits tasks into stages before dispatch (at most 3 files, with `check:` and `steps:` each). | Rooms of 20-40 steps instead of 125. This is the structural fix for weak models on long tasks. | L | existing `rig-bridge-2026-09-29-a-task-too-big-for-one-room-is-split-before-work-starts` (un-defer parts 2-4) |
| 5 | Fix goal-watch's stale write-back, and leave one verdict consumer. | Restores the 2-round budget (today p90 is 11 rounds) and the validate gate (which fails open after the overwrite). | S | `rig-bridge-2026-10-03-goal-watch-writes-back-a-stale-record` |
| 6 | Make the reviewer independent and narrow: a different served model from the author, not an unrated xs model, judging the diff against the stage and the check result, with at most 5 line-anchored findings; approval tied to the head. | Turns 66% rejections and 6% recovery into a usable signal. Removes stale approvals. | M | `rig-bridge-2026-10-03-the-reviewer-is-the-authors-model` |
| 7 | One model per room. LiteLLM fallback switches the room explicitly and records it, instead of a per-request lottery. | Restores cache hits and consistency. Makes outcome-per-model measurable. | M | `rig-model-2026-10-03-a-room-talks-to-three-models` |
| 8 | Fix the no-commit guard: the bridge checkpoint-commits the dirty tree; progress counts a dirty tree. | Stops killing working rooms (10 stopped so far). Gives s1 and handover real checkpoints. | S | `rig-bridge-2026-10-03-the-no-commit-guard-asks-for-a-forbidden-commit` |
| 9 | Rewrite the workspace skill and brief: about 1,000 words in total, rules not stories, with factual errors fixed. | Fewer contradictions. Part of the prefix cut. | S | `rig-skills-2026-10-03-the-workspace-skill-and-brief-are-essays` |
| 10 | Hand over plan-less rooms at the ceiling too. | Covers the context-exhausted rooms the handover path skips. | S | `rig-bridge-2026-10-03-a-room-without-a-plan-file-never-hands-over` |
| 11 | One lock and atomic writes for `providers.yaml`; fold model-repair into model-guard. | Removes lost deny and pin edits and the whole-file rollback race. | S | `rig-model-2026-10-03-five-policy-writers-share-no-lock` |
| 12 | OnFailure on 109 units; report-only jobs exit 0; delete the dead units. | A failed overseer is noticed. | S | `rig-host-2026-10-03-a-failed-unit-on-devtools-tells-nobody` |

**Order of work.** Do 5, 8 and 10 first: they are small correctness fixes that make the measurements trustworthy. Then do 1 and 2, the model and context levers that pay off without any redesign. Then 3 and 6, then 4, which builds on 3, then 7.

## 9. Delete or simplify

- **goal-watch's second verdict consumer** (`goal-watch.py:600-700`) and its `save_row`: one owner of the goal record.
- **The `if False:` auto-merge block** (`goal-watch.py:715-745`) and `maybe_redrive_goal` (`bridge.py:6838`, a duplicate of goal-watch's redrive and skipped for panel rooms).
- **model-repair** (104): superseded by model-guard by its own header. It owns the non-atomic whole-file rollback.
- **`openrouter/free` as a lane head**: an unrated rotating router can be neither measured nor cached, and it served only 20% of `code` anyway.
- **`plan-paid → qwen3:4b`** as the last rung's fallback.
- **The keyword-triggered skill injection in worker rooms** (38.5k chars on one first message).
- **The browser tools and most ServerKit tools** in rooms whose task names no page or app runtime.
- **Workspace-skill sections** that a hook already enforces or that do not apply to a coding room: the outbox, Telegram, http dev sites, demos, plan-mark history, and incident stories.
- **The plan-lane auto-switch** (`rigcore/handover.py:30-50`, plan → code once a plan is saved). With planning done before dispatch it has no job.
- **Repo units not installed anywhere**: `oh-conversation-monitor`, `oh-pending-flush`, `oh-sandbox-reap`, `mega-revert-watch`, `shared-perms-guard`. Verify first with `systemctl list-unit-files` on each host.
- **The `obs-cap-guard` pilot flag** (24 per-room flags live). Either make it the default or delete it; a per-room flag that only the dispatcher's canary sets is a permanent half-state.
- **model-plan's ordering passes.** Collapse score, `quality_class`, `TIE_WINDOW`, `lead_penalty`, probe and capacity demotions into the three-key order in §2. That is a separate refactor; it is already tracked as `rig-model-2026-09-29-model-plan-is-4500-lines-in-one-script`.

## Existing task files referenced rather than duplicated

- `rig-bridge-2026-09-29-a-task-too-big-for-one-room-is-split-before-work-starts`: the pre-dispatch planner.
- `rig-model-2026-09-30-nobody-draws-conclusions-from-the-failure-data`: outcome-weighted rating.
- `rig-model-2026-09-29-escalation-has-no-model-stronger-than-the-one-that-failed`: kimi-k3 on a strong lane.
- `rig-canvas-2026-09-27-pilot-trim-observations-and-cache-reads`: obs-cap rollout.
- `rig-core-2026-09-29-step-18-the-events-loop-moves-and-bridge-py-becomes-an-entry-point`: the single supervisor.
- `rig-model-2026-09-29-model-plan-is-4500-lines-in-one-script`: the planner simplification.
- `rig-canvas-2026-09-16-forward-the-no-commit-ladder-to-the-panel`: panel display of the guard. The new guard task fixes the guard itself.
