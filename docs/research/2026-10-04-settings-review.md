# Settings review: what the owner should control, and from where

Date: 2026-10-04. Reviewer: an independent agent with no prior context. Read-only on every host.

**The question:** which settings are missing, and which ones the owner should and can control from the
panel, versus what should stay in files or code.

**Method:**
1. Read the Settings page, its schema (`SETTINGS_SCHEMA` in `devtools-stacks/host-scripts/review-server`,
   `rigcore/panel/settings.py`) and every reader of each value.
2. Took live screenshots on LXC 109, with non-GET requests blocked and every run of 6 or more digits
   masked before the shot (chat ids and user ids must not land in the repo).
3. Inventoried every file and env knob in the bridge, goal-watch, rig-autodispatch, rig.conf, the
   gateway (`devtools-stacks/litellm/`) and the timers on 109, 104 and serv1. I compared repo and live.
   `bridge.py`, `goal-watch.py`, `rig-autodispatch`, `rigcore/common/config.py` and the gateway scripts
   have the same md5 on both sides, so the repo defaults are what runs.
4. Mined `docs/TASKS/done`, `docs/TASKS/proposed`, `docs/research` and the git log for decisions the
   owner had to ask an operator to make by hand. Only one session hand-off file exists
   (`docs/sessions/2026-09-30-operator-handoff.md`), and it holds no settings story.

No secret value is quoted here. Secrets appear by name, presence and length only.

Screenshots: `docs/research/panel-redesign-2026-10-04/shots-settings/settings-{desk,phone}-{light,dark}.png`
(1440 and 390 wide, full page).

---

## 1. The Settings page as it is

Six cards rendered from one schema. Each has a "як це працює" fold, and one save bar writes only the
fields that changed. Page height is 2,877 px on a desk and 4,242 px on a phone (390, dpr 2). There is no
horizontal overflow.

| Card | Keys | Stored in | Read by |
|---|---|---|---|
| Вигляд | `theme`, `density`, `lang`, `refresh`, `filter` | localStorage and `settings.json` (theme, density, refresh); `settings.json` (lang, filter) | `panel.js applyAppearance()`, `refreshSeconds()` |
| Куди | `platform`, `notify_chat`, `token` (secret), `chat` | `settings.json`; the bridge `.env` (`TG_BOT_TOKEN`, `TG_ALLOWED_CHATS`) | rig-notify on every host, the bridge gate |
| Що й коли | 11 `notify_*` switches, `quiet_hours`, `quiet_from`, `quiet_to`, `quiet_mute_all` | `settings.json`, mirrored to the bridge `/data/panel-settings.json` | rig-notify; the bridge `gate_settings()` |
| Хто може діяти | `allowed_users` | bridge `/data/allowed-users.json` (absent live) | `allowed_users()` in bridge |
| Rig | `default_lang` | `/etc/rig.conf` `DEFAULT_LANG` | `dispatch_task()` in the panel only |
| Диспетчеризація | `starting_instruction` | `settings.json`, mirrored to `/data/starting-instruction.txt` (0 bytes live) | panel `dispatch_task()`, bridge `starting_instruction()` |

Per-project automation (level, parallel rooms 1 to 3, parallel-safe) moved to the Projects page on
2026-09-27. It shares the same `/api/dash/settings` write path, stored in `project-policy.json`.

Live values (non-secret):
- Most notice categories are off. `notify_rooms`, `notify_reviews` and `notify_overseer` are on, the last
  only by default because the key is absent.
- Quiet hours are on, 23:00 to 08:00.
- `filter` is `working`.
- `starting_instruction` is empty.
- The bot token is present.
- Projects pie-js (auto-merge, 2 rooms, parallel-safe), kontrl and vicus (auto-merge) are set.
- `/etc/rig-autodispatch.conf` says `off`.

**What the screenshots show:**
- On a desk, the switch checklist puts the box about 80 px away from its label. On a phone the grid
  breaks labels mid-phrase ("кімнати й" / "диспетчер") and the box floats between two labels. It is hard
  to tell which box belongs to which line. See `settings-phone-dark.png`.
- The Вигляд card is the first thing on the page. On a phone, the controls the owner actually uses
  (notices, who may act, the starting instruction) are 2,000 to 3,500 px down.
- The page offers nothing about how the rig works (dispatch, room limits, review, money). The Now page
  says "Перемикач у /etc/rig-autodispatch.conf", which points the owner at a shell.

---

## 2. Inventory of knobs that change behaviour

About 135 bridge env names, about 30 rig-autodispatch knobs, about 40 gateway knobs, 11 rig.conf keys
and about 70 timers exist. The table keeps every knob a person could plausibly want to change, plus
every knob involved in a finding. Pure paths, URLs, regexes and render timings are summarised in the
last row of each block.

The "freq" column is how often the owner would plausibly change the knob: d = daily, w = weekly,
r = rare, n = never.

### 2.1 Dispatch and rooms

