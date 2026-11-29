"""`rigcore.common.i18n` - the language in effect and the two places text a person (or a model) reads comes from.

* `t(id, **named)` - the catalogue for what a PERSON sees (Telegram messages and cards, panel text, `merge_why` and hold
  reasons, notices): `rigcore/i18n/en.json` is the source, `rigcore/i18n/uk.json` its translation, keyed by stable ids with
  named `{placeholders}` (`str.format`; a literal brace is written `{{` / `}}`). An id missing from the active language falls
  back to English, then to the bare id. Log lines, comments and docstrings are English in the code and never go through it.
* `tr(key, *args)` - the older dictionaries `MSG_EN`/`MSG_UK` (text sent to a model or an operator, `%`-formatted, positional).
  They stay plain dicts here; folding them into the JSON catalogue is a separate change.
* `CYR` - a bare transliteration table used well past i18n proper (`bkey` in `common.text`).

`tests/test_user_text_catalogue.py` keeps the two catalogues in step and ratchets the Cyrillic left outside them."""
import json as _json
import os as _os
import string as _string

import rigcore.common.config as _config
import rigcore.common.state as _state


def lang():
    """The language in effect right now: an operator's own `/lang` choice, else this rig's DEFAULT_LANG.

    One global, not per-chat: this bridge's own state already treats itself as a single operator's
    tool (TG_ALLOWED_CHATS/ALLOWED_USERS gate *access*, they do not model separate accounts; STATE's
    "bindings" key topics and chats to rooms, never to a language), so a per-chat language would add a
    second axis of state nothing else in this file has, for a bot this rig's owner is the one real
    user of. Re-read from STATE on every call rather than cached, so a `/lang` sent mid-conversation
    takes effect on the very next message with nothing restarted.
    """
    got = str(_state.STATE.get("lang") or "").strip().lower()
    return got if got in ("en", "uk") else _config.DEFAULT_LANG


def set_lang(value):
    """Persist an operator's language choice. Raises ValueError for anything but "en"/"uk"."""
    value = str(value or "").strip().lower()
    if value not in ("en", "uk"):
        raise ValueError(value)
    with _state.LOCK:
        _state.STATE["lang"] = value
        _state.save_state(_state.STATE)


