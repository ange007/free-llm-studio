# Why the review never approves (13 rooms, 2 reviewer rooms)

Read-only triage, 2026-10-04. Sources: panel `/api/dash/rooms` and `/api/dash/task-page`, the goal records in
`/data/run-snapshots/*.goal.json` on LXC 109, the canvas events of every room, `docker logs oh-telegram`, and
`git` inside `agent-canvas`. Nothing was changed on any host. Limits: the bridge log on LXC 109 starts at
2026-10-03 21:58, so earlier fix-round decisions are read from the goal records, not from log lines. The gateway
(LXC 104) logs were not read; call counts are the panel's own.

## The headline

The message «рев'ю просило правки (кіл: N) і схвалення не давало» is built from two facts only: `review_ok` is
false and `review_rounds > 0` (`rigcore/merge/policy.py:322-329`). It says nothing about whether a fix round ran.
Of the 13 task rooms, **8 never received a single review-driven fix round**. The `AUTO_FIX_ROUNDS_MAX=2` limit
stopped nobody: the review loop was blocked, starved or misled before it got to the limit. Only 5 rooms had a
fix round on record (`fix_goals` or `fix_rounds_history`): 92ef9061, 000fce89, 195f6664, c262813d, 262ab040.

The stop reason is different in almost every room, but five causes repeat. Four of them are rig bugs.

## Failure modes, ranked by rooms hit (rooms overlap)

| # | Mode | Rooms | Fault |
|---|------|------:|-------|
| 1 | No fix round ever delivered (lane switch failed, tree retired, project busy, budget already spent) | 8 | rig |
| 2 | The reviewer or the hygiene gate diffed `base-tip..branch` (two-dot) on a base that had moved on, so «reverts merged work», «deletes N files», «junk file added» are phantom | 7 (3 dominated by it) | rig |
| 3 | One counter `auto_fix_rounds` is spent by hygiene, regression-reset, build-fix and review rounds alike, and feeds the lane ladder | 6 had a counter > 0 with no review fix goal; 2 reached 2/2 | rig |
| 4 | Broken or missing worktree under a live room (own `git init`, dangling `.git` pointer, empty dir) | 4 | rig |
| 5 | Author model could not produce a correct change (orphaned code, wrong imports, async bug, task too large) | 5 | model / task |
| 6 | Reviewer unstable: three different reviewers in three rounds with disjoint findings; a lower-rated reviewer; empty replies | 3 parents + 2 stuck reviewer rooms | model, plus rig (watchdog) |
| 7 | Round-regression check reset a fix round for editing the room's own task file | 2 (c262813d, 92ef9061 partly) | rig |
| A | Call burn amplifier: condense, re-read, hook refusal, condense | 6 rooms with 26-122 hook refusals each | rig + model |

## Per-room table

Columns: what the reviewer asked (B = blocker, M = major; anchored = the `where` names a path:line; anchors were
all present on file:line unless said), whether a fix round ran, review head vs fix, why it stopped, fault.