| Knob | Lives in | Value (live) | Read by | Effect | Freq |
|---|---|---|---|---|---|
| autodispatch mode | `/etc/rig-autodispatch.conf` | `off` (missing file means `dry`) | `rig-autodispatch` each tick; MCP `autodispatch_mode` writes it | Whether rooms start by themselves | **d** |
| autodispatch timer | `rig-autodispatch.timer` | every 3 min | systemd | Tick length | n |
| `AUTODISPATCH_MAX_ACTIVE` | `rig-autodispatch:194` env | 2 | rig-autodispatch | Rooms the machine may have running | **w** |
| `MAX_ACTIVE_TASKS` | `rigcore/common/config.py:133`, compose sets 4 | **4** | `rigcore/dispatch.py:410` (bridge and Telegram dispatch) | Rooms the bridge may start | **w** |
| per-project level, parallel rooms, parallel-safe | `/var/lib/review-server/project-policy.json`, 2 mirrors | see section 1 | panel, bridge, rig-autodispatch, `deny-npm-install.py` | Auto-review or auto-merge; rooms per project | w (panel) |
| `AUTODISPATCH_SCOUT` | `rig-autodispatch:141` env | on | rig-autodispatch | A scout plans before dispatch | r to w |
| scout policy | `/var/lib/review-server/scout-policy.json` | absent, so `scout.DEFAULT_POLICY` | `rigcore/scout.py:48` | Small or medium thresholds, lanes | r |
| `AUTODISPATCH_SPLIT` | `rig-autodispatch:134` | on | rig-autodispatch | Split large tasks first | r |
| `AUTODISPATCH_DENY` | `rig-autodispatch:275` | `free-llm` | rig-autodispatch | Projects a machine may not touch | r |
| `MAX_PER_DAY`, `MIN_GAP_MIN` | `rig-autodispatch:204, 213` | 200, 0 | rig-autodispatch | No longer throttles (owner decision 2026-09-27) | n |
| `TASK_COOLOFF_H`, `FAILURE_RETRY_COOLOFF_MIN`, `PROJECT_BACKOFF_*` | `rig-autodispatch:220-252` | 24 h, 10 min, 30/60/120/240 min, cap 6 h | rig-autodispatch | Backoff after failures | r |
| `MIN_HEADROOM`, `PURSE_MAX_PCT`, `SNAPSHOT_MAX_MIN`, `MAX_WORDS` | `rig-autodispatch:258-271` | 0.2, 95, 60, 6000 | rig-autodispatch | Quota guards; task size refused | r |
| `RUNAWAY_CALLS` / `_HOURS` | `rig-autodispatch:2013` | 1500 / 96 | rig-autodispatch | Runaway room flag | r |
| `GOAL_ITERATIONS`, `REVIEW_ITERATIONS`, `CONFLICT_ITERATIONS` | `config.py:346, 417, 476` | 200, 80, 100 | bridge | Step budget per room kind (the canvas caps at 300) | r |
| `SECOND_CEILING_CALLS` / `_HOURS` | `config.py:386` | 600 / 24 | bridge | Second ceiling on a room | r |
| `STALL_*`, `STUCK_*`, `NUDGE_LIMIT`, `NO_COMMIT_RUNG1-3` | `config.py:192-231` | for example 2700 s silent, 3 nudges, 50/100/150 calls | bridge guards | When a room is nudged, revived or called stuck | r |
| starting instruction | `settings.json` and `/data/starting-instruction.txt` | empty | panel and bridge dispatch | Appended to every room's system prompt | w (panel) |
| room language | `/etc/rig.conf DEFAULT_LANG`, copied into the bridge `.env` | uk | panel `dispatch_task()`; bridge `i18n` reads its `.env` copy | Language of the brief, nudges and warnings | r |
| poll, stream, history and Telegram render knobs (about 40) | `config.py`, compose | compose overrides `POLL_*` | bridge | Responsiveness and chat rendering | n |

### 2.2 Review, fix and merge

| Knob | Lives in | Value | Read by | Effect | Freq |
|---|---|---|---|---|---|
| `AUTO_FIX_ROUNDS_MAX` | `config.py:441`, also in `.env` | 2 | `gate/rounds.py:367`, `gate/hygiene.py:342` | Review-to-fix rounds before "gave up" | **w** |
| `AUTOMERGE_DELAY_MINUTES` | `config.py:336` | 30 | merge policy | Wait before an auto-merge | w |
| `AUTOMERGE_DAILY_CAP` | `config.py:337` | 3 | merge policy | Auto-merges per project per day | w |
| `AUTOMERGE_DIFF_FILE_CAP` / `_LINE_CAP` | `config.py:342` | 200 / 5000 | merge policy | Size above which auto-merge refuses; the owner asked "why a limit at all" | r |
| `ARBITER_DAILY_CAP` | `config.py:471` | 5 | `review/arbiter.py` | Paid arbiter calls per day | w |
| `STATIC_REVIEW_TOKEN_CAP` | `config.py:470` | 60000 | `review/static.py` | Size of the static review | r |
| reviewer lanes (`ESCALATION_LANES`, `REVIEW_POOL`) | `reviewer.py:887`, `independence.py:30` | strong, reasoning, plan-paid | bridge | Which lanes review | r |
| `GOAL_WATCH_COOLDOWN`, `_SETTLE_SECONDS`, `_REVIEWS_PER_PASS` | `goal-watch.py:21, 47, 220` | 600, 21600, 1 | goal-watch | Re-review pacing | r |
| review prompts (`REVIEWER_BRIEF`, `REVIEW_BRIEF`) | `bridge.py:6392`, `review/brief.py:29` | prose | reviewer rooms | What a reviewer checks | r (developer) |

### 2.3 Notices

| Knob | Lives in | Value | Read by | Effect | Freq |
|---|---|---|---|---|---|
| `platform` | `settings.json` | telegram | rig-notify; bridge gate (`none` silences) | Where notices go | r |
| `TELEGRAM_OFF` env | bridge env | unset | `rigcore/notify.py:28` | Silences the bridge | n |
| `/data/telegram.off` flag | bridge data dir | absent | `rigcore/notify.py:31` | Silences the bridge | r |
| 11 `notify_*` categories | `settings.json` | 3 on, 8 off | rig-notify and the bridge gate | Which categories reach Telegram | w |
| quiet hours (`quiet_*`) | `settings.json` | on, 23:00 to 08:00 | rig-notify; bridge gate (not `quiet_mute_all`) | Notices wait for a digest | r |
| `GATE_QUIET_DEFAULT`, hardcoded `Europe/Kyiv` | `notify.py:80, 123` | 23:00 to 08:00 | bridge | Defaults repeated from the schema | n |
| `TG_PER_MIN` | `config.py:102` | 18 | `tg()` | Telegram rate | n |
| overseer report | `rig-overseer.timer` on 109 | 20:40 UTC daily | systemd | When the daily report runs | r |
| failures digest | `room-failures-digest.timer` | Mon 07:00 UTC | systemd | Weekly digest | r |

