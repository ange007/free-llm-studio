# Model instructions by role, 2026-10-04

An independent review of every text this rig gives to a model. I changed nothing live.

**What I read:**
- the code at `origin/main` `39b2cec` (archive: «docs: condenser threshold 70k -› 45k after the prefix cut»);
- live state on 109 (canvas settings and agent profiles, rendered skills, goal records, conversation events of the 91 most recent rooms) and on 104 (`config.yaml` lane names).

**Live matches the repo.** These md5s are equal on both sides:
- `01-workspace.md` (`de9d684a`);
- `review-server` (`15fee1f9`);
- `worker-tool-profiles.json`;
- `worker-suffix.md`;
- `system-suffix.md`.

The live rigcore release is `9d4d98db7ed7` (archive: «docs: the check and the pre-dispatch split are built, with outcomes»). So the 10-04 worker brief, the skill rewrite, the worker profiles and the reviewer brief are **installed**. The Status sections of `rig-skills-2026-10-03-…` and `rig-canvas-2026-10-03-…` still say "not installed".

Paths are relative to `devtools-stacks/` unless they start with `docs/`. "Words" are whitespace words of the English text; "tok" is chars/3.6.

## The short answer

1. **Roles are not cleanly separated.**
   - Only the panel-dispatched worker room gets a role-specific prefix (the `worker-*` canvas profiles).
   - Every other room the bridge creates starts from the global settings. That covers the reviewer, the hand-over heir, the clean-round room, the findings room and the conflict resolver. They get the always-on worker skill `01-workspace`, `00-defaults`, `ws-steps`, every keyword skill the brief happens to trigger, the Telegram outbox hint, the ask tool and the full tool set.
   - A reviewer is told "you change nothing" by its brief. The skill under it says "make the first change to the task's code within 30 steps".
   - The single-shot roles are clean in their instructions, but their inputs are not. These are the splitter, arbiter, static reviewer and note writer.
   - The note writer's "TASK" is not the task. In 54 of 54 fix-round records, the `objective` it copies holds only stacked review messages.
2. **The hints help in content but confuse in form, and they pile up.**
   - Seven of them contradict the brief or a hook: they name tools the room lacks, drop the `worktree` key, or say "ask me and wait" in rooms where nobody answers.
   - All of them arrive in Ukrainian into English-briefed rooms.
   - Review fixes pile up in the goal: a median of 4 appended fix blocks per record, max 22,821 chars, with the same hygiene block repeated four times in one record.
   - `nudge_announced` and the tier ladder can fire in the same poll cycle with opposite orders ("call the tool now" and "do not start; ask and wait").
3. **The rig forbids what its own texts order.**
   - The hygiene fix text says `git rm`. The pre-review gate says `git checkout <base> -- <file>`. The conflict brief's first step is `git merge --squash`. `deny-git-writes` refuses all three.
   - Measured: 16 git-write attempts and 12 hook refusals followed a hygiene message.
   - Four texts tell the room to write `PLAN.md`/`PLAN-*.md`. Hygiene flags a new root `PLAN*.md` as junk, and did so in 12 delivered fix messages.
   - DONE WHEN prints `php artisan test …` into a sandbox with no `php` (41 `php: not found` observations). It also prints `npx vitest run …` into a `lib` room whose profile lacks `run_unit_spec`.
   - The reviewer brief says findings outside the diff "are discarded". Since `1191b2a` (archive: «fix: a review whose findings all point at unchanged lines does not…»), the code keeps them when nothing else is left.

## How this was measured

| what | how |
|---|---|
| live = repo | md5 of the skill, review-server, profiles and suffixes on 109 against the worktree |
| what each room kind is given | canvas `GET /api/agent-profiles/<name>` and `/api/settings`; `SystemPromptEvent` and first `MessageEvent` (`activated_skills`, `extended_content`) of reviewer `f2f056fd` and task room `cef83df6` |
| how often each hint fires | user-role `MessageEvent`s in the 91 newest conversations on 109, matched by a fixed phrase of each i18n key (`.scratch` script, deleted) |
| what follows a hint | the next agent events after `ladder_to_code`; terminal commands with `git rm/checkout/restore/add/commit` and `git write refused by hook` observations before and after a hygiene message |
| fix-round goal text | `objective` of every `run-snapshots/*.goal.json` that holds review-fix text (54 records) |

**Caveat.** The 91 rooms predate the 10-04 worker-profile install, since no worker room has been dispatched since 10-03 22:51. Counts of the old prefix's skills are history. The hint, hook, hygiene, review and fix-round paths are unchanged by that install, so their counts stand.

## Inventory

**Verdict.** K means keep, R means rewrite (the text is below), D means delete.

**Role-specific?** "yes" means only the role it is written for sees it. "**no**" means another role sees it too, by mistake.

### Worker room (panel dispatch, `worker-lib`/`worker-app`/`worker-site`)

