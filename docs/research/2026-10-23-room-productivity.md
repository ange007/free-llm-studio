# Продуктивність кімнат, 2026-10-23 (43 робочі кімнати, 2026-10-18 → 2026-10-23)

## Коротко (українською)

**Що виміряно.** 43 робочі кімнати за 5 днів, 9 486 дій, 267 млн токенів запиту. Злито 13 (30%), на них пішло 54 млн токенів (20%).
Куди йдуть кроки: **читання 44%, пошук 23%, тести 12%, git 7%, правки лише 7%**. Перша правка - медіана на 38-й дії; 31 кімната з 43 не
зробила жодної правки за перші 20 дій. Кімнати, що злилися, і ті, що ні, поводяться однаково (читання 40% проти 45%) - різниця в розмірі:
злиті мали в середньому 146 дій, незлиті 253.

**Головні причини.**
1. **Довгі кімнати не зливаються, але з'їдають майже все.** 23 кімнати понад 200 дій: злито 3, 217 млн токенів (81%). 20 кімнат до 200 дій:
   злито 10, 50 млн. **46% усіх токенів витрачено після 150-ї дії** кімнати. Підказка «зупинись і закінчуй» на 150 кроках не допомагає.
2. **Кімната шукає те, що бриф уже назвав.** 41% пошуків - за ім'ям, яке бриф сам писав у зворотних лапках. `code-index`, що відповідає «де X»
   за 2 с, викликано **0 разів** за 5 днів.
3. **Перечитування.** 41% читань файлів - діапазон, який кімната вже читала, але конденсація викинула з контексту; ще 9,5% - перечитування того,
   що досі в контексті. Конденсація кожні ~22 дії (вікно 45k токенів, префікс ~9k, після стиснення ~24k).
4. Кімната на гілці, де робота вже є, отримує бриф «побудуй усе з нуля», а зауваження рев'ю - в самому кінці (3059ae98: 281 дія, 0 правок).

**Що зроблено (коміти на гілці `room-productivity-2026-10-23`).**
- Бриф отримує блок **WHERE**: рядки, де визначені функції/класи, які названі в плані, кроках і тексті задачі, у дереві самої кімнати
  (`code-index locate`, новий модуль `rigcore.common.codewhere`). Перше повідомлення конденсація не викидає, тож адреси лишаються назавжди.
- `code-index show <ім'я>` - текст одного визначення з номерами рядків (замість вгадування діапазону `sed -n`); правило 7 у `01-workspace` і
  блок WHERE його називають.
- `rig/room-steps` - повторюване вимірювання (запускати щотижня), яке дало числа вище.
- Дві пропозиції в `docs/TASKS/proposed/`: бюджет дій за даними злитих кімнат (кімната без зеленої перевірки після нього віддає етап на
  перерозбиття) і бриф для кімнати на гілці з готовою роботою.

**Очікуваний ефект.** WHERE + show: пошук за названими іменами з 41% до <20% пошуків, частка пошуку з 23% до ~15%, перша правка раніше на ~10
дій, ~5% менше дій на кімнату. Бюджет дій (пропозиція): до ~100 млн токенів за 5 днів (-35..45%) ціною, можливо, одного пізнього злиття з 13.

**Що треба поставити.** `code-index` на CT 109 у `/mnt/mega/.tools/code-index` (rig-ship його не ставить), rigcore (`common/codewhere.py`,
`panel/brief.py`) + перезапуск review-server, скіл `01-workspace.md` у скіли канви. Тести: вузькі зелені, `--affected` - див. нижче.

---

## Method

Read-only. Sources on CT 109: the panel's `/api/dash/rooms` (room rows: task, project, merged, fail code, prompt tokens), the canvas
events of each room (`/root/.openhands-canvas/agent-canvas/conversations/<cid>/events`), the goal records in
`/opt/stacks/oh-telegram/data/run-snapshots`; on LXC 104 the gateway's `LiteLLM_SpendLogs` (per-call prompt and cached tokens, by the
`room` the call's metadata names). Window: task rooms created 2026-10-18 00:00 to 2026-10-23 17:30 UTC with at least 20 actions (43 rooms;
3 reviewer rooms left out).

The numbers come from `rig/room-steps` (committed with this note):

    ssh root@192.168.1.152 "pct exec 109 -- python3 - --since 2026-10-18" < rig/room-steps