### 2.4 Gateway and money (LXC 104)

| Knob | Lives in | Value | Read by | Effect | Freq |
|---|---|---|---|---|---|
| provider enabled list | `providers.yaml enabled:` (and `free_providers:`) | 9 in repo, 11 live | model-plan, provider-apply | Which providers are planned | w (panel /providers) |
| `paid:` per provider | `providers.yaml:117` | all false | model-plan, quota_gate | Pay-as-you-go on or off | r (panel) |
| `last_chance:` / `lead:` order | `providers.yaml` | empty / set | model-plan, gates | Which provider's money may be spent and in what order | r (panel) |
| **`usd_day` per provider** | panel `/providers` field, written to `paid_daily_usd:` by `provider-apply:326` | absent live | **nothing reads it** | None | (broken, see section 4) |
| last-chance key budget | `host-scripts/last-chance-key:38` | 1.00 USD per 24 h, 30 RPM | the LiteLLM key row | Hard money stop on the rung | r |
| OpenRouter day limit, balance floor | `openrouter-watch:36-37` | 0.30 USD, 1.00 USD | openrouter-watch | Pauses OpenRouter | r |
| OpenCode purse, HIGH/LOW | `providers.yaml opencode_purse`, `opencode-usage:45` | 85 / 40 % | opencode-usage | Steps off paid windows | r |
| `capacity`, `model_capacity`, `provider_rpm`, `provider_tpm`, `provider_request_cap` | `providers.yaml` | per provider | model-plan, model-daily-cap | Daily and per-minute limits | w (panel) |
| `paused:` with `retry_after` | `providers.yaml:333` | openrouter-free until 2026-10-05; cline_pass undated | model-plan, quota_gate | Provider is out until a date | **d (written by tools only)** |
| `deny:` (policy and owner kinds) | `providers.yaml:348` | about 39 | model-plan and the cap tools | Bans a model on lanes; policy entries never auto-lift | w |
| `tiers.<lane>.min_quality` and friends | `providers.yaml:135` | 30 to 80 | model-plan; rewritten by model-guard | Lane quality floor | r (two writers) |
| `pin_head:` | `providers.yaml:748` | 2 expired entries in repo | model-plan; model-repair writes, litellm-unpin removes | Forces a lane head | n |
| `router_settings` (`num_retries` 2, `cooldown_time` 60, `allowed_fails` 4, `retry_policy`) | `config.yaml`, generated by `model-plan --apply --write` | as shown | LiteLLM | Retry and cooldown behaviour | n |
| fallbacks, aliases, per-deployment rpm, tpm, timeout, weight | `config.yaml` (generated) | 86 rows live, 67 in repo | LiteLLM | Routing | n (owned by model-plan) |
| model-plan weights and thresholds (`DEFAULT_WEIGHTS`, `HEAD_WEIGHT` 20, `RELIABILITY_*`, and so on) | `model-plan` | constants | model-plan | Scoring | n |
| script thresholds in model-guard, model-daily-cap, model-health, model-refusals, rpm_gate, chain_deadline, quota_gate | the scripts | constants | themselves | When a model is rested, denied or lifted | n |

### 2.5 Rig-level files and timers

| Knob | Lives in | Value | Read by | Freq |
|---|---|---|---|---|
| `PROJECTS_ROOT`, `KIT_DIR`, `LITELLM_URL`, `WORKSPACE_ROOT`, `APP_HOST_PROJECTS_ROOT`, `SK_MCP_URL`, `WEBSEARCH_MCP_URL`, `APPHOST` | `/etc/rig.conf` | the rig's addresses | about 20 scripts | n |
| `CANVAS_LANES` | `/etc/rig.conf` | reasoning code review plan fast bulk strong | canvas-llm-profiles | r |
| `RIG_API_PORT` | repo `rig.conf` | 4010; **absent live** | rig-api, review-server | n |
| about 70 timers | 109, 104 and serv1 | for example autodispatch 3 min, goal-watch 5 min (its description says 20), overseer daily, nightly vzdump 03:30 keep 2 | systemd | n to r |
| failed units now | 104 `model-autoroute-apply`; serv1 `rig-storage-guard`, `rig-backup-stale-check` | failed | | B: show |
| role profiles, suffix prompts, sub-agent prompts, skills, hooks | `canvas-*-profiles`, `etc-openhands/*.md`, `oh-subagents/`, `openhands-canvas/skills/`, `canvas-workspace/` | prose | canvas | r (developer) |
| project rules | `<project>/.freellm/{branch,toolchain,hygiene,readignore,generated,deploy}`; `/data/project-notes.json`; `PROJECT-BRIEF.md` | per project | autodispatch, sk-run, bridge, review-server | r |

---

## 3. Classification

### (A) The owner controls these in the panel