| Room (task) | Review ask | Fix round? | Next review saw the fix? | Why it stopped | Fault |
|---|---|---|---|---|---|
| 030c6e08 poster-gen-01 (3 rounds, 2245 calls) | R1 (lane `review`): 1B 4M 1m (display_errors, debug error_log, draft file, task-file claim; 2 unanchored). R2 (`review-static`): 1M `Utils.php:275`. R3 (`lead` = kimi-k3): 2M, one of which is «validate red: REFUSED demo/ajax.php: no such file in the tree 030c6e08» | No `fix_goals`; `auto_fix_rounds`=1 came from hygiene. Rooms 030c6e08, f7e20eed, d994f9b3, 51a2492b all worked the same task | No. `review_head` = `prereview_head` = 547c578 and the branch head never moved after 2026-10-03 22:47 although the rooms kept editing for 7+ h; edits stayed in dirty trees (030c6e08's tree is a fresh `git init`, branch `master`, no commits, 5 dirty files) | Three reviewers, three disjoint finding sets (none repeated), then work that cannot be committed | rig (tree), model (reviewer variance) |
| 6f0a390a pie-js-24-s15 (2 rounds, 1781 calls) | R1: 3B 1M (`doc` free var, wrong exports, **«reverts merged pie-js-04»**, addImage missing). R2: 3B 1M (same exports/async/addImage, `workspace:*` breaks `npm ci`) | No `fix_goals`. `auto_fix_rounds`=1 = lint/hygiene | Yes, head moved (d7e6f46), but the same 3 blockers came back. A third reviewer room f2f056fd is stuck and `review_cid` still points at 652d8616 | Task too large; the rig already split it into s1-s4 (s1 4fa9bb5f is `stuck`) | model/task; phantom finding #2 is rig |
| 0877cd56 pie-js-13 (1182 calls) | R1 (`strong`): 3B 2M: 242 orphaned lines in `export.ts:245`, TS2322 at `export.ts:44`, no vector geometry, probe test leftover | **No**: `правки: 0877cd56: раунд не пішов (switch_failed, рівень strong)` 22:23:28. The hygiene note (PROJECT-MAP.md) had already spent round 1, so the ladder asked for `strong` and the switch did not take | n/a | Room later called `submit_task_outcome done` having kept the raster-only behaviour. Branch left broken (preview build failed `export.ts(402,1) '}' expected`) | rig (switch kills the round), model (openrouter/free author) |
| 4e0d1e92 pie-js-13 (heir, flash) | R1: 1B (TS2322 real) 2M (**both phantom**: «deletes pie-js-12-s1 work», «reverts pie-js-04») | No (stale sweep: «проект(и) components/pie-js уже зайняті іншою кімнатою» 07:31) | n/a | Heir finished via `finish` with a message to the outbox instead of a change | rig (two-dot), model |
| 262ab040 pie-js-13 (heir, kimi-k3) | R1 = same 3 findings; R2: 1B (TS2322) 3M (2 phantom, 1 real: no loader test) | One recorded (`fix_rounds_history` round 1, lane `code`) | **No**: round 2 judged head 528f215, identical to the heir predecessor's round-1 head, so the fix produced no commit. The «same head twice» guard did not trip because the history is carried over by the heir | 289 actions, 6 «repeated same action» nudges (`history.ts` reread 5 times) | rig (phantoms), model |
| 92ef9061 pf-03 (970 calls) | R1: 1B (`#[Test]` not imported so PHPUnit sees no tests) 2M (committed `testing.sqlite`; hash compare) ; 2 minor and 2 unanchored dropped | Yes: hygiene round 23:50 (testing.sqlite), review round 1 at 02:49 (`Round 1 of 2`); `auto_fix_rounds`=2 | `round_regression_check` reset the branch: «files outside the task (3): phpunit.xml, routes/web.php, src/Auth/Models/User.php»; autofix then reverted again (`phpunit.xml`, a contract test) | Paused at `audit_hold`; budget 2/2 spent on hygiene + one review round | rig (budget share, regression scope), model (nemotron) |
| 000fce89 prod-47-s1 (133 calls) | R1+R2 (same): 1M, test named `test_manual_mode_includes_approval_hours_estimate` missing | Yes (plan lane, round 1) | Not evaluable: the room's tree has no checkout (`tests/` does not exist). 29 goal-audit redrives in ~80 s, each answered `blocked` | `blocked`: first npm peer-dep conflict, then a worktree directory with no repository | rig (tree), env |
| 195f6664 prod-47-s2 (running) | R1 by `gemini-3.8-flash` («lower-rated reviewer», author kimi-k3 after `review-static` read-timed-out at 150 s): 1B, the key is not in the SPA message store `resources/js/src/libs/i18n/locales/{en,uk}.json` | Yes, round 1/2 started 06:45 | Pending | Running; 11 audit redrives | in progress |
| c262813d prod-47-no-checkout (999 calls, `stuck`) | R1 (kimi-k3): 1B, `$t('...manual_approval_info')` key missing in `resources/lang/{en,uk}/panel.php` | Yes: round 1 at 01:09, round 2 at 03:59. R1 was **reset by the rig** (`files outside the task (1): docs/TASKS/vicus-prod-47-no-checkout.md`, round 1 «worse than round 0») | No second review ever ran | 450 actions, 233 `view` calls, 32 hook refusals, 17 condensations, 11 rate-limit errors, wandering through `libs/php-foundation` at the end. 2/2 used. The finding itself pointed at `panel.php`, while 195f6664 shows the SPA reads `locales/*.json`: likely a misdirected finding | rig (reset), model (reviewer + author) |
| 50ab0d53 vicus-e2e-60 | R1 `review-static`: 1B (task text weakened; reasonable), 1M (seeder removal, phantom), 1m `.gitignore` | No (hygiene note only: 13 junk test-results files) | n/a | Paused; outcome `done` claimed from historical runs, environment down | model/task |
| d26bb8f8 vicus-e2e-60 (heir) | R1: **5 blockers, all phantom** (deletes 6 of 7 settings tabs, SSR, TariffOrdersSeeder, i18n barrel); 11 unanchored dropped | No review fix; it got the hygiene text and did 23 actions, head unchanged (408fba3) | n/a | Reviewer room 771df0f5 then never landed a verdict | rig (two-dot, reviewer room) |
| a8d917b9 pie-js-25 | R1 (`strong`): 2B (examples bundles replaced by `// dummy`), 2M, **PROJECT-MAP.md deleted: restore it** | **No**: `правки: a8d917b9: раунд не пішов (switch_failed, рівень strong)` 00:17:33 | n/a | The hygiene gate had earlier told the room to remove PROJECT-MAP.md; it did, and the reviewer then demanded it back. Contradictory automated asks | rig (two-dot, switch) |
| f63860d6 foundation-test-13 | R1: 1M («record test run evidence» in the task file) 1m | No: the sweep skips it forever, `правки: f63860d6: власне дерево кімнати - '.git' не файл або rev-parse не відповів - пропускаю` (4 times) | n/a | Room finished and its tree was retired; the only route for a fix is the sweep, which refuses a missing tree | rig |
| reviewer f2f056fd (for 6f0a390a) | n/a | n/a | n/a | kimi-k3 returned empty messages 3 times (`Your last response did not include a function call`), canvas status `stuck`, 0 calls, 4+ h | model + rig (watchdog) |
| reviewer 771df0f5 (for d26bb8f8) | n/a | n/a | n/a | Same; also its title is a message body | model + rig |

## Root causes with file:line

### 1. Two-dot diffs on a moved base (rig bug, 7 rooms)
Every review-side diff is `git diff "$BASE".."$branch"`, a tree-to-tree comparison, so everything the base gained
since the fork reads as a deletion by the branch:
`rigcore/review/static.py:92,110,236,238`, `rigcore/gate/hygiene.py:120,122,129`, `rigcore/gate/rounds.py:190`,
`rigcore/merge/policy.py:578`, `rigcore/git.py:1019,1030`. The agent reviewer's own brief is correct (three-dot,
`review/brief.py:35`), so the same branch is judged on two different diffs.
Measured in `agent-canvas` now (base `future` for pie-js, `master` for vicus):