An action is classified by its tool and, for `terminal`, by its first verb: `read` (`file_editor view`, `sed -n`, `cat`, `head`, `git
show` ...), `search` (`rg`, `grep`, `find`, `ls`, `code-index` ...), `edit` (any other `file_editor` command, `sed -i`, a heredoc or a
redirect into a source file), `test` (the ServerKit test tools, `validate_code`, a test runner in the terminal), `git`, `think`,
`subagent`, `finish`, `other`. A re-read is a read of a path and line range covered by an earlier read of the same file with no edit of
that file in between; it is *live* when the earlier read's action or observation is not in any condensation's `forgotten_event_ids`,
*dropped* otherwise.

## Numbers

| | all 43 | merged 13 | not merged 30 |
|---|---|---|---|
| actions (mean per room) | 9 486 (221) | 1 903 (146) | 7 583 (253) |
| read / search / test / git / edit | 44.3 / 22.6 / 12.1 / 7.3 / 7.3% | 40.4 / 17.1 / 16.6 / 11.5 / 8.3% | 45.3 / 24.0 / 11.0 / 6.3 / 7.0% |
| first edit, median action | 38 (4 rooms none) | 29 | 40.5 (4 none) |
| re-read of a range still in context | 9.5% of reads | 11.0% | 9.3% |
| re-read of a range a condensation dropped | 40.8% of reads | 34.1% | 42.1% |
| searches for a name the brief named | 41.4% of searches | 29.8% | 43.4% |
| actions per condensation | 21.9 | 22.9 | 21.6 |
| ended at the step limit (300) | 9 | 2 (merged through an heir) | 7 |
| prompt tokens | 267-271M | 53.7M | 217M |

Per project:

| project | rooms | merged | mean actions | read / search / edit | first edit | searches for named names |
|---|---|---|---|---|---|---|
| pie-js | 30 | 12 | 205 | 48.5 / 21.7 / 6.6% | 33 | 45% |
| kontrl | 5 | 1 | 224 | 40.2 / 20.3 / 11.0% | 38 | 75% |
| vue-block-builder | 3 | 0 | 396 | 37.0 / 30.7 / 6.7% | 123 | 3% |
| vue-edit-form-inputs | 5 | 0 | 207 | 32.1 / 21.2 / 8.1% (tests 24%) | 48 | 48% |

**Size, not behaviour, separates merged from not.** Merged rooms took 23, 35, 38, 40, 78, 82, 84, 101, 135, 159, 292, 341 and 495 actions.
Rooms over 200 actions: 23, merged 3 (two of them through a fresh heir), 216.8M tokens - 81% of the window. Rooms of 200 or fewer: 20,
merged 10, 50.4M. 121.8M tokens (46%) were spent after a room's 150th action. The budget nudge at 150 steps ("Stop exploring and wrap up
now") reached ed73b1e6, 433bdfc1, 04b1243c, 47b80640 and 1270df07; each ran on to 300.

**The first 20 actions** are reads and searches: not merged 53% read, 25% search, 2% edit; merged 48% read, 15% search, 5% edit (the
brief's own step 1 is `git status` and `PROJECT-MAP.md`). 31 of 43 rooms made no edit in their first 20 actions.

**How much of its context a room re-reads.** Of 3 490 reads that name a path, 49% covered a range already read in an unchanged file;
four fifths of those came after a condensation had dropped the earlier copy. The heaviest: ed73b1e6 read `tool-panel.ts` 221 times
(1 337 lines then), 3059ae98 97 times, 1270df07 `select-search/index.vue` 83 times. Condensation summaries already carry a `FILES_READ`
section (387 of 435 condensations, median 6 files, 313 with line numbers - `canvas_ui_tool.py` `CONDENSER_DIGEST`); a summary line does not
give the room the exact text it needs to edit, so it reads again.

**Window arithmetic** (spend logs, 37 rooms, 6 882 calls): the first call carries ~9.0k tokens (system prompt, tools, brief), a
condensation brings the prompt back to ~24.2k, it grows ~2.4k a call, the condenser fires at 45k (`max_tokens` 45000 on every room's
agent). Mean prompt 31.1k. Cached share on these calls: 33% of prompt tokens (`usage_object.prompt_tokens_details.cached_tokens`; the
59% in docs/OPERATOR.md was measured 2026-10-13 on a different mix of providers).

**Why rooms end** (the reasons overlap; from the room rows and goal records). Of 43: merged 13; the review asked for changes 10;
review ok but not merged because the only approval came from a weaker reviewer (`weak_approval`) 5; merge `blocked` 4; step limit 9
(7 of them not merged); `LLMServiceUnavailableError` 3; running or paused at the time of reading 5. Per task, inside the window: pie-js-30 s3 took 5 rooms, s4 4 (plus d92c2ac7 before it); pie-js-32 s2-s4 took 8.

**Which tool calls fail.** Model-side: at least 49 malformed calls (`think` 18, mostly called with a `command` field; `terminal` 19,
arguments that do not validate or are not JSON; `file_editor` 7; `validate_code` 4; `run_unit_spec` 1). Hook refusals, each one wasted step: the skill-on-tool hook's first-call refusal 48
(`safe-code-changes`, `serverkit-testing`, `frontend-build`), big-file whole view refused with an outline 45, a repeated whole view
41, `vitest` in the terminal 15, `cd` into another room's or the shared tree 27, reads under `vendor/`/`dist/` 10. None is large; all
together about 2.5% of actions.

**The brief.** Median 3 970 characters (~1k tokens); 9 rooms carried the scout's `## Plan` (started 2026-10-22), up to 11 638
characters. 1031 of the 2 113 searches (all rooms) and 880 of the searches made before the first edit looked for a name the brief had
written in backticks. Terminal commands over the window: `sed -n` 2 144, `head` 2 114, `cat` 1 799, `rg` 1 495, `grep` 1 000, `ls` 911,
`PROJECT-MAP` 83, `code-index` **0** (rule 7 of `01-workspace.md` names it), `outline` 2.

**One brief that contradicts its branch.** 3059ae98 (pie-js-30-s4) continued a branch that already held three commits of earlier rooms; its
brief was the first-attempt brief (plan: create the test, move the loop) with the open review findings appended at the very end. It ran
281 actions, 189 reads, 0 edits, and ended at the step limit. The other room in the window with work on its branch and a fix-shaped brief
(1497414b) also made 0 edits, so the brief is a part of the cause, not all of it.

## What does not help (simulated before building)

Raising the condenser's window (owner's rule: simulate before any context change). Model from the spend logs above: condensations scale
with the cycle length, re-reads of dropped ranges (15% of actions) with the number of condensations, the mean prompt with the window:

| trigger | calls | mean prompt | total prompt tokens | condensations |
|---|---|---|---|---|
| 45k (now) | 6 882 | 31.1k | 214M | 873 |
| 60k | -4.4% | 40.8k | +25% | 589 |
| 80k | -7.4% | 53.6k | +59% | 410 |
| 100k | -9.1% | 66.4k | +94% | 314 |

Two thirds of the prompt tokens are not cached on these routes, so a wider window costs far more than the reads it saves. Not built.
Extending the whole-file re-read refusal (`dedupe-reads.py`) to ranges would touch at most the 9.5% live re-reads (~3% of actions), and
`tests/test_dedupe_reads_ranged_reads_always_pass.py` keeps ranges free on purpose. Not built.

## Changes made

All on branch `room-productivity-2026-10-23`, on top of `installed` 898f01eb (rebased; first measured and tested on 5ea02cff, no shared file changed between the two).

1. **80797a57 - the WHERE block.** `code-index locate <names> --in <task files> --json` (new verb): where each name is defined and the line
   its definition ends on (brace depth for PHP/JS/TS/Vue, indentation for Python), a name defined in the task's FILES answered from
   there only, a name with more than 3 homes reported as ambiguous. `rigcore.common.codewhere` takes the code names a brief writes in
   backticks (plan, steps, assumptions, the task file's body), asks `locate` once on the room's own tree at dispatch (20 s timeout, the
   brief goes out without the block on any failure), keeps a definition in FILES, else the one definition outside test trees, drops a
   lower-case word that is only a field or constant, and renders one line per file under FILES, at most 1 400 characters:

       WHERE (the code index of your tree when you started; do not search for these. `/workspace/.tools/code-index show <name>` prints
       one with its line numbers, `where <name>` finds it again after an edit moved it):
         packages/element/src/pie-editor.ts (3036 lines)
         packages/element/src/pie-editor/tool-panel.ts (1281 lines): renderObject 394-422, renderObjects 429-440, writeObject 540-573, ...
         packages/core/src/objects/registry.ts: toolForObject 169-175
         packages/element/src/pie-editor/shared-values.ts: sharedProps 61-70

   (a dry run on the live pie-js-30-s4 task file; on kontrl-api-41 it resolves `normalize 29-45, canonicalOrRaw 53-56` in
   `WorkTagFormat.php`; cold index of a tree from the host 0.1-8.7 s.) `panel/brief.py` `worker_brief` places it right after FILES. The
   first user message is among the events the condenser keeps (`keep_first` 6), so the locations survive every condensation.
2. **b69c006e - `code-index show <name>`**: the text of one definition with line numbers (`--file` picks one of several homes, `--limit`
   cuts a long one and says the `view_range` of the rest). Rule 7 of `01-workspace.md` (and its template) and the WHERE header name it.
3. **08f2ab7e, 51044824 - `rig/room-steps`**: this measurement, repeatable, with a `with WHERE / without WHERE` split and a count of
   `code-index` calls.

Tests: `tests/test_code_index_locate.py` (spans in TS, PHP, Python, `--in`, ambiguous/missing, `show`), `tests/test_brief_says_where_the_code_is.py`
(names, filtering, failure gives no block, the brief carries the block after FILES and stays byte-stable), `tests/test_room_steps.py`.
Narrow runs on CT 109 green. `rig/slot-test rooms --affected` (338 modules): 8 920 passed, 8 failed, 6 of them in the
baseline; the two new ones (`test_one_place_per_path_2026_10_22` - a `/workspace` literal in `codewhere.py`; `test_rigcore_layers` -
`render` and `_span` already defined in other rigcore modules) are fixed in 708c433a, and those two files with the brief and
code-index tests pass narrowly (41 passed).

Universal by construction: no project, provider or model is named; the names come from the task's own text and the index of the room's
own tree. One owner: "where is X" stays `code-index`'s answer; the brief only asks it.

## Filed

- `docs/TASKS/proposed/rig-dispatch-2026-10-23-a-room-past-the-action-count-merged-rooms-need-hands-its-stage-back.md` (major) - the design
  for the biggest lever, below.
- `docs/TASKS/proposed/rig-panel-2026-10-23-a-room-on-a-branch-that-holds-the-work-is-briefed-to-build-it-again.md` (moderate).
- Related, already proposed and confirmed by these numbers: `rig-dispatch-2026-10-21-a-stage-that-burns-rooms-is-split-again-not-reopened`
  (the action budget hands its stages to that re-split).

### Design: an action budget read from merged rooms

- **Decision and its one owner.** When a task room stops being worth its steps is decided in one place, `supervise/nudges.py`
  `nudge_budget`, which already counts a room's actions and speaks at the `BUDGET_RUNGS`. Today it only talks; the limit that ends a room
  is the canvas's 300 (`TASK_ITERATIONS`).
- **The number is data.** The 90th percentile of the actions merged rooms of the last 14 days needed, between a floor and a ceiling
  (today: 13 merged rooms, p90 about 300 because of three heir-assisted ones; without them 159). `rig/room-steps --json` already yields
  the series; a small publisher writes it where `nudge_budget` reads it, so a change in what merges moves the budget, not a code edit.
- **What happens at the budget.** A room with a green DONE WHEN run on its head is left to finish (it is reporting); one without is
  stopped with a reason the panel shows, and its stage goes to the re-split, never to another room on the same brief.
- **Expected effect.** Up to the 121.8M tokens spent after action 150 in this window (46%), minus what the re-split rooms spend; one
  merge of 13 (9a6c51e2 at 495 actions) came that late without an heir.
- **Risk.** A stage that genuinely needs 300 actions is split instead; the splitter already exists and the owner can raise the percentile.

## Expected effect of what was built

- Searches for a name the brief named: from 41% of searches to under 20% in rooms with WHERE (the block resolved 10 of 16 names on
  pie-js-30-s4, 4 of 10 on kontrl-api-41; names of new code cannot resolve).
- Search share 22.6% → ~15%; first edit 38 → ~28; about 5% fewer actions a room (~500 of 9 486 actions in a comparable window, ~15M
  prompt tokens). vue-block-builder's briefs name almost no code (3% of its searches), so it will gain little until its tasks or plans
  name functions.
- Cost: the block adds up to ~350 tokens to the first message, ~200 typical. It sits in the fixed prefix (cached where the provider
  caches); uncached it is +0.6% of a 31k call, against each avoided action's full 31k call.

## How to measure it next week

After the ship, on CT 109:

    ssh root@192.168.1.152 "pct exec 109 -- python3 - --since <ship date>" < rig/room-steps

Compare the `with WHERE` group to this note's baseline (`all`): searches for named names (41.4%), search share (22.6%), first edit (38),
mean actions (221), `code-index` calls (0), tokens per merged room. A WHERE that rooms ignore shows as named-name searches still above
30% with `code-index` calls near 0; then the block's wording, not its content, is the next thing to change. The action-budget proposal
is measured by the same tool: tokens after action 150 (46% now) and merges per 100M tokens (13 per 267M now).

## Not measured

- Whether the WHERE block changes behaviour: nothing is shipped; the dry runs show the block, not a room using it.
- `code-index` from the review-server host reads the room's tree over the projects mount; cold builds took 0.1-8.7 s on the host (kontrl
  6.5 s). A dead NFS mount would hang it like the dispatch's own git calls do; the 20 s timeout bounds a slow one, not a hung D state.
- The condenser summary's quality per lane (the condense lane head timed out 36 of 37 calls on 2026-10-23, `2026-10-23-rig-health.md`).