| # | Setting (registry key) | Control | Default | Safe range | Confirmation | Undo | Takes effect |
|---|---|---|---|---|---|---|---|
| A1 | `dispatch.mode`: Автозапуск задач | 3-way segmented control: вимк / пробно / увімк | dry | off, dry, on | Yes when turning **on**: "кімнати почнуть працювати й витрачати квоту" | One tap back; the history line says who changed it and when | Next tick (at most 3 min) |
| A2 | `rooms.max_running`: Кімнат одночасно | stepper | 2 | 1 to 4 | Yes above 2: "більше пам'яті на 109 і більше квоти" | Stepper back | Next dispatch; running rooms are not stopped |
| A3 | per project: level, parallel rooms, parallel-safe (exists, on Projects) | choice, stepper, switch | auto-review, 1, off | the 3 levels; 1 to 3 | Yes for auto-merge: "злиття без тебе" | Back to the previous level | Next ending, next dispatch |
| A4 | `review.fix_rounds`: Раундів виправлення | stepper | 2 | 0 to 4 | No | Stepper back | The next review round |
| A5 | `merge.delay_min`: Затримка автозлиття | choice: 0, 15, 30, 60, 120 min | 30 | 0 to 240 | No | Back | The next auto-merge |
| A6 | `merge.per_day`: Автозлиттів на день на проєкт | stepper | 3 | 0 to 10 (0 means auto-merge is paused everywhere) | No | Back | Immediately |
| A7 | `dispatch.scout`: Розвідка перед стартом | switch | on | on or off | No | Switch | Next dispatch |
| A8 | `money.paid_usd_day`: Платні витрати на день, $ | number | 1.00 | 0 to 5.00 | Yes above the current value: "до $X на добу" | Back; history | Applied on the gateway through the existing encrypted request (about 2 min) |
| A9 | `money.arbiter_per_day`: Платний арбітр, викликів на день | stepper | 5 | 0 to 20 | No | Back | Immediately |
| A10 | provider pause until a date / resume (on /providers) | button plus date | none | up to 30 days | Yes: "провайдер не отримає жодного запиту до …" | "Повернути зараз" | Next model-plan run |
| A11 | owner deny of a model ("ніколи не брати цю модель") (on /providers) | button | none | none | Yes | "Дозволити знову" | Next model-plan run |
| A12 | notices: platform, destination, 11 categories, quiet hours (exists) | choice, switches, times | as today | as today | No | Switch back | Next notice |
| A13 | `notify.who_may_act` (exists) | text list of ids | empty | digits only | Yes when emptying it | Previous list in history | Next message |
| A14 | `rooms.instruction`: Стартова інструкція (exists) | textarea | empty | up to 4000 chars | No | Previous text in history | Next room |
| A15 | `rooms.language`: Мова кімнат (exists, but needs fixing) | choice: uk, en | uk | uk, en | No | Back | Next room, **including bridge rooms** |
| A16 | appearance: theme, density, panel language, refresh (exists) | as today | system, comfortable, uk, 60 | refresh 0 or 15 to 900 | No | Back | Immediately, this browser |

The A list is deliberately short. Everything on it is something the owner has decided at least once in
the record:
- autodispatch on and off: twice documented, plus every experiment;
- parallel rooms;
- fix rounds: two requests and four tasks citing the knob;
- the auto-merge caps;
- the last-chance money and the lead provider;
- notices and quiet hours;
- the starting instruction;
- the scout.

### (B) The owner can view but not edit: a read-only "Що зараз діє" block

- **Lanes:** each lane's head model and its standbys, from `model-plan` output. A hand choice belongs to
  model-plan inputs; per-lane variants are a separate open task.
- **Paused providers and models**, with their return time and the reason. Tools write them; the owner
  acts through A10 and A11.
- Lane holds (`guard.json paused_until`, `lane-pause.json`).
- **Dispatch state:** breaker, project backoff, why nothing is dispatched (task
  `rig-panel-2026-09-29-why-nothing-is-dispatched-is-only-in-the-journal`).
- Step budgets: 200 per room, 80 for a reviewer, canvas cap 300.
- Auto-merge diff caps of 200 files and 5000 lines. Show them; editing is not worth a control until the
  owner decides whether the limit should exist at all.
- Scout thresholds (3 files / 300 lines; 6 / 900).
- Gateway daily caps against today's usage (`usage.json`).
- Timers that are failed or late. Today three are failed: `model-autoroute-apply` on 104, and
  `rig-storage-guard` and `rig-backup-stale-check` on serv1.
- Per-project rules: `.freellm/branch`, `toolchain`; project notes. These are later candidates for A.
- The bot token: present or absent, and its length. The chats the bridge has learned.

### (C) Operator-only, kept in files

| Group | Why it stays in files |
|---|---|
| Secrets: provider keys, `TG_BOT_TOKEN`, `LITELLM_KEY`, `WEBHOOK_TOKEN`, `RIG_CHECK_KEY`, canvas session key, the panel token | Secrets. Provider keys already travel encrypted from /providers. The bot token keeps its write-only box, but see S11. |
| Addresses and paths in `/etc/rig.conf`, `.env` URLs, ports, TLS paths | They differ per rig, not per day. A wrong value cuts the panel off from what it would need to undo it. |
| Bridge poll, stream, render, sweep and guard timings (about 100 knobs) | Rarely touched. A wrong value makes rooms look stuck. The 2026-10-03 review already warns against adding more env knobs. |
| Gateway `router_settings`, fallbacks, model-plan weights and thresholds, guard and health constants | `config.yaml` is generated. These are tuning for the planner, not owner decisions. A wrong value takes every lane down. |
| Timers and their schedules (including the overseer and the backups) | Rare. Turning off a notice category is the owner's lever, not the timer. |
| Role profiles, suffix prompts, sub-agent prompts, skills, hooks, the deny list | Developer artefacts that need review and tests. The 2026-10-04 role-instruction research argues against owner edits. The starting instruction (A14) is the owner's hook. |
| `AUTODISPATCH_DENY`, `SPLIT`, backoff ladders, `MIN_HEADROOM`, `PURSE_MAX_PCT` | Safety rails. Rare. |