| branch | base commits not in branch | files two-dot | files three-dot |
|---|---:|---:|---:|
| pie-js-13 (0877cd56) | 14 | 28 | 6 |
| pie-js-24-s15 (6f0a390a) | 15 | 33 | 11 |
| pie-js-25 (dc8598cc / a8d917b9) | 15 | 31 | 8 |
| vicus-e2e-60 (00bb4905) | 11 | 120 | 24 |

The vicus prod-47 branches have 0 commits of drift and are clean in both views, so the phantom class is specific
to branches cut early and reviewed late. `round_snapshots[0].files` of the pie-js rooms lists
`docs/TASKS/done/pie-js-12-s1-history-serialize.md` and `docs/TASKS/pie-js-04-pie-path-event.md`, which the rooms
never touched. Findings quoted as phantom: 4e0d1e92 and 262ab040 («diff deletes the merged pie-js-12-s1 work»,
«reverts the merged pie-js-04 work»), 6f0a390a R1, d26bb8f8 (5 of 5), 50ab0d53 (seeder).

### 2. The fix round dies when a lane switch does not take (rig bug)
`reviewer.py:845-853`: `rotate_worker` returns `switch_failed` and `auto_fix_round` returns False, so the card is
shown and no fix is sent. `lanes.py:388-435` computes `failed = rounds + 1` from the shared counter, so one
hygiene round makes the very first review fix a «second failure» and demands a lane change to `strong`. The
switch then fails (`switch_llm ... не приліпилось`; lane `review`/`strong` absent from the router for an hour,
«lane wait: ... відсутній у роутері»). Log: `22:23:28 правки: 0877cd56: раунд не пішов (switch_failed, рівень strong)`,
`00:17:33 правки: a8d917b9: ...` identical. The safe behaviour is to stay on the current lane.

