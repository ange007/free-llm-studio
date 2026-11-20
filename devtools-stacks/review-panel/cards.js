// The owner's card: one task or room that waits for the owner, as the server describes it (rigcore.panel.inbox), drawn
// and acted on. Shared by the inbox (/inbox) and the task page (/task), which shows the card of its own task on top.
// The server decides which actions a card offers and whether each can be used now; this file draws them and says what
// each one sends. Needs panel.js (esc, t, post, get, ask, toast, holdAnswer, actionBtn, stateChip, foreign, openRaw).
addDict({
  uk: {
    i_k_ask: "питання кімнати", i_k_paid_consent: "платна спроба", i_k_confirm: "дозвіл", i_k_merge: "злиття", i_k_changes: "правки після рев'ю",
    i_k_split: "розбиття", i_k_contradiction: "суперечність", i_k_verdict: "вердикт", i_k_decision: "рішення",
    i_k_gaveup: "rig здався", i_k_assumptions: "припущення", i_k_conflict: "конфлікт з базою", i_room: "кімната {c}",
    i_ago: "{t} тому", i_default: "за замовчуванням", i_deadline: "без відповіді за {n} хв кімната візьме: {d}",
    i_textPh: "або свою відповідь…", i_reasonPh: "причина відмови (необов'язково)", i_tgNote: "Повідомлення в Telegram буде оновлено.",
    i_delivered: "Передано кімнаті.", i_failed: "Не вдалося: {e}", i_done: "Зроблено.", i_refused: "Кімната не прийняла: {e}",
    i_handed: "Передано rig. Виконує - результат скажу тут.", i_decDone: "Виконано: {e}", i_decQueued: "Прийнято, чекає: {e}", i_decRefused: "Не виконано: {e}", i_lastRefused: "«{a}» не виконано, {t}: {e}",
    i_queued: "У черзі (№{n}): наступний вільний лейн - твій.", i_queuedLine: "«{a}» у черзі (№{n}), {t}: наступний вільний лейн - твій",
    i_decSlow: "rig не відповів за 5 хв - рішення не втрачено, стан на сторінці задачі.",
    i_min: "{n} хв", i_hour: "{n} год", i_day: "{n} д",
    i_splitting: "Lead розбиває задачу. Це кілька хвилин.", i_split_split: "Розбито на {n} етапів.",
    i_split_person: "Lead не зміг розбити надійно: {why}", i_split_other: "Розбиття: {s} {why}", i_split_lost: "Результат розбиття не з'явився.",
    i_askMissing: "Текст питання не збережено. Відкрий кімнату, щоб побачити, про що вона питає.",
    i_askStale: "Кімната вже не працює: відповідь знову відкриє її.", i_open: "відкрити кімнату",
    i_askDead: "Відповісти не можна: {why}. Закрий задачу або відкрий на ній нову кімнату.",
    i_roomSays: "кімната каже", i_staleAsk: "Кімната {room} питала без тексту питання і вже не працює: питання закрито як застаріле. Варіанти були: {options}",
    e_error: "Остання кімната завершилась помилкою: {err}", e_error_other: "Остання кімната завершилась помилкою, а її причини в записах немає.", e_error_rig: "Остання кімната впала на збої rig, а не на задачі: {err}",
    e_earlier: "Позначка audit стосується попередньої спроби {mark}. Остання кімната {room} закінчила, і audit не вважає її порожньою: файл задачі вона, схоже, змінила.",
    e_review: "Кімната закінчила, але рев'ю просило правки. Їх уже {rounds} {rounds|раз|рази|разів} віддавали кімнаті, і rig далі не йде.",
    e_partial: "Кімната сама сказала, що зробила лише частину. Її слова нижче.", e_blocked: "Кімната сама сказала, що не змогла продовжити. Її слова нижче.",
    e_red: "Кімната закінчила, але прогін або перевірка червоні.",
    i_taskSays: "слова задачі", i_reasonWhy: "чому", i_taskIs: "Що задача мала зробити",
    dc_merge: "зливаю", dc_fix: "передаю правки задачі", dc_overrule: "перекриваю рев'ю", dc_park: "лишаю гілку", dc_other: "виконую рішення",
    tr_deciding: "{verb}… {t}", tr_deciding_queued: "рішення прийнято, rig ще не взяв його… {t}", tr_deciding_slow: "{verb}… {t}: rig не відповів понад 5 хв, але рішення не втрачено",
    i_infoLine: "Scout вибрав це сам; перевизнач, якщо не згоден:", i_assume: "змінити", i_noteTitle: "Рішення для задачі", i_notePh: "Що вирішено? Це піде в файл задачі.",
    i_reopenTitle: "Що не зроблено?", i_reopenPh: "Примітка: з неї стане відкритий пункт у файлі задачі.",
    i_assumeTitle: "Нове припущення", i_assumePh: "Що має бути замість цього?",
    r_confirm: "Кімната чекає дозволу виконати дію.",
    r_paid_consent: "Етапу лишилась одна платна спроба: без твого дозволу вона не піде.",
    r_merge_ok: "Умови злиття виконані. Автозлиття для проєкту вимкнене, тож рішення за тобою.",
    r_changes_returned: "Рев'ю просило правки, а кімната вже не працює. Їх уже віддавали кімнаті: {rounds} {rounds|раз|рази|разів}.",
    r_split: "План не розбив задачу надійно: потрібне розбиття людиною.",
    r_contradiction: "Scout знайшов суперечність, яку не розв'язати самому. Подробиці нижче.",
    r_verdict: "Усі пункти ({boxes}) позначено: прийняти чи повернути?", r_decision: "Задача чекає твого рішення. Подробиці нижче.",
    r_dep_rejected: "Задача залежить від відхиленої ({on}): прибери залежність у файлі або поверни ту задачу, сама вона не рушить.",
    r_owner_park: "Rig зупинився на цій задачі й чекає тебе: {reason}",
    r_merge_refused: "Робота зелена, але злиття відхилено з причини, яку вирішуєш ти: {why}",
    r_merge_conflict: "Гілка конфліктує з базою ({files}), а раунд узгодження кімнати вже вичерпано. «Злити» запускає розв'язувач конфлікту; можна й відкласти гілку чи почати з чистої бази.",
    tr_reconcile_pending: "Гілка конфліктує з базою ({files}): rig сам віддає кімнаті раунд узгодження, щойно звільниться місце. Від тебе нічого не треба.",
    tr_cap_wait: "Ліміт кімнат на задачу вичерпано ({reason}): це лічильник rig, він знімається сам, коли мине його вікно. Від тебе нічого не треба.",
    tr_wait_old: "Rig чекає на цій задачі понад 7 днів ({reason}): це в дайджесті оператора, не твоя картка.",
    tr_gate_failing: "Прогін, validate або перевірка задачі червоні ({why}): це правки кімнати, rig віддає їх сам, від тебе нічого не треба.",
    tr_fix_round_pending: "Рев'ю повернуло правки: rig сам запускає раунд виправлень або наступний рівень, від тебе нічого не треба.",
    tr_second_review: "Схвалення дав слабший за поріг або за автора рев'ювер ({why}): друге рев'ю на сильнішій моделі іде само, від тебе нічого не треба.",
    tr_review_again: "Рев'ю схвалило іншу голову, ніж є в гілки ({why}): rig робить нове рев'ю сам.",
    tr_check_unmeasured: "Перевірку задачі не вдалося запустити ({why}); її заміряють знову, від тебе нічого не треба.",
    tr_retry_rung: "Кімната нічого не лишила в дереві. Одна повторна спроба на наступному рівні, щойно є вільна лінія.",
    tr_released: "Кімната на паузі довше за ліміт утримання і місця не тримає: наступна кімната продовжить її гілку, щойно буде вільне місце. Від тебе нічого не треба.",
    tr_unread: "Rig ще не може прочитати, що лишила кімната: перечитує щопроходу, а за добу спитає тебе.",
    tr_look_pending: "Місток ще не подивився, що кімната лишила в дереві.",
    r_empty_rooms: "Збій rig: за добу на цю задачу відкрито кімнат {opened}, порожніх з них {rooms}. Кімната не змогла передати задачу новій, і rig не відкриватиме нових, поки не зміниться причина.",
    r_out_of_steps: "Кімната вичерпала кроки.", r_gave_up: "Кімнату покинуто після повторів.",
    r_review_exhausted: "Рев'ю просило правки {rounds} разів, а далі rig не йде.",
    r_room_error: "Кімната завершилась помилкою, і rig її не повторює. Продовжити, почати з чистої бази чи закрити - твоє рішення.", r_room_stuck: "Кімната застрягла.",
    tr_reviving: "Кімната мовчить, rig її оживляє: спроба {tries} з {of}. Від тебе нічого не треба.",
    tr_resuming: "Кімнату зупинила не її помилка ({fail}: збій моделі чи шлюзу або хост упав під нею): rig сам продовжить її з того ж місця, щойно буде вільна лінія. Від тебе нічого не треба.",
    r_stall_gave_up: "Кімната мовчала, rig оживляв її {tries} {tries|раз|рази|разів} і зупинив: далі вирішуєш ти.",
    tr_merged: "Задачу злито.", tr_paused: "Задача на паузі.", tr_fix_round: "Кімната працює над правками рев'ю, раунд {rounds}.", tr_room: "Кімната працює над задачею.",
    tr_review_running: "Іде рев'ю.", tr_depends_on: "Чекає на {on}.", tr_carried: "Етап 0 схвалено: окремо не зливається, його несе останній етап.", tr_carried_by: "Етап 0 схвалено: окремо не зливається, зайде в базу разом з етапом {stage}.", tr_blocked_on: "Чекає: файл задачі каже, що вона заблокована.",
    tr_umbrella: "Парасолька: сама не запускається, зіллється, коли злиті всі етапи. Чекає на етапи {stages}, відкритих: {n}.",
    tr_umbrella_stuck: "Парасолька чекає на етапи {stages}: відкритих {n}, на {stuck} rig здався (перший: {first}).", tr_queued: "У черзі: кімнати ще немає.",
    tr_own_repo: "Це репозиторій самого rig: кімнату тут запускаєш ти (кнопка «запустити» на задачі). Сам rig її не відкриє.",
    tr_project_paused: "Проєкт на паузі, доки його не відновлять: rig не відкриває тут кімнат. Відновити можна на сторінці проєктів. {why}",
    tr_project_held: "Проєкт зупинено на час: rig не відкриває тут кімнат, поки пауза не мине або її не зніме той, хто її поставив. {why}",
    tr_project_off: "Проєкт не внесений у список (або його автоматизація вимкнена): rig не відкриває тут кімнат сам. Познач проєкт на сторінці проєктів, якщо rig має брати його задачі.",
    tr_taken: "Задачу взяла людина або агент вручну, rig її не чіпає: {why}",
    i_tried: "що пробували · кімнат: {n}", i_tried_rev: "рев'ю: {v}{r}", i_triedMore: "ще {n}",
    tr_merge_ok: "Умови злиття виконані, автозлиття ввімкнене: rig зіллє сам.",
    a_text: "надіслати", a_paid_yes: "дозволити одну платну спробу", a_paid_no: "не платити, паркувати", a_allow: "дозволити", a_refuse: "відмовити", a_merge: "злити", a_park: "відкласти",
    a_reviewer: "незалежний рев'юер", a_fix: "повернути на виправлення", a_overrule: "злити попри рев'ю", a_mark_merged: "позначити злитим",
    a_resplit: "хай lead розіб'є ще раз", a_open: "відкрити файл", a_whole: "запустити цілою", a_clarify: "відповісти й запустити",
    a_accept: "прийняти й закрити", a_reopen: "повернути", a_note: "записати рішення", a_dispatch: "запустити", a_newroom: "нова кімната на задачі",
    a_clear: "скинути позначку, спробувати ще раз", a_close: "закрити", a_scratch: "з чистої бази", a_continue: "продовжити", a_split: "розбити", a_override: "змінити припущення",
    a_done: "готово ({n})",
    c_title: "{a}?", c_mark_merged: "Записати, що гілку {task} злито? Риг не побачив цієї гілки й нічим не довів злиття; запис скаже, що це сказала людина.",
    c_merge: "Злити гілку {task} у основну?", c_overrule: "Злити {task}, хоча рев'ю просило правки? Це буде записано як «попри рев'ю».",
    c_scratch: "Почати {task} з чистої бази? Попередню гілку кімната не продовжить.", c_close: "Закрити {task}? Файл піде в done/ з приміткою «закрито вручну».",
    c_clear: "Зняти паузу з {task}? У файл задачі буде дописано cleared_on із сьогоднішньою датою, і rig спробує ще раз.",
    c_split: "Попросити lead розбити {task} ще раз? Модель думає кілька хвилин; позначку «розбиття людиною» буде знято.",
    c_whole: "Запустити {task} цілою? Позначку «розбиття людиною» буде знято з файлу, і почнеться кімната.",
    i_k_pack: "набір інструментів", a_admit_pack: "допустити", a_discard_pack: "відкинути",
    r_pack_ready: "Набір {name} (шаблон {template}, версія {version}) перевірено в пісочниці на хості застосунків: образ {size} МБ із дозволених {budget} МБ, зелені фікстури зелені, червона червона й називає свій тест. «Допустити» комітить його теку в репозиторій rig; встановить і ще раз перевірить його наступне розгортання, не панель.",
    i_packRuns: "прогони фікстур · {n}", i_packRun: "{suite}, uid {uid}: вихід {exit}", i_packDiff: "що буде закомічено · файлів: {n}",
    i_packOk: "як треба", i_packBad: "не так",
    c_admit_pack: "Закомітити набір {task} у репозиторій rig? На хости його поставить наступне розгортання (rig-ship), панель нічого не встановлює.",
    c_discard_pack: "Відкинути кандидата {task}? Його результат буде забуто; зробити такий самий можна знову з форми.",
    i_k_sync_conflict: "конфлікт синхронізації", a_keep_server: "лишити серверну", a_keep_far: "лишити з далекого боку", a_keep_both: "лишити обидві",
    r_sync_conflict: "Юніт {unit}: {count} файл(ів) змінено і тут, і в сховищі ({files}). Серверна копія лишила назву, копія зі сховища лежить поруч як .conflictN. Що лишити? Інша копія збережеться в резервній теці 14 днів.",
    c_keep_server: "Лишити серверні копії в {task}? Копії зі сховища підуть у резервну теку.", c_keep_far: "Лишити копії зі сховища в {task}? Серверні підуть у резервну теку.",
  },
  en: {
    i_k_ask: "room question", i_k_paid_consent: "paid attempt", i_k_confirm: "permission", i_k_merge: "merge", i_k_changes: "changes after review",
    i_k_split: "split", i_k_contradiction: "contradiction", i_k_verdict: "verdict", i_k_decision: "decision",
    i_k_gaveup: "rig gave up", i_k_assumptions: "assumptions", i_k_conflict: "conflict with the base", i_room: "room {c}",
    i_ago: "{t} ago", i_default: "default", i_deadline: "with no answer in {n} min the room takes: {d}",
    i_textPh: "or your own answer…", i_reasonPh: "reason for refusing (optional)", i_tgNote: "The Telegram message will be updated.",
    i_delivered: "Passed to the room.", i_failed: "Failed: {e}", i_done: "Done.", i_refused: "The room did not take it: {e}",
    i_handed: "Passed to the rig. It is carrying it out - the outcome will show here.", i_decDone: "Done: {e}", i_decQueued: "Accepted, waiting: {e}", i_decRefused: "Not done: {e}", i_lastRefused: "\"{a}\" was not done, {t}: {e}",
    i_queued: "Queued (#{n}): the next free lane is yours.", i_queuedLine: "\"{a}\" is queued (#{n}), {t}: the next free lane is yours",
    i_decSlow: "The rig has not answered in 5 min - the decision is not lost; the task page shows where it stands.",
    i_min: "{n} min", i_hour: "{n} h", i_day: "{n} d",
    i_splitting: "The lead is splitting the task. It takes a few minutes.", i_split_split: "Split into {n} stages.",
    i_split_person: "The lead could not split it reliably: {why}", i_split_other: "Split: {s} {why}", i_split_lost: "No split result appeared.",
    i_askMissing: "The question's text was not kept. Open the room to see what it asks.",
    i_askStale: "The room has stopped: an answer will resume it.", i_open: "open the room",
    i_askDead: "It cannot be answered: {why}. Close the task or start a new room on it.",
    i_roomSays: "the room says", i_staleAsk: "Room {room} asked with no question text and has stopped: the question was closed as stale. The options were: {options}",
    e_error: "The last room ended in an error: {err}", e_error_other: "The last room ended in an error, and the records do not say why.", e_error_rig: "The last room died on a rig fault, not on the task: {err}",
    e_earlier: "The audit mark is about an earlier attempt, {mark}. The last room, {room}, finished and the audit does not call it empty: it seems to have changed the task file.",
    e_review: "The room finished, but the review asked for changes. They were handed to the room {rounds} time(s) already, and the rig goes no further.",
    e_partial: "The room itself said it did only part of the work. Its words are below.", e_blocked: "The room itself said it could not go on. Its words are below.",
    e_red: "The room finished, but its run or check is red.",
    i_taskSays: "the task's words", i_reasonWhy: "why", i_taskIs: "What the task was to do",
    dc_merge: "merging", dc_fix: "handing the changes to the task", dc_overrule: "overruling the review", dc_park: "keeping the branch", dc_other: "carrying out the decision",
    tr_deciding: "{verb}… {t}", tr_deciding_queued: "decision received, the rig has not taken it yet… {t}", tr_deciding_slow: "{verb}… {t}: the rig has not answered in over 5 min, but the decision is not lost",
    i_infoLine: "The scout chose these itself; override one if you disagree:", i_assume: "change", i_noteTitle: "Decision for the task", i_notePh: "What is decided? It goes into the task file.",
    i_reopenTitle: "What is not done?", i_reopenPh: "A note: it becomes an open box in the task file.",
    i_assumeTitle: "New assumption", i_assumePh: "What should it be instead?",
    r_confirm: "The room waits for permission to act.",
    r_paid_consent: "The stage has one paid attempt left: it does not run without your yes.",
    r_merge_ok: "The merge conditions are met. Auto-merge is off for the project, so the decision is yours.",
    r_changes_returned: "Review asked for changes and the room is no longer working. They were handed to the room {rounds} time(s) already.",
    r_split: "The plan could not split the task reliably: a person has to split it.",
    r_contradiction: "The scout found a contradiction it cannot settle. Details below.",
    r_verdict: "All boxes ({boxes}) are ticked: accept or send back?", r_decision: "The task waits for your decision. Details below.",
    r_dep_rejected: "The task depends on a rejected one ({on}): take the dependency out of the file or bring that task back, it will not move on its own.",
    r_owner_park: "The rig stopped on this task and waits for you: {reason}",
    r_merge_refused: "The work is green, but the merge was refused for a reason you decide: {why}",
    r_merge_conflict: "The branch conflicts with the base ({files}) and the room's reconcile rounds are spent. \"Merge\" starts the conflict resolver; you may also park the branch or start again from a clean base.",
    tr_reconcile_pending: "The branch conflicts with the base ({files}): the rig hands the room a reconcile round itself as soon as a place is free. Nothing is asked of you.",
    tr_cap_wait: "The cap on rooms for this task is reached ({reason}): a counter of the rig's, it lifts by itself when its window passes. Nothing is asked of you.",
    tr_wait_old: "The rig has waited on this task for more than 7 days ({reason}): it is in the operator digest, not a card of yours.",
    tr_gate_failing: "The run, the validate gate or the task check is red ({why}): the room's to fix, the rig hands it back itself, nothing is asked of you.",
    tr_fix_round_pending: "The review returned changes: the rig starts the fix round or the next rung by itself, nothing is asked of you.",
    tr_second_review: "The approval came from a reviewer weaker than the floor or than the author ({why}): a second review on a stronger model runs by itself, nothing is asked of you.",
    tr_review_again: "The review approved another head than the branch has ({why}): the rig reviews again by itself.",
    tr_check_unmeasured: "The task check could not be run ({why}); it is measured again, nothing is asked of you.",
    tr_retry_rung: "The room left nothing in the tree. One retry on the next rung as soon as a lane is free.",
    tr_released: "The room has been paused longer than the hold limit and holds no place: the next room continues its branch as soon as a place is free. Nothing is asked of you.",
    tr_unread: "The rig cannot read what the room left yet: it tries again every pass and asks you after a day.",
    tr_look_pending: "The bridge has not yet looked at what the room left in its tree.",
    r_empty_rooms: "Rig fault: {opened} rooms were opened on this task today, {rooms} of them empty. A room could not hand the task to a new one, and the rig opens no more until the reason changes.",
    r_out_of_steps: "The room ran out of steps.", r_gave_up: "The room was given up after retries.",
    r_review_exhausted: "Review asked for changes {rounds} times and the rig goes no further.",
    r_room_error: "The room ended in an error and the rig does not retry it. Continue, restart from a clean base or close - your call.", r_room_stuck: "The room is stuck.",
    tr_reviving: "The room has gone silent and the rig is reviving it: try {tries} of {of}. Nothing is asked of you.",
    tr_resuming: "The room was stopped by something that was not its fault ({fail}: a model or gateway fault, or the host went down under it): the rig resumes it where it stood as soon as a lane is free. Nothing is asked of you.",
    r_stall_gave_up: "The room went silent, the rig revived it {tries} time(s) and stopped it: what next is yours to decide.",
    tr_merged: "The task is merged.", tr_paused: "The task is paused.", tr_fix_round: "The room is working on the review's changes, round {rounds}.", tr_room: "A room is working on the task.",
    tr_review_running: "Review is running.", tr_depends_on: "Waits for {on}.", tr_carried: "Stage 0 is approved: it is not merged alone, it is carried to the last stage.", tr_carried_by: "Stage 0 is approved: it is not merged alone, it lands with stage {stage}.", tr_blocked_on: "Waits: the task file says it is blocked.",
    tr_umbrella: "Umbrella: it is never run itself and merges when every stage is merged. It waits for stages {stages}, open: {n}.",
    tr_umbrella_stuck: "The umbrella waits for stages {stages}: {n} open, the rig gave up on {stuck} (first: {first}).", tr_queued: "Queued: no room yet.",
    tr_own_repo: "This is the rig's own repository: you start a room here yourself (the \"run\" button on the task). The rig never opens one.",
    tr_project_paused: "The project is paused until it is resumed: the rig opens no rooms here. Resume it on the projects page. {why}",
    tr_project_held: "The project is stopped for a while: the rig opens no rooms here until the pause ends or whoever set it lifts it. {why}",
    tr_project_off: "The project is not on the list (or its automation is off): the rig opens no rooms here by itself. Mark it on the projects page if the rig should take its tasks.",
    tr_taken: "A person or an agent took the task by hand, the rig leaves it alone: {why}",
    i_tried: "what was tried · rooms: {n}", i_tried_rev: "review: {v}{r}", i_triedMore: "{n} more",
    tr_merge_ok: "The merge conditions are met and auto-merge is on: the rig merges it itself.",
    a_text: "send", a_paid_yes: "allow one paid attempt", a_paid_no: "do not pay, park", a_allow: "allow", a_refuse: "refuse", a_merge: "merge", a_park: "park",
    a_reviewer: "independent reviewer", a_fix: "send back to fix", a_overrule: "merge despite review", a_mark_merged: "mark merged",
    a_resplit: "let the lead split again", a_open: "open the file", a_whole: "run it whole", a_clarify: "answer and run",
    a_accept: "accept and close", a_reopen: "send back", a_note: "record the decision", a_dispatch: "run", a_newroom: "start a new room on the task",
    a_clear: "clear the mark, try again", a_close: "close", a_scratch: "from a clean base", a_continue: "continue", a_split: "split", a_override: "change an assumption",
    a_done: "done ({n})",
    c_title: "{a}?", c_mark_merged: "Record that the {task} branch was merged? The rig cannot see the branch and nothing proved the merge; the record will say a person said so.",
    c_merge: "Merge the {task} branch into main?", c_overrule: "Merge {task} although review asked for changes? It is recorded as \"despite review\".",
    c_scratch: "Start {task} again from a clean base? The room will not continue the old branch.", c_close: "Close {task}? The file moves to done/ with the note \"closed by hand\".",
    c_clear: "Lift the park on {task}? cleared_on with today's date is written into the task file and the rig tries again.",
    c_split: "Ask the lead to split {task} again? The model thinks for a few minutes; the \"split by a person\" mark is removed.",
    c_whole: "Run {task} whole? The \"split by a person\" mark is removed from the file and a room starts.",
    i_k_pack: "toolchain pack", a_admit_pack: "admit", a_discard_pack: "discard",
    r_pack_ready: "Pack {name} (template {template}, version {version}) was checked in a sandbox on the app host: the image is {size} MB of the {budget} MB allowed, the green fixtures are green, the red one is red and names its test. \"Admit\" commits its folder into the rig repository; the next ship installs it and checks it again, not the panel.",
    i_packRuns: "fixture runs · {n}", i_packRun: "{suite}, uid {uid}: exit {exit}", i_packDiff: "what will be committed · files: {n}",
    i_packOk: "as expected", i_packBad: "not as expected",
    c_admit_pack: "Commit the {task} pack into the rig repository? The next ship (rig-ship) puts it on the hosts; the panel installs nothing.",
    c_discard_pack: "Discard the {task} candidate? Its result is forgotten; the same one can be made again from the form.",
    i_k_sync_conflict: "sync conflict", a_keep_server: "keep the server's", a_keep_far: "keep the far side's", a_keep_both: "keep both",
    r_sync_conflict: "Unit {unit}: {count} file(s) changed both here and in the storage ({files}). The server's copy kept the name, the storage's lies beside it as .conflictN. Which to keep? The other is kept in the backup folder for 14 days.",
    c_keep_server: "Keep the server's copies in {task}? The storage's go to the backup folder.", c_keep_far: "Keep the storage's copies in {task}? The server's go to the backup folder.",
  },
});