### (D) To remove or derive automatically

| Item | Why |
|---|---|
| `filter` (Стартовий фільтр рев'ю) | `/review` only redirects now and no page reads the value. The live value `working` is not even one of its choices, so the select shows "відкриті" and is wrong about what is stored. |
| `refresh` as a panel-wide setting | Only `/dash` reads it. Now, Inbox and Projects hard-code 15 s; Task hard-codes 20 s. Either every page reads it, or it is removed. S9 makes every page read it. |
| `AUTODISPATCH_MAX_ACTIVE` together with `MAX_ACTIVE_TASKS` | One concept, two values (2 and 4). Replace both with A2. Also delete the copy `THROUGHPUT_MAX_ACTIVE = 2` in review-server. |
| `TELEGRAM_OFF` env and the `/data/telegram.off` flag | Three switches for one fact. `platform = none` is the one the owner can reach. |
| `/etc/rig-autodispatch.conf` | Becomes registry key A1. The MCP `autodispatch_mode` writes through the registry. |
| `panel-settings.json`, 2 copies of `project-policy.json`, `starting-instruction.txt` | Four mirrors of panel state. They are replaced by one store mounted read-only where it is needed (section 5). |
| `paid_daily_usd` (`usd_day` on /providers) | Written, never enforced. Either wire it to the per-provider budget or delete the field (S5). |
| `WATCH_DEBOUNCE_SECONDS` (`bridge.py:5646`) | Overwritten by `bridge.py:9819`, so it has no effect. |
| `THINK_EDIT_SECONDS`, `OH_BASE_URL`, `WORKTREE_TASKS` | Read by nothing. |
| compose lines that equal the code default (`TOOL_EVENTS`, `STREAM_DELTAS`, `RICH_TABLES`, `ASK_BUTTONS`, `AUTO_CLOSE_TOPIC`, `HISTORY_MESSAGES`, `SYNC_HISTORY_MESSAGES`, `TRANSCRIBE_MODEL`), and `AUTO_FIX_ROUNDS_MAX` in `.env` | They look like settings and do nothing. |
| `MAX_PER_DAY = 200`, `MIN_GAP_MIN = 0` | No longer throttles by the owner's 2026-09-27 decision. Delete the code paths. |
| `PROJECT_PARALLEL_MIN/MAX/DEFAULT` in review-server and again in rig-autodispatch; `HOLD_LIMIT_DISPLAY`, `HOLD_MAX_AGE_H_DISPLAY`, `THROUGHPUT_CYCLE_SECONDS` | Copies of another program's constant. Derive them from the registry or from the owner. |
| 5 "busy states" tuples with different members | `BUSY_STATES`, `DISPATCH_HOLD_STATES`, `OVERLAP_ACTIVE_STATES`, `REGATE_BUSY_STATES`, `BUSY_STATUSES`. One constant in `rigcore`. Not a setting. |
| `GOAL_COOLDOWN` (300) and `GOAL_WATCH_COOLDOWN` (600); `NO_COMMIT_RUNG1` copied as `AUTODISPATCH_FAILURE_MIN_CALLS` | Same concept, separate numbers. |
| `budget_gate.py`, `ollama-watchdog`, `enable_health_check_routing` / `background_health_checks` (false), expired `pin_head` entries | Dead on the gateway. |
| The `dash_messenger()` comment "Three, not four. `reviews` was removed" | Stale: `NOTIFY_EVENTS` has 11 entries, including reviews. |

---

## 4. Findings

### 4.1 Missing: decisions with no control, or that need a shell

1. **Autodispatch off, dry or on.** The owner's most frequent decision has no control. The Now page tells
   the owner to edit `/etc/rig-autodispatch.conf`. It was flipped by shell for the 2026-10-05 experiment
   and the 2026-09-29 canary.
2. **How many rooms at once.** It is not a setting the owner can reach, and it lives in two places with
   different values (section 4.2, item 2).
3. **Fix rounds** (`AUTO_FIX_ROUNDS_MAX`). Env only. The bridge reads `.env` only when the container is
   created, so changing it means an operator recreating the container. It was asked about on 09-29 and
   09-30.
4. **Auto-merge pace:** the delay (30 min) and the per-day cap (3). Env only, while auto-merge itself is a
   panel choice.
5. **A money ceiling the owner can set.** The real ceilings are hardcoded: last-chance 1.00 USD per day,
   OpenRouter 0.30 USD per day. The one field the panel offers is dead (section 4.2, item 1).
6. **Pausing or resuming a provider, and banning a model,** as the owner's own act. Only tools write
   `paused:` and `deny:`. The panel shows paused providers, per proposed task
   `rig-model-2026-10-04-the-panel-shows-paused-providers-with-a-return-time`, but cannot set them.
7. **Scout on or off.** Env only (`AUTODISPATCH_SCOUT`).
8. **Paid arbiter calls per day.** Env only (`ARBITER_DAILY_CAP`).
9. **Undo and a change history.** No setting records its previous value or who changed it.
   `actions.log` notes messenger saves only.
10. **A view of what is in force:** lanes and their heads, caps against usage, failed timers. Today it is
    scattered over Now, /providers and the gateway UI.

### 4.2 Broken: shown but not wired, a dead path, two sources, or a stored default that wins

1. **`usd_day` on /providers is a dead money control.** The panel writes `paid_daily_usd:` through
   `provider-apply:326`. A grep of `/etc/litellm` and `/usr/local/bin` on 104 finds it only in
   `provider-apply` and its backups, and the live `providers.yaml` has no such block. A daily dollar
   limit that the owner sets is enforced by nothing. This is the most dangerous item, because it
   concerns money.
2. **Room limit has two sources of truth.** `AUTODISPATCH_MAX_ACTIVE` is 2 and the bridge's
   `MAX_ACTIVE_TASKS` is 4 (compose line 54; `printenv` in the container says 4). A third copy,
   `THROUGHPUT_MAX_ACTIVE = 2`, sits in review-server.
3. **"Мова кімнат" does not reach the bridge.** The panel writes `/etc/rig.conf DEFAULT_LANG`. The bridge
   reads its `.env` copy, made by `rig-stack-env` when the container is created. A change on the page
   affects panel-dispatched rooms only, until an operator recreates the container.
4. **"Оновлення, секунд" applies to one page out of five.** Only `/dash` calls `refreshSeconds()`.
5. **"Стартовий фільтр рев'ю" is dead and wrong.** No page reads it. The stored `working` is not a choice,
   so the page shows "відкриті".
6. **Telegram off has three switches:** `platform = none`, `TELEGRAM_OFF`, and `/data/telegram.off`.
   Only the first is on the page.
7. **Panel state has four mirrors:** `panel-settings.json`, 3 copies of `project-policy.json` (panel,
   bridge `/data`, canvas hooks dir), and `starting-instruction.txt`. Each is "best effort": a failed
   copy is logged and the save still reports success. That is a second source of truth that can
   silently go stale.
8. **Two writers for the same keys.** `messenger_apply()` and `settings_write()` both write `platform`
   and `notify_*` into `settings.json`, each with its own validation.
9. **The notice checklist layout is broken.** The box is detached from its label on a desk, and on a
   phone labels split mid-phrase (screenshots). The owner cannot tell which box is which.
10. **`WATCH_DEBOUNCE` is assigned twice** (`bridge.py:5646` reads `WATCH_DEBOUNCE_SECONDS`=30;
    `bridge.py:9819` reads `WATCH_DEBOUNCE`=45). The first is dead.
11. **The `goal-watch.timer` description says every 20 minutes;** it runs every 5. The rig-architecture
    skill also still describes a 20-minute autodispatch and a 45-minute gap; live is 3 minutes and 0.
12. **A browser value overrides the system.** For `theme`, `density` and `refresh`, localStorage wins
    over the host value, and the top-bar theme button writes localStorage only. That is acceptable for
    appearance. But `lang` is host-stored with "your own switch still wins", so for a non-engineer the
    same page has two different precedence rules. The registry makes this explicit per key
    (`scope: browser`).
13. **The link at the foot of the page points to a tab that is not there.** It says "автоматизація
    налаштовується на вкладці «задачі»", but the tab is called «проєкти» in the top bar.
14. **Repo drift on settings files.** `RIG_API_PORT` is in the repo's `rig.conf` and absent from live
    `/etc/rig.conf`. The repo's `providers.yaml` and `config.yaml` lag live (86 rows against 67, and
    three callbacks missing).