### 3. One budget counter for four different things (rig bug)
`auto_fix_rounds` is incremented by hygiene (`gate/hygiene.py:341-347`), pre-review blockers
(`gate/rounds.py:437-441`), regression reset (`gate/rounds.py:367-369`), refused `done`
(`review/reviewer.py:494-497`), build-fix (`oh-telegram/bridge.py:5073`) and the review fix itself
(`reviewer.py:844,863`). Six rooms had the counter at 1 with no review fix; 92ef9061 and c262813d hit 2/2 with
one review round each. The two review rounds the loop was designed for never happen.

### 4. The regression check punishes what the rig asked for (rig bug)
`gate/rounds.py:131-136` calls any changed file «outside the task» unless the task names it. The room is told to
write evidence into its task file and plan file (`docs/TASKS/<task>.md`, `docs/plans/PLAN-<task>.md`), and the
brief says to put out-of-scope files under `## Out of scope` in the task file. c262813d: round 1 was reset to
d14ad0c for editing `docs/TASKS/vicus-prod-47-no-checkout.md`; the room lost its work and round 2 was sent with
«round 1 was worse than round 0». The note says «Round 2 of 2», so the budget was gone by 03:59.

### 5. Broken worktree under a live room, and nothing checks it before a goal is pushed (rig bug)
In `agent-canvas`: 030c6e08's tree has its own `.git` directory (master, no commits, 5 dirty files); 262ab040's
`.git` file points to `/mnt/mega/components/pie-js/.git/worktrees/pie-js3` which the canvas cannot open (`not a git
repository`); 000fce89 and d26bb8f8 have a directory with no repository at all; `git worktree list` marks the
poster-gen trees `prunable`. Effects: validate says `REFUSED demo/ajax.php: no such file in the tree 030c6e08` and
the reviewer counts it as a major (round 3); no commit can reach the branch (poster-gen head frozen at 547c578 for
7+ h across four heir rooms); 000fce89 answered `blocked` 29 times in 80 s to goal-audit redrives. The stale-changes
sweep treats an unhealthy tree as «skip» (`review/sweeps.py:122-125`) instead of repairing it, so f63860d6 can never
be fixed.

### 6. The reviewer watchdog ignores `stuck` (rig bug)
`review/reviewer.py:1306`: `if status not in ("error", "idle"): ... continue`. Both reviewer rooms are
`execution_status: stuck` (canvas, after three empty replies), `reviewer_stuck_since` is empty, `verdict_taken` is
unset, so they are never retried, retired or unlinked; the parent's `review_cid` stays set and refuses a new
reviewer. They have been stuck since 22:40 and 23:47 and burn 0 calls, so the cost is the lock, not money.
Kimi-k3 as reviewer returning empty replies is the model half; `verdict_nudge_once` (`reviewer.py:634-651`) asks
once and then nothing falls back to another lane.