# Extracted 2026-09-15 from the live host's bridge.py (192.168.1.232, /opt/stacks/studio-bridge/bridge.py)
# by function/call-site match against this file's own English text at the same sites - the live text is
# the `uk` value below verbatim; MSG_EN is this repo's pre-existing English at the same site, moved into
# the dict rather than reworded. Keys are named for the function/purpose they came from, not numbered,
# so a reader can tell what a call site does without following it back here.
MSG_EN = {
    "handoff_request": (
        "Hand over your work: this conversation is about to be closed, and a new one with a clean context \n"
        "will continue it. Write a short briefing for it, no preamble:\n"
        "1. What is already done - by item, with file names.\n"
        "2. What is left to do, in order.\n"
        "3. What commands to check the result with (exact lines).\n"
        "4. Pitfalls: what was already tried and did not work, which spots are fragile.\n"
        "5. Where the plans and notes that need reading next are kept.\n\n"
        "Do not start or change anything - only the briefing."
    ),
    "outbox_hint": (
        "Put files meant for me in `%s` (create the folder yourself). From there "
        "they land in this task's own topic. Say in the message what the file is "
        "and what to do with it - a file without that leaves the work of guessing to "
        "whoever receives it."
    ),
    'batch_hint': 'Of your last %d terminal calls, %d read one file each. Each call resends the whole conversation. Read small files together: `for f in a b c; do echo "=== $f"; cat "$f"; done`.',
    # The wording is fixed on purpose: only the numbers change, so the three messages a room gets in its life cost a few dozen tokens each.
    'budget_hint': 'Budget: %s. Stop exploring and wrap up now: make sure the change is in the files (the rig saves them, you need not commit), run the DONE WHEN calls, then report what is done and what is left.',
    # A reviewer's version of the same rung: it has no plan or commit to wrap up, only a verdict to submit. The tool name is the argument.
    'budget_hint_reviewer': 'Budget: %s. Submit your verdict now with what you have: call %s once (state, a one-sentence summary, the findings). Run no more tests. A review that ends without the call is thrown away and read again from zero.',
    'budget_steps': '%d of %d steps used, %d left',
    'stale_build': 'The front end is not rebuilt: in `%s`, %s is %d s newer than the build. Run run_npm_script(app="%s", script="build", worktree="%s").',
    'test_stretch': 'You have taken %d actions since your last test run and changed files in them. Run %s now and quote the passed and failed counts, then carry on.',
    'silent_finish': 'You stopped without an outcome. Call submit_task_outcome_v2 once: what you did, what is left.',
    # A room's need_tools_v1 call (rigcore.supervise.needtools): the heir's one line after the task block, and why a call got nothing. Wording fixed, only the names change.
    'needtools_heir': 'The room before you asked for the tool set `%s` (%s) and the rig started you with it. Its work is committed on this branch: continue the task from the DONE WHEN above. Do not ask for tools again.',
    'needtools_refused_unknown': 'need_tools_v1: there is no tool set `%s`. The sets are: %s. Continue with the tools you have.',
    'needtools_refused_used': 'need_tools_v1 was already used for this task, so `%s` is not started. Continue with the tools you have, or report blocked with what is missing.',
    'needtools_refused_have': 'You already have the tools of the set `%s` in this room. Use them.',
    'needtools_refused_unavailable': 'The rig cannot start a room with the set `%s` now. Continue with the tools you have, or report blocked with what is missing.',
    'project_notes': 'Before you finish: in `PROJECT-MAP.md` of each project you touched, below the "below - by hand" mark, add 3-5 lines on what the files do not show: what took long to find, which decision is not obvious, what would break if done "the logical way". Do not rewrite the generated part.',
    "handoff_opening": (
        "%s\n\n---\n\n**Hand-off from the previous conversation.** This is context, not a task — "
        "check on disk whatever you're relying on:\n\n%s"
    ),
    'reread_item': '- %s: %d times',
    'rereading_files': 'You opened these files over and over:\n%s\nWrite what you learned into `docs/TASKS/plans/PLAN-<task>.md`; it survives condensation. Then open only line ranges: `rg -n <symbol> <file>`, then `view` with `view_range`.',
    'condense_history_header': '\n\nWhat I asked in this conversation, oldest first:\n',
    'condense_gaps': '\n\nThe summary of your condensed history lost: %s. Exactly as your task record has them (use these as written, not as you remember them):\n%s',
    'condense_reminder': 'Reminder after the history was condensed. The task has not changed:\n\n%s%s\n\nDo not redo finished work: check on disk what exists, then continue.',
    'interrupted_external': 'Work was interrupted from outside: docker restarted on this host. It was not your mistake. Continue where you stopped; check on disk what is already done.',
    'reply_cut_off': 'Your reply was cut off mid-word by the provider. Continue: action first, explanation after.',
    'no_tool_call_stopped': 'You described an action but called no tool. The turn ended. Call the tool now.',
    'tools_rejected_schema': '%d tool calls in a row were rejected by the schema. Example: %s The conversation now runs on a stronger model. Repeat the last step with every required field (`file_editor` needs `path` and `command`).',
    'ladder_to_code': 'The plan is saved: %d items. This conversation now runs on the code model. Do not start yet: ask me one question, whether to start now, with the options on separate lines, and wait for my answer.',
    'ladder_save_plan': 'Before you implement, save the plan in `docs/TASKS/plans/PLAN-<task>.md` as `- [ ]` items: one step each, with the files it touches. Do not start the implementation yet.',
    'ladder_to_review': 'You finished on the code model. This conversation now runs on the review model: re-read your own diff as if someone else wrote it - what breaks, which cases are not covered, where the tests lie. Fix what you find and say what you fixed.',
    'unfinished_tracker': 'The task is not closed: items remain in the tracker:%s%s%sContinue with them. An item no longer needed or not working out: mark it and say why. Do not stop silently.',
    'loop_head_identical': 'You repeated the same action %d times: %s',
    'loop_head_alternating': 'You go back and forth between two actions; the last one: %s',
    'loop_head_variations': 'You hit the same spot %d times in a row, changing only the pattern: %s',
    'loop_head_errors': 'The last %d actions failed; the last one: %s',
    'loop_head_default': 'You look stuck on %s',
    'loop_body_empty': 'The result is empty every time. What you search for is not here. Search another directory or another name.',
    'loop_body_no_command': 'There is no php, composer or artisan in this sandbox. Run PHP tests with run_tests(app, filter, worktree).',
    'loop_body_bad_args': 'The tool refused your arguments. Pass only the fields in its schema. For ServerKit runs always pass `app` and `worktree`.',
    'loop_body_no_replacement': '`old_str` did not match the file, so nothing was replaced. Do not repeat it: view the exact lines with `view_range`, copy the text exactly, spaces included, or rewrite the file with `create`.',
    'loop_body_bad_path': 'The tool does not accept this path. Pass an absolute path under `%s/` and check that the file exists.',
    'loop_body_denied': 'This path cannot be read (usually `.debris` or other service files). Leave it out of the search.',
    'loop_body_missing': 'There is no file at this path. Stop guessing the name: list the folder, or take the path from the config or `composer.json`.',
    'loop_body_tool_error': 'The tool returns an error, not a result:\n```\n%s\n```\nRepeating it will not help. Fix the cause the error names (path, arguments, environment), or get the same information another way.',
    'loop_body_same_output': 'Same result as before:\n```\n%s\n```\nDo not repeat the command. Use the result, or take another route.',
    'loop_body_default': 'The step is not moving. Take a different approach: another tool, another route to the same information, or a smaller step.',
    'loop_body_last_output': '\nYour last result:\n```\n%s\n```',
    'loop_extra_alternating': '\nTwo actions that undo each other go nowhere. Pick one and follow it.',
    'loop_extra_variations': '\nA new pattern is not a new step. Four variants found nothing: look in another place.',
    'loop_extra_errors': '\nWhen different commands fail in a row, the cause is usually shared: the environment or the path. Check that first.',
    'loop_tail': '\nIn one sentence: what you looked for and what you found. Then take a different next step. No way forward: call submit_task_outcome_v2 with state=blocked.',
    'loop_tail_reviewer': '\nIn one sentence: what you wanted to learn from it. The result above does not change until the code does, and you change nothing: judge the diff with what you have and call %s once.',
    # The block a re-read brief carries after a reviewer ended without a verdict (`review.spent.carry_block`): the first reader's last run, so the next does not repeat it.
    'review_prior_test': 'A reviewer before you read this same head and ran out of steps without a verdict. Its last test run was `%s`, exit code %s. The end of its output:\n```\n%s\n```\nDo not run that call again: the code has not changed. Read the diff and judge. Run a test only for something this run did not cover.',
    'loop_model_switched': ' The model of this conversation was switched. Use the result you already have and go on with the plan.',
    # handover.switch_before_end: the room made no change and was moved one rung up its ladder; this is the first thing its new model reads
    'stuck_switched': 'The rig moved this conversation from lane %s to lane %s: %d tool calls so far and no file of the task changed. '
                      'Do not re-read or re-plan. Start with one concrete edit to a file the task names, then run its check. '
                      'You have %d calls on this lane to change a file; with none changed the room is ended and the task is cut smaller.',
    # rig-canvas-2026-09-16: a room that is *running*, healthy, and simply never lands a commit - the
    # gap every existing loop guard misses because it keys on repetition, not on progress. Text sent
    # into the conversation itself, so it stays in the bot's configured language like `loop_advice` does.
    'commit_guard_rung1': '%d tool calls so far and no file changed. Make the smallest change you can justify, or call submit_task_outcome_v2 with state=blocked and what you need. The rig saves your files; you need not commit.',
    "commit_guard_stop_op": (
        "🛑 %s Ladder against no change: %d calls, ~%d min, ~%d input tokens — no file changed, branch is empty."
    ),
    "commit_guard_rung1_op": "⚠️ %d calls, no file changed — told it to change something or report blocked.",
    "commit_guard_end_op": "🛑 %d calls and no file changed — ended the room; its task goes on in smaller stages.",
    "commit_guard_stopped": "Stopped it.",
    "commit_guard_stop_failed": "Could not stop it: %s",
    # rig-canvas-2026-09-21: a room cut off mid-call keeps reporting `running` for ever. See
    # `stall_watch()` for the measurements behind the thresholds and behind interrupt-not-pause.
    "stall_revived": (
        "♻️ Room `%s` — %s: still `running`, no event for %d min (%s). "
        "Revive attempt %d of %d: %s"
    ),
    "stall_gave_up": (
        "🛑 Room `%s` — %s: `running` with no event for %d min, and %d revive attempts did not "
        "take. Stopped it, so its status stops claiming it is working%s%s.%sNothing was deleted and "
        "the branch is intact — this one needs a person."
    ),
    "stall_freed": ", and released the project claim it was holding (%s)",
    "stall_stop_failed": " — but stopping it failed: %s",
    # rig-bridge-2026-09-21: the lane is missing from the running router, which is a window of
    # seconds-to-an-hour on this rig. See the block above `wait_for_lane()` for the measurement.
    "lane_wait_started": (
        "⏳ The gateway does not have lane `%s` in its running router right now, so room `%s` "
        "cannot make a call. This clears itself once the proxy reloads — I am holding the room "
        "open and retrying with backoff for up to %d min rather than ending it. Nothing is lost "
        "meanwhile."
    ),
    "lane_wait_resumed": "▶️ Lane `%s` is answering again after %d min — resuming (attempt %d).",
    "lane_wait_gave_up": (
        "🛑 Lane `%s` has not come back in %d min (%d attempts to resume). That is longer than a "
        "deferred reload can explain, so this one needs a person."
    ),
    "deadline_default_taken": (
        "No answer came in %d min, so I'm taking your proposed default: %s. "
        "If the person says otherwise, you'll redo it."
    ),
    "context_prefix": "[context: working with %s — paths are absolute, do not touch other folders]%s%s",
    "review_branch_header": "🔎 **BRANCH REVIEW**%s - an independent reader, not a person.",
    "review_fix_instruction": "Fix it point by point and say when it's done.",
    "review_side_deleted": "deleted line",
    "review_side_line": "line",
    "review_general": "General: %s",
    "review_changes_requested": (
        "The review has looked at this branch and is asking for changes. This is not a new task - the same one, plus:"
    ),
    "review_order_instruction": (
        "Order: first a reply to each point (fixed / justified why it stays), then a run, then a report. Commit nothing."
    ),
    'handover_previous_grown': 'The previous conversation on this task grew to %d events, so you start from a clean state. Its work is committed. Read the state from the repository: the plan shows what is left (`- [ ]`), `git log` and `git diff` show what is done. Do not re-plan finished work.',
    'handover_run_red': 'The last full run is red: %s',
    'handover_make_green': 'Make the suite green first, then everything else.',
    'handover_task_branch': 'Task branch: `%s`. It is checked out in your tree.',
    'lost_tool_call': 'Your last tool call arrived as text (`</function>`, `</tool_call>`), so it did not run. Repeat it as a real tool call. Do not copy that markup from the history.',
    "worktree_own_tree_a": "You are working in the task's **own tree**: `(this conversation's own tree)`.",
    "worktree_branch_yours": "Your branch, your tree: other tasks do not switch you, and you do not touch them.",
    "worktree_in_folder": "You are working in the folder `%s`%s - this is this task's own tree.",
    "worktree_on_branch": " on branch `%s`",
    "worktree_only_there_counts": (
        "Only there does your work count: every path in the task is relative to this folder, "
        "and every file you create or change lies under it. A change made anywhere else does "
        "not belong to this task: it will not be reviewed or merged."
    ),
    "worktree_shared_folder": (
        "`%s` is the project's shared folder, edited by every other task. Read it if "
        "you need to; never write to it. If a path could be read as either folder, it "
        "means yours."
    ),
    "worktree_test_key_note": (
        "Run tests **with the tree's key**: `worktree=\"%s\"` in serverkit tools\n"
        "(`run_tests`, `run_phpunit`, `run_npm_script`, `migrate_test`). Without the key the run goes\n"
        "against the canonical folder and the shared database - i.e. it measures work that isn't yours,\n"
        "and I don't count it."
    ),
    "worktree_vendor_note": (
        "`vendor` and `node_modules` are mounted read-only: they are shared across all trees. If the\n"
        "branch genuinely changes dependencies - say so, don't install them yourself."
    ),
    "project_brief_commission": (
        "First - the project's memory: %s. The file PROJECT-BRIEF.md has already been created with a\n"
        "skeleton of questions and with measured evidence (layers with file counts, local dependencies,\n"
        "what the repo already says). Fill in the TODO(agent) sections before planning: every claim -\n"
        "with a reference to a file; whatever you couldn't establish - \"unknown\", nothing about plans,\n"
        "60-120 lines. Every following task will read this instead of studying the project from scratch,\n"
        "so a lie here is more costly than not knowing."
    ),
    "reviewer_no_test_run": "no run recorded",
    'verdict_as_text': 'Your verdict was text. The pipeline reads only the tool. Call submit_review_v6 once with the same verdict.',
    'reviewer_retry_nudge': 'A gateway error cut your last turn. Continue where you stopped, then call submit_review_v6 once with your verdict.',
    "undetermined": "(undetermined)",
    'unclosed_items_note': '%s%s%d plan items are still open (`- [ ]`). The work is not finished: take the next item, make the change, mark it `- [x]`, check it with a run.',
    'continue_where_stopped_full': 'Continue the task. Do not redo finished work. Check DONE WHEN, then call submit_task_outcome_v2.',
    'continue_where_stopped_short': 'Continue the task. Do not redo finished work.',
    "opened_ahead_of_time": (
        "This conversation was opened ahead of time — there is no task yet. Don't do "
        "anything and don't check anything: wait until I write what's needed."
    ),
    "compact_new_task": (
        "This conversation's history has been compacted — the previous task is closed, no "
        "need to return to it.\n\n**New task.**\n\n%s\n\nBefore doing anything, check on "
        "disk what already exists of this."
    ),
    "new_task_announced": (
        "**New task.** Consider everything discussed earlier in this conversation finished, and "
        "do not return to it unless I ask separately.%s%s%s%sBefore doing anything — check on "
        "disk what already exists from this list."
    ),
    "create_new_project": (
        "Create a new project \"%s\": the folder %s with a minimal structure "
        "(README.md with the name, .gitignore, and whatever is appropriate for the kind of "
        "project I'll name next). Commit nothing. Once you've created it — say what you did, "
        "and ask me what kind of project this will be and what to do next."
    ),
    # New with this change (not extracted from live - the /lang command did not exist before it):
    "lang_status": "Bot language: **%s** (this rig's default is %s). Change it: /lang uk or /lang en.",
    "lang_set": "Bot language: **%s**.",
    "lang_bad_value": "Only these: uk, en.",
    "owner_start_queued": "Queued: the next free lane is yours (%s).",
    "owner_start_started": "Started: a lane was free.",
    # a room whose turn ended without `finish` (`supervise.nofinish`): resumed once on the next link of its lane
    "nofinish_resume": ("Your turn ended without finishing the task: %s. The task is not done and nothing was submitted. Continue now: act "
                        "through tool calls, run the task's check, and call submit_task_outcome_v2 only when it is done."),
}
MSG_UK = {
    "handoff_request": (
        "Передай справи: цю розмову зараз закриють, а роботу продовжить нова з чистим контекстом.\n"
        "Напиши стислий інструктаж для неї, без вступів:\n"
        "1. Що вже зроблено — по пунктах, із назвами файлів.\n"
        "2. Що лишилось зробити, у порядку.\n"
        "3. Якими командами перевіряти результат (точні рядки).\n"
        "4. Граблі: що вже пробували й не вийшло, які місця крихкі.\n"
        "5. Де лежать плани й нотатки, які треба читати далі.\n\n"
        "Нічого не починай і не змінюй — лише інструктаж."
    ),
    "outbox_hint": (
        "Файли для мене кладь у `%s` (теку створи сама). Звідти вони йдуть саме в "
        "топік цієї задачі. І в повідомленні скажи, що це за файл і що з ним "
        "робити - файл без цього перекладає роботу на того, хто його отримав."
    ),
    "handoff_opening": (
        "%s\n\n---\n\n**Передача справ від попередньої розмови.** Це контекст, не завдання — "
        "перевір на диску те, на що спираєшся:\n\n%s"
    ),
    "commit_guard_stop_op": (
        "🛑 %s Драбина проти «жодної зміни»: %d викликів, ~%d хв, ~%d вхідних токенів — файли не змінені, гілка порожня."
    ),
    "commit_guard_rung1_op": "⚠️ %d викликів, жодного зміненого файлу — попросив щось змінити або сказати, що заблокований.",
    "commit_guard_end_op": "🛑 %d викликів і жодного зміненого файлу — зупинив кімнату; її завдання піде далі меншими етапами.",
    "commit_guard_stopped": "Зупинив.",
    "commit_guard_stop_failed": "Зупинити не вдалось: %s",
    # rig-canvas-2026-09-21: кімната, обрізана посеред виклику, назавжди лишається `running`.
    "stall_revived": (
        "♻️ Кімната `%s` — %s: досі `running`, жодної події %d хв (%s). "
        "Спроба підняти %d з %d: %s"
    ),
    "stall_gave_up": (
        "🛑 Кімната `%s` — %s: `running` без жодної події %d хв, і %d спроби підняти не дали нічого. "
        "Зупинив її, щоб статус більше не казав, ніби вона працює%s%s.%sНічого не видалено, гілка "
        "ціла — далі потрібна людина."
    ),
    "stall_freed": ", і звільнив заявку на проект, яку вона тримала (%s)",
    "stall_stop_failed": " — але зупинити не вдалось: %s",
    # rig-bridge-2026-09-21: лейна немає в *робочому* роутері - на цьому ригу це вікно від секунд
    # до години. Вимірювання - у блоці над `wait_for_lane()`.
    "lane_wait_started": (
        "⏳ У шлюзі зараз немає лейна `%s` у робочому роутері, тож кімната `%s` не може зробити "
        "виклик. Це минає само після перезавантаження проксі — тримаю кімнату відкритою і "
        "повторюю з відступом до %d хв, а не закриваю її. Нічого не втрачено."
    ),
    "lane_wait_resumed": "▶️ Лейн `%s` знову відповідає після %d хв — продовжую (спроба %d).",
    "lane_wait_gave_up": (
        "🛑 Лейн `%s` не вернувся за %d хв (%d спроб продовжити). Це довше, ніж може пояснити "
        "відкладене перезавантаження, — далі потрібна людина."
    ),
    "deadline_default_taken": (
        "Відповіді не було %d хв, тож беру запропоноване тобою за замовчуванням: %s. "
        "Якщо людина скаже інакше - переробиш."
    ),
    "context_prefix": "[контекст: працюємо з %s — шляхи абсолютні, інші теки не чіпай]%s%s",
    "opened_ahead_of_time": (
        "Розмову відкрито заздалегідь — задачі поки немає. Нічого не роби і нічого не "
        "перевіряй: чекай, доки я напишу, що потрібно."
    ),
    "compact_new_task": (
        "Історію цієї розмови стиснуто — попереднє завдання закрите, повертатись до нього не "
        "треба.\n\n**Нове завдання.**\n\n%s\n\nПерш ніж щось робити, перевір на диску, що з "
        "цього вже існує."
    ),
    "new_task_announced": (
        "**Нове завдання.** Усе, про що йшлося раніше в цій розмові, вважай завершеним і не "
        "повертайся до нього, поки я не попрошу окремо.%s%s%s%sПерш ніж щось робити — перевір "
        "на диску, що вже існує з цього переліку."
    ),
    "create_new_project": (
        "Створи новий проект «%s»: теку %s з мінімальною структурою (README.md з "
        "назвою, .gitignore, і те, що доречно для типу проекту, який я назву далі). Нічого не "
        "комітити. Коли створиш — скажи, що зробив, і спитай мене, що це буде за проект і що "
        "робити далі."
    ),
    # New with this change (not extracted from live - the /lang command did not exist before it):
    "lang_status": "Мова бота: **%s** (типова для цього рига — %s). Змінити: /lang uk або /lang en.",
    "lang_set": "Мова бота: **%s**.",
    "lang_bad_value": "Є лише: uk, en.",
    "owner_start_queued": "У черзі: наступний вільний лейн - твій (%s).",
    "owner_start_started": "Запущено: лейн звільнився.",
}
# rig-prompts-2026-10-04-injected-hints-contradict-the-brief: what the bridge says *to a model* in a task room is
# English whatever DEFAULT_LANG is, like the brief, the skill and the tool descriptions it sits next to. These keys
# have no MSG_UK entry. DEFAULT_LANG still picks the language of what a person reads (notices, stall, lane, `*_op`)
# and of the chat-room frames a person's own messages travel in (`context_prefix`, `new_task_announced`, ...).
MODEL_KEYS = frozenset({
    "needtools_heir", "needtools_refused_unknown", "needtools_refused_used", "needtools_refused_have", "needtools_refused_unavailable",
    "batch_hint", "budget_hint", "budget_hint_reviewer", "loop_tail_reviewer", "review_prior_test", "budget_steps", "stale_build", "test_stretch", "silent_finish", "project_notes", "reread_item", "rereading_files",
    "condense_history_header", "condense_reminder", "condense_gaps", "interrupted_external", "reply_cut_off", "no_tool_call_stopped",
    "tools_rejected_schema", "ladder_to_code", "ladder_save_plan", "ladder_to_review", "unfinished_tracker",
    "loop_head_identical", "loop_head_alternating", "loop_head_variations", "loop_head_errors", "loop_head_default",
    "loop_body_empty", "loop_body_no_command", "loop_body_bad_args", "loop_body_no_replacement", "loop_body_bad_path",
    "loop_body_denied", "loop_body_missing", "loop_body_tool_error", "loop_body_same_output", "loop_body_default",
    "loop_body_last_output", "loop_extra_alternating", "loop_extra_variations", "loop_extra_errors", "loop_tail",
    "loop_model_switched", "stuck_switched", "commit_guard_rung1", "review_branch_header",
    "review_fix_instruction", "review_side_deleted", "review_side_line", "review_general", "review_changes_requested",
    "review_order_instruction", "handover_previous_grown", "handover_run_red", "handover_make_green",
    "handover_task_branch", "lost_tool_call", "worktree_own_tree_a", "worktree_branch_yours", "worktree_in_folder",
    "worktree_on_branch", "worktree_only_there_counts", "worktree_shared_folder", "worktree_test_key_note",
    "worktree_vendor_note", "project_brief_commission", "reviewer_no_test_run", "verdict_as_text",
    "reviewer_retry_nudge", "undetermined", "unclosed_items_note", "continue_where_stopped_full",
    "continue_where_stopped_short", "nofinish_resume",
})
_CATALOGUE_DIR = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), "i18n")
_CATALOGUES = {}