### 4.3 Secrets

- **The bot token** is write-only on the page, shown as present plus a length. No value goes outbound;
  verified in the rendered DOM. **But it is accepted as plain JSON on any port.** On the plain `:8099`
  (the `?plain=1` route this review used) it would cross the LAN unencrypted, while provider keys are
  encrypted to the gateway key. A secret write should be refused on the plain port (S11).
- **A real Telegram id is hardcoded in a placeholder.** The `allowed_users` placeholder in
  `SETTINGS_SCHEMA` contains a 9-digit number that also occurs in the bridge's live `state.json`, so it
  is a real id. It is shown on the page and committed in the repo. It is not a credential, but it should
  be a made-up example.
- **The page shows the learned chat id in clear text** ("зараз піде в …") and in the chat choices. That
  is acceptable for the owner's own panel, but it is why every screenshot must be masked. The harness
  used here masks every run of 6 or more digits.
- The panel token lives in the page `<meta>`. That is by design (it stops cross-origin writes, not
  passers-by), and it is why page source must never be dumped.
- No API key, master key or provider key is readable from any panel answer that I checked
  (`/api/dash/settings` returns `secrets: {token: {present, len}}` only).

---

## 5. The registry: one small `rigcore` module

**Name:** `devtools-stacks/rig-core/rigcore/common/settings.py`. It sits at the L0 layer next to
`config.py`, with no imports beyond the standard library, so the panel, the bridge, rig-autodispatch
and the canvas hook can all import it. It is about 200 lines.

**One store:** `/var/lib/rig/settings.json` on 109.
- Its directory is bind-mounted **read-only** into the `oh-telegram` container as `/rig` and into
  `agent-canvas`. It is a directory, not a file, because an atomic `os.replace` breaks a single-file bind
  mount.
- `litellm-usage-push` already carries the notice settings to 104 and serv1. It carries this one file
  instead.
- The panel is the only writer. rig-ops MCP and scripts write through `rigcore.common.settings.write()`.

```python
# rigcore/common/settings.py - every owner setting, one place. A key here is the only source of its value.
@dataclass(frozen=True)
class Setting:
    key: str                 # "dispatch.mode"
    kind: str                # "choice" | "int" | "float" | "bool" | "text" | "time" | "ids"
    default: object
    group: str               # "work" | "review" | "money" | "notify" | "look"
    choices: tuple = ()
    min: float | None = None
    max: float | None = None
    scope: str = "rig"       # "rig" | "project" | "browser"
    store: str = "settings"  # "settings" (/var/lib/rig/settings.json) | "gateway" (encrypted request)
    reload: str = "read"     # "read": mtime-checked on every read | "tick": the next dispatcher tick | "room": the next room
    confirm_uk: str = ""     # non-empty means the page asks before saving; {value} is filled in
    uk: str = ""             # label
    hint_uk: str = ""        # one line on what it does
    en: str = ""
    hint_en: str = ""

SETTINGS = (...)             # the table below; secrets are not allowed here (kind "secret" does not exist)

def get(key, project=None)   # value, or the project's own value, else the default. Never os.environ.
def values()                 # every key, for the panel answer
def write(changes, who)      # validate against kind, choices and range, then atomic write; returns (changed, refused).
                             # Appends {"at", "who", "key", "was", "now"} to a 50-entry "history" list in the store.
def undo(key, who)           # writes back the "was" of the newest history entry for key
```