| # | text | where | size | asks | conflicts / ambiguity for a weak model | role-specific | verdict |
|---|---|---|---|---|---|---|---|
| W1 | workspace skill, 47 rules | `oh-skills/01-workspace.md.tmpl`; live `/root/.openhands-canvas/skills/01-workspace.md` | 994 w, about 1.7k tok | paths, reading, tool fields, working, plans/git, finishing | rule 17's npm list lacks `typecheck`, which the checks use (`checkplan.NPM_SCRIPTS`). Rules 38-39 put `PLAN.md` at the root, which hygiene flags (`gate/hygiene.py:209-219`). Rule 28 tells the room to split the task itself, which duplicates `split.py`, and the stage files it writes become new dispatches. Rule 46 says "If you have `submit_task_outcome_v1`", which invites skipping it. Rule 47 restates the language rule in a third form. | **no**: every bridge room loads it too (§R) | R (rules 17, 28, 38, 46, 47) |
| W2 | `WORKER_BRIEF` + `worker_brief()` | `host-scripts/review-server:3979-4129` | 156 w fixed, 277-304 rendered | TASK / FILES / DONE WHEN / STEPS / RULES / FINISH | "Note anything else in the task file; do not edit it." The "it" reads as the task file, yet STEPS 1-2 order notes into the task file. DONE WHEN is the raw shell `check:` ("Run it yourself"), which a room cannot run (§3). "Bulk reading: a sub-agent (`task` tool, `code-explorer`)" is fine. | yes | R (FILES line, DONE WHEN) |
| W3 | `brief_language()` | `review-server:4132-4144` | 13 w | notes in `uk`, answer a person in their own language | three language rules in one prefix (W1 rule 47, W4, W3); the brief itself is English, so "the language of the request" is English | yes | K (and delete the other two) |
| W4 | worker suffix | `etc-openhands/worker-suffix.md`, rendered with the `uk` clause, 594 chars live | 46 w + clause 47 w | the skill binds; language | duplicates W1 rule 47 and W3 | yes | R (operator line only) |
| W5 | `submit_task_outcome_v1` description | `rigcore/outcome.py:58-90` | 194 w (schema) | done/partial/blocked/wrong-task, `acceptance_quote` | `done` is defined as "the `acceptance:` line is met", not the DONE WHEN check. `blocked` means "something outside the task", but W1 rule 36 uses `blocked` for "two attempts failed". It does not say that `done` over a red or unmeasured run is refused (`reject_done_over_bad_run`). | yes | R (needs `_v2`: a changed schema needs a new tool name) |
| W6 | inlined skills in the brief (`ws-sites`, `ws-demo` for `site`) | `review-server:4056-4080` | ≤4,000 chars | per-profile extras | none found | yes | K |
| W7 | canvas profiles | `/etc/openhands/worker-tool-profiles.json`, `canvas-worker-profiles` | - | tools: `terminal`, `file_editor`, `task_tool_set` + ServerKit subset | the `lib` subset lacks `run_unit_spec` and `run_e2e`, which every pie-js stage `check:` maps to; `app` lacks `run_phpunit` | yes | R (tool lists) |

### Reviewer (agent room) and static reviewer

| # | text | where | size | asks | conflicts / ambiguity | role-specific | verdict |
|---|---|---|---|---|---|---|---|
| V1 | `REVIEW_BRIEF` | `rigcore/review/brief.py:13-31` | 167 w | check branch, read diff, ≤5 findings, `submit_review_v1` | "anything outside the diff are not findings and are discarded". The code keeps unanchored blocker/major findings when all fell (`reviewer.py:957-959`), so the brief now suppresses exactly the "caller not updated" finding the 10-04 fix was for. The format `blocker\|major \| file:line \| …` uses the field separator `\|` as "or". A model that copies it writes `blocker\|major\|f.ts:3\|…`, and `parse_findings` then reads `where="major"`. DONE is the acceptance only and ignores `check:`. | yes | R |
| V2 | `reviewer_scope_note` + `reviewer_duty_note` | `i18n.py:339-348`, `:685-694`; appended at `reviewer.py:294-306` | 89 w (uk) | PROJECT-BRIEF.md rules | in Ukrainian after an English brief; paid on every review for a file few diffs touch | yes | R (one English line, only when the diff touches the file) |
| V3 | what else the reviewer is given | `dispatch.start_conversation` → global `agent_settings` (`dispatch.py:433`), `tools_profile="review"` | measured on `f2f056fd`: system prompt 16,357 chars, `dynamic_context` 24,412, keyword skills 25,877 (5 skills), 41 tools; about 19k tok of text before the tool schemas | - | It holds `01-workspace` (worker rules: "first change within 30 steps", "validate_code on every file you changed", PLAN files, `submit_task_outcome_v1`), `00-defaults` ("question the task", "Asking the user", `conversation_switch_model`), `ws-steps`, and `safe-code-changes`/`ws-tests`/`ws-grounding`/`ws-worktree`/`cross-project-work` triggered by the words git/diff/branch/test/done. It also gets the Telegram outbox hint (`dispatch.py:591-595`) and the ask tool. It has no `file_editor`, yet skill rule 8 and `big-read-guard`'s refusal both say "`view` with `view_range`". | **no** | R (a reviewer profile, §tasks) |
| V4 | `verdict_as_text`, `reviewer_retry_nudge` | `i18n.py:350-358`; `reviewer.py:589`, `:1256` | 31/44 w | give the verdict as a tool call | Ukrainian; otherwise right | yes | R (English) |
| V5 | `REVIEW_TOOL_SPEC` | `reviewer.py:502-530` | 163 w | state, summary, findings | the enum allows `minor`, which the anchors drop; `where` says "file:line, or the file alone", but a bare file is always dropped (`anchors.is_anchored`) | yes | R (`_v2`, with V1) |
| V6 | `STATIC_REVIEW_SYSTEM` | `review/static.py:193-206` | 128 w | JSON verdict, findings, `need_more` | Invites `minor`/`nit` and "file or file:line", which the rules drop. No cap of 5, no "line inside the diff", no `diagnosis`. Three reviewer texts give three finding vocabularies. | yes | R |