### 7. Junk reviewer title (rig bug, cosmetic)
`goal-watch.py:717-718` passes `row.get("title") or title` where `title` is the canvas conversation title, which
the canvas derives from the first user message. For the heir d26bb8f8 that message is the fix block
(`records.py:739` `FIX_BLOCK_MARKS`: «Рев'ю подивилось цю гілку»). `reviewer.py:376` then uses it as
`"рев'ю: %s" % title`. Use the task name.

### 8. Reviewer variance (model, not fixable in code)
030c6e08: `review_models = [review, review-static, lead]`, three lanes, three disjoint finding sets
(R1 6 findings, R2 1, R3 2); no finding was repeated or confirmed fixed. 195f6664's reviewer was `gemini-3.8-flash`
rated lower than the author kimi-k3 after the static pass timed out (`рев'ю-статик: ... Read timed out (read
timeout=150)`). The arbiter only runs on repeated findings (`reviewer.py:1031-1035`), so disjoint sets never meet it.

### 9. Call-burn loop (999 / 1781 / 2245)
It is a cycle, not a bug in one place: context compaction (17-30 condensations per room) drops file contents,
the agent re-reads, `canvas-workspace/dedupe-reads.py` refuses the third unchanged read (122 refusals in
6f0a390a, 76 in 0877cd56, 35 in 030c6e08; each refusal is a model call), the agent reads a range instead, then
condenses again. Add rate-limit retries (up to 18 `LLMRateLimitError` in one room), goal-audit redrives (29 in
000fce89, 11 in 195f6664) and nudges. c262813d: 450 actions, 233 of them `file_editor view`. The hook counts reads
across condensations, which is the reverse of what a condensation implies. There is no convergence because the
fix that would end the loop (a committed change and a re-review) is blocked by causes 2-5.

## Answers to the suspects

- Reviewer flags outside the task scope: yes, but mostly because of cause 1 (it sees other tasks' merges as the
  branch's own deletions). 4e0d1e92, 262ab040, d26bb8f8, 6f0a390a R1, 50ab0d53.
- Fix round given findings without code context: not the case. `review_fix_note` (`reviewer.py:795-822`) and
  `fix_round_goal` carry task block, numbered items and file:line; all fix messages seen include them. The weak
  spot is a wrong finding (c262813d), not a missing one.
- Reviewer model changes between rounds: yes, 030c6e08 (three lanes), 195f6664, f2f056fd. Author models also
  change (`model_switches`, heirs); 4e0d1e92 on flash, 262ab040 on kimi-k3.
- Recheck not using the new commit: 262ab040 re-reviewed head 528f215 (no new commit); 030c6e08 never got a new
  head. Where the head moved (6f0a390a) the review did see it.
- 999 / 2245 calls: section 9.
- Stuck reviewers and junk title: sections 6 and 7.

## Fixes, ranked by merges unlocked per effort

| Rank | Fix | Effort | Rooms it frees | Type |
|---:|---|---|---|---|
| 1 | Use `$BASE...branch` (or `merge-base`) in the 9 diff sites; optionally rebase the branch before the first review | S | 7 (pie-js-13 x3, 6f0a390a, a8d917b9, d26bb8f8, 50ab0d53) | rig bug |
| 2 | `switch_failed` falls back to `stay` and the round goes; `failed` counts review fix rounds only | S | 0877cd56, a8d917b9 | rig bug |
| 3 | Split the counter: `hygiene_rounds`, `regression_rounds`, `review_fix_rounds`; the cap and the ladder read the last | M | 6 (0877cd56, a8d917b9, 50ab0d53, d26bb8f8, 030c6e08, 6f0a390a), plus 92ef9061 and c262813d | rig bug |
| 4 | Worktree health check before delivering a fix or pushing a goal; repair (`ensure_task_tree`) instead of skip; stop redrives while the tree is missing | M | 030c6e08, 000fce89, f63860d6, 262ab040 | rig bug |
| 5 | Exempt the room's own task and plan file from «outside the task»; do not reset for doc-only changes | S | c262813d, 92ef9061 | rig bug |
| 6 | Watchdog: treat `stuck` like `error`; fall back to the next review lane after one empty reply | S | 2 reviewer rooms, 2 parents | rig bug |
| 7 | Reviewer title from the task name | XS | cosmetic | rig bug |
| 8 | `merge_why` should say what really happened (no fix ran; fix pending; reset) | S | clarity | rig bug |
| 9 | Reset the dedupe-reads counter on a Condensation event | S | calls only | rig bug (amplifier) |
| - | Reviewer finding quality (c262813d wrong store), author quality on pie-js-13/24, task sizing | n/a | 0877cd56, 6f0a390a, 92ef9061, 030c6e08 | model / task |

Fixes 1, 2, 5 and 6 are each a few lines and together cover 10 of the 13 rooms in at least one of their stops.
They will not make every one of them merge: 0877cd56, 6f0a390a, 92ef9061 and 030c6e08 also need a better author.

## Task files
`docs/TASKS/proposed/rig-review-2026-10-04-*.md`: two-dot diffs, failed switch cancels the fix, shared budget,
broken worktree, regression scope, watchdog `stuck`, reviewer title, `merge_why`, dedupe-reads reset.