**Rules:**
- **No env override for a registry key.** The `config.py` and `rig-autodispatch` constants it replaces
  are deleted, along with their `.env` and compose lines. That is what makes it one source.
- **Shell readers use a tiny CLI.** `rig-setting <key>` prints the value, so a shell script never parses
  the JSON itself. `DEFAULT_LANG` leaves `/etc/rig.conf`, and the readers that used it switch to
  `rig-setting rooms.language`: `rig-stack-env`, `canvas-agent-profiles` and `i18n.py`. `/etc/rig.conf`
  keeps only what differs between rigs (addresses), which is what its own header says it is for.
- `store: "gateway"` keys are written by the panel as the existing encrypted provider request.
  `provider-apply` applies them, and `get()` returns the last value the gateway acknowledged
  (`result.json`).
- A reader never caches longer than one mtime check. That is the shape `gate_settings()` already uses.
- `SETTINGS_SCHEMA` in review-server and `project_policy_schema()` become a projection of `SETTINGS`
  (labels and hints live in the registry). The page still renders from one answer.

**Keys:**

| Key | Kind | Default | Range | Store | Reload | Replaces |
|---|---|---|---|---|---|---|
| `dispatch.mode` | choice | dry | off, dry, on | settings | tick | `/etc/rig-autodispatch.conf` |
| `rooms.max_running` | int | 2 | 1 to 4 | settings | tick | `AUTODISPATCH_MAX_ACTIVE`, `MAX_ACTIVE_TASKS`, `THROUGHPUT_MAX_ACTIVE` |
| `dispatch.scout` | bool | true | | settings | tick | `AUTODISPATCH_SCOUT` |
| `project.level` | choice per project | auto-review | off, auto-review, auto-merge | settings (`projects` map) | read | `project-policy.json` x3 |
| `project.parallel_rooms` | int per project | 1 | 1 to 3 | settings | tick | the same, plus `PROJECT_PARALLEL_*` x2 |
| `project.parallel_safe` | bool per project | false | | settings | tick | the same |
| `review.fix_rounds` | int | 2 | 0 to 4 | settings | read | `AUTO_FIX_ROUNDS_MAX` |
| `merge.delay_min` | int | 30 | 0 to 240 | settings | read | `AUTOMERGE_DELAY_MINUTES` |
| `merge.per_day` | int | 3 | 0 to 10 | settings | read | `AUTOMERGE_DAILY_CAP` |
| `money.paid_usd_day` | float | 1.00 | 0 to 5 | gateway | about 2 min | `last-chance-key DEFAULT_USD_DAY`, `paid_daily_usd`, the `usd_day` field |
| `money.arbiter_per_day` | int | 5 | 0 to 20 | settings | read | `ARBITER_DAILY_CAP` |
| `rooms.instruction` | text, at most 4000 | "" | | settings | room | `starting_instruction`, `starting-instruction.txt` |
| `rooms.language` | choice | uk | uk, en | settings | room | `default_lang`, `/etc/rig.conf DEFAULT_LANG`, the bridge `.env DEFAULT_LANG` |
| `notify.platform` | choice | telegram (none without a token) | telegram, ntfy, none | settings | read | `platform`, `TELEGRAM_OFF`, `telegram.off` |
| `notify.chat` | choice | "" | learned chats | settings | read | `notify_chat` |
| `notify.<category>` x 11 | bool | true | | settings | read | `notify_*` |
| `notify.quiet`, `notify.quiet_from`, `notify.quiet_to`, `notify.quiet_all` | bool, time, time, bool | false, 23:00, 08:00, false | HH:MM | settings | read | `quiet_*`, `GATE_QUIET_DEFAULT` |
| `notify.who_may_act` | ids | [] | digits | settings | read | `allowed-users.json` |
| `look.theme`, `look.density`, `look.lang`, `look.refresh` | choice, choice, choice, int | system, comfortable, uk, 60 | refresh 0 or 15 to 900 | settings, `scope: browser` | read | the four appearance keys; `filter` is deleted |

These stay out of the registry: secrets (`TG_BOT_TOKEN` and `TG_ALLOWED_CHATS` stay in the bridge
`.env`, behind the messenger door) and everything in class C.

---

## 6. Settings page layout (phone first)

The order is by how often the owner touches a group, not by where the value is stored. Each setting has
a label and one line on what it does, in Ukrainian. The technical "як це працює" stays folded, as today.
Each group ends with a quiet "змінено: …, учора 21:04 · повернути" line taken from the registry history.