### Arbiter, splitter, note writer, conflict resolver, overseer (single-shot or narrow)

| # | text | where | size | asks | conflicts / ambiguity | role-specific | verdict |
|---|---|---|---|---|---|---|---|
| A1 | `ARBITER_SYSTEM` + prompt | `review/arbiter.py:43-56` | 81 w | upheld true/false per disputed finding | It asks to "quote what you were given", and `apply_arbiter_rulings` (`:23-42`) matches by loose containment, so a paraphrase matches nothing or the wrong finding. The "room's claim" is `outcome_note` (one or two sentences), not the diff of the lines named. | yes | R (ids) |
| S1 | splitter `SYSTEM` | `rigcore/split.py:130-144` | 167 w | JSON stages with files/check/steps | It says "2-6 steps" while `validate_plan` takes 1-6. Steps carry no rule against commits or installs or running PHP in the terminal, and they are printed verbatim as the worker's STEPS. A check may be `php artisan test` or `npx vitest run` whatever the stage room can call. | yes | R (3 lines) |
| N1 | note writer system prompt | `rigcore/common/handover_note.py:120-124` | 80 w | JSON `tried`/`do_not` | Clean in itself. Its `TASK:` is `row["objective"]`, which in every fix-round record is review boilerplate (§2), so the strong-lane call is spent on noise. The note it renders is Ukrainian with English model lines. | yes | K (prompt); fix the input (B) |
| N2 | `render_note` head/tail, `STANDING_DO_NOT` | `handover_note.py:22-26`, `:152-167` | about 60 w | the clean round's first message | It has no task id, task file, FILES or DONE WHEN, because the "## Задача" section is the stacked fix text. | yes | R |
| C1 | `CONFLICT_BRIEF` | `rigcore/merge/conflicts.py:59-108` | 463 w | resolve conflict markers, `submit_conflict_resolution_v1` | Step 1 is `git merge --squash`, which `deny-git-writes` refuses (`merge` is in its verb list). "Ignore the earlier note about an outbox folder" is a patch over the outbox-hint bleed. Never run: 0 records. | yes | R (before first use) |
| O1 | `rig-overseer` `ASK` | `host-scripts/rig-overseer:647-700` | about 520 w | daily patterns and ≤N findings as JSON | clear, constrained, fact-only | yes (ops) | K |
| P1 | `model-probe`, `tool_probe` prompts | `litellm/model-probe`, `litellm/tool_probe.py` | tiny | liveness | not role instructions | - | K |

### Hints and nudges the bridge injects (`rigcore/common/i18n.py`, sent through `inject`/`send_message`/`set_goal`/`ask_agent`)

**Counts.** "Fired" counts user-role messages in the 91 newest rooms. Hints that cannot reach a panel worker room are marked TG (Telegram or chat-only).