const Cards = (() => {
  const ageWord = minutes => minutes < 90 ? t("i_min", {n: minutes}) : minutes < 2880 ? t("i_hour", {n: Math.round(minutes / 60)}) : t("i_day", {n: Math.round(minutes / 1440)});
  const room8 = c => c.room ? c.room.slice(0, 8) : "";
  const taskArgs = c => ({project: c.project, task: c.task});
  const edit = (c, extra) => post("/api/dash/task", Object.assign(taskArgs(c), extra));

  // The server's reason as a sentence: the code and its numbers are the server's, the words are this page's.
  function reasonText(c){
    // how a given-up task's last attempt really ended (rigcore.panel.ending): a room that died on an error
    if(c.ended){
      const e = c.ended.vars || {};
      const tail = c.ended.code !== "error" ? "" : e.fault === "rig" ? "_rig" : e.kind === "other" ? "_other" : "";     // "ended in an error: the room ended in an error" says nothing twice
      const ended = t("e_" + c.ended.code + tail, {err: esc(t("err_" + e.kind)), mark: esc(e.mark), room: esc(e.room), rounds: esc(e.rounds)});
      // a park says why the rig stopped and what lifts it; how the last room ended is a fact beside it, not instead of it
      return c.reason && c.reason.code === "owner_park" ? ended + "<br>" + reasonWords(c.reason) : ended;
    }
    return reasonWords(c.reason);
  }

  // A decision the rig is carrying out (`rigcore.panel.decisions`): «зливаю… 0:45». The one sentence for it, on every page and in the
  // Review section's status row. `age_s` is the server's, `slow` is true after five minutes; `taken` false is a press the bridge has not
  // picked up yet (`rigcore.presses` takes it within seconds), said as such rather than as work in progress.
  const clock = s => Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
  function deciding(p){
    const key = "dc_" + p.action, verb = t(t(key) === key ? "dc_other" : key), age = Number(p.age_s) || 0;
    if(p.slow || age >= 300) return t("tr_deciding_slow", {verb, t: clock(age)});
    return t(p.taken === false ? "tr_deciding_queued" : "tr_deciding", {verb, t: clock(age)});
  }

  // A reason the server gave as a code and numbers, as a sentence: a task's own (`tr_`: the states the rig works on) or a
  // card's (`r_`: the owner's). "" for a code with no words (a room's question has its own text). The records' words are
  // foreign text, marked so.
  function reasonWords(reason){
    const v = {}, vars = (reason && reason.vars) || {}, code = (reason || {}).code;
    if(code === "deciding") return deciding(vars);
    Object.keys(vars).forEach(k => { v[k] = esc(vars[k]); });
    ["what", "note", "why", "reason"].forEach(k => { v[k] = vars[k] ? foreign(vars[k]) : ""; });
    for(const prefix of ["tr_", "r_"]){
      const text = t(prefix + code, v);
      if(text !== prefix + code) return text;
    }
    return "";
  }

  // Where a task or room is opened: the card's own place when the server names one (a toolchain pack's), its room's page when it has a
  // room, else the task's.
  const href = c => c.href || (c.room ? "/task?cid=" + encodeURIComponent(c.room) : "/task?" + new URLSearchParams({project: c.project, task: c.task}));

  // The room's own words, in the language it wrote them, folded: they are evidence, not the card's message.
  const flat = x => String(x || "").split(/\s+/).join(" ").trim();
  // the gate's reason (`reason.vars.why`) is shown once, as the reason: the room's own words are not folded again when they say the same
  const says = c => c.why && flat(c.why) !== flat(((c.reason || {}).vars || {}).why) ? "<details class=says><summary>" + esc(t("i_roomSays")) + "</summary><div class=why>" + foreign(c.why) + "</div></details>" : "";
  // The owner's last action on this room that was refused or failed (`c.refused`, rigcore.panel.decisions): a red line on the card until the
  // card's state moves on - a refusal is never only a toast that came and went (2026-10-31: refused merges came back as the same card).
  function refusedHtml(r){
    if(!r) return "";
    const key = "a_" + r.action, label = t(key) === key ? r.action : t(key);
    const at = Date.parse(r.at || ""), when = isNaN(at) ? "" : t("i_ago", {t: ageWord(Math.max(0, Math.round((Date.now() - at) / 60000)))});
    return "<div class='ferr t-bad' data-refused>" + esc(t("i_lastRefused", {a: label, t: when, e: r.text || r.state || ""})) + "</div>";
  }
  // The owner's start that met a full rig (`c.queued`, rigcore.common.ownerstarts): «продовжити» у черзі (№1) - the next free lane is his; a queued
  // start the door refused when its lane came is said like any refusal.
  function queuedHtml(q){
    if(!q) return "";
    if(q.state !== "queued") return refusedHtml(q);
    if(q.kind === "fix") return "<div class='fq' data-queued data-fix>" + esc(q.text) + "</div>";     // the owner's fix note: the server says it, with the live place
    const key = "a_" + q.action, label = t(key) === key ? q.action : t(key);
    const at = Date.parse(q.at || ""), when = isNaN(at) ? "" : t("i_ago", {t: ageWord(Math.max(0, Math.round((Date.now() - at) / 60000)))});
    return "<div class='fq' data-queued>" + esc(t("i_queuedLine", {a: label, n: q.position || 1, t: when})) + "</div>";
  }
  // The task file's own words a reason quotes (a decision's, a contradiction's, what blocks it): foreign text, folded.
  const fold = (summary, raw) => raw ? "<details class=says><summary>" + esc(summary) + "</summary><div class=why>" + foreign(raw) + "</div></details>" : "";
  const taskSays = reason => { const v = (reason && reason.vars) || {}; return v.what ? fold(t("i_taskSays"), v.what) : fold(t("i_reasonWhy"), v.why); };
  // What the task was to do: the task file's own summary (`c.about`), a link to the task page.
  const aboutHtml = (c, href) => c.about ? "<div class=about data-about>" + esc(t("i_taskIs")) + ": <a href='" + esc(href) + "'>" + esc(c.about) + "</a></div>" : "";
  // What a task page offers elsewhere: the decisions in its Review section, "open the file" in its header. It shows each once.
  const DECISIONS = ["merge", "fix", "overrule", "park", "reviewer", "open"];

  function optionsHtml(c, href){
    const a = c.ask;
    const off = !a.can_answer;
    const link = href ? " <a href='" + href + "'>" + esc(t("i_open")) + "</a>" : "";   // a task page is already the room's page
    return (a.missing ? "<div class=q>" + esc(t("i_askMissing")) + link + "</div>" : "<div class=q>" + esc(a.question) + "</div>") +
      says(c) +
      (!a.can_answer ? "<div class=why>" + esc(t("i_askDead", {why: (t("off_" + a.off) === "off_" + a.off ? a.off || "" : t("off_" + a.off)) + (a.why ? " (" + a.why + ")" : "")})) + "</div>"
        : a.room_on ? "" : "<div class=why>" + esc(t("i_askStale")) + "</div>") +
      "<div class=opts role=group>" + a.options.map((o, i) =>
        "<button type=button class=btn data-opt=" + i + " aria-pressed=false" + (off ? " disabled" : "") + "><span class=k>" + (i + 1) +
        "</span><span>" + esc(o) + "</span>" + (o === a.default ? "<small>" + esc(t("i_default")) + "</small>" : "") + "</button>").join("") + "</div>" +
      (a.left_min != null ? "<div class=why>◷ " + esc(t("i_deadline", {n: a.left_min, d: a.default})) + "</div>" : "") +
      "<div class=acts>" + (a.multi ? "<button type=button class='btn ok' data-multi disabled>" + esc(t("a_done", {n: 0})) + "</button>" : "") +
      (a.can_answer ? "<input type=text data-text placeholder='" + esc(t("i_textPh")) + "' aria-label='" + esc(t("i_textPh")) + "'>" : "") +
      actionsHtml(c.actions, x => t("a_" + x.key)) + "</div>";
  }

  // What was tried on a task the rig gave up on (`c.tried`, rigcore.panel.inbox): its rooms, newest first, how each ended. The way on is the buttons below it.
  function triedHtml(c){
    const tr = c.tried;
    if(!tr || !tr.rooms) return "";
    const rows = (tr.list || []).map(r => "<li><a href='/task?cid=" + encodeURIComponent(r.room || r.cid) + "'>" + esc(r.cid) + "</a> " +
      esc([r.status, r.outcome].filter(Boolean).join(" · ") + (r.verdict ? " · " + t("i_tried_rev", {v: r.verdict, r: r.rounds ? " ×" + r.rounds : ""}) : "")) +
      (r.note ? "<div class=sub>" + foreign(r.note) + "</div>" : "") + "</li>").join("");
    return "<details class=tried><summary>" + esc(t("i_tried", {n: tr.rooms})) + "</summary><div class=why><ul>" + rows + "</ul>" +
      (tr.rooms > (tr.list || []).length ? esc(t("i_triedMore", {n: tr.rooms - tr.list.length})) : "") + "</div></details>";
  }

  // A toolchain pack to admit (rigcore.panel.packforms): every fixture run of its check, and the files an admit commits, as a diff. Both
  // are folds: the reason above says the result in one sentence.
  function packHtml(c){
    const p = c.pack || {}, runs = p.runs || [];
    const rows = runs.map(r => "<li>" + stateChip(r.ok ? "merged" : "gaveup", "", t(r.ok ? "i_packOk" : "i_packBad")) + " " +
      esc(t("i_packRun", {suite: r.suite, uid: r.uid, exit: r.exit})) + (r.why ? "<div class=sub>" + foreign(r.why) + "</div>" : "") + "</li>").join("");
    return "<details class=says><summary>" + esc(t("i_packRuns", {n: runs.length})) + "</summary><ul class=why>" + rows + "</ul></details>" +
      "<details class=says><summary>" + esc(t("i_packDiff", {n: p.files || 0})) + "</summary><pre class='diff scrollx' tabindex=0 aria-label='" + esc(t("i_packDiff", {n: p.files || 0})) + "'>" + esc(p.diff || "") +
      "</pre></details>";
  }

  function bodyHtml(c, href, own){
    if(c.kind === "ask") return optionsHtml(c, href);
    if(c.kind === "pack"){
      const acts = actionsHtml(c.actions, x => t("a_" + x.key));
      return "<div class=rs>" + reasonWords(c.reason) + "</div>" + packHtml(c) + (acts ? "<div class=acts>" + acts + "</div>" : "");
    }
    const text = reasonText(c);
    const body = (c.kind === "confirm" && c.pending ? "<div class=q><code>" + esc(c.pending) + "</code></div>" : "") +
      (text ? "<div class=rs>" + text + "</div>" : "") + aboutHtml(c, href) + (c.kind !== "confirm" ? taskSays(c.reason) : "") +
      (c.kind !== "confirm" ? says(c) : "") + (c.kind === "gaveup" ? triedHtml(c) : "") + failHtml(c.error) + refusedHtml(c.refused) + queuedHtml(c.queued);
    const reason = c.kind === "confirm"
      ? "<input type=text data-reason placeholder='" + esc(t("i_reasonPh")) + "' aria-label='" + esc(t("i_reasonPh")) + "'>" : "";
    const acts = actionsHtml(c.actions.filter(x => !own || DECISIONS.indexOf(x.key) < 0), x => t("a_" + x.key));
    return body + (acts || reason ? "<div class=acts>" + reason + acts + "</div>" : "");
  }

  // `href`: where the title links; `titled` false leaves the title out, and with it the decisions the Review section of the
  // page already offers (a card on its own task's page).
  function html(c, href, titled){
    const where = [c.project, c.room ? t("i_room", {c: room8(c)}) : ""].filter(Boolean).join(" · ");
    return "<article class='pcard " + c.state + " kind-" + c.kind + "' data-id='" + esc(c.id) + "'>" +
      "<div class=hd>" + stateChip(c.state, "", t("i_k_" + c.kind)) + "<span>" + esc(where) + "</span>" +
      "<span class=age>" + esc(t("i_ago", {t: ageWord(c.waiting_min)})) + "</span></div>" +
      (titled === false ? "" : "<div class=tt><a href='" + href + "'>" + esc(c.task || room8(c)) + "</a></div>") +
      bodyHtml(c, href, titled === false) + "<div class=sentline data-sent></div></article>";
  }

  // The scout's assumptions: nothing waits on them, each can be overruled.
  function assumptionButton(c, i, action){
    return action ? actionBtn({key: "override", on: action.on, off: action.off, style: ""}, t("i_assume")).replace("<button ", "<button data-i=" + i + " ") : "";
  }
  function infoHtml(c, href){
    if(c.kind === "ask_stale") return "<article class='pcard queued kind-assumptions' data-id='" + esc(c.id) + "'><div class=hd>" +
      stateChip("queued", "", t("i_k_ask")) + "<span>" + esc(c.project) + "</span></div><div class=tt><a href='" + href + "'>" + esc(c.task || room8(c)) +
      "</a></div><div class=rs>" + esc(t("i_staleAsk", {room: room8(c), options: (c.options || []).join(" / ")})) + "</div></article>";
    const action = c.actions.find(x => x.key === "override");
    const rows = (c.assumptions || []).map((a, i) => "<li>" + foreign(a) + " " + assumptionButton(c, i, action) + "</li>").join("");
    return "<article class='pcard queued kind-assumptions' data-id='" + esc(c.id) + "'><div class=hd>" +
      stateChip("queued", "", t("i_k_assumptions")) + "<span>" + esc(c.project) + "</span></div>" +
      "<div class=tt><a href='" + href + "'>" + esc(c.task) + "</a></div><div class=rs>" + esc(t("i_infoLine")) + "</div><ul>" + rows + "</ul></article>";
  }

  // ------------------------------------------------------------ what each button sends, by the server's action key.
  // A key that is not here is not offered by the server either (tests/test_panel_inbox.py walks both lists).
  const SEND = {
    allow: (c, el) => post("/api/confirm", {cid: c.room, accept: true}),
    refuse: (c, el) => post("/api/confirm", {cid: c.room, accept: false, reason: (el.querySelector("[data-reason]") || {value: ""}).value}),
    merge: c => post("/api/decide", {cid: c.room, action: "merge"}),
    park: c => post("/api/decide", {cid: c.room, action: "park"}),
    reviewer: c => post("/api/decide", {cid: c.room, action: "reviewer"}),
    fix: c => post("/api/decide", {cid: c.room, action: "fix"}),
    overrule: c => post("/api/decide", {cid: c.room, action: "overrule"}),
    mark_merged: c => post("/api/decide", {cid: c.room, action: "mark_merged"}),
    paid_yes: c => post("/api/decide", {cid: c.room, action: "paid_yes"}),
    paid_no: c => post("/api/decide", {cid: c.room, action: "paid_no"}),
    scratch: c => post("/api/dash/task", Object.assign({action: "dispatch", from_scratch: true}, taskArgs(c))),
    dispatch: c => post("/api/dash/task", Object.assign({action: "dispatch"}, taskArgs(c))),
    newroom: c => post("/api/dash/task", Object.assign({action: "dispatch"}, taskArgs(c))),
    continue: c => post("/api/dash/room", {action: "continue", cid: c.room}),
    close: c => post("/api/dash/task-hold", Object.assign({action: "close"}, taskArgs(c))),
    accept: c => post("/api/dash/task-hold", Object.assign({action: "close"}, taskArgs(c))),
    clear: c => post("/api/dash/task-hold", Object.assign({action: "clear"}, taskArgs(c))),
    resplit: c => edit(c, {action: "split"}),
    split: c => edit(c, {action: "split"}),
    whole: c => edit(c, {action: "whole"}),
    note: (c, el, text) => edit(c, {action: "note", text}),
    reopen: (c, el, text) => edit(c, {action: "note", text, reopen: true}),
    override: (c, el, text, index) => edit(c, {action: "assume", index, text}),
    admit_pack: c => post("/api/packs", {action: "admit", name: c.task}),
    discard_pack: c => post("/api/packs", {action: "discard", name: c.task}),
    keep_server: c => post("/api/sync", {action: "conflict-keep-server", unit: c.task}),
    keep_far: c => post("/api/sync", {action: "conflict-keep-far", unit: c.task}),
    keep_both: c => post("/api/sync", {action: "conflict-keep-both", unit: c.task}),
  };
  // Taking these back is not possible once the room has them, so they ask first; answers have the undo window instead.
  const CONFIRM = {merge: "c_merge", overrule: "c_overrule", mark_merged: "c_mark_merged", scratch: "c_scratch", clear: "c_clear", close: "c_close", accept: "c_close",
                   resplit: "c_split", split: "c_split", whole: "c_whole", admit_pack: "c_admit_pack", discard_pack: "c_discard_pack",
                   keep_server: "c_keep_server", keep_far: "c_keep_far"};
  // These need the owner's own words first: [dialog title, placeholder]. The text is what the file gets.
  const WRITES = {note: ["i_noteTitle", "i_notePh"], reopen: ["i_reopenTitle", "i_reopenPh"], override: ["i_assumeTitle", "i_assumePh"]};
  const HOLD = {allow: true, refuse: true};

  async function openFile(c){
    const d = await get("/api/dash/task?project=" + encodeURIComponent(c.project) + "&task=" + encodeURIComponent(c.task));
    if(d.error) toast(d.error, "bad"); else openRaw(d.raw);
  }

  // After an answer is handed over: what the bridge did with it, from the file it leaves for the panel.
  async function watchResult(c, pending){
    for(let i = 0; i < 12; i++){
      await new Promise(done => setTimeout(done, 2500));
      try{
        const r = (await get("/api/answer/result?cid=" + encodeURIComponent(c.room))).result;
        if(r && r.id === pending){ if(r.state === "refused") toast(t("i_refused", {e: r.text}), "bad"); return; }
      } catch(error){ return; }
    }
  }

  // A decision (/api/decide) is carried out by the bridge on its next tick, which takes seconds to minutes: the page says it was handed
  // over, never "done", and says the outcome when the bridge has written it (`/api/decide/result`, the task page's own reading) - a refusal
  // in red with its reason. 2026-10-26: "merge" on two weak-approval cards answered "Done." and the refusal 96 s later was never shown.
  const DECIDE_OK = ["merged", "parked", "done", "confirmed"];
  async function watchDecision(c, pending, host){
    for(let i = 0; i < 100; i++){
      await new Promise(done => setTimeout(done, 3000));
      let got;
      try{ got = await get("/api/decide/result?cid=" + encodeURIComponent(c.room)); } catch(error){ continue; }
      const r = got && got.result;
      if(!r || r.id !== pending) continue;
      const said = String(r.text || "").replace(/[`*]/g, "").slice(0, 400);
      // `queued`: accepted, and it waits for something the text names (a lane, a place) - neither done nor refused (decide.card_fix)
      const word = r.state === "queued" ? "i_decQueued" : (DECIDE_OK.indexOf(r.state) >= 0 ? "i_decDone" : "i_decRefused");
      toast(t(word, {e: said || r.state}), word === "i_decRefused" ? "bad" : "");
      return host.reload();
    }
    toast(t("i_decSlow"), "bad");
  }

  // The split runs on the lead lane for minutes: say how it ended when it has.
  async function watchSplit(c, host){
    toast(t("i_splitting"));
    for(let i = 0; i < 100; i++){
      await new Promise(done => setTimeout(done, 3000));
      let job;
      try{ job = await get("/api/dash/task-job?project=" + encodeURIComponent(c.project) + "&task=" + encodeURIComponent(c.task)); } catch(error){ continue; }
      if(job.state === "running") continue;
      if(job.state === "none") return toast(t("i_split_lost"), "bad");
      if(job.status === "split") toast(t("i_split_split", {n: (job.stages || []).length}));
      else toast(job.status === "person" ? t("i_split_person", {why: job.why}) : t("i_split_other", {s: job.status, why: job.why}), "bad");
      return host.reload();
    }
    toast(t("i_split_lost"), "bad");
  }

  // An answer is shown as sent at once and handed over when the undo window ends. Undo puts everything back as it was.
  function answer(el, c, button, label, send, host){
    const line = el.querySelector("[data-sent]");
    const controls = Array.prototype.filter.call(el.querySelectorAll(".opts .btn, .acts .btn, .acts input"), x => !x.disabled);
    el.dataset.busy = "1";
    host.hold(1);
    controls.forEach(x => { x.disabled = true; });
    if(button) button.setAttribute("aria-pressed", "true");
    holdAnswer(line, {label, note: t("i_tgNote"), send,
      done: reply => {
        host.hold(-1); el.dataset.busy = "";
        if(el.contains(document.activeElement)) document.activeElement.blur();
        toast(t("i_delivered"));
        host.answered(c);
        if(reply.pending) watchResult(c, reply.pending);
      },
      undo: () => {
        host.hold(-1); el.dataset.busy = "";
        controls.forEach(x => { x.disabled = false; });
        Array.prototype.forEach.call(el.querySelectorAll(".opts .btn"), x => x.setAttribute("aria-pressed", "false"));
        el.querySelectorAll("[data-multi]").forEach(x => { x.disabled = true; });
      }});
  }

  // One action: confirm or ask for words where it needs them, send, say what happened, ask the host to reload.
  async function run(c, key, button, el, host, index){
    let text;
    if(WRITES[key]){
      const old = key === "override" ? (c.assumptions || [])[index] : "";
      text = await ask({action: button.textContent, target: c.task, what: t(WRITES[key][0]), input: {placeholder: t(WRITES[key][1]), value: old || ""}});
      if(!text) return;
    } else if(CONFIRM[key] && !(await ask({action: button.textContent, target: c.task, what: t(CONFIRM[key], {task: c.task}), danger: key !== "merge" && key !== "whole" && key !== "admit_pack"}))) return;
    button.disabled = true;
    let reply;
    try{ reply = await SEND[key](c, el, text, index); } catch(error){ reply = {ok: false, error: String(error)}; }
    button.disabled = false;
    if(!reply || !reply.ok){ toast(t("i_failed", {e: (reply && reply.error) || "?"}), "bad"); return host.reload(); }
    if(reply.queued){ toast(t("i_queued", {n: reply.position || 1})); return host.reload(); }     // a full rig: queued (202), the card says so
    if(reply.pending && (key === "resplit" || key === "split")){ toast(t("i_done")); return watchSplit(c, host); }
    if(reply.pending){ toast(t("i_handed")); host.reload(); return watchDecision(c, reply.pending, host); }
    toast(t("i_done"));
    host.reload();
  }

  async function act(el, c, button, host){
    const key = button.dataset.a;
    if(key === "open") return openFile(c);
    if(key === "text"){
      const box = el.querySelector("[data-text]"), text = box.value.trim();
      if(!text){ box.focus(); return; }
      return answer(el, c, button, text, () => post("/api/ask", {cid: c.room, text}), host);
    }
    if(HOLD[key]) return answer(el, c, button, button.textContent, () => SEND[key](c, el), host);
    if(SEND[key]) return run(c, key, button, el, host, button.dataset.i === undefined ? undefined : Number(button.dataset.i));
  }

  // One listener on `root` for every card inside it. `host`: find(el) -> the card of a `.pcard`, reload(), hold(+1|-1)
  // while an answer waits out its undo window, answered(card) once it was handed over.
  function wire(root, host){
    root.addEventListener("click", event => {
      const el = event.target.closest(".pcard");
      const button = event.target.closest("button");
      if(!el || !button || button.disabled) return;
      const c = host.find(el);
      if(!c) return;
      if(button.dataset.opt !== undefined){
        if(c.ask.multi){
          button.setAttribute("aria-pressed", button.getAttribute("aria-pressed") === "true" ? "false" : "true");
          const picked = el.querySelectorAll(".opts [aria-pressed=true]").length, done = el.querySelector("[data-multi]");
          done.disabled = !picked; done.textContent = t("a_done", {n: picked});
          return;
        }
        const i = Number(button.dataset.opt);
        return answer(el, c, button, c.ask.options[i], () => post("/api/ask", {cid: c.room, choice: [i]}), host);
      }
      if(button.dataset.multi !== undefined){
        const picks = Array.prototype.map.call(el.querySelectorAll(".opts [aria-pressed=true]"), x => Number(x.dataset.opt));
        return answer(el, c, null, picks.map(i => c.ask.options[i]).join("; "), () => post("/api/ask", {cid: c.room, choice: picks}), host);
      }
      if(button.dataset.a) act(el, c, button, host);
    });
  }

  return {html, infoHtml, wire, run, openFile, reason: reasonText, reasonWords, deciding, clock, taskSays, fold, href, ago: ageWord, SEND, HOLD};
})();