```
Налаштування
┌ Робота ────────────────────────────────────────────────┐
│ Автозапуск задач            [ вимк | пробно | увімк ]  │
│   Чи починає rig нові задачі сам. «Пробно» лише пише,  │
│   що б запустив.                                       │
│ Кімнат одночасно            [ − 2 + ]                  │
│   Скільки задач rig веде водночас. Більше = швидше,    │
│   але більше пам'яті й квоти.                          │
│ Розвідка перед стартом      [■]                        │
│   Швидкий план перед кодом: менше марних кімнат.       │
│ Мова кімнат                 [ українська ▾ ]           │
│   Якою мовою агенти пишуть тобі й одне одному.         │
│ Стартова інструкція         [ textarea ]               │
│   Додається до кожної нової кімнати.                   │
│ Автоматизація по проєктах → «Проєкти»                  │
└────────────────────────────────────────────────────────┘
┌ Перевірка і злиття ────────────────────────────────────┐
│ Раундів виправлення         [ − 2 + ]                  │
│   Скільки разів rig сам повертає роботу на             │
│   виправлення, перш ніж спитати тебе.                  │
│ Затримка автозлиття         [ 30 хв ▾ ]                │
│   Час, щоб ти встиг зупинити злиття.                   │
│ Автозлиттів на день         [ − 3 + ]                  │
│   На один проєкт. 0 = автозлиття на паузі.             │
└────────────────────────────────────────────────────────┘
┌ Гроші ─────────────────────────────────────────────────┐
│ Платні витрати на добу      [ $1.00 ]                  │
│   Більше rig не витратить, навіть якщо безкоштовне     │
│   скінчилось.                                          │
│ Платний арбітр, разів на добу [ − 5 + ]                │
│   Сильна модель розсуджує спірне рев'ю.                │
│ Паузи провайдерів і заборони моделей → «Провайдери»    │
└────────────────────────────────────────────────────────┘
┌ Сповіщення ────────────────────────────────────────────┐
│ Куди   [ Telegram ▾ ]  [ чат ▾ ]  [надіслати тестове]  │
│ Що надсилати  (one box per row, label beside its box): │
│   [■] кімнати й запуск  [■] рев'ю  [ ] моделі …        │
│ Тихі години  [■]  з [23:00] до [08:00]  [ ] і критичні │
│ Хто може діяти  [ ids ]                                │
│   Порожньо = будь-хто з дозволеного чату.              │
└────────────────────────────────────────────────────────┘
┌ Вигляд ────────────────────────────────────────────────┐
│ Тема · Щільність · Мова панелі · Оновлення (сек)       │
└────────────────────────────────────────────────────────┘
▸ Що зараз діє (лише перегляд)
   смуги та їхні моделі · паузи й заборони з часом повернення · сьогоднішні
   ліміти проти витраченого · бюджети кроків · ліміти автозлиття ·
   невдалі таймери
▸ Підключення
   Токен бота: є, N символів [замінити] (only on https)
```

**Layout rules:**
- Phone: a single column with 44 px rows. Switches are one row each: box, then label, then the hint
  under the label. That fixes item 9 in section 4.2. Groups after "Сповіщення" start folded on a phone.
- Desk: the same order, two columns from 1100 px. Робота and Перевірка sit on the left; Гроші and
  Сповіщення on the right.
- Confirmation is a small sheet that states the effect in one sentence ("Кімнати почнуть працювати й
  витрачати квоту. Увімкнути?"). Only the keys with `confirm_uk` ask.
- Undo is the history line, one tap.

---

## 7. Implementation plan (small slices, each a task file)

| Slice | Task file (`docs/TASKS/proposed/`) | Depends on |
|---|---|---|
| S1 | `rig-panel-2026-10-04-settings-s01-one-registry-and-one-store.md` | none |
| S2 | `rig-panel-2026-10-04-settings-s02-autodispatch-mode-from-the-panel.md` | S1 |
| S3 | `rig-panel-2026-10-04-settings-s03-one-limit-for-rooms-at-once.md` | S1 |
| S4 | `rig-panel-2026-10-04-settings-s04-review-and-merge-knobs-leave-the-env.md` | S1 |
| S5 | `rig-panel-2026-10-04-settings-s05-the-daily-money-limit-is-enforced-or-gone.md` | none (wiring); S1 for the registry key |
| S6 | `rig-panel-2026-10-04-settings-s06-the-owner-pauses-a-provider-and-bans-a-model.md` | none |
| S7 | `rig-panel-2026-10-04-settings-s07-one-switch-silences-telegram.md` | S1 |
| S8 | `rig-panel-2026-10-04-settings-s08-room-language-reaches-the-bridge.md` | S1 |
| S9 | `rig-panel-2026-10-04-settings-s09-dead-and-duplicate-knobs-removed.md` | none |
| S10 | `rig-panel-2026-10-04-settings-s10-the-page-is-grouped-by-what-the-owner-decides.md` | S1 to S4 |
| S11 | `rig-panel-2026-10-04-settings-s11-a-secret-is-never-accepted-in-clear.md` | none |

**Order:**
1. S9, S11 and S5 first. They are independent and small, and S5 concerns money.
2. Then S1, the foundation.
3. Then S2, S3 and S4, which are the owner's most frequent decisions.
4. Then S7 and S8.
5. Last, S6 and S10.

Each slice deletes what it replaces in the same commit.

**What this supersedes:**
- `docs/TASKS/proposed/rig-panel-settings-candidates-2026-09-15.md`: its top candidate (`MAX_ACTIVE_TASKS`)
  is S3. The bridge render toggles it listed are class C here.
- `rig-panel-2026-09-26-a-project-can-be-set-to-review-and-merge-its-rooms-by-itself.md` is still
  `proposed`, though the control is live. It should move to done.

**Related open tasks:**
- `rig-panel-2026-09-29-why-nothing-is-dispatched-is-only-in-the-journal.md` (feeds B)
- `rig-model-2026-10-04-the-panel-shows-paused-providers-with-a-return-time.md` (B, then S6)
- `rig-panel-2026-09-29-the-settings-payload-is-refetched-on-every-page.md`
- `rig-bridge-2026-09-26-a-room-that-runs-out-of-steps-can-be-given-more.md`: a per-room action, not a
  setting.