| key | sent from | w (en) | fired | judgement | verdict |
|---|---|---|---|---|---|
| `review_changes_requested` + `review_branch_header` + `review_fix_instruction` + `review_order_instruction` | `bridge.py:5291-5320` (`take_reviews`), `reviewer.py:80-98` | 23+10+10+21 | 107 in 47 rooms | Appended to `objective` and re-set as the goal every round, so it piles up (§2). Two different orders in one message: "fix point by point and say when done" against "first reply to each point, then a run, then a report". It never names the task, the task file or DONE WHEN. | R |
| hygiene fix (`gate/hygiene.py:322-324`, not i18n) | `hygiene_auto_fix` | about 40 (uk) | 69 in 36 rooms | Says "`git rm`", which is refused. It flags a root `PLAN*.md`, which the skill demands. It says "submit again" (`подай знову`), but nothing can be submitted; the room just ends its turn. | R |
| pre-review blockers (`gate/rounds.py:416-419`) | `pre_review_gate` | about 30 (uk) | 2 in 2 rooms | "`git checkout <base> -- <file>`" is refused | R |
| `done` refused (`reviewer.py:441-442`, not i18n) | `reject_done_over_bad_run` | about 30 (uk) | 0 in sample | Hard-coded feminine "Ти заявила"; "prove a green run of the task's package" has no command | R |
| `continue_where_stopped_full/_short` | `room.py:341-347` | 34/15 | 67 in 35 (with other "Продовж" text) | Fine in intent. "Bring the work to a state where it can be handed off" is vague; the goal should restate DONE WHEN. | R |
| step-limit continue (`review-server:8389`, English) | panel "continue" | 62 | 9 in 9 | Fine. It is the only hint in English. | K |
| `rereading_files` | `bridge.py:2924-2954` | 99 | 36 in 17 | Useful. It says "`PLAN-*.md`" (hygiene flags it at the root) and "`grep -n`" where the skill says `rg -n`. | R |
| `no_tool_call_stopped` / `reply_cut_off` / `interrupted_external` | `bridge.py:3010-3045` | 59/34/46 | 36 / 18 / - | Useful; keep the idea. It fires on `finished` in the same cycle as the tier ladder (§2). | R (shorter, English) |
| `commit_guard_rung1/2` | `bridge.py:3597-3652` | 41/39 | new text not yet seen; the old "Закомить" text 18 in 12 | Correct since `25a4579` (archive: «fix: goal-watch stops overwriting the record, the guard stops asking…»). Sent by `send_message`, not `inject`, so it bypasses the 120 s cooldown. | K (English) |
| `unfinished_tracker` | `bridge.py:3322-3370` | 40 | 11 in 8 | Reads `task_tracker`, which worker profiles no longer have, so it is dead there. In bridge rooms it is fine. | K |
| `ladder_to_code` | `handover.py:41-57` | 47 | 6 in 6 | "Do not start the implementation yourself: ask me one question … and wait." Panel rooms have no ask tool, and the brief says "Nobody answers questions". 5 of 6 rooms ended the turn right after it. Worker profiles stand on the `plan` lane (live `llm_profile_ref: plan`), so this fires on panel rooms. | D for panel rooms |
| `ladder_save_plan` | `handover.py:59-67` | 48 | 5 in 5 | "duplicate the same items in task_tracker": worker rooms have no `task_tracker` | D for panel rooms |
| `ladder_to_review` | `handover.py:69-83` | 51 | 6 in 6 | Turns a worker into its own reviewer on the `review` lane, just before an independent reviewer runs. It costs a round and no gate reads its result. | D |
| `loop_body_bad_args` | `bridge.py:3492` | 40 | part of 36 loop messages | "for `run_tests` that is `app` and `filter`, without `timeout` or anything else of your own". This tells the room to drop `worktree`, which skill rule 16 and `worktree_test_key_note` require ("without the key … I don't count it"). | R |
| `loop_body_no_command` | `:3490` | 42 | 41 `php: not found` observations | Right, but it names `run_phpunit`, which no worker profile has | R |
| `loop_body_empty`, `loop_body_same_output`, `loop_extra_variations` | `:3488-3512` | 58/46/26 | - | "read the whole file" is refused by `big-read-guard` over 400 lines | R |
| `loop_tail` | `:3515` | 33 | - | "If you don't see a way forward - ask me" contradicts "Nobody answers questions"; it should say "report `blocked`" | R |
| `batch_hint` | `bridge.py:2479-2508` | 94 | 8 in 8 | It quotes "around 62 thousand tokens" per call; the prefix is now 12-20k with a 45k condenser. The for-loop advice is right. | R |
| `stale_build` | `bridge.py:2700-2717` | 46 | 0 | `serverkit_run_npm_script %s build`: the name does not exist in single-MCP rooms (rule 15), and there is no `worktree` | R |
| `missing_tests` | `bridge.py:2720-2732` | 48 | 3 in 3 | `serverkit_run_tests <project>`: wrong name, wrong field (`app`), no `worktree`; it fires only on `/app/` or `.php` paths | R |
| `silent_finish` | `bridge.py:2798-2832` (`ask_agent`) | 64 | 0 | Fine; it should ask for `submit_task_outcome_v1` rather than prose | R |
| `project_notes` | `bridge.py:2857-2871` | 81 | 0 | Asks to edit `PROJECT-MAP.md` outside FILES, which s1 may count as out-of-scope | D for panel rooms |
| `tools_rejected_schema` | `bridge.py:3055-3077` | 37 | 9 in 8 | Good | K (English) |
| `lost_tool_call` | `bridge.py:5708` | 49 | 5 in 4 | Good | K (English) |
| `condense_reminder` | `bridge.py:2970-3007` | 34 | - | Restates `task_text` or the last user message. For panel rooms that is the brief, which is good. | K |
| `outbox_hint` | `dispatch.py:591-595` | 48 | 7 in 7 (reviewers, heirs) | A Telegram file-delivery rule sent to every bridge room, reviewers included; it triggers `ws-output` (2k chars) | D except in Telegram chat rooms |
| `handover_previous_grown` + `handover_run_red/make_green/task_branch` | `handover.py:512-520` | 64+ | 7 in 4 | The text is fine. It is prefixed by `objective`, which is stacked review text (§2). | R (input) |
| `worktree_*` (`worktree_brief`) | `rigcore/git.py:675-687` | about 190 | bridge rooms | Fine and accurate (key, shared folder, vendor read-only) | K |
| `unclosed_items_note` | `bridge.py:6897`, `goal-watch.py:819` | 30 | 0 | Prefixed by `objective` again | R (input) |
| `project_brief_commission` | `gate/tests.py:116` | 83 | 0 | Separate memory runs only | K |
| TG-only: `handoff_request`, `handoff_opening`, `compact_new_task`, `new_task_announced`, `opened_ahead_of_time`, `create_new_project`, `context_prefix`, `deadline_default_taken`, `lang_*`, `stall_*`, `lane_wait_*`, `commit_guard_*_op` | `bridge.py` `handle()` and notices | - | - | Person-facing or chat rooms; not judged here | K |

### Hook refusals (text a model reads)

