# Здоров'я rig, 2026-10-23 (вікно 48 год: 2026-10-21 12:00 → 2026-10-23 12:00 UTC)

Тільки вимірювання, нічого на хостах не змінено. Джерела: панель `/api/now` і `/api/dash/rooms` на CT 109, журнал
`rig-autodispatch` (17 135 рядків за 48 год), записи цілей у `run-snapshots`, події кімнат, `usage.json` / `config.yaml` /
журнал `litellm` на LXC 104 (24 год), `sk-run` журнал і docker-томи на VM 105, `dmesg` serv1.

Відомий контекст (не нові знахідки): 38 задач pie-js з рев'ю, розпаузені vue-edit-form-inputs (efi) і vue-block-builder (vbb),
пауза kontrl / vicus / libs від власника, сьогоднішні постачання (readiness check, mirror sync, proj-test/sk-run, панель, межа доби в core).

## Цифри

| що | значення |
|---|---|
| диспетчер: відкрито кімнат | 12 (pie-js 6, vbb 3, efi 3); 935 тиків, 614 «нічого запускати» |
| диспетчер: вбитий таймаутом юніта (420 с) | **19 разів за ~15 год** (6 за годину 10-22 21:00), усі посеред scout/split/plan |
| запобіжник (breaker) | спрацював 10-21 01:29, знятий руками о 16:00 - 14,5 год без запусків (72 відмови у вікні) |
| scout: результатів | 25; 6 «lead не відповів», 4 «не JSON», 1 «NOT written: git commit failed: Not currently on any branch» (vbb, 01:29) |
| робочих кімнат створено | 17 (pie-js 11, vbb 3, efi 3); 3 ще працюють |
| злито | **3 задачі** (pie-js-40-s1, pie-js-30-s3, pie-js-40-s2), усі 10-22 10:03-13:44; **сьогодні 0** |
| закінчились на ліміті кроків (MaxIterationsReached) | 4 за 24 год: 1270df07 efi, 04b1243c vbb, 47b80640 vbb, 3059ae98 pie-js |
| рев'ю «ok», але не злито (weak_approval) | 3: 3059ae98, 47b80640, 522f75d0 |
| рев'ю просило правки | 3 (d92c2ac7, 1497414b, 19a8e666 - fix round у паузі) |
| кімнати без комітів | 0 серед закінчених (усі гілки мають 3-23 коміти) |
| чекає власника | 3059ae98 (weak approval), 47b80640 (owner_park: check green on base) |
| токени (prompt) 17 кімнат вікна | 101 млн, 3 387 викликів; кімнати, що злились, - 6,6 млн (6,5%) |
| на одне злиття (панель, 10-22) | 434 виклики, 10,5 млн токенів |
| шлюз 24 год | 3 888 викликів, 147 збоїв (3,8%), 101,4 млн токенів на вході; пік 07:00 UTC - 48 збоїв із 507 |
| шлюз: голова condense (step-5-preview) | **36 з 37 викликів - таймаут 120 с** |
| шлюз: strong через glm-5.3 | 27 з 28 збоїв (до перепланування) |
| шлюз: `chain_deadline ... not opening` | strong-fb 924, condense-fb 864, review-fb 142, code-fb 135 рядків |
| шлюз: quota_gate тримає ключ NIM step-5-preview | 348 разів; справжніх 429 від провайдерів - 21 (gemini-3.8-flash 14) |
| платні гроші сьогодні | $0,0073 (gemini у рев'ю); Copilot 0/200; opencode-go на паузі за темпом (3% при денній нормі 2,5%) |
| квоти | ModelScope 122/122 кредитів доби; Mistral / Cohere / OrcaRouter - HTTP 402; OpenRouter кредит -0,20 (старе, daily/weekly 0) |
| черга утримує | free-llm 64 (own_repo), pie-js 49 (project_busy), efi 17 (overlap_unknown), vbb 14 (base_broken), kontrl 5 |
| пропозиції | 301, з них 233 не проходять readiness check (free-llm 178 з 198: no_check 158, evidence_missing 127) |
| хости | serv1 RAM 22/30 ГБ, local-lvm 72%; NFS «not responding» 11 рядків 10-22 18:15; 109 диск 61%, 105 диск 70%, 104 load 6,4 |

## Знахідки за впливом

### 1. vbb стоїть на хибному «база зламана» - 14 задач (major) → `rig-apphost-2026-10-23-a-neighbours-dependency-volume-goes-stale-when-its-package-json-changes`
- 11:41:52 `goal-watch-run`: `base: components/vue-block-builder: the base is broken: Error: Cannot find module '@vitejs/plugin-vue2'`;
  з 11:44 диспетчер: `components/vue-block-builder 14 task(s) skipped: its base is broken`.
- Канонічне дерево vbb і том `nodedeps_vue-block-builder` (оновлений 11:18) мають `@vitejs/plugin-vue2` 2.3.4.
- Причина: efi-коміт `0e8f811` (10:16 UTC, release 0.3.1) додав `@vitejs/plugin-vue2` у `vite.config.lib.ts` efi; `pretest:vue2` у vbb
  збирає сусіда (`scripts/efi-sibling.mjs`); том `nodedeps_vue-edit-form-inputs` від 2026-09-06 має лише `plugin-vue` і монтується
  сусідові read-only без перевірки, чи він відповідає lock-файлу сусіда (`sk-run-tools.sh:476`, `proj-test` `_dep_volume_mounts`).
- Наслідок: проєкт, щойно розпаузений власником, не отримує кімнат; 04b1243c (17 млн токенів) вимірювали проти «зламаної бази».

### 2. Схвалена робота йде до власника, бо сильний рецензент на мить недоступний (major) → `rig-review-2026-10-23-a-second-review-waits-for-a-reader-at-the-bar-before-the-owner-is-asked`
- 3 з 3 сьогоднішніх «ok» не злиті: `merge_code weak_approval`, рецензент фактично `openai/Qwen3.8-27B` (70,7) < автор 77 − 5;
  записи раундів кажуть `reviewer_model gemini/gemini-3.8-flash`, а `review_strength_info.source = spend` - Qwen (review-fb5, 71 виклик за добу).
- Gemini (голова лінії рев'ю) мав 19 викликів, 4 збої, 14 відповідей 429 - рев'ю спускається ланцюгом нижче планки.
- `second_review` (`rigcore/review/start.py:489-493`) ставить `none` і картку власнику одразу, якщо в цю мить жодна голова не дотягує;
  у 47b80640 і 3059ae98 `review_second_since == review_second_tried_at` - жодного повтору.

### 3. Задачі efi стоять як «невідоме перекриття», хоча шляхи в доказах є (major) → `rig-dispatch-2026-10-23-plain-evidence-paths-count-as-an-unknown-overlap`
- Черга: `overlap_unknown` 17 задач efi, «no evidence file path is named in its evidence or title».
- `taskfile.EVIDENCE_PATH_RE` (`common/taskfile.py:309`) бачить лише шляхи в зворотних лапках; efi-a11y-control-attributes має
  `src/components/composables/useDynamicOptions.ts:24-26` і `src/components/EditFormInputs.vue:55-60` без лапок і без `files:`
  (20 з 32 задач efi без `files:`). Навик rig-task-writing сам вчить писати `path:line` без лапок.
- Наслідок: у efi працює лише одна кімната замість двох.

### 4. Голова лінії, що падає майже на кожному виклику, лишається головою весь день (major) → `rig-model-2026-10-23-a-lane-head-that-fails-nearly-every-call-stays-head-for-the-day`
- condense: step-5-preview 36/37 таймаутів по 120 с; кожна конденсація чекає 120 с марно, потім fallback (north-mini-code 116/116 ок),
  а коли той повільний - `chain_deadline 240 s ... not opening condense-fbN` (864 рядки) і конденсація падає.
- strong: glm-5.3 27/28 збоїв, поки був головою.
- Суміжне вже запропоновано (не дублюю): `rig-model-2026-10-21-a-lane-that-times-out-moves-to-its-next-link` (на рівні кімнати),
  `rig-model-2026-10-20-one-key-rate-cap-shared-by-five-lanes` (348 утримань ключа NIM step-5-preview за добу: він голова code, strong,
  reasoning, plan, bulk, condense і review-fb7).

### 5. Диспетчер вбивається таймаутом юніта посеред scout/split (moderate) → `rig-dispatch-2026-10-23-a-dispatch-tick-has-one-time-budget-under-its-unit-timeout`
- 19 × `rig-autodispatch.service: Failed with result 'timeout'` за ~15 год; приклад: тик 2454331 почав split efi-api-options о 09:59:57,
  убитий о 10:05:38. Кожен крок має свій дедлайн (`scouting.py:76-88`), а сума кроків тику - ні, тоді як `TimeoutStartSec=420`.
- Наслідок: втрачені виклики lead, повторні split тієї ж задачі (pie-js-plugin-locales і efi-api-options-shadowed-and-untyped - по 2 вбитих split), до 7 хв без рішень.

### 6. Кімнати на ліміті кроків читають, а не роблять (спостереження, без нової задачі)
- Частка читань (view/cat/sed/rg) серед дій: 3059ae98 95% (263/278, 1 тест), 47b80640 72%, 04b1243c 67%, 1270df07 65%.
- Усі робочі кімнати вікна мають автором step-5-preview. pie-js-30-s4 пройшла 4 кімнати (d92c2ac7, 1497414b, 3059ae98, 7da63aad) -
  це покриває вже запропонована `rig-dispatch-2026-10-21-a-stage-that-burns-rooms-is-split-again-not-reopened`.

### 7. Дрібніше
- Запобіжник 10-21 тримав диспетчер 14,5 год, поки його не зняли руками (поза сьогоднішнім днем; варто перевірити, чи він дзвонить власнику).
- Scout для vbb о 01:29 не записав план: `git commit failed: Not currently on any branch` (канонічне дерево було detached; зараз `master`).
- Останній шанс 67537e0b: 36 викликів, 1,1 млн токенів, провайдер записаний як `openai` і ціна 0,0 - ідентифікація рахунку неточна
  (суміжна пропозиція `rig-model-2026-10-22-unstamped-gateway-rows-read-as-money`).
- 233 з 301 пропозицій не пройшли б readiness check - переважно задачі самого rig (`no_check`, шляхи на хостах).

## Задачі
П'ять файлів у `docs/TASKS/proposed/` (знахідки 1-5). Двері панелі (`/api/dash/add-task`, навіть `dry_run`) відмовили:
«основне дерево free-llm брудне (не лише CRLF)», тому файли закомічені в робочому дереві, а `rigcore.common.taskready.check_ready_text`
канонічного дерева на CT 109 повернув для всіх п'яти 0 відмов і 0 приміток.

## Що не виміряно
- Чому саме три кімнати пішли за ліміт кроків після «ok» рев'ю (події переглянуто лише як суміш дій).
- Чи справді `nodedeps_vue-edit-form-inputs` - єдине, що валить базу vbb: прогону з оновленим томом не робив (тести тільки в слотах).
- Ефект сьогоднішньої зміни межі доби в core: скидання квот стоять на 00:00 UTC (opencode-go, OpenRouter, Cloudflare) і 16:00 UTC (ModelScope);
  помилок, пов'язаних із межею, у журналах не знайшов, але доба ще не перейшла.
- Вартість ModelScope (122 кредити за добу) у гривнях/доларах: кредити безкоштовні чи ні - не перевіряв.
