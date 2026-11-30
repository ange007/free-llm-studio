// taskctl.js - the owner's controls on the project list and its task rows: run a task now (with a lane, and "start anyway" where the dispatcher
// has an owner override), edit or move a task file, queue or reject a proposal (`/proposed`), pause and resume a task or a project, and make a new
// project or take in (adopt) a folder that is already there - the new-project form offers it for a name that exists. Needs panel.js (esc, t, addDict,
// get, post, ask, toast, foreign). A page asks for the buttons (`TaskCtl.taskButtons`, `TaskCtl.projectButtons`), wires its root once
// (`TaskCtl.wire(root, {reload})`) and `TaskCtl.newProject({reload})` opens the form behind its own button. Every write is a POST with the panel
// token to the endpoints the server already guards: this file decides nothing a gate decides, it shows which gate said no.

addDict({
  uk: {
    tc_cancel: "скасувати", tc_loading: "Читаю…", tc_load_fail: "Не вдалося: сервер не відповів.", tc_save: "зберегти", tc_close: "закрити",
    tc_run_btn: "запустити", tc_edit_btn: "редагувати", tc_pause: "пауза", tc_resume: "відновити", tc_resume_project: "відновити проєкт",
    tc_run_title: "Запустити задачу зараз", tc_lane: "Лінія (lane)", tc_lane_auto: "автоматично ({lane})",
    tc_gates_ok: "Усі перевірки диспетчера пройдено: {n}.", tc_run: "запустити", tc_anyway: "запустити попри це", tc_starting: "Запускаю…",
    tc_started: "{task}: відкрито кімнату {cid}.", tc_queued: "{task}: у черзі (№{n}) - наступний вільний лейн твій.", tc_cleared_note: "Позначку знято (cleared_on записано), але запуск відхилено далі.",
    tc_g_paused: "Шлюз", tc_g_task: "Файл задачі", tc_g_hold: "Утримання або парк", tc_g_ticked: "Чекбокси", tc_g_check: "Перевірка задачі",
    tc_g_room: "Кімнати й лінії", tc_g_preflight: "Проєкт готовий", tc_g_lane: "Лінія", tc_g_carry: "Тест етапу 0", tc_g_origin: "Основа гілки",
    tc_g_override: "Дозвіл", tc_g_other: "Відмова",
    tc_o_clear: "«Запустити попри це» запише cleared_on у файл задачі (власний важіль власника в диспетчера, використовується раз) і запустить; решту перевірок буде запитано знову.",
    tc_o_owner: "«Запустити попри це» піде попереду раундів виправлень, що чекають на лінію; більше нічого не знімається.",
    tc_edit_title: "Редагувати задачу", tc_title: "Назва", tc_goal: "Текст під назвою (мета, чекбокси, розділи)", tc_accept: "Приймання (одне речення, яке можна перевірити)",
    tc_evidence: "Докази (один факт із шляхом у проєкті на рядок)", tc_files: "Файли, яких торкається зміна (через кому)", tc_check: "Перевірка (одна команда: червона до зміни, зелена після)",
    tc_prio: "Пріоритет (важливість)", tc_deps: "Залежить від (id через кому)", tc_where: "Де лежить задача", tc_note: "Причина або підсумок",
    tc_s_queue: "черга (docs/TASKS)", tc_s_proposed: "пропозиції (proposed)", tc_s_done: "закриті (done)", tc_s_rejected: "відхилені (rejected)",
    tc_sev_critical: "критична", tc_sev_major: "велика", tc_sev_moderate: "помірна", tc_sev_minor: "дрібна",
    tc_q_btn: "у чергу", tc_q_wait: "ставлю в чергу…", tc_q_done: "{task}: у черзі.", tc_q_many: "У чергу поставлено: {ok} із {n}.", tc_q_not: "Не поставлено в чергу: {list}",
    tc_q_ask: "Поставити в чергу задач: {n}? Диспетчер візьме їх у роботу за важливістю. Кожна — окремий коміт у дереві свого проєкту.",
    tc_rj_btn: "відхилити", tc_rj_title: "Відхилити пропозицію", tc_rj_what: "Задача піде в docs/TASKS/rejected разом із причиною; з редагування її можна повернути.",
    tc_rj_reason: "Причина відхилення (обов'язкова)", tc_rj_done: "{task}: відхилено.", tc_open_btn: "відкрити",
    tc_saved: "{task}: збережено, коміт {commit}.", tc_edit_hint: "Одна зміна — один коміт у дереві проєкту, без push. Поки над задачею працює кімната, редагувати не можна.",
    tc_pause_task: "Поставити задачу на паузу", tc_pause_project: "Поставити проєкт на паузу",
    tc_pause_task_what: "На цій задачі не відкриється жодна кімната, а кімнати rig, що вже працюють, буде призупинено.",
    tc_pause_project_what: "У цьому проєкті не відкриється жодна кімната.",
    tc_why: "Причина (необов'язково)", tc_hours: "Годин (не заповнено: за налаштуванням, до 72)", tc_pause_rooms: "призупинити й кімнати, що вже працюють у проєкті",
    tc_paused: "{target}: на паузі.", tc_resume_what: "Зняти паузу: диспетчер знову зможе відкривати кімнати.", tc_resumed: "{target}: паузу знято.",
    tc_how: "Скільки", tc_for_hours: "на кілька годин (до 72)", tc_until_resume: "доки я не відновлю",
    tc_held_open: "пауза без строку", tc_held_until: "пауза до {when}", tc_paused_open: "{target}: на паузі, доки ти не відновиш.",
    tc_np_btn: "новий проєкт", tc_np_title: "Новий проєкт", tc_np_name: "Назва (одне слово: a-z 0-9 . _ @ -)",
    tc_np_initbranch: "Початкова гілка (не заповнено: main)",
    tc_np_hint: "Тека створюється просто в корені проєктів; поза ним нічого не створюється й не клонується. Назва, що вже є, відхиляється.",
    tc_np_preview: "переглянути", tc_np_create: "створити", tc_np_path: "Буде створено", tc_np_files: "Файли: {files}",
    tc_np_git: "git init, гілка {branch}, перший коміт; нічого не відправляється.",
    tc_np_store: "Задачі проєкту з першого ж пишуться в його сховище завдань (refs/rig/tasks), docs/TASKS не трекається.",
    tc_np_auto: "Автоматизація проєкту вимкнена, поки її не ввімкнено в налаштуваннях проєкту.",
    tc_np_later: "Тут не робиться, потрібне окремо:", tc_np_nd_hooks: "охоронні хуки кімнат (oh-hooks-apply)", tc_np_nd_suite: "набір тестів проєкту",
    tc_np_nd_stack: "стек на VM 105 (sk-run)", tc_np_nd_automation: "рівень автоматизації (поки вимкнено)", tc_np_done: "Проєкт {name} створено.",
    tc_np_source: "Звідки", tc_np_src_empty: "порожній: файли завантажу через SFTP", tc_np_src_git: "з git (клонувати)", tc_np_url: "Адреса git (https://, ssh:// або git@host:; без пароля в ній)",
    tc_np_branch: "Гілка (не обов'язково)", tc_np_user: "Користувач для токена (не обов'язково)", tc_np_token: "Токен (не обов'язково; йде лише в сховище секретів хоста застосунків)",
    tc_np_token_https: "Токен для приватного репозиторію вводиться лише через https.", tc_np_will_clone: "Клонувати {url}, гілка {branch}, на хості застосунків.",
    tc_np_mirror: "Дзеркало в /srv/git: {mirror} (mirror-sync зробить його сам).", tc_np_cred: "Токен користувача {user} - у сховище секретів, не в адресу.",
    tc_np_clone: "клонувати", tc_np_cloning: "Клоную на хості застосунків…", tc_np_cloned: "Проєкт {name} склоновано.",
    tc_np_upload: "Файли - через SFTP (сторінка «Синхронізація і файли»), коли доступ увімкнено.",
    tc_np_src_storage: "зі сховища (скопіювати)", tc_np_remote: "Сховище (назва зі сторінки «Сховища»)", tc_np_rpath: "Шлях у сховищі",
    tc_np_will_copy: "Скопіювати {spec} ({mb} МБ, файлів: {files}) на хост застосунків (вільно {free} ГБ); далі - pull за розкладом, який задаси.",
    tc_np_copy: "скопіювати", tc_c_no_storage: "Потрібна назва сховища зі сторінки «Сховища» і шлях у ньому без `..`.", tc_c_too_big: "{name} не вміститься: {why}",
    tc_ad_exists: "Тека {name} уже є. Її можна взяти в rig як є: додається лише те, чого бракує.", tc_ad_git_init: "git init, гілка {branch}, перший коміт усієї теки; нічого не відправляється.",
    tc_ad_git_present: "git уже є: один коміт лише файлів ігнорування, решта змін лишається як є.", tc_ad_add: "{file}: додати {lines}",
    tc_ad_nothing: "Тут уже є все потрібне: нічого не зміниться.", tc_ad_go: "взяти в rig", tc_ad_done: "{name}: узято.", tc_ad_same: "{name}: нічого не змінено.",
    tc_c_missing: "Теки {name} у корені проєктів немає.",
    tc_c_bad_action: "Невідома дія.", tc_c_invalid: "Назва — одне слово з маленьких літер, цифр і . _ @ - , з літери, 2-41 символ, наприклад shop-api.",
    tc_c_reserved: "{name} не може бути назвою проєкту: це контейнер або службова тека.", tc_c_exists: "{name} уже є: поверх нічого не створюю.",
    tc_c_no_root: "Корінь проєктів на цьому хості недоступний.", tc_c_stale: "Те, що буде створено, змінилося після перегляду: переглянь ще раз.",
    tc_c_failed: "Проєкт {name} створити не вдалося; усе зроблене прибрано.",
    tc_c_bad_source: "Джерело git не таке, яке rig клонує: https:// без пароля в адресі, ssh:// або git@host:.", tc_c_tls: "Токен вводиться лише через https.", tc_c_host: "Хост застосунків не створив {name}: {why}",
    tc_c_working: "Над цією задачею працює кімната: зміни зараз заборонені.", tc_c_bad_ref: "Яка задача в якому проєкті?",
    tc_c_no_task: "Такого файлу задачі в проєкті немає.", tc_c_duplicate: "Ідентифікатор задачі є більш ніж в одному місці: {names}. Прибери зайве вручну.",
    tc_c_bad_target: "Перенести можна лише в: {values}.", tc_c_bad_title: "Потрібна назва: один рядок, не довший за {limit} символів.",
    tc_c_bad_goal: "Текст довший за {limit} символів.", tc_c_no_acceptance: "Потрібне приймання: одне речення, яке можна перевірити.",
    tc_c_bad_severity: "Пріоритет має бути одним із: {values}.", tc_c_self_depends: "Задача не може залежати від самої себе.",
    tc_c_unknown_depends: "Таких задач у проєкті немає: {names}.", tc_c_cycle: "Ці залежності змусили б задачі чекати одна одну назавжди.",
    tc_c_need_reason: "Для відхилення потрібна причина.", tc_c_no_front: "У файлі немає шапки: поля тут змінити не можна.",
    tc_c_held: "{project} - власне дерево рига, rig-ship тримає його на встановленому коміті: панель там нічого не комітить. Його задачі переносять у репозиторії рига (rig-ops proposal_decide).",
    tc_c_target_exists: "{path} уже існує: нічого не перезаписую.", tc_c_unchanged: "Нічого не змінилося.", tc_c_commit: "Зміну не закомічено: {why}", tc_c_not_ready: "Задача не готова до черги: {reasons}",
    tc_c_bad_evidence: "Докази - щонайбільше {limit} пунктів, кожен один рядок до {chars} символів.", tc_c_bad_files: "Файли - щонайбільше {limit} шляхів відносно проєкту, через кому, без `..`.",
    tc_c_bad_check: "Перевірка - одна команда до {chars} символів.", tc_c_not_draft: "Виправлення пропонується лише для запропонованої задачі; ця лежить у {state}.",
    tc_c_fix_unavailable: "Лінія lead не відповіла: {why}", tc_c_fix_unreadable: "Лінія lead відповіла без полів, які можна застосувати.",
    tc_c_fix_none: "Лінія lead не запропонувала зміни, яку прийме редагування ({why}).",
    tc_fx_btn: "запропонувати виправлення", tc_fx_title: "Виправлення для черги", tc_fx_wait: "Питаю лінію lead, що змінити, щоб задача пройшла перевірку готовності… (до 4 хв; нічого не записується)",
    tc_fx_apply: "застосувати", tc_fx_ready: "Після цієї зміни задача проходить перевірку готовності: її можна ставити в чергу.",
    tc_fx_left: "Перевірка готовності й після цієї зміни каже:", tc_fx_already: "Задача вже проходить перевірку готовності: виправляти нічого.",
    tc_fx_applied: "{task}: виправлення застосовано, коміт {commit}.",
  },
  en: {
    tc_cancel: "cancel", tc_loading: "Reading…", tc_load_fail: "Failed: the server did not answer.", tc_save: "save", tc_close: "close",
    tc_run_btn: "run", tc_edit_btn: "edit", tc_pause: "pause", tc_resume: "resume", tc_resume_project: "resume the project",
    tc_run_title: "Run the task now", tc_lane: "Lane", tc_lane_auto: "automatic ({lane})",
    tc_gates_ok: "Every dispatcher check passed: {n}.", tc_run: "run", tc_anyway: "start anyway", tc_starting: "Starting…",
    tc_started: "{task}: room {cid} opened.", tc_queued: "{task}: queued (#{n}) - the next free lane is yours.", tc_cleared_note: "The mark is cleared (cleared_on written), but the start was refused further on.",
    tc_g_paused: "Gateway", tc_g_task: "Task file", tc_g_hold: "Hold or park", tc_g_ticked: "Boxes", tc_g_check: "The task's check",
    tc_g_room: "Rooms and lanes", tc_g_preflight: "Project ready", tc_g_lane: "Lane", tc_g_carry: "Stage-0 test", tc_g_origin: "Branch base",
    tc_g_override: "Override", tc_g_other: "Refused",
    tc_o_clear: "\"Start anyway\" writes cleared_on in the task file (the owner's own lever with the dispatcher, used once) and then runs it; the other checks are asked again.",
    tc_o_owner: "\"Start anyway\" goes ahead of the fix rounds waiting for a lane; nothing else is lifted.",
    tc_edit_title: "Edit the task", tc_title: "Title", tc_goal: "Text under the title (goal, boxes, sections)", tc_accept: "Acceptance (one checkable sentence)",
    tc_evidence: "Evidence (one fact with a path in the project per line)", tc_files: "Files the change touches (comma separated)", tc_check: "Check (one command: red before the change, green after)",
    tc_prio: "Priority (severity)", tc_deps: "Depends on (ids, comma separated)", tc_where: "Where the task lives", tc_note: "Reason or outcome",
    tc_s_queue: "queue (docs/TASKS)", tc_s_proposed: "proposed", tc_s_done: "done", tc_s_rejected: "rejected",
    tc_sev_critical: "critical", tc_sev_major: "major", tc_sev_moderate: "moderate", tc_sev_minor: "minor",
    tc_q_btn: "queue it", tc_q_wait: "queueing…", tc_q_done: "{task}: queued.", tc_q_many: "Queued: {ok} of {n}.", tc_q_not: "Not queued: {list}",
    tc_q_ask: "Queue {n} tasks? The dispatcher takes them up by severity. Each one is its own commit in its project's tree.",
    tc_rj_btn: "reject", tc_rj_title: "Reject the proposal", tc_rj_what: "The task goes to docs/TASKS/rejected with its reason; the edit form can bring it back.",
    tc_rj_reason: "Reason for rejecting (required)", tc_rj_done: "{task}: rejected.", tc_open_btn: "open",
    tc_saved: "{task}: saved, commit {commit}.", tc_edit_hint: "One change is one commit in the project's tree, never pushed. While a room works the task it cannot be edited.",
    tc_pause_task: "Pause the task", tc_pause_project: "Pause the project",
    tc_pause_task_what: "No room is opened on this task, and the rig's rooms already working on it are paused.",
    tc_pause_project_what: "No room is opened in this project.",
    tc_why: "Reason (optional)", tc_hours: "Hours (empty: the setting's default, at most 72)", tc_pause_rooms: "also pause the rooms already working in the project",
    tc_paused: "{target}: paused.", tc_resume_what: "Lift the pause: the dispatcher may open rooms again.", tc_resumed: "{target}: pause lifted.",
    tc_how: "How long", tc_for_hours: "for a number of hours (at most 72)", tc_until_resume: "until I resume",
    tc_held_open: "paused, no end", tc_held_until: "paused until {when}", tc_paused_open: "{target}: paused until you resume it.",
    tc_np_btn: "new project", tc_np_title: "New project", tc_np_name: "Name (one word: a-z 0-9 . _ @ -)",
    tc_np_initbranch: "Initial branch (empty: main)",
    tc_np_hint: "The folder is made directly in the projects root; nothing is created or cloned outside it. A name that already exists is refused.",
    tc_np_preview: "preview", tc_np_create: "create", tc_np_path: "Will be created", tc_np_files: "Files: {files}",
    tc_np_git: "git init, branch {branch}, a first commit; nothing is pushed.",
    tc_np_store: "The project's tasks are written to its task store (refs/rig/tasks) from the very first one; docs/TASKS is not tracked.",
    tc_np_auto: "The project's automation is off until it is switched on in the project's settings.",
    tc_np_later: "Not done here, needed separately:", tc_np_nd_hooks: "the rooms' guard hooks (oh-hooks-apply)", tc_np_nd_suite: "the project's test suite",
    tc_np_nd_stack: "the stack on VM 105 (sk-run)", tc_np_nd_automation: "the automation level (off for now)", tc_np_done: "Project {name} created.",
    tc_np_source: "Source", tc_np_src_empty: "empty: I will upload the files over SFTP", tc_np_src_git: "from git (clone)", tc_np_url: "Git address (https://, ssh:// or git@host:; no password in it)",
    tc_np_branch: "Branch (optional)", tc_np_user: "User of the token (optional)", tc_np_token: "Token (optional; it goes only to the app host's secret store)",
    tc_np_token_https: "A token for a private repository is typed only over https.", tc_np_will_clone: "Clone {url}, branch {branch}, on the app host.",
    tc_np_mirror: "Mirror in /srv/git: {mirror} (mirror-sync makes it by itself).", tc_np_cred: "The token of {user} goes to the secret store, not into the address.",
    tc_np_clone: "clone", tc_np_cloning: "Cloning on the app host…", tc_np_cloned: "Project {name} cloned.",
    tc_np_upload: "The files: over SFTP (the \"Sync and files\" page) once access is on.",
    tc_np_src_storage: "from a storage (copy)", tc_np_remote: "Storage (a name from the Storages page)", tc_np_rpath: "Path in the storage",
    tc_np_will_copy: "Copy {spec} ({mb} MB, {files} files) to the app host ({free} GB free); then pull on the schedule you set.",
    tc_np_copy: "copy", tc_c_no_storage: "A storage name from the Storages page and a path in it with no `..`.", tc_c_too_big: "{name} does not fit: {why}",
    tc_ad_exists: "The folder {name} exists. It can be taken in as it is: only what is missing is added.", tc_ad_git_init: "git init, branch {branch}, a first commit of the whole folder; nothing is pushed.",
    tc_ad_git_present: "git is there: one commit of the ignore files only, every other change stays as it is.", tc_ad_add: "{file}: add {lines}",
    tc_ad_nothing: "Everything needed is already here: nothing will change.", tc_ad_go: "take in", tc_ad_done: "{name}: taken in.", tc_ad_same: "{name}: nothing changed.",
    tc_c_missing: "There is no folder {name} in the projects root.",
    tc_c_bad_action: "Unknown action.", tc_c_invalid: "A name is one word of lower-case letters, digits and . _ @ - starting with a letter, 2-41 characters, for example shop-api.",
    tc_c_reserved: "{name} cannot be a project name: it is a container or a tool folder.", tc_c_exists: "{name} already exists: nothing is created over it.",
    tc_c_no_root: "The projects root is not available on this host.", tc_c_stale: "What would be created has changed since the preview: preview again.",
    tc_c_failed: "The project {name} could not be created; whatever was made has been removed.",
    tc_c_bad_source: "The git source is not one the rig clones: https:// with no password in the address, ssh:// or git@host:.", tc_c_tls: "A token is typed only over https.", tc_c_host: "The app host did not make {name}: {why}",
    tc_c_working: "A room is working on this task: changes are off for now.", tc_c_bad_ref: "Which task, in which project?",
    tc_c_no_task: "The project has no such task file.", tc_c_duplicate: "The task id exists in more than one place: {names}. Remove one by hand.",
    tc_c_bad_target: "It can only be moved to: {values}.", tc_c_bad_title: "A title is needed: one line, at most {limit} characters.",
    tc_c_bad_goal: "The text is longer than {limit} characters.", tc_c_no_acceptance: "The acceptance is needed: one checkable sentence.",
    tc_c_bad_severity: "The priority must be one of: {values}.", tc_c_self_depends: "A task cannot depend on itself.",
    tc_c_unknown_depends: "These tasks do not exist in the project: {names}.", tc_c_cycle: "These dependencies would make tasks wait for each other for good.",
    tc_c_need_reason: "A rejection needs its reason.", tc_c_no_front: "The file has no front matter: its fields cannot be changed here.",
    tc_c_held: "{project} is the rig's own tree, held at the installed commit by rig-ship: the panel commits nothing there. Its tasks are moved in the rig's repository (rig-ops proposal_decide).",
    tc_c_target_exists: "{path} already exists: nothing is overwritten.", tc_c_unchanged: "Nothing changed.", tc_c_commit: "The change was not committed: {why}", tc_c_not_ready: "The task is not ready for the queue: {reasons}",
    tc_c_bad_evidence: "The evidence is at most {limit} items, each one line of at most {chars} characters.", tc_c_bad_files: "The files are at most {limit} paths relative to the project, comma separated, with no `..`.",
    tc_c_bad_check: "The check is one command of at most {chars} characters.", tc_c_not_draft: "Only a proposed task gets a suggested fix; this one is in {state}.",
    tc_c_fix_unavailable: "The lead lane did not answer: {why}", tc_c_fix_unreadable: "The lead lane answered with no fields to apply.",
    tc_c_fix_none: "The lead lane proposed no change the edit door takes ({why}).",
    tc_fx_btn: "suggest a fix", tc_fx_title: "A fix for the queue", tc_fx_wait: "Asking the lead lane what to change so the task passes the readiness check… (up to 4 min; nothing is written)",
    tc_fx_apply: "apply", tc_fx_ready: "With this change the task passes the readiness check: it can be queued.",
    tc_fx_left: "The readiness check still says, after this change:", tc_fx_already: "The task already passes the readiness check: nothing to fix.",
    tc_fx_applied: "{task}: fix applied, commit {commit}.",
  },
});