| hook | text | judgement | verdict |
|---|---|---|---|
| `deny-git-writes.py:121-126` `reason_git` | "… The bridge commits a room's work when the room ends. Report what changed (`git status`, `git diff`) and **stop there**." | "stop there" reads as "stop the task". A weak model told by hygiene to `git rm` then gets this and stops. | R |
| `big-read-guard.py:132-140` | outline plus "`view` with `view_range` … (or `sed -n`)"; "If you truly need the whole file, say so out loud" | Fine for workers. For a reviewer only `sed -n` exists. "say so out loud" changes nothing, since the guard refuses up to 10 times. | R (last sentence) |
| `dedupe-reads.py:175-188` | "write down … in `PLAN-*.md`" | 760 refusals in 91 rooms. The `PLAN-*.md` advice meets the hygiene root rule. | R (one word: the plan path) |

## 1. Are the roles cleanly separated?

**No.** Only one path gives a room a role-specific prefix: `review-server`'s panel dispatch, through `agent_profile_id` = `worker-*`. Every room the bridge creates goes through `rigcore.dispatch.start_conversation`. That function builds `agent_settings` from the canvas's global settings (`dispatch.py:179-247`, `:433`). So:

| room kind | created by | gets |
|---|---|---|
| worker (panel) | `review-server:6071-6436` | worker profile: 3 tool sets + ServerKit subset, skills `01-workspace` + project `AGENTS.md`/`CLAUDE.md`, worker suffix, outcome tool, no ask tool |
| reviewer | `reviewer.py:334` | global: `01-workspace` (worker rules), `00-defaults`, `ws-steps`, keyword skills, `system-suffix.md` (396 w, declares 00-defaults and 01-workspace binding), ask tool, outbox hint, `terminal` + the full ServerKit set (41 tools on `f2f056fd`) |
| hand-over heir, clean-round room | `handover.py:532` | the same global set, with `pick_profile` tools (`task_tracker`, browser for some), ask tool, outbox hint; first message = `objective` (stacked review text) + a note |
| findings room | `reviewer.py` `findings_task` | the same global set |
| conflict resolver | `conflicts.py:183` | the same global set on `lite` tools, plus a brief that has to say "ignore the outbox note" |

**Role bleed, concretely:**
- **The reviewer** is told by `01-workspace`:
  - rule 26: "Make the first change to the task's code within 30 steps";
  - rule 43: "Run `validate_code` on every file you changed";
  - rule 46: "call `submit_task_outcome_v1`";
  - rule 38: "A plan … is a file in the project".

  It is told by `00-defaults`:
  - "Question the task - does this need to exist?";
  - "When you need a decision, end the message with the question";
  - "`conversation_switch_model(tier, reason)`", a tool it does not have.

  Its own brief says "You did not write it and you change nothing." `system-suffix.md` says the two skills "bind exactly as this message does".
- **A worker** is turned into a self-reviewer by `ladder_to_review` ("Switched to review: reread your own diff …") on the `review` lane, one step before the independent reviewer.
- **The note writer** gets review boilerplate as `TASK:`. Its standing do-not lines are about the task, but the task never reaches it.
- **The worker's skill** still carries the splitter's job (rule 28: size the task and write stage files). `split.py` now does that before dispatch.

Two existing tasks close part of this. Both should be folded into task C below:
- `rig-panel-2026-09-22-a-panel-asked-reviewer-inherits-a-writers-toolset`;
- `rig-canvas-2026-09-22-a-skill-triggers-on-the-rigs-own-boilerplate`.

## 2. Do the injected hints help or confuse? Do they pile up?

**Content.** Most hints name a real failure and a real way out: loops, the lost tool call, the cut-off reply, schema rejections, re-reading. Keep those ideas.

**Form.** They confuse in five ways:
1. **They contradict the brief.** See the table: `loop_body_bad_args` drops `worktree`; `stale_build`/`missing_tests` name tools that do not exist; `ladder_save_plan` needs `task_tracker`; `ladder_to_code` and `loop_tail` say "ask me"; three loop bodies say "read the whole file".
2. **Language.**
   - The brief, the skill, the suffix and the tool descriptions are English.
   - Every bridge hint is Ukrainian, because `DEFAULT_LANG=uk` and `tr()` picks `MSG_UK`. That is the result of `rig-i18n-73-the-bridge-speaks-to-the-model-in-ukrainian`, which routed the hints through the language setting rather than fixing their language.
   - Several hard-code a gender: "Ти заявила", "Ти написав", "де стала".
   - For gpt-oss-20b and nemotron, an instruction in a second language next to English rules is one more thing to reconcile.
   - Model-facing text should be English. Only the room's notes follow `DEFAULT_LANG` (W3).
3. **The goal piles up.**
   - `take_reviews` (`bridge.py:5291-5320`) sets `objective = previous objective + "---" + fix text` and re-sets it as the canvas goal.
   - For panel rooms the previous objective was empty: `review-server` never writes the brief into the record. So every fix-round record starts with `---`. That holds for 54 of 54; only 4 even contain the task id.
   - Each round re-sends every earlier round's demands, fixed or not. The median is 4 blocks, p90 7, max 8, up to 22,821 chars.
   - `poster-gen-01` heir `d994f9b3` carries the same hygiene block four times, each ordering `git rm` on `PLAN.md` and two scratch files.
   - `unclosed_items_note` and the hand-over text are built on the same field.