def catalogue(language):
    """`{id: text}` of one language's JSON catalogue, read once. A missing or unreadable file is an empty catalogue
    (the id then falls back to English, then to itself) - never an exception inside a notice."""
    got = _CATALOGUES.get(language)
    if got is None:
        try:
            with open(_os.path.join(_CATALOGUE_DIR, language + ".json"), encoding="utf-8") as fh:
                got = _json.load(fh)
        except (OSError, ValueError):
            got = {}
        _CATALOGUES[language] = got
    return got


def placeholders(text):
    """The set of named placeholders a catalogue text uses."""
    return {name.split(".")[0].split("[")[0] for _, name, _, _ in _string.Formatter().parse(text) if name}


def t(text_id, **named):
    """The catalogue text for `text_id` in the language in effect, formatted with `named`.

    Falls back to English, then to the bare id, and a text that cannot be formatted (a missing name) comes back
    unformatted: a wrong or half-filled message is better than a KeyError inside whatever handler is sending it.
    """
    text = catalogue(lang()).get(text_id) or catalogue("en").get(text_id) or text_id
    try:
        return text.format(**named)
    except (KeyError, IndexError, ValueError):
        return text


def lazy_attrs(module_name, table):
    """A module-level `__getattr__` for constants that are catalogue texts: `{ATTRIBUTE: id}` -> `t(id)` read on each access, so a `/lang`
    change applies at once and nothing is frozen at import (`__getattr__ = _i18n.lazy_attrs(__name__, {"DENIED_TEXT": "tg.access.denied"})`)."""
    def getter(name):
        if name in table:
            return t(table[name])
        raise AttributeError("module %r has no attribute %r" % (module_name, name))
    return getter