const TaskCtl = (() => {
  const WHO = "owner";
  const enc = encodeURIComponent;

  // What a refusal says: the page's own words for its code (filled from `values`), else the server's sentence as it came.
  function said(reply){
    const key = "tc_c_" + (reply && reply.code);
    return reply && reply.code && t(key) !== key ? esc(t(key, reply.values || {})) : foreign((reply && reply.error) || "?");
  }

  // One dialog: a title, a body, a line that says what happened, and a row of buttons. `acts` redraws the row.
  function modal(title, wide){
    const dialog = document.createElement("dialog");
    dialog.className = "ask" + (wide ? " wide" : "");
    dialog.innerHTML = "<form class=in method=dialog onsubmit='return false'><h3>" + esc(title) + "</h3><div data-body></div><div class=said data-said></div><div class=acts data-acts></div></form>";
    dialog.addEventListener("close", () => dialog.remove());
    document.body.appendChild(dialog);
    const box = {
      el: dialog,
      f: name => dialog.querySelector("[data-f=" + name + "]"),
      body: html => { dialog.querySelector("[data-body]").innerHTML = html; },
      say: (html, fine) => { const line = dialog.querySelector("[data-said]"); line.className = "said" + (fine ? " fine" : ""); line.innerHTML = html; },
      close: () => dialog.close(),
      acts: list => {
        const row = dialog.querySelector("[data-acts]");
        row.innerHTML = list.map((a, i) => "<button type=button data-i=" + i + (a.cls ? " class=" + a.cls : "") + (a.off ? " disabled" : "") + ">" + esc(a.label) + "</button>").join("");
        row.querySelectorAll("button").forEach(button => { button.onclick = () => list[Number(button.dataset.i)].run(); });
      },
    };
    dialog.showModal();
    return box;
  }

  // The page does not redraw a row that holds the focus (`patchKeyed`'s `keep`), and a closed dialog gives the focus back to the button that opened it:
  // let go of it, or the row would show the old state until the owner clicked elsewhere.
  const done = (opts, text) => {
    toast(text);
    if(document.activeElement && document.activeElement.blur) document.activeElement.blur();
    if(opts && opts.reload) opts.reload();
  };

  // ------------------------------------------------------------ run now
  const gateRow = g => "<div class=gate><b>" + esc(t("tc_g_" + g.gate) === "tc_g_" + g.gate ? t("tc_g_other") : t("tc_g_" + g.gate)) + ":</b> " + foreign(g.why) + "</div>";

  function drawRun(box, project, task, info, opts, lane){
    const bad = info.gates.filter(g => !g.ok), first = bad[0], override = first ? first.override : "";
    const options = "<option value=''>" + esc(t("tc_lane_auto", {lane: info.default_lane || "?"})) + "</option>" +
      info.lanes.map(l => "<option value='" + esc(l) + "'" + (l === lane ? " selected" : "") + ">" + esc(l) + "</option>").join("");
    box.body("<p class=what><span class=target>" + esc(task) + "</span></p><label class=f for=tc-lane>" + esc(t("tc_lane")) + "</label>" +
      "<select id=tc-lane data-f=lane>" + options + "</select>" + (info.default_why ? "<p class=sub>" + foreign(info.default_why) + "</p>" : "") +
      (bad.length ? bad.map(gateRow).join("") : "<p class=sub>" + esc(t("tc_gates_ok", {n: info.gates.length})) + "</p>") +
      (info.cleared_on ? "<p class=sub>" + esc(t("tc_cleared_note")) + "</p>" : ""));
    box.say(override ? esc(t("tc_o_" + override)) : "", true);
    const start = why => () => startRun(box, project, task, info, opts, why);
    const acts = [{label: t("tc_cancel"), run: box.close}];
    if(!first) acts.push({label: t("tc_run"), cls: "go", run: start("")});
    else if(override) acts.push({label: t("tc_anyway"), cls: "danger", run: start(override)});
    box.acts(acts);
  }

  async function startRun(box, project, task, info, opts, override){
    const lane = box.f("lane").value;
    box.say(esc(t("tc_starting")), true);
    let reply;
    try{ reply = await post("/api/dash/task", Object.assign({action: "dispatch", project, task}, lane ? {lane} : {}, override ? {override} : {})); }
    catch(error){ return box.say(esc(t("tc_load_fail"))); }
    if(reply.queued){ box.close(); return done(opts, t("tc_queued", {task, n: reply.position || 1})); }    // a full rig: the owner-start queue (202)
    if(reply.ok){ box.close(); return done(opts, t("tc_started", {task, cid: String(reply.cid || "").slice(0, 8)})); }
    // refused: which gate said no, and "start anyway" only where the dispatcher has an owner override for it
    const refused = reply.gate ? {gate: reply.gate, ok: false, why: reply.error || "", override: reply.override || ""} : null;
    if(!refused) return box.say(said(reply));
    drawRun(box, project, task, Object.assign({}, info, {gates: [refused], cleared_on: reply.cleared_on || ""}), opts, lane);
  }

  async function runNow(project, task, opts){
    const box = modal(t("tc_run_title"));
    box.say(esc(t("tc_loading")), true);
    box.acts([{label: t("tc_cancel"), run: box.close}]);
    let info;
    try{ info = await get("/api/dash/run-options?project=" + enc(project) + "&task=" + enc(task)); }
    catch(error){ return box.say(esc(t("tc_load_fail"))); }
    drawRun(box, project, task, info, opts, "");
  }

  // ------------------------------------------------------------ edit and move
  async function edit(project, task, opts){
    const box = modal(t("tc_edit_title"), true);
    box.say(esc(t("tc_loading")), true);
    box.acts([{label: t("tc_cancel"), run: box.close}]);
    let d;
    try{ d = await get("/api/dash/task-edit?project=" + enc(project) + "&task=" + enc(task)); }
    catch(error){ return box.say(esc(t("tc_load_fail"))); }
    const field = (id, label, control) => "<label class=f for=tc-e-" + id + ">" + esc(label) + "</label>" + control;
    const options = (items, now, word) => items.map(v => "<option value='" + esc(v) + "'" + (v === now ? " selected" : "") + ">" + esc(word(v)) + "</option>").join("");
    box.body("<p class=sub><span class=target>" + esc(task) + "</span> " + esc(d.path) + "</p>" +
      field("title", t("tc_title"), "<input type=text id=tc-e-title data-f=title maxlength=200 value='" + esc(d.title) + "'>") +
      field("goal", t("tc_goal"), "<textarea id=tc-e-goal data-f=goal class=tall>" + esc(d.goal) + "</textarea>") +
      field("accept", t("tc_accept"), "<input type=text id=tc-e-accept data-f=acceptance value='" + esc(d.acceptance) + "'>") +
      ("evidence" in d ? field("evidence", t("tc_evidence"), "<textarea id=tc-e-evidence data-f=evidence>" + esc(d.evidence.join("\n")) + "</textarea>") +
        field("files", t("tc_files"), "<input type=text id=tc-e-files data-f=files value='" + esc((d.files || []).join(", ")) + "'>") +
        field("check", t("tc_check"), "<input type=text id=tc-e-check data-f=check value='" + esc(d.check || "") + "'>") : "") +
      field("sev", t("tc_prio"), "<select id=tc-e-sev data-f=severity>" + (d.severity ? "" : "<option value='' selected>—</option>") +
        options(d.severities, d.severity, v => t("tc_sev_" + v)) + "</select>") +
      field("deps", t("tc_deps"), "<input type=text id=tc-e-deps data-f=depends_on list=tc-e-others value='" + esc(d.depends_on.join(", ")) + "'>" +
        "<datalist id=tc-e-others>" + d.others.map(v => "<option value='" + esc(v) + "'>").join("") + "</datalist>") +
      field("to", t("tc_where"), "<select id=tc-e-to data-f=to>" + options(d.states, d.state, v => t("tc_s_" + v)) + "</select>") +
      "<div data-note hidden>" + field("note", t("tc_note"), "<input type=text id=tc-e-note data-f=note maxlength=1000>") + "</div>" +
      "<p class=sub>" + esc(t("tc_edit_hint")) + "</p>");
    const note = box.el.querySelector("[data-note]"), to = box.f("to");
    to.onchange = () => { note.hidden = !(to.value === "rejected" || to.value === "done") || to.value === d.state; };
    box.say("", true);
    box.acts([{label: t("tc_cancel"), run: box.close}, {label: t("tc_save"), cls: "go", run: async () => {
      box.say(esc(t("tc_loading")), true);
      let reply;
      try{
        // evidence, files and check only when the form read them (a server that has no such fields is not sent them)
        const brief = "evidence" in d ? {evidence: box.f("evidence").value.split("\n"), files: box.f("files").value, check: box.f("check").value} : {};
        reply = await post("/api/dash/task-edit", Object.assign({project, task, title: box.f("title").value, goal: box.f("goal").value, acceptance: box.f("acceptance").value},
          brief, {severity: box.f("severity").value, depends_on: box.f("depends_on").value, to: to.value, note: box.f("note").value}));
      } catch(error){ return box.say(esc(t("tc_load_fail"))); }
      if(!reply.ok) return box.say(said(reply));
      box.close();
      done(opts, t("tc_saved", {task, commit: reply.commit}));
    }}]);
  }

  // ------------------------------------------------------------ queue and reject (the Proposals page)
  // The same endpoint as the edit form (`POST /api/dash/task-edit`, one owner commit per move), asked for one move only.
  const moveTo = async (project, task, body) => {
    try{ return await post("/api/dash/task-edit", Object.assign({project, task}, body)); } catch(error){ return {ok: false, error: t("tc_load_fail")}; }
  };
  // What a refusal says as plain text (a toast sets textContent): the page's own words for its code, else the server's sentence.
  const saidPlain = reply => {
    const key = "tc_c_" + (reply && reply.code);
    return reply && reply.code && t(key) !== key ? t(key, reply.values || {}) : String((reply && reply.error) || "?");
  };

  // `items`: `{project, task}` or a list of them. Each is moved in turn (one commit each); one that is refused (no acceptance, a room at work) does not stop
  // the others, and is told by name at the end. Several at once are asked about first: that is work for the dispatcher.
  async function queue(items, opts){
    const list = Array.isArray(items) ? items : [items];
    if(!list.length) return;
    if(list.length > 1 && !(await ask({action: t("tc_q_btn"), target: String(list.length), what: t("tc_q_ask", {n: list.length})}))) return;
    let ok = 0;
    const refused = [];
    for(const item of list){
      const reply = await moveTo(item.project, item.task, {to: "queue"});      // not ready (`taskready`): refused and told by name - the panel has no "anyway"
      if(reply.ok) ok++; else refused.push(item.task + " (" + saidPlain(reply) + ")");
    }
    if(!refused.length) return done(opts, list.length === 1 ? t("tc_q_done", {task: list[0].task}) : t("tc_q_many", {ok, n: list.length}));
    toast((ok ? t("tc_q_many", {ok, n: list.length}) + " " : "") + t("tc_q_not", {list: refused.join("; ")}), "bad");
    if(opts && opts.reload) opts.reload();
  }

  // A rejection carries its reason (taskedit refuses one without): asked here, written to the file's `outcome:`.
  function reject(project, task, opts){
    const box = modal(t("tc_rj_title"));
    box.body("<p class=what><span class=target>" + esc(task) + "</span> " + esc(t("tc_rj_what")) + "</p><label class=f for=tc-rj-note>" + esc(t("tc_rj_reason")) + "</label>" +
      "<input type=text id=tc-rj-note data-f=note maxlength=1000 autocomplete=off>");
    box.say("", true);
    const go = async () => {
      const note = box.f("note").value.trim();
      if(!note) return box.say(esc(t("tc_c_need_reason")));
      box.say(esc(t("tc_loading")), true);
      const reply = await moveTo(project, task, {to: "rejected", note});
      if(!reply.ok) return box.say(said(reply));
      box.close();
      done(opts, t("tc_rj_done", {task}));
    };
    box.acts([{label: t("tc_cancel"), run: box.close}, {label: t("tc_rj_btn"), cls: "danger", run: go}]);
    box.f("note").onkeydown = event => { if(event.key === "Enter"){ event.preventDefault(); go(); } };
    box.f("note").focus();
  }

  // ------------------------------------------------------------ suggest a fix (a not-ready draft)
  // `POST /api/dash/task-fix-suggest` writes nothing: the lead lane drafts the fields, the server checks the draft again (`taskready`) and answers the diff
  // and what is still wrong. "apply" sends those fields to the edit door (`/api/dash/task-edit`), one owner commit; nothing is applied without the press.
  const diffHtml = text => "<pre class=diff data-fx-diff>" + String(text || "").replace(/\n$/, "").split("\n").map(line =>
    /^\+(?!\+\+ )/.test(line) ? "<ins>" + esc(line) + "</ins>" : /^-(?!-- )/.test(line) ? "<del>" + esc(line) + "</del>" : esc(line)).join("\n") + "</pre>";
  const leftHtml = found => {
    const left = (found || []).filter(f => !f.note);
    return left.length ? "<p class=sub>" + esc(t("tc_fx_left")) + "</p><ul class=pwhy data-fx-left>" + left.map(f => "<li>" + esc(f.text[lang] || f.text.en) + "</li>").join("") + "</ul>"
      : "<p class=sub data-fx-ready>" + esc(t("tc_fx_ready")) + "</p>";
  };
  async function suggestFix(project, task, opts){
    const box = modal(t("tc_fx_title"), true);
    box.body("<p class=what><span class=target>" + esc(task) + "</span></p>");
    box.say(esc(t("tc_fx_wait")), true);
    box.acts([{label: t("tc_cancel"), run: box.close}]);
    let reply;
    try{ reply = await post("/api/dash/task-fix-suggest", {project, task}); } catch(error){ return box.say(esc(t("tc_load_fail"))); }
    if(!box.el.open) return;                              // closed while the lane thought
    if(!reply.ok) return box.say(said(reply));
    if(reply.already) return box.say(esc(t("tc_fx_already")), true);
    box.body("<p class=what><span class=target>" + esc(task) + "</span> " + esc(reply.path) + "</p>" + diffHtml(reply.diff) + leftHtml(reply.findings));
    box.say("", true);
    box.acts([{label: t("tc_cancel"), run: box.close}, {label: t("tc_fx_apply"), cls: "go", run: async () => {
      box.say(esc(t("tc_loading")), true);
      const applied = await moveTo(project, task, reply.fields);
      if(!applied.ok) return box.say(said(applied));
      box.close();
      done(opts, t("tc_fx_applied", {task, commit: applied.commit}));
    }}]);
  }

  // ------------------------------------------------------------ pause and resume
  // A task is paused with `POST /api/dash/task` hold, a whole project with `POST /api/dash/project` hold (the same store, task `*`).
  async function pause(project, task, opts){
    const box = modal(t(task ? "tc_pause_task" : "tc_pause_project"));
    box.body("<p class=what><span class=target>" + esc(task || project) + "</span> " + esc(t(task ? "tc_pause_task_what" : "tc_pause_project_what")) + "</p>" +
      "<label class=f for=tc-h-why>" + esc(t("tc_why")) + "</label><input type=text id=tc-h-why data-f=why maxlength=300>" +
      "<label class=f for=tc-h-mode>" + esc(t("tc_how")) + "</label><select id=tc-h-mode data-f=mode><option value=hours>" + esc(t("tc_for_hours")) + "</option><option value=open>" + esc(t("tc_until_resume")) + "</option></select>" +
      "<div data-hours><label class=f for=tc-h-hours>" + esc(t("tc_hours")) + "</label><input type=number id=tc-h-hours data-f=hours min=1 max=72 step=1></div>" +
      (task ? "" : "<label class=switch><input type=checkbox data-f=rooms> " + esc(t("tc_pause_rooms")) + "</label>"));
    const mode = box.f("mode");
    mode.onchange = () => { box.el.querySelector("[data-hours]").hidden = mode.value === "open"; };
    box.say("", true);
    // "until I resume" is the same hold with no end of its own (`indefinite`): it never touches the project's automation level, which is Settings'.
    box.acts([{label: t("tc_cancel"), run: box.close}, {label: t("tc_pause"), cls: "go", run: async () => {
      const open = mode.value === "open";
      const body = Object.assign({action: "hold", project, who: WHO, why: box.f("why").value.trim()}, open ? {indefinite: true} : {hours: box.f("hours").value || undefined},
        task ? {task} : {pause_rooms: box.f("rooms").checked});
      let reply;
      try{ reply = await post(task ? "/api/dash/task" : "/api/dash/project", body); } catch(error){ return box.say(esc(t("tc_load_fail"))); }
      if(!reply.ok) return box.say(foreign(reply.error || "?"));
      box.close();
      done(opts, t(open ? "tc_paused_open" : "tc_paused", {target: task || project}));
    }}]);
  }

  async function resume(project, task, opts){
    if(!(await ask({action: t("tc_resume"), target: task || project, what: t("tc_resume_what")}))) return;
    let reply;
    try{ reply = await post(task ? "/api/dash/task" : "/api/dash/project", Object.assign({action: "release", project}, task ? {task} : {})); }
    catch(error){ return toast(t("tc_load_fail"), "bad"); }
    if(!reply.ok) return toast(reply.error || "?", "bad");
    done(opts, t("tc_resumed", {target: task || project}));
  }

  // ------------------------------------------------------------ a new project: preview, then confirm
  function newProject(opts){
    const box = modal(t("tc_np_title"));
    let gen = 0;
    // The preview generation: every edit of the form and every close bumps it, so a reply to a preview of a
    // superseded plan is discarded instead of drawn (and instead of offering an adopt), and a late confirm never
    // acts on a form that has moved on.
    box.el.addEventListener("close", () => { gen++; });
    const text = (id, key, extra) => "<label class=f for=tc-np-" + id + ">" + esc(t(key)) + "</label><input id=tc-np-" + id + " data-f=" + id +
      " autocomplete=off autocapitalize=none spellcheck=false " + (extra || "type=text") + ">";
    box.body("<label class=f for=tc-np-name>" + esc(t("tc_np_name")) + "</label><input type=text id=tc-np-name data-f=name maxlength=41 autocomplete=off autocapitalize=none spellcheck=false placeholder='shop-api'>" +
      "<label class=f for=tc-np-source>" + esc(t("tc_np_source")) + "</label><select id=tc-np-source data-f=source><option value=empty>" + esc(t("tc_np_src_empty")) +
      "</option><option value=git>" + esc(t("tc_np_src_git")) + "</option><option value=storage>" + esc(t("tc_np_src_storage")) + "</option></select>" +
      "<div data-local>" + text("initbranch", "tc_np_initbranch", "type=text placeholder='release/2026'") + "</div>" +
      "<div data-git hidden>" + text("url", "tc_np_url", "type=url placeholder='https://github.com/owner/repo.git'") + text("branch", "tc_np_branch") +
      text("user", "tc_np_user") + (location.protocol === "https:" ? text("token", "tc_np_token", "type=password") : "<p class=sub>" + esc(t("tc_np_token_https")) + "</p>") + "</div>" +
      "<div data-storage hidden>" + text("remote", "tc_np_remote", "type=text placeholder='gdrive'") + text("path", "tc_np_rpath", "type=text placeholder='work/shop-api'") + "</div>" +
      "<p class=sub>" + esc(t("tc_np_hint")) + "</p><div data-plan></div>");
    const name = box.f("name"), slot = box.el.querySelector("[data-plan]"), source = box.f("source"), gitBox = box.el.querySelector("[data-git]"),
      localBox = box.el.querySelector("[data-local]");
    const gitFields = () => ({url: box.f("url").value.trim(), branch: box.f("branch").value.trim(), user: box.f("user").value.trim()});
    // From git: preview what is cloned where, then the app host clones it (a token, when given, goes once to its credential store, never into the URL).
    async function clonePreview(){
      const seen = gen;
      box.say(esc(t("tc_loading")), true);
      const reply = await call("clone-preview", gitFields());
      if(seen !== gen) return;      // the form changed (or closed) while the preview was in flight: the reply is for another plan
      if(!reply.ok) return box.say(said(reply));
      const plan = reply.plan;
      slot.innerHTML = "<p class=what>" + esc(t("tc_np_path")) + ": <span class=target>" + esc(plan.path) + "</span></p><ul class=plan>" +
        "<li>" + esc(t("tc_np_will_clone", {url: plan.url, branch: plan.branch || "-"})) + "</li><li>" + esc(t("tc_np_mirror", {mirror: plan.mirror})) + "</li>" +
        (plan.user ? "<li>" + esc(t("tc_np_cred", {user: plan.user})) + "</li>" : "") + "</ul>";
      box.say("", true);
      box.acts([{label: t("tc_cancel"), run: box.close}, {label: t("tc_np_clone"), cls: "go", run: async () => {
        box.say(esc(t("tc_np_cloning")), true);
        const token = box.f("token") ? box.f("token").value : "";
        const made = await call("clone", Object.assign(gitFields(), {confirm: plan.digest}, token ? {token} : {}));
        if(seen !== gen) return;
        if(box.f("token")) box.f("token").value = "";
        if(!made.ok) return box.say(said(made));
        box.close();
        done(opts, t("tc_np_cloned", {name: made.name}));
      }}]);
    }
    // From a storage: preview (the app host's size check), then the project is made and its first pull starts there.
    const storeBox = box.el.querySelector("[data-storage]");
    const storeFields = () => ({remote: box.f("remote").value.trim(), path: box.f("path").value.trim()});
    // The initial branch of the LOCAL repository: sent only with a local preview/create, and only when named - an empty field is the
    // server's own default (`main`), so a form that never touches it keeps sending the old shape. Clone, adopt and copy never see it:
    // their `branch` (a clone's) is the git box's own field.
    const localFields = () => { const branch = box.f("initbranch").value.trim(); return branch ? {branch} : {}; };
    async function copyPreview(){
      const seen = gen;
      box.say(esc(t("tc_loading")), true);
      const reply = await call("copy-preview", storeFields());
      if(seen !== gen) return;
      if(!reply.ok) return box.say(said(reply));
      const plan = reply.plan;
      slot.innerHTML = "<p class=what>" + esc(t("tc_np_path")) + ": <span class=target>" + esc(plan.path) + "</span></p><ul class=plan><li>" +
        esc(t("tc_np_will_copy", {spec: plan.spec, mb: Math.round((plan.bytes || 0) / 1048576), files: plan.count || 0, free: Math.round((plan.free || 0) / 1073741824)})) + "</li></ul>";
      box.say("", true);
      box.acts([{label: t("tc_cancel"), run: box.close}, {label: t("tc_np_copy"), cls: "go", run: async () => {
        box.say(esc(t("tc_loading")), true);
        const made = await call("copy", Object.assign(storeFields(), {confirm: plan.digest}));
        if(seen !== gen) return;
        if(!made.ok) return box.say(said(made));
        box.close();
        done(opts, made.sentence || t("tc_np_done", {name: made.name}));
      }}]);
    }
    source.onchange = () => { gitBox.hidden = source.value !== "git"; storeBox.hidden = source.value !== "storage"; localBox.hidden = source.value !== "empty"; ask1(); };
    gitBox.addEventListener("input", () => ask1());
    storeBox.addEventListener("input", () => ask1());
    localBox.addEventListener("input", () => ask1());    // the branch is in the plan's digest: a new name is another plan
    const ask1 = () => {
      gen++;
      slot.innerHTML = "";
      box.say("", true);
      box.acts([{label: t("tc_cancel"), run: box.close}, {label: t("tc_np_preview"), cls: "go", run: preview}]);
    };
    async function call(action, extra){
      try{ return await post("/api/dash/new-project", Object.assign({action, name: name.value.trim()}, extra || {})); }
      catch(error){ return {ok: false, error: t("tc_load_fail")}; }
    }
    // A name that is a folder already: the same form takes it in (adopt) - only what is missing is added, as one commit, never a push.
    async function adopt(){
      const seen = gen;
      const reply = await call("adopt-preview");
      if(seen !== gen) return;
      if(!reply.ok) return box.say(said(reply));
      const plan = reply.plan, adds = Object.keys(plan.add).map(f => "<li>" + esc(t("tc_ad_add", {file: f, lines: plan.add[f].join(" ")})) + "</li>").join("");
      slot.innerHTML = "<p class=what>" + esc(t("tc_ad_exists", {name: plan.name})) + " <span class=target>" + esc(plan.path) + "</span></p><ul class=plan>" +
        (plan.nothing ? "<li>" + esc(t("tc_ad_nothing")) + "</li>" : "<li>" + esc(t(plan.git === "init" ? "tc_ad_git_init" : "tc_ad_git_present", {branch: plan.branch})) + "</li>" + adds) + "</ul>";
      box.say("", true);
      box.acts([{label: t("tc_cancel"), run: box.close}].concat(plan.nothing ? [] : [{label: t("tc_ad_go"), cls: "go", run: async () => {
        box.say(esc(t("tc_loading")), true);
        const made = await call("adopt", {confirm: plan.digest});
        if(seen !== gen) return;
        if(!made.ok) return box.say(said(made));
        box.close();
        done(opts, t(made.commit ? "tc_ad_done" : "tc_ad_same", {name: made.name}));
      }}]));
    }
    async function preview(){
      if(source.value === "git") return clonePreview();
      if(source.value === "storage") return copyPreview();
      const seen = gen;
      box.say(esc(t("tc_loading")), true);
      const fields = localFields();
      const reply = await call("preview", fields);
      if(seen !== gen) return;      // the form changed (or closed) while the preview was in flight: the reply is for another plan
      if(!reply.ok && reply.code === "exists") return adopt();
      if(!reply.ok) return box.say(said(reply));
      const plan = reply.plan;
      slot.innerHTML = "<p class=what>" + esc(t("tc_np_path")) + ": <span class=target>" + esc(plan.path) + "</span></p><ul class=plan>" +
        "<li>" + esc(t("tc_np_files", {files: plan.files.map(f => f.path).join(", ")})) + "</li><li>" + esc(t("tc_np_git", {branch: plan.branch})) + "</li>" +
        (plan.store ? "<li>" + esc(t("tc_np_store")) + "</li>" : "") +
        "<li>" + esc(t("tc_np_auto")) + "</li>" +
        "<li>" + esc(t("tc_np_upload")) + "</li></ul>" +
        "<p class=sub>" + esc(t("tc_np_later")) + " " + reply.not_done.map(k => esc(t("tc_np_nd_" + k))).join("; ") + ".</p>";
      box.say("", true);
      box.acts([{label: t("tc_cancel"), run: box.close}, {label: t("tc_np_create"), cls: "go", run: async () => {
        box.say(esc(t("tc_loading")), true);
        const made = await call("create", Object.assign({confirm: plan.digest}, fields));
        if(seen !== gen) return;
        if(!made.ok) return box.say(said(made));
        box.close();
        done(opts, t("tc_np_done", {name: made.name}));
      }}]);
    }
    name.oninput = ask1;                                   // another name is another plan: it is previewed again before it can be confirmed
    name.onkeydown = event => { if(event.key === "Enter"){ event.preventDefault(); preview(); } };
    ask1();
    name.focus();
  }

  // ------------------------------------------------------------ the buttons a page draws
  // Which kind of pause is on, when it ends if it does, who took it and why: "paused until 14:30 UTC · owner · release freeze" or "paused, no end · owner".
  const heldLine = h => [t(h.indefinite ? "tc_held_open" : "tc_held_until", {when: utcWhen(h.until)}), h.who, h.why].filter(Boolean).join(" · ");
  const button = (act, project, task, label, off) => "<button type=button class=btn data-tc=" + act + " data-project='" + esc(project) + "' data-task='" + esc(task || "") + "'" +
    (off ? " disabled title='" + esc(t("tc_c_working")) + "'" : "") + ">" + esc(label) + "</button>";
  // `held`: the hold on the task (or, with `scope` "project", the one on its whole project: then the button gives the project back). `working`: a room
  // works the task, so run and edit are off (the server refuses them too); pause and resume are the brake and stay on. `open` false: a closed or
  // proposed task is only edited. `fix`: the server offers "suggest a fix" (a draft the readiness check refuses, in a tree the panel commits in).
  function taskButtons(project, task, held, opts){
    const o = opts || {}, project_wide = held && o.scope === "project";
    const brake = held ? button("resume", project, project_wide ? "" : task, t(project_wide ? "tc_resume_project" : "tc_resume")) : button("pause", project, task, t("tc_pause"));
    return "<div class=tbtns>" + (o.open === false ? "" : button("run", project, task, t("tc_run_btn"), o.working)) + button("edit", project, task, t("tc_edit_btn"), o.working) +
      (o.fix ? button("suggest", project, task, t("tc_fx_btn"), o.working) : "") +
      (o.open === false ? "" : brake) + "</div>" + (held && !o.quiet ? "<div class=tab data-held>" + esc(heldLine(held)) + "</div>" : "");
  }
  const projectButtons = (project, held) => "<div class=pctl>" + button(held ? "resume" : "pause", project, "", t(held ? "tc_resume" : "tc_pause")) +
    (held ? "<span class=sub data-held>" + esc(heldLine(held)) + "</span>" : "") + "</div>";

  // The three controls of a proposed task: queue it, reject it (asks why), open its task page (`href`: the page's own link to it). `held`: its project's tree
  // is one the panel commits nothing in (the rig's own, `taskedit.tree_held`): only "open" - a queue or reject there could never land.
  // `notReady`: the readiness check refuses it (`taskready`) - no "queue" at all: a room could not carry it out (the owner, 2026-11-02); "suggest a fix"
  // in its place, "reject" and "open".
  const proposalButtons = (project, task, href, held, notReady) => "<div class=tbtns>" +
    (held ? "" : (notReady ? "" : button("queue", project, task, t("tc_q_btn"))) + (notReady ? button("suggest", project, task, t("tc_fx_btn")) : "") +
      button("reject", project, task, t("tc_rj_btn"))) +
    "<a class=btn data-open href='" + esc(href) + "'>" + esc(t("tc_open_btn")) + "</a></div>";

  const ACT = {run: runNow, edit, pause, resume, queue: (project, task, opts) => queue([{project, task}], opts), reject, suggest: suggestFix};
  // While an action talks to the server its row says so: the row is busy (no second click, buttons off) and a queue button says what it does.
  // Without it a move to the queue (one commit in the project's tree, seconds) looked like a click that did nothing (the owner, 2026-10-23).
  function wire(root, opts){
    root.addEventListener("click", async event => {
      const el = event.target.closest("[data-tc]");
      if(!el || !ACT[el.dataset.tc]) return;
      event.preventDefault();
      event.stopPropagation();
      const row = el.closest(".prow, .pcard, .tbtns") || el;
      if(row.getAttribute("aria-busy") === "true") return;
      const label = el.textContent;
      row.setAttribute("aria-busy", "true");
      row.querySelectorAll("button").forEach(button => { button.disabled = true; });
      if(el.dataset.tc === "queue") el.textContent = t("tc_q_wait");
      try{
        await ACT[el.dataset.tc](el.dataset.project, el.dataset.task, opts);
      } finally {
        if(row.isConnected){
          row.removeAttribute("aria-busy");
          row.querySelectorAll("button").forEach(button => { button.disabled = false; });
          el.textContent = label;
        }
      }
    });
  }

  return {runNow, edit, pause, resume, queue, reject, suggestFix, newProject, taskButtons, projectButtons, proposalButtons, wire};
})();