4. **Same-cycle conflicts.**
   - On a `finished` poll, `nudge_announced` runs first (`bridge.py:10218-10222`), then the cascade at `:10288-10341`.
   - `inject()` has a 120 s cooldown, which stops two `inject` calls. But the loop advice and the commit guard use `send_message` directly (`:3529`, `:3558`, `:3639`, `:3651`), `silent_finish` uses `ask_agent`, and review fixes use `set_goal`. None of these see the cooldown.
   - `push_unfinished`'s result is not assigned to `acted` (`:10306`), so a second instruction can follow it in the same cycle. The comment above it says that must not happen.
   - goal-watch, a separate process, sets goals on the same `finished` status.
5. **Interrupts.** A message to a running room makes the agent server write an `InterruptEvent` and pause the room. `room.inject` re-runs it (`room.py:124`), but `send_message` callers do not. Six rooms sat paused for hours after the re-read hint (`room.py:127-129`).

## 3. Where the texts order what the rig forbids, or expect output it does not parse

| text says | the rig does | evidence |
|---|---|---|
| hygiene: "Прибери це з дерева (`git rm` …)" | `deny-git-writes` refuses `rm` | 16 git-write attempts, 12 refusals after a hygiene message (91 rooms) |
| s2: "Поверни тести (`git checkout <база> -- <файл>`)" | refuses `checkout` | `rounds.py:418` |
| conflict brief step 1: `git merge --squash` | refuses `merge` | `conflicts.py:73`; dormant (0 runs) |
| skill rules 38-39, `ladder_save_plan`, `rereading_files`, `dedupe-reads`: write `PLAN.md`/`PLAN-*.md` | hygiene: a new root file outside `HYGIENE_ROOT_CONFIG_ALLOW` is junk (`bridge.py:5509`, `hygiene.py:209-219`) | 12 fix messages flagged a root `PLAN*.md` |
| `deny-git-writes` refusal: "… and stop there" | the room is expected to keep working | wording, `deny-git-writes.py:125` |
| `loop_body_bad_args`: `run_tests` takes only `app` and `filter` | without `worktree` the run measures the shared checkout and is not counted | `i18n.py:165-169` against skill rule 16, `git.py:685` |
| `stale_build`, `missing_tests`: `serverkit_run_*` | the tool is `run_*` in single-MCP rooms | skill rule 15 |
| `ladder_save_plan`: "duplicate in task_tracker" | worker profiles have no `task_tracker` | `worker-tool-profiles.json` |
| `ladder_to_code`, `loop_tail`, `00-defaults`: ask and wait | panel rooms have no ask tool; the brief says nobody answers | 5 of 6 rooms ended the turn right after `ladder_to_code` |
| DONE WHEN: "`php artisan test tests/…` passes. Run it yourself" | the sandbox has no `php` (skill rule 5) | 41 `php: not found` observations; the room must call `run_tests(app, filter, worktree)` |
| DONE WHEN: "`npx vitest run <spec> && npm run typecheck`" | `lib` ServerKit tools lack `run_unit_spec`; skill rule 17 does not list `typecheck` | every split pie-js stage (`pie-js-24-s15-s1..s4`) |
| reviewer brief: findings outside the diff "are discarded" | kept when nothing else is left (`reviewer.py:957-959`) | since `1191b2a` (archive: «fix: a review whose findings all point at unchanged lines does not…») |
| reviewer brief: `blocker\|major \| file:line \| …` | `parse_findings` splits on `\|`: a literal copy gives `where="major"` | `findings.py:180-190` |
| static reviewer: severities `minor`/`nit`, `where` "file or file:line" | dropped by `anchors.filter_findings` | `anchors.py:86-96` |
| `REVIEW_TOOL_SPEC.where`: "file:line, or the file alone" | a bare file is always unanchored | `anchors.is_anchored` |
| outcome tool: `acceptance_quote` "the run that meets the acceptance" | no code checks the quote; `done` is judged on the recorded run | `reject_done_over_bad_run` |
| worker brief: "Note anything else in the task file; do not edit it" | the task file is where STEPS put notes | wording |
| reviewer: "`view` with `view_range`" (skill rule 8, `big-read-guard`) | reviewer has no `file_editor` | `TOOL_PROFILES["review"]` |

## Rewrites

Every text below is short, imperative, and one fact per line. `{…}` is filled by the code.

### R1. Worker brief (W2): the FILES and DONE WHEN lines

```
FILES you may change: {files}. Need another file? Write its path and why under `## Out of scope` in the task file. Do not edit it.
DONE WHEN: {check_calls} is green.
  Run it yourself with these exact calls before you finish.
  The rig runs the same calls after you stop. Nothing else counts as done.
```

`{check_calls}` is `checkplan.plan_check(check)` rendered as tool calls, with `app` and `worktree` filled in. For example:
```
run_unit_spec(app="pie-js", spec="packages/core/src/__tests__/assets.test.ts", worktree="0877cd56")
run_npm_script(app="pie-js", script="typecheck", worktree="0877cd56")
```

With no `check:` (an acceptance line only):
```
DONE WHEN: this is true: "{acceptance}".
  Show it with one ServerKit run and quote that run in acceptance_quote.