def tr(key, *args, **kwargs):
    """Look up `key` in the active language's dictionary, `%`-format it if args/kwargs are given.

    Falls back to English, then to the bare key, rather than raising - a missing translation must
    degrade to a wrong-language message, never crash into some unrelated handler's `except Exception`
    with a KeyError instead of whatever the operator or the agent actually needed to read.
    """
    table = MSG_EN if (key in MODEL_KEYS or lang() != "uk") else MSG_UK
    text = table.get(key) or MSG_EN.get(key) or key
    if kwargs:
        return text % kwargs
    if args:
        return text % args
    return text


# Transliteration for branch names: a person reads the branch when deciding what to merge. Reversibility is not
# needed, legibility is — "зелений прогін" must come out as `zelenyi-prohin`, not as nothing.
CYR = {
    "а": "a", "б": "b", "в": "v", "г": "h", "ґ": "g", "д": "d", "е": "e", "є": "ie", "ж": "zh",
    "з": "z", "и": "y", "і": "i", "ї": "i", "й": "i", "к": "k", "л": "l", "м": "m", "н": "n",
    "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "shch", "ь": "", "ю": "iu", "я": "ia", "ы": "y", "э": "e", "ъ": "",
    "ё": "e",
}

__all__ = ['CYR', 'MODEL_KEYS', 'MSG_EN', 'MSG_UK', 'catalogue', 'lang', 'placeholders', 'set_lang', 't', 'tr']