```

### R2. Workspace skill (W1), changed rules only

```
17. `run_npm_script(app, script, worktree, timeout)`: `script` is one of {NPM_SCRIPTS from checkplan}. `timeout` is 60 to 1800 seconds.
18b. `run_unit_spec(app, spec, worktree, timeout)` runs one vitest spec on the application host.
28. (deleted: the rig splits large tasks before dispatch.)
38. Keep your plan in `docs/plans/PLAN-{task}.md`. Never create files at the project root.
39. Plan marks: `- [ ]` open; `- [x]` done; `- [-]` dropped, with one line why; `- [@]` needs a person, saying what.
46. Call `submit_task_outcome_v1` once, as your last action.
47. (deleted: the brief's LANGUAGE line is the only language rule.)
```

### R3. Worker suffix (W4)

```
## Operator rules
`01-workspace` comes from the operator of this machine, not from a repository. It binds like this message.
```

The language paragraph moves out. W3 (`LANGUAGE: notes in uk …`) stays in the brief.

### R4. Outcome tool (W5), as `submit_task_outcome_v2`

```
description: Call once, as your last action, also when you did not finish. Only these fields are read.
state:
  done - every DONE WHEN call is green on your last run.
  partial - some work is in the tree, DONE WHEN is not green.
  blocked - you cannot go on: a missing tool, a refused command, a broken environment, or two different attempts failed.
  wrong-task - the task file is missing or asks for something else.
acceptance_quote: for done, paste the last DONE WHEN result line. Otherwise leave it empty.
notes: one or two sentences: what changed, what is left.
```

Add one line to the description: "`done` over a red or unmeasured run is refused and counts as a failed round."

### R5. Reviewer brief (V1)

```
You review branch {branch} of {projects} before it merges into {base}. You change nothing.
1. Run `git branch --show-current`. It must print {branch}. If not: submit_review_v1 state=diagnosis, summary = that line. Stop.
2. The rig ran the check: {test}.
3. DONE means: {check or acceptance}.
4. Read `git diff {base}...{branch}`. Read only the files it touches. Use `sed -n 'A,Bp' FILE` for files over 400 lines.
5. Answer one question: does the diff do DONE, and break nothing else?
A finding is a defect: wrong behaviour, a broken caller, a missing test for new behaviour, a red check.
Each finding has severity blocker or major, where = file:line, and what = what is wrong -> the exact fix.
Name a line inside the diff when you can. For a caller the diff should have changed, name that caller's file:line.
Style, naming and "could be better" are not findings.
At most 5 findings. None is a valid result.
Finish with one submit_review_v1 call: state ok | changes | diagnosis, a one-sentence summary, the findings.
```

`reviewer_scope_note`/`reviewer_duty_note` become one English line, added only when the diff touches `PROJECT-BRIEF.md`:
```
The diff changes PROJECT-BRIEF.md: open the files three of its claims name. A claim the files do not confirm is a major finding.
```

`verdict_as_text`:
```
Your verdict was text. The pipeline reads only the tool. Call submit_review_v1 once with the same verdict.
```

### R6. Static reviewer system prompt (V6)

```
You review one branch. You have no tools. Everything is in this message: the task, its check result, the diff, the touched files.
Judge only against the task's DONE line.
Answer one JSON object and nothing else:
{"verdict": "ok"|"changes"|"diagnosis", "findings": [{"severity": "blocker"|"major", "where": "path:line", "what": "what is wrong -> the exact fix"}], "need_more": ["path"]}
A finding is a defect, not style.
At most 5 findings. `where` names a line in the diff, or the line of a caller the diff should have changed.
`diagnosis`: the diff and the task describe different things.
`need_more`: only paths you must see to decide. Otherwise omit it.
```

### R7. Arbiter (A1)

```
You settle review findings that came back after the author said they were fixed.
For each finding id below, read the current diff and decide.
upheld=true: the defect is still in the diff now.
upheld=false: it is fixed, or it was never a defect.
Answer one JSON object and nothing else: {"rulings": [{"id": "F1", "upheld": true, "why": "one sentence with file:line"}]}
```

The prompt lists findings as `F1 [major] path:line - what`. `apply_arbiter_rulings` matches by `id` only.

### R8. Splitter (S1), lines added to `SYSTEM`

```
Each `steps` line is one edit or one ServerKit run. 1-6 steps.
Never write steps that commit, push, install packages, or run php or composer in a terminal: the rig does those.
`check` uses only runners the stage room has: {runners for the project's worker profile}.
```

### R9. Fix-round message (replaces `review_changes_requested` + header + `fix_instruction` + `order_instruction`, and the hygiene and s2 texts)

The goal is replaced each round, never appended:
```
TASK {task}: {title}. Task file: {taskfile}.
DONE WHEN: {check_calls or acceptance}.
Round {n} of {max}. Fix these, nothing else:
1. {severity} {where} - {what}
2. ...
Then run DONE WHEN, then call submit_task_outcome_v1.
```

For hygiene, each finding line is one of:
```
{path}: new file at the project root. Delete it with `rm {path}`; move notes to docs/plans/.
{path}: generated or ignored file. Delete it with `rm {path}`.
{path}: test deleted. Restore it: `git show {base}:{path} > {path}`.
```

The `done` refusal:
```
Your `done` was refused: {problem}. Make DONE WHEN green, or call submit_task_outcome_v1 with state=partial.
```

### R10. Clean-round note (N2)

The head and tail are kept, and the task section changes:
```
## Task
TASK {task}: {title}. Task file: {taskfile}.
DONE WHEN: {check_calls or acceptance}.
FILES: {files}
```

`build_prompt` gets the same three lines as `TASK:`, not `objective`.

### R11. Hints (English, model-facing; the person-facing chat notices stay in `DEFAULT_LANG`)

```
loop_body_bad_args: The tool refused your arguments. Pass only the fields in its schema. For ServerKit runs always pass `app` and `worktree="{key}"`.
loop_body_no_command: There is no php, composer or artisan in this sandbox. Use run_tests(app, filter, worktree) or run_php(app, script).
loop_body_empty: The result is empty every time. What you search for is not here. Search another directory or name.
loop_body_same_output: Same result as before. Do not repeat the command. Use it, or take another route.
loop_tail: In one sentence: what you looked for and what you found. Then take a different next step. No way forward: call submit_task_outcome_v1 with state=blocked.
batch_hint: {lone} of your last {n} terminal calls read one file each. Each call resends the whole conversation. Read files under 400 lines together: `for f in a b c; do echo "=== $f"; cat "$f"; done`.
stale_build: The front end is not rebuilt: {newest} is newer than the build. Run run_npm_script(app="{app}", script="build", worktree="{key}").
missing_tests: You changed {n} code files and ran no tests. Run run_tests(app="{app}", worktree="{key}"). Quote passed and failed counts.
rereading_files: You opened these files {n} times: {list}. Write what you learned into docs/plans/PLAN-{task}.md. Then open only line ranges: `rg -n <symbol> <file>`, then `view_range`.
no_tool_call_stopped: You described an action but called no tool. The turn ended. Call the tool now.
reply_cut_off: Your reply was cut off mid-word by the provider. Continue: action first, explanation after.
continue_where_stopped_full: Continue the task. Do not redo finished work. Check DONE WHEN, then call submit_task_outcome_v1.
silent_finish: You stopped without an outcome. Call submit_task_outcome_v1 once.
```

Delete for panel rooms: `ladder_to_code`, `ladder_save_plan`, `ladder_to_review`, `project_notes`. Delete `outbox_hint` everywhere except Telegram chat rooms.

### R12. Hook refusal texts

`deny-git-writes.reason_git`:
```
Refused: `{cmd}` writes git. The rig commits your files when the room ends.
To undo a file: `git show {base}:path > path`, or `rm path` for a new file.
Keep working.
```

`big-read-guard` last sentence (no outline):
```
Find the place with `rg -n <symbol> {path}`, then read that range with `view_range` or `sed -n 'A,Bp'`.
```

`dedupe-reads`: replace "`PLAN-*.md`" with "`docs/plans/PLAN-<task>.md`".

## Task files

| letter | file in `docs/TASKS/proposed/` | severity |
|---|---|---|
| A | `rig-prompts-2026-10-04-fix-texts-order-git-writes-the-hook-refuses` | major |
| B | `rig-prompts-2026-10-04-a-fix-round-forgets-the-task-and-restates-old-fixes` | major |
| C | `rig-prompts-2026-10-04-bridge-made-rooms-skip-the-worker-and-reviewer-profiles` | major |
| D | `rig-prompts-2026-10-04-done-when-names-a-check-the-room-cannot-run` | major |
| E | `rig-prompts-2026-10-04-injected-hints-contradict-the-brief` | major |
| F | `rig-prompts-2026-10-04-review-prompts-disagree-on-what-a-finding-is` | moderate |
| G | `rig-prompts-2026-10-04-the-worker-texts-keep-five-loose-rules` | minor |

These open tasks are referenced, not duplicated:
- `rig-bridge-2026-10-03-the-reviewer-is-the-authors-model`: its s3 is still open.
- `rig-panel-2026-09-22-a-panel-asked-reviewer-inherits-a-writers-toolset` and `rig-canvas-2026-09-22-a-skill-triggers-on-the-rigs-own-boilerplate`: closed by C.
- `rig-canvas-2026-10-04-the-memory-index-tells-every-room-a-false-serverkit-fact`.
- `rig-core-2026-09-30-user-facing-text-is-hardcoded-ukrainian`.
- `rig-canvas-2026-09-29-a-room-resends-sixteen-million-tokens-per-fix-round`.
- `rig-bridge-2026-10-04-a-scout-plans-the-task-before-anyone-writes-code`.

## What I would do, in order

1. **Task A** (forbidden orders and the plan path) and **task B** (the fix round forgets the task). Both are small, and they are the cheapest explanation for part of the 6% recovery rate. A weak model that gets four stacked, partly forbidden demands with no task in them cannot converge.
2. **Task D** (DONE WHEN is a call the room can make). It is the "one definition of done" the 10-03 review asked for, now that `check:` exists.
3. **Task C** (bridge-made rooms get a role profile). It removes the reviewer's worker rules and about 25k chars of keyword skills per review.
4. **Task E** (hints) and **task F** (review prompts). Then **task G** (small worker-text fixes).

Measure on the rooms after each: git-write refusals per room, `php: not found` per room, fix-round objective length, rejection→ok rate (baseline 5 of 81), and tool-not-found errors.
