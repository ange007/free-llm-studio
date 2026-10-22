# Decisions without one owner: an audit (2026-10-22)

The owner asked, 2026-10-22: «І шукаємо одразу інші місця з рішеннями в кількох місцях без спільної точки щоб виправити».
This audit lists every **decision** the rig and core make in more than one place with no single owner. It covers those beyond
the five consolidations already under way, which this audit does not redo:

- **(1) identity.** Provider/model identity and price class move to core `lib/identity.py` (design `2026-10-20-one-identity-layer-design.md`).
- **(2) state.** Task and room state move to `rigcore/state/` (design `2026-10-22-one-state-model-for-tasks-and-rooms-design.md`).
- **(3) when.** Rules for when the next attempt happens are being inventoried (`2026-10-22-every-rule-that-decides-when-work-happens.md`).
- **(4) ladder.** Lane choice moves to `rigcore/common/ladder.py`.
- **(5) client access.** Client access moves to core (`2026-10-22-client-access-belongs-to-the-core-design.md`).

**Method.**
- Everything below was read from code, task files and git log. No code was run.
- Six searches were made, one per decision cluster. Each high-severity claim was then re-read at its line, and these are marked **(verified)**.
- Any line not marked verified is a reading of the code, not a measurement.

**Path prefixes.**
- `RC/` = `free-llm/devtools-stacks/rig-core/rigcore/`
- `HS/` = `free-llm/devtools-stacks/host-scripts/`
- `AH/` = `free-llm/devtools-stacks/app-host-scripts/`
- `RP/` = `free-llm/devtools-stacks/review-panel/`
- `CW/` = `free-llm/devtools-stacks/canvas-workspace/`
- `CORE/` = `free-llm-core/`

Severity scale: **S1** money or data loss, **S2** wrong action, **S3** wrong display. Frequency is how often the decision is taken.

## Ranking

| # | Decision | Sev | Freq | Folds into | Fix first? |
|---|---|---|---|---|---|
| F1 | Is a branch merged (and may it be deleted) | S1 | every merge | partly (2) | **yes, step 1 now** |
| F2 | Is a lane or deployment paid (the rig side) | S1 | every dispatch, switch and review | (1) rig steps; (4) | **yes** |
| F3 | Is a test run green, and for which head | S2, near S1 | every merge | no | **yes** |
| F4 | The day boundary and time zone | S1 (quota), S3 (display) | continuous | partly (3) | **yes** (DST on 2026-10-25) |
| F5 | What is secret-shaped, and where masking happens | S1 (leak) | rare event, high cost | no | yes, small |
| F6 | Which branch is the base | S2 | every run, merge and GC | no | after F1/F3 |
| F7 | Is a task done/open/rejected, plus task-file parsing | S2 | every tick | partly (2) | after (2) lands |
| F8 | Was a room's end an infra fault | S2 (ladder towards paid; breaker) | every error end | partly (4) | yes, small |
| F9 | A project's automation level, pause and list | S2 | every tick and merge | no | owner question first |
| F10 | Localised text used as logic | S2 / S3 | every card and merge | partly (2) | with F1 |
| F11 | Project root and canonical tree naming | S2 latent (feeds F1) | every path | no | with F1 |
| F12 | Notifications: dedup, quiet hours, what rings | S3 (noise or silence) | continuous | no | later |
| F13 | Duplicated knobs with different defaults | S2 latent | on change | partly (3) | later |
| F14 | Spend readers and money windows | S3 (S1 latent) | continuous | (1) C10 | later |
| F15 | Task size and complexity | S2 (a task never dispatched) | per task | no | later |
| F16 | Lane and role names hard-coded in the rig | S2 latent | per dispatch | (4) + (5) | note only |
| F17 | Model-name normalisation for reviewer strength | S2 | per review | (1) `model_key` | note only |
| F18 | Room alive/stuck/silent; busy-status tuples | S2 | every tick | (2) + (3) | note only |
| F19 | Dangerous-command vocabulary | S3 | rare | no | later |

---

## F1. Is a branch merged (and may it be deleted)? S1

**The decision.** The intended owner is `RC/common/mergetruth.py`. Its `ok()` checks that the branch is an ancestor, newer than
`created`, and not first-parent. Its `same()` checks cherry or patch-id over the newest 300 commits. Its `is_merged` is documented as
"the one reading". Most readers bypass it.

**Implementations.**
- `RC/merge/finish.py:504-517` **(verified)**.
  - It runs `git rev-parse --verify` on the branch inside the **canvas view** (`_config.CANVAS_PROJECT_ROOT/<project>`).
  - "No" is logged as `гілки … немає - вважаю злитою` and returns `"вже злито"`.
  - `RC/decide.py:557-569` then sets `merged=True` and pops `branch`. `telegram/callbacks.py:398` does the same.
  - `finish.py:1038` supersedes sibling attempts on the same result.
- About 35 readers use the raw `row.get("merged")` flag:
  - `superseded.py:73,137`, `merge/finish.py:307,489`, `decide.py:488,878`, `records.py:848,977`
  - `review/sweeps.py:186,509`, `gate/tests.py:845`, `merge/policy.py:874`, `basebroken.py:60`, `previewgc.py:57`
  - `panel/taskclose.py:531`, `panel/taskpage.py:348`
- `HS/review-server:400-402` (`branch-ancestor-of-base`): a bare ancestor check. A branch that never committed reads as merged.
- `RC/common/taskdone.py:47` (`BRANCH:merged`): bare `merge-base --is-ancestor`.
- `RC/panel/taskrows.py:55-57`: `ahead>0` means live, else the flag.
- `RC/panel/taskwrite.py:327` (`work_landed_in_base`): ancestry of head, mergedhead or mergedcommit, with no patch-id.
- `RC/merge/breaker.py:199` (`_landed`): ancestry against the canonical `HEAD`, not `$BASE`.
- Commits ahead are counted as `base..branch` in `RC/git.py:1001` (`branch_load`), `RC/dispatcher/branches.py:49` and `AH/sk-worktree:482`. A squash or cherry-pick merge reads as not merged.
- Deletions:
  - `RC/panel/roomguard.py:121`, `panel/roomsweeps.py:185`, `panel/worktrees.py:502` and `git.py:903` run `branch -D` with no merged or ahead check.
  - `git.py:1086` uses `-d`, which is safe.

**How they differ.**
- **Missing does not mean merged.** A branch can be missing from the canvas view because of the `-D` paths above, a wrong root spelling (F11), or a mount the sandbox does not see. In each case the record is stamped merged forever (`is_merged`: a "no" from git never un-merges), its branch field is dropped, and the siblings are superseded. `mergetruth.ok` would say no.
- **Hand squash.** A squash merged by hand reads merged to mergetruth and merge-crosscheck, but `live` on the panel and not-merged to `commits_ahead` and `sk-worktree`.

**Symptoms.**
- `docs/TASKS/done/rig-panel-11-a-working-room-reads-as-merged.md`
- `done/rig-records-2026-10-13-the-merged-flag-misses-merges-made-outside-the-merge-step.md`
- `proposed/rig-records-2026-10-13-readers-of-merged-move-to-the-git-truth.md`, partly done: about 8 of 35 readers moved.

**Owner.** `RC/common/mergetruth.py`, extended with `may_delete(branch)`.

**Steps.**
1. In `finish.py`, a missing branch asks `mergetruth.ok/same` on the host tree (`records.project_on_host`). Only a yes is "вже злито". Otherwise refuse with "branch missing, not merged". This is one function and one test.
2. Every `branch -D` site calls `mergetruth.may_delete` (merged by git, or zero commits ahead and no worktree). Otherwise it uses `-d`.
3. Move the raw-flag readers to `is_merged` in the batches of the existing proposed task, gates and sweeps first.
4. `review-server:400`, `taskdone` `BRANCH:merged`, `breaker._landed` and `taskrows` call mergetruth (or read its published answer).
5. The state model (2) reads `is_merged` as an input and never the flag.

## F2. Is a lane or deployment paid? (the rig side) S1

The identity design covers core and the panel's `settled_free`. It does **not** cover the bridge's lane-level readers below. One proposed
task, `docs/TASKS/proposed/rig-bridge-2026-10-22-the-bridge-reads-a-lane-as-paid-from-provider-names.md`, covers R1 only.

**Implementations.**

| # | Place | Rule |
|---|---|---|
| R1 | `RC/gateway.py:59-60` `litellm_tiers` **(verified)** | `paid = model starts with openrouter/ and has no ":free", or starts with mistral/`. Two provider prefixes. |
| R2 | `RC/common/ladder.py:99-108` `deployment_is_free` **(verified)** | free when `model_info.free` is true, or both cost fields are present and zero |
| R3 | `RC/common/ladder.py:116` `lane_is_free` | every row has `free` and not `paid` |
| R4 | `RC/dispatcher/laneread.py:77-92` `router_lane_is_free` **(verified)** | R2, but zero costs in `litellm_params` count as free |
| R5 | `RC/review/independence.py:239-243` `_paid` **(verified)** | the head row's R1 flag; `lead` is exempt (`:36-40`) |
| R6 | `RC/panel/dispatching.py:531` `agent_lanes` **(verified)** | any row with R1 `paid` |
| R7 | `RC/dispatch.py:705` → `ladder.heir_lane` **(verified)** | any row with R1 `paid` |
| R8 | `RC/panel/attemptlane.py:43,67` **(verified)**, `RC/lanes.py:409` | "usable = not R1 paid", the automatic ladder's money guard |
| R9 | `CW/ai_command.py:137-157` **(verified)** + `CW/ai-tasks.json` `paid_lanes` | listed name (`plan-paid`, `review-paid`, `reasoning-paid`, `code-paid`), or every row priced |
| R10 | `RC/telegram/commands_settings.py:26-45,219-224` | R1 split; `TIER_PAID` repeats R9's names |
| core | `CORE/lib/identity.py` `price_class` → stamped by `modelplan/writer.py:458` as `model_info.price_class` | the intended owner. **No rig code reads it.** |

**How they differ.**
- **(verified)** `review-static-fb5` is `openrouter/openrouter/free`, stamped `price_class: free`, `free: true`, zero cost (`litellm/config.yaml:1508-1513`).
  - R1 says paid. R2 and core say free.
  - So `lane_is_free("review-static")` is false, `agent_lanes` lists the lane as paid, and the heir refuses it.
- **Every metered provider R1 does not name reads as unpaid** (vercel, zen, deepinfra, novita, xai/deepseek direct). The money guards built on R1 do not hold for those lanes:
  - "the automatic ladder never starts on a paid lane" (R8)
  - "a reviewer never spends" (R5)
  - "the heir never inherits a paid lane" (R7)
- **(verified)** R4 reads the included (subscription) row `lead-fb2` as free: zero `litellm_params` costs, no `free` flag.
  - Core's `quota_gate.price_free` (`CORE/litellm/quota_gate.py:919-924`) says explicitly that this reading is wrong.
  - All three included rows sit on `lead` today, so this is latent.
- R5 (head only) and R6/R7 (any row) answer the same lane in opposite ways.
- R5 exempts `lead` while core's `lane_roles.ROLES["lead"]` says `paid: no`.
- R9's names `review-paid`, `reasoning-paid` and `code-paid` do not exist in core's role table.

**Owner.** Core already stamps `model_info.price_class`. In the rig, one reader: `ladder.deployment_class(model_info)` gives `free` / `included` / `metered` / `unknown`, with unknown read as metered. Lane-level answers are derived from it: `lane_class(rows, lane, scope="head"|"chain")`.

**Steps** (fold into identity rig steps R1-R4, after C6):
1. `litellm_tiers` adds `price_class` from `model_info` and computes `paid = class in (metered, unknown)`. Callers do not change. This alone fixes R5-R8 and R10.
2. `laneread.router_lane_is_free` drops the `litellm_params` merge and uses `deployment_class`.
3. `ai_command.lane_is_priced` and `TIER_PAID` read the class. Delete `paid_lanes` from `ai-tasks.json`.
4. Decide R5's `lead` exemption with core's role data (`paid_by_design`). See F16.
5. Delete the R1 prefix rule. Add a test that no rig file contains `startswith("openrouter/")` or `":free"`.

## F3. Is a test run green, and for which head? S2, near S1

**Implementations.**
- **Writers.**
  - `RC/actions/result.py:386-388`: exit code 0 means green. Skipped and flaky tests count as passed; exit 124 counts as plain red.
  - "Tests actually ran" has four rules:
    - `gate/tests.py:225` looks for a `Tests:`, `OK (` or `assertions` substring.
    - `_npm_suite` (`:796-801`) needs a package-shaped line.
    - `_php_suite` (`:818`) and `gate/check.py:419-434` need `counts.reported`.
    - `verdict_for_each_package` (`:599`) also uses `failed` and `files_failed`.
- **Freshness readers.**
  - Exact head equality: `gate/tests.py:164`, `gate/check.py:476`, `merge/policy.py:457`, `gate/rounds.py:317`.
  - `merge/policy.py:534` uses `run_still_valid`. That compares the diff between two heads by `CODE_EXT` (`gate/tests.py:906`) **(verified)**: `.php .js .ts .vue .py .sh .sql .yml .yaml`.
  - `panel/worktrees.py:550` uses a prefix match.
  - `RC/outcome.py:229` `gate_green` **(verified)** is `test_green is True and bool(test_head)`, with no comparison to the current head.
  - `review/brief.py:131` tells the reviewer "green" with no head check.

**How they differ.**
- **Missing extensions.** `CODE_EXT` lacks `.tsx .jsx .json .css .html .mjs`. A commit touching only those keeps an older green valid for merge, while the review is invalidated by exact head. `gate/validate.py:465` treats `.tsx`, `.jsx` and `.json` as checkable.
- **Empty head.** `run_still_valid` (`gate/tests.py:456`, **verified**) returns valid on an empty `test_head`. `gate/rounds.py:379` sets `test_head=""` after a regression reset and keeps `test_green`.
- **Stale reds and greens.** The unmeasured path (`gate/tests.py:246-262`) keeps the old `test_green`. Readers of `test_green is False` ignore the head: `common/refusal.py:71`, `review/escalate.py:58`, `common/cause.py:224`, `handover.py:685`.
- **Recorded head may not be the tested head.** `test_head` is the ref read *before* a run of up to 1500 s. `AH/proj-test:156,198` reports the sha it actually tested, and nothing reads it.

**Symptom.** `docs/TASKS/done/rig-gate-2026-10-12-how-a049dad-merged-with-a-parse-error.md`: kontrl-tariff-34 merged on a run measured at another head.

**Owner.** `RC/gate/tests.py`. One `run_verdict(row, head_now) -> green|red|stale|unmeasured`, used by every reader.

**Steps.**
1. Invert the rule: `run_still_valid` treats every changed file as code unless its extension is docs-only (`validate.DOCS_ONLY_EXT`). An empty `test_head` is stale.
2. Add `run_verdict` and move `outcome.gate_green`, `brief` and the four `test_green is False` readers to it.
3. Record the sha `proj-test` reports as `test_head`. Refuse when it differs from the ref.
4. One "tests ran" parser returning `counts.reported`, shared by apps, packages and checks.

## F4. The day boundary and time zone. S1 (quota), S3 (display)

**Implementations.**
- **Provider day.** `CORE/litellm/day_window.py:46-84`, used by `model-daily-cap:158-179,628`, `model-usage-json`, `quota-watch:732`, `quota_gate:217`, `provider-state:275` and `quota_state:421`.
- **UTC day.**
  - `CORE/litellm/model-guard:556-567` `next_reset` **(verified)**: "every free allowance turns over at midnight UTC".
  - Pauses and relapse in `model-daily-cap:2084`.
  - `modelplan/quota.py:136-139`, `quota_gate._paused:202`, `quota-watch:530,541` (pacing), `plan_limits.py:196`, `lane_policy.py:162` (`paid_daily_usd`).
- **Host-local with no zone.** `gateway_store.py:524`, `model-health:588`, `model-watch:173,309`, `litellm-unpin:128`, and `RC/lanes.py:84` (`budget_watch`).
- **Kyiv.**
  - `RC/common/counters.py:15-18` (auto-merge and arbiter caps) and `RC/notify.py:149` (quiet hours) hard-code `Europe/Kyiv`.
  - The `DISPLAY_TZ` setting exists (`RC/common/config.py:240`) and governs neither.
  - `config.py:241` `DISPLAY_OFFSET_HOURS=3` is a **fixed offset (verified)**, used in 3 places.
- **Rolling 24 h.** `model-usage-json:514,553`, `rig-health-daily:44`.
- **Timers.**
  - `rig-health-morning.timer` runs at 08:30 Kyiv but is deduped by a UTC date key (`rig-health-daily:398`).
  - `room-failures-digest.timer` has no zone.

**How they differ.**
- In `model-daily-cap`, blocks use the provider day while pauses use UTC.
- `model-guard`'s pause on a Pacific-day provider (Gemini) ends 7-8 h away from the real reset.
- `probe_spend_today(<UTC date>)` is added to provider-day counts (`model-daily-cap:2007`).
- Kyiv leaves summer time on **2026-10-25**. After that every place using `DISPLAY_OFFSET` shows times an hour late.

**Symptoms.**
- Core `29e98c7`, 2026-10-20: 34 calls counted against a limit of 20 when the provider's day held 21.
- `modelplan/quota.py:136`: 4,818 attempts against a documented 1,000 after a local date un-paused OpenRouter.

**Owner.** Core `day_window.py` for anything about a provider's allowance. In the rig, one `RC/common/clock.py` (`owner_day()`, `to_display()`) driven by `DISPLAY_TZ`. `counters`, `notify`, `budget_watch` and the panel use it.

**Steps.**
1. Before 2026-10-25: replace `DISPLAY_OFFSET` uses with `zoneinfo(DISPLAY_TZ)`. This is three call sites.
2. `model-guard.next_reset` and `model-daily-cap` pauses call `day_window` for the provider.
3. Hand the remaining UTC pacing (`quota-watch`, `plan_limits`) to the (3) inventory: they are "when" rules.
4. `counters` and `notify` read `clock`. The `budget_watch` day becomes `owner_day`.

## F5. What is secret-shaped, and where masking happens. S1 (leak)

**Implementations.** There are eleven independent lists:
- `RC/common/scrub.py:24-28` (`scrub`) and `:43-56` (`mask_known`).
- `RC/git.py:1580` `SECRET_SHAPES`.
- `RC/review/packet.py:303`.
- `HS/review-server:1958` **(verified)**: the "last guard" is `mask_known(text, known_secret_values())`. Its exact values are gateway, panel, IDE, management and bot keys; its only shapes are the bot token and `sk-`.
- One table copied three times: `HS/rig-failed-units`, `rig-unit-failed`, `litellm-engine-watch`.
- `AH/app-vendor-guard:272`, `AH/sk-demo.py:58`, `HS/room-failures:172`, `HS/kit-export:42`, `HS/rig-carry-tools:70`.
- Both CI greps, `.github/checks.yml:23` in rig and in core.

**How they differ.**
- **The panel's last guard.** It does not mask provider key shapes (`AIza…`, `nvapi-…`, `gsk_…`, `ghp_…`, `xai-…`, PEM). Any upstream error that quotes one passes unless `scrub()` ran earlier.
- **The notify path.** `rig-notify` and `RC/notify.py` mask nothing. Only three callers redact, and only `sk-` and `key=value` forms.
- **`SECRET_SHAPES` (the commit gate).** It lacks `nvapi`, `gsk_`, `xai-`, `hf_`, `gho_`/`ghs_`, `github_pat_`, `xox`, `AKIA` and Bearer.
- **Hyphenated keys.** `rig-carry-tools` and both CI greps stop at a hyphen, so `sk-or-…` and `sk-ant-…` keys are missed. This is from reading the regexes, not from testing a sample.
- **Bot-token shape.** `settings.py:452` accepts 20+ characters after the colon; `scrub._BOT_TOKEN` masks only 30+.

**Symptoms.**
- `done/rig-host-57-a-shared-secret-sat-in-clear-text-in-the-synced-mirror`
- `done/rig-canvas-2026-09-23-the-canvas-secret-key-was-echoed-into-an-agent-transcript`

**Owner.** `RC/common/scrub.py`: one `SHAPES` table plus `mask_known`. `git.SECRET_SHAPES` becomes an import. Host scripts import `rigcore.common.scrub` (it is installed under `/usr/local/lib/free-llm`). The CI greps are generated from the table, or a test holds them equal to it.

**Steps.**
1. `review-server._json` applies `scrub` shapes as well as `mask_known`.
2. `rig-notify` masks every outgoing text with the same function.
3. Move the copy-pasted host tables to the import.
4. Unify `SECRET_SHAPES` with the CI greps, plus a parity test.

## F6. Which branch is the base? S2

**Implementations.** The owner, by comment, is `RC/git.py:1598` `BASE_RULE_SH`: `.freellm/branch`, then the main tree's HEAD unless it is a room branch, then `master`, then `main`, then HEAD. The copies:
- `HS/review-server:234` and `RC/dispatcher/branches.py:23`: a different last fallback.
- `AH/sk-worktree:698-704`: no last fallback.
- `AH/sk-run-deps.sh:139-146` **(verified)**: `.freellm/branch`, then `master`, then `main`, and the current branch only if none exist. If the project stands on `future` with `master` present, this denies the run.
- `AH/sk-worktree:451` `default_branch`: `master` else `main`. It drives tree GC, so on a `future` project every room tree looks "ahead" and is kept.
- `RC/state/inputs.py:342-350` **(verified)**: `main` before `master`, with no `.freellm/branch` and no HEAD. **This is the new state model's base.**
- `RC/split.py:762`, `RC/panel/worktrees.py:203` (warning only).
- Defaults without `--branch`: `AH/proj-test:149` uses `future` and `AH/rig-test-env:83` uses `main`.
- The base **head** used for measurement is `rev-parse HEAD` of the canonical checkout (`git.py:812-835`), decided separately from the base **name**.

**Symptoms.**
- `done/rig-canvas-2026-09-23-pie-js-rooms-are-cut-from-main-while-the-owner-works-on-future.md`
- `done/rig-canvas-24-branch-helpers-assume-master.md`
- `done/rig-canvas-26-diff-smells-same-master-bug.md`

Each was fixed by adding another copy.

**Owner.** `RC/git.py` `BASE_RULE_SH`, with a Python twin in the same module. App-host shell scripts source one shared `base-branch.sh` shipped beside `sk-run`.

**Steps.**
1. Fix `state/inputs._base_name` to use the rule now, before the state model goes live.
2. `sk-run-deps.sh` and `sk-worktree` source `base-branch.sh`, with a parity test against `BASE_RULE_SH`.
3. `proj-test` and `rig-test-env` with no `--branch` use the rule.
4. The base head is `rev-parse $BASE`, not `HEAD`.

## F7. Is a task done, open or rejected? Plus task-file parsing. S2

**Implementations for "done".**
- `RC/common/taskdone.py:36-57` **(verified)**. It reads git on the base. `done/` gives DONE, and **"gone" also gives DONE**.
- `RC/common/taskfile.py:445` `task_in_done`: the working tree.
- `RC/common/parkclose.py:44-58`: "gone" only after 2 looks 30 min apart.
- `RC/admission.py:194`: the `done/` copy wins.
- `RC/state/roles.py:81-90` + `state/inputs.py:376`: open wins; gone after 3 builds.
- `RC/common/stageclose.py:81`.
- `RC/audit/taskfacts.py:198`: globs every project's `done/`.
- `RC/audit/finished.py:51`: one look.
- `RC/panel/taskedit.py:40`, `HS/overseer_drafts.py:225`, `HS/overseer_facts.py:154`, `RC/panel/throughput.py:40`.

**How they differ.**
- **Rejected reads as done.** A task moved to `docs/TASKS/rejected/` (72 files there today, verified) reads DONE ("already done on the base branch") to `taskdone`, orphan to `roles`, and closed to `parkclose`.
- **Re-opened tasks.** A task with both copies is DONE for `taskdone` and `admission`, and OPEN for `task_in_done`, `parkclose` and `roles`.
- **Status is never read.** Front-matter `status:` is never consulted (`taskfile.STATUSES` has no reader). 19 `done/` files say `open` or `proposed`, and 4 queued files say `proposed` and are dispatched.

**Parsing.** `taskfile.py` is the owner and is mostly used. The bypasses:
- `depends_on` (`RC/dispatcher/eligibility.py:163`, **verified**) matches `[a-z0-9][a-z0-9\-]{6,}`.
  - A dependency id under 7 characters (`pf-04`) or one with uppercase letters is ignored by the dispatcher.
  - The panel (`panel/states.py:199`, `taskpage.py:250`) shows "waits for pf-04".
- Five id-validity regexes with different lengths and character sets. Five copies of the branch-to-task id rule, and `taskrelations` uses a prefix match.
- Acceptance comes from front matter only in `eligibility:156`, `gate/check.py:134` and `split.py:168`, but `review/brief.py:114` also reads the `## Acceptance` section. Such a task is reviewable but never dispatched.
- `finish.py:250` closes stages with a one-level `grep '^parent:'`; `taskfile.open_stages_of` is transitive.
- "All boxes ticked" is computed 5 times over different text windows.
- `BACKLOG.md` and `TRIAGE-*.md` count as tasks in five listers.

**Symptom.** `done/rig-panel-2026-10-18-a-park-outlives-its-task.md`: 5 of 6 parks sat on done or missing tasks.

**Owner.** `RC/common/taskfile.py`: `task_place(project, task, source="base"|"tree") -> open|proposed|done|rejected|gone|both`, plus `depends_on(fields)`, `TASK_ID_RE`, `task_of_branch()`, `acceptance(text)` and `is_task_file(name)`. **Folds into (2)**: `state/roles.task_filed_as` must consume `task_place`, not re-implement it.

**Steps.**
1. `taskdone`: `rejected/` gives REJECTED, which is not DONE. Both copies present gives OPEN. These are two lines.
2. One `depends_on` parser in `taskfile`, used by `eligibility` and the panel.
3. `acceptance()` reads front matter or the section, everywhere.
4. Move the id and branch regexes into `taskfile`.
5. The state model's input reads `task_place`.

## F8. Was a room's end an infra fault? S2

**Implementations.**
- `HS/infra_fault.py:40-44` **(verified)**.
  - `INFRA_CODES`: llmserviceunavailable, llmtimeout, apiconnection, ratelimit, llmauthentication, timeout.
  - `INFRA_MARKERS`: connection error, midstreamfallback, 503, 429, 502, 504, bad gateway, summarization failure.
  - Also the restart window and `SPENT_RE`.
  - Used by `canvas-lane-follow` (resume), `dispatcher/rooms.py:79-106` (failure breaker) and `model-outcomes:588` (credit).
- `HS/room-failures:77-80` **(verified)**: "kept here so a host without that module still classifies".
  - Adds internalservererror, serviceunavailable, quota, high demand, overloaded.
  - Lacks llmauthentication, timeouterror, 502, 504, bad gateway, midstream, summarization.
- `RC/common/scrub.py:105-116` `fail_kind` **(verified)**: a third vocabulary of 9 kinds. `RC/common/infraend.py` builds the ladder's "infra end" on it (`INFRA_KINDS`) plus dead lanes and audit holds.
- `RC/common/roomerrors.py`; and `RC/room.py:515` with `"maximum iterations" in detail`.

**How they differ.**
- **A 502 or 504 end.** It is infra for the breaker and resume; "timeout" or "provider_down" for the ladder; and **not** infra in the failure digest.
- **An "overloaded" end.** It is infra for the digest and the ladder, but not for the breaker or resume, so the room is not resumed.
- **Why it matters.** The ladder's `infraend` decides whether an end moves the task up towards the paid rung, and the breaker decides whether dispatch stops.

**Owner.** `RC/common/infraend.py`, with `scrub.fail_kind` as the single code table. `infra_fault.py` keeps only its canvas reading and restart window and maps through `fail_kind`. `room-failures` imports it, with no fallback copy (rigcore is installed on the host).

**Steps.**
1. Make `infra_fault.INFRA_*` derived from `fail_kind` kinds.
2. Delete `room-failures`' copy.
3. Add a test corpus of 20 real error texts that every reader classifies the same.

## F9. A project's automation level, pause and list. S2

**Implementations.**
- `RC/common/settings.py:183` **(verified)**: `project.level` defaults to `auto-review`.
- `settings.py:318-324` `dispatch_level` **(verified)**: an unlisted project is `off`.
- `RC/records.py:1340` `project_policy` (strictest level, else `auto-review`) is used by `decide.py:174` (the auto-merge pass), the review loop, hygiene and landing.
- `RC/panel/inbox.py:101` and `pageactions.py:227` use a per-project set.
- Project pause: `RC/common/holds.py` (task `*`) is read by `eligibility`, `admission`, `parked` and `parkhold`.
  - `RC/decide.py:165-178` `_automerge_rows` **(verified)** never consults holds.
  - `holds.py:9` says a hold "is a pause and nothing more: the project's automation level stays".
- "Stopped" is duplicated in `RC/panel/rooms.py:443-456` and `RC/state/inputs.py:452-460`, over different goal-dir sources.
- Project list, four definitions: `RC/git.py:186-204` (includes dot-dirs), `RC/panel/stores.py:57-69` (skips dot-dirs), `HS/canvas-worker-profiles:72`, and a literal tuple in `AH/project-dir-perms-guard:35`.
- `AUTODISPATCH_DENY` (`holds.py:179`) is env-only, with a literal default `free-llm` rather than `KIT_DIR`.

**How they differ.**
- **A paused project still merges.** A project the owner "stopped" still auto-merges green work, because the merge pass ignores the hold. This is by the holds design, but the panel calls the project "paused" and "nobody's work for the rig". **Owner question:** should a project hold also stop auto-merge?
- **Unlisted projects.** The panel shows an unlisted project's tasks as `queued` while the dispatcher holds them. See `proposed/free-llm-panel-2026-10-21-the-inbox-classification-follow-ups.md` item 1.

**Owner.** `RC/common/settings.py`: `project_mode(project) -> {level_for_rooms, dispatch, held, merge_allowed}`, read by the dispatcher, the merge pass, the panel and state.

**Steps.**
1. Ask the owner about hold versus auto-merge.
2. Add `project_mode`, and point the panel's `project_stop` and state's `_project_stop` at it.
3. One `projects()` lister (in `git.py` or `places.py`) that skips dot-dirs; the host scripts use it.

## F10. Localised text used as logic. S2 / S3

**Implementations (verified where marked).**
- `RP/panel.js:326-327` **(verified)**: `why.indexOf("червоний")` gives red; `"прогон"` gives noRun.
  - `gate/check.py:473,509` write "червона" (feminine), so a red check falls through to `reviewPending`.
  - An English rig (`DEFAULT_LANG` defaults to `en`) never matches.
- `RC/decide.py:541` **(verified)** and `RC/telegram/callbacks.py:367` use `"рев'ю" in why` to decide whether to start a reviewer.
  - The English i18n strings lack the word.
  - The Ukrainian `merge.weak_approval` has it, so pressing merge on a weak approval opens an extra reviewer on a Ukrainian rig.
- `RC/merge/policy.py:855,870,914` `REMEASURABLE_REFUSALS` and `NO_GREEN_RUN` are substring tests on `merge_why`.
- Result enums as Ukrainian words: `"злито"`, `"вже злито"`, `"без зеленого прогону"`, `"брудне дерево"`, `"конфлікт"`.
  - Used in `decide.py:557-559`, `merge/finish.py:484,1038`, `merge/policy.py:740`, `telegram/callbacks.py:301-398` and `telegram/commands_room.py:511`.
- `RC/panel/throughput.py:35` parses a sentence that `callbacks.py:336` writes differently.
- `RC/gate/validate.py:331` matches `"не налаштовано"` in `AH/sk-validate.py` output.
- English needles: `RC/panel/states.py:139` (prefixes of `rig-autodispatch` sentences), `RC/dispatcher/explain.py:16-30`, and `HS/rig-health-daily:182` (re-parses the same output).

**Owner.** A code beside every sentence. `merge_code` is written with `merge_why`, `result_code` comes from `git_finish_branch`, and `blocked_code` comes from the dispatcher. `RC/i18n` renders. Logic reads only codes. Note: (2) lists `panel.js taskStatus` as a judge it removes. This finding is the producer side, which it does not cover.

**Steps.**
1. `git_finish_branch` returns codes (`merged`, `already`, `dirty`, `conflict`, `no_green`); the Ukrainian words become rendering only. Do this together with F1 step 1.
2. `merge_allowed` returns `(ok, code, why)`. `decide` and `callbacks` test `code == "needs_review"`.
3. `panel.js` reads `merge_code`.
4. The dispatcher publishes `blocked_code`, and `states.py` and `rig-health-daily` read it.

## F11. Project root and canonical tree naming. S2, latent (feeds F1)

**Implementations.**
- `rig.conf`: `PROJECTS_ROOT=/mnt/mega`, `WORKSPACE_ROOT=/mnt/mega`, `APP_HOST_PROJECTS_ROOT=/opt/data/cloud/mega/Domains`.
- `RC/common/config.py`: `:90` `CANVAS_PROJECT_ROOT=/workspace`, `:215` `CANON_ROOT=/opt/data/cloud/mega/Domains`, `:220` `WORKTREE_ROOT=/workspace/.worktrees`.
- `HS/rig-worktree-gc:82` defines **`CANON_ROOT` = `/mnt/mega`**: the same name for a different directory.
- About 25 host scripts use `rigconf.get("PROJECTS_ROOT")`. `HS/rig-health-daily:45` hard-codes it. `RC/audit/config.py:15` uses its own env var, `ROOM_AUDIT_PROJECTS`.
- `/mnt/mega/free-llm/devtools-stacks/...` literals that ignore `KIT_DIR`: `dispatcher/knobs.py:51,74`, `review/independence.py:45,128`, `scout.py:199`, `config.py:540`.
- 21 `/workspace` literals in 11 rigcore files.
- Seven canvas hooks repeat `SHARED_ROOTS=/workspace:/projects:/opt/data/cloud/mega/Domains`.
- `AH/sk-run:25,108` hard-codes the app-host root and ignores `SK_ROOT` and `SK_TREES`.
- The goal-records directory has nine env names: `AUTODISPATCH_GOAL_DIR`, `SNAP_DIR`, `RUN_SNAP_DIR`, `RIG_STALE_HOLDS_GOAL_DIR`, `RIG_GOAL_DIR`, `ROOM_AUDIT_GOALS`, `ROOM_FAILURES_GOALS`, a literal in `model-outcomes:74`, and `task-forge:50` (a different dir).

**Symptoms.**
- `proposed/rig-model-2026-09-29-three-gateway-scripts-bypass-rigconf-for-the-projects-root.md`, still open.
- `rigconf.py:3-8` records "walks an empty directory and reports success".

**Owner.** `HS/rigconf.py` with one `places` table (projects root per host, canvas view root, worktree root, goal dir, kit dir). `config.py` reads it, and the canvas hooks get it through generated env.

**Steps.**
1. Rename `rig-worktree-gc`'s `CANON_ROOT`.
2. Replace the nine goal-dir names with `RIG_GOAL_DIR` (old names read as aliases for one release).
3. Replace the `KIT_DIR` literals.
4. Make the `/workspace` literals read `config.CANVAS_PROJECT_ROOT`.

## F12. Notifications: dedup, quiet hours, what rings. S3

**Implementations.**
- **Gate A.** `free-llm/devtools-stacks/litellm/rig-notify`:
  - 24 h repeat fold (`:150`), critical alerts once an hour (`:118`).
  - Quiet hours at Kyiv 23-08 queue every non-critical message, including silent ones (`:159-160,1100`).
- **Gate B.** `RC/notify.py:324` + `RC/common/noticerules.py`:
  - 6 h and 2 h fold windows; a repeat edits the first message.
  - Quiet hours hold only `SOUND` messages (`notify.py:369`).
  - Spooled notices bypass Gate B (`:737`).
- **Own dedup state.** `rig-failed-units` (24 h), `rig-idle-alarm` (12 h, `--urgent`), `rig-stale-holds` (24 h), `model-watch-notify` (a day), `rig-update` (7 d), `rig-gateway-watch`/`site-watch` (on transition), `lanes.budget_watch` (local day), `supervise/stall.py` (1 h).
- **`--urgent` skips the fold.** `stack-update.sh`, `projects-root-watch`, `app-vendor-guard`, `mega-revert-watch`, `rig-vhost-nfs-guard` and `rig-hv-pull` use it; `rig-notify-unit-failed` has no `--kind`.
- **Direct ntfy posts.** `CORE/litellm/model-repair:123`, `model-autoroute:98-110`, `stack-update.sh:50`, `site-watch:231`.

**How they differ.**
- Repeats are counted on A and edited on B.
- During quiet hours, a silent message is queued on A and sent on B.
- `rig-run:139-141` justifies `--urgent` by a hold mechanism that `rig-notify:66-68` says is gone.

**Owner.** `noticerules.py` as the one table, which `rig-notify` also loads (rigcore is on the host). One dedup store keyed by `--kind`.

**Steps.**
1. `rig-notify` reads `noticerules` for SOUND and quiet hours.
2. Scripts with their own state files pass `--kind` and drop their timers.
3. Remove the ntfy posts.

## F13. Duplicated knobs with different defaults. S2, latent

| Knob | Places and defaults |
|---|---|
| Step budget | `config.py:578` `TASK_ITERATIONS=300` (setting) **(verified)**; `panel/now.py:28` `STEP_BUDGET=300` **(verified)**; `split.py:53` `MAX_ITER_CALLS=270` **(verified)**; `config.py:486` `SECOND_CEILING_CALLS=600` |
| "6 h" silent/error hold | `places.py:215` (env `AUTODISPATCH_PAUSED_HOLD_H`); `rig-stale-holds:136`; `stale.py:25`; `audit/hold.py:24`; `review-server:1274`; `config.py:454` `CLAIM_STALE_HOURS`; `config.py:166` `ROOM_IDLE_DROP`; `conv-retire.service:9`. Registry `holds.default_hours` is 4; `unexplained.py:24` uses 24. (3) |
| Test slot idle TTL | registry `tests.slot_ttl_hours=2`, `slotenv.py:131` 2; `rig.conf.example:97` and `rig-apphost-gc` 24, and `rig-apphost-gc:70` passes `rig.conf` first, so precedence is **inverted** |
| Test memory | `rig.conf.example:77` 3G; `rig-test-env:162` 4G; `rig-test-cap` 5G max |
| Language | `config.py:157` `en`; `rig.conf` `uk`; registry `uk`; bridge `STATE["lang"]` |
| Quiet hours | `settings.py:214-217` and a copy in `rig-notify:159` |
| Empty env value | `rigconf.get` and `config._setting` treat it as unset; `slotenv.conf` and core `lib/env.py:72` let it win |

**Owner.** The `settings.py` registry. Literals become `config` reads.

**Steps.**
1. Derive `STEP_BUDGET` and `MAX_ITER_CALLS` from `TASK_ITERATIONS`.
2. Fix `rig-apphost-gc` precedence.
3. Decide the empty-value rule once, in `lib/env.py`, and copy it to `rigconf`.
4. Hand the 6 h family to (3).

## F14. Spend readers and money windows. S3 (S1 latent)

**Readers.**
- Rolling 24 h from `usage.json`: `RC/lanes.py:40-75` (`budget_state`, called "today") and `RC/panel/providers.py:63-109`.
- Provider day: `CORE/litellm/quota-watch`, `lane_policy.money_ceilings`.
- LiteLLM's own budget window: `max_budget` with `budget_duration: 1d` per deployment, and the last-chance key's `24h`.
- `HS/room_keys.py:451` `activity`: 14 days of local-time date strings.
- `RC/canvas.py:1162` `accumulated_cost`, the OpenHands estimate, read by `telegram/commands_view.py` and `supervise/stall.py`.

**Latent risks.**
- `model-usage-json:64` keeps only `LIMIT 60` rows ordered by calls, so a rare expensive row reads as 0.
- `budget_state` sums spend per alias but compares it with per-deployment caps.

**Owner.** Core publishes spend per purse with its window, in `usage.json`. The rig reads only that. This **folds into (1) C10**, the stores keyed by route.

## F15. Task size and complexity. S2

**Implementations.**
- `RC/dispatcher/knobs.py:173` `MAX_WORDS=6000`, checked in `eligibility.py:139`.
- `RC/split.py:51,64-66,159-200`: more than 3 files means large. The clause rule only applies with `SIZE_SPLIT=on`, which is set nowhere.
- `RC/scout.py:57-67,92,440,613`: small up to 3 files / 300 lines, medium up to 6 / 900, `direct_max_files=3`.
- `MAX_STEPS` is 6 in `split.py` and `checkplan.py:23`, and 8 in `scout.py`.

**How they differ.**
- **Over 6000 words is a dead end.** Such a task is held by `judge_task` as "wants splitting", but only tasks that pass `judge_task` reach `pick_after_split`, so it is never split.
- **A 4-6 file task.** `split` calls it large, the scout may call it medium and dispatch it whole, and with the scout off it is split.

**Owner.** `RC/scout.py` `work_size` as the one sizing rule; `split.estimate` delegates to it.

**Steps.**
1. Route over-limit tasks to the split path instead of holding them.
2. Use one file threshold and one `MAX_STEPS`.

## F16. Lane and role names hard-coded in the rig. S2, latent. Folds into (4) and (5)

**Implementations.** Core's role table is `CORE/litellm/lane_roles.py:93-109`, published as `guard.json` `lane_roles` (only the `client` field is read). The rig keeps its own lists:
- `RC/lanes.py:126` `PEER_LANES`: no `strong`.
- `RC/review/independence.py:35,42,367` `REVIEW_POOL`, `AGENT_POOL`, `WORK_LANES`.
- `RC/review/static.py:170`, `RC/review/arbiter.py:16`, `RC/scout.py:65,80`.
- `RC/panel/rooms.py:31` `MAIN_TIERS`: no `strong`, but includes `plan-paid`.
- `RC/telegram/commands_settings.py:26-45`.
- `RC/panel/allmodels.py:34,38`.
- `RC/panel/lane_setting.py`, a whole copy of `lane_policy` held equal by a parity test.
- `free-llm/devtools-stacks/conversation-mcp/server.py:131`.

**Owner.** Core publishes `shape`, `paid_by_design` and `steps` in `lane_roles`, and the rig derives its pools from that data. Hand this list to (4) and (5); no separate design is needed.

## F17. Model-name normalisation for reviewer strength. S2. Folds into (1)

**Implementations.**
- `RC/review/independence.py:54-58` `model_key` (a copy of `quality-index-build` `norm`), `:95` `VARIANT_TAIL`, `:98-104` `canonical`.
  - `canonical` drops dots, so it equates `x-2.5` and `x-25`, which core `lib/rating_match.canon` keeps apart.
  - `VARIANT_TAIL` misses nvfp4, mxfp4, w4a16, gguf and q4km.
- `independence._entry` (`:74-91`) does not use `rating_match` aliases or families, so a reviewer rated in core can be "unknown" in the rig.
- `independence.py:~314` compares per-model "agentic else overall" values, which mixes scales (~11 against ~60).
- `RC/common/ladder.py:254` `same_served_model`, `CORE/litellm/room_switches.py:~63`, and `HS/model-outcomes:624` versus `review/routerating.route_of`: two route keys for one model.

**Symptom.** `docs/TASKS/rig-review-2026-10-13-author-model-label-is-wrong-in-20-of-27-rounds.md`.

**Owner.** `lib/identity.model_key` plus `rating_match`, as rig step R2 of (1). **Add to (1):** the mixed-scale comparison in independence, which identity does not cover.

## F18. Room alive/stuck/silent, and busy-status tuples. S2. Folds into (2) and (3)

**Clocks and thresholds.**
- Four clocks: `updated`, `last_step`, `age_any` and file mtime.
- Thresholds:
  - `panel/states.py` 2 and 15 min
  - `supervise/stall.py` 45, 90 and 10 min
  - `review/watch.py` 10 min, `review/watchdog.py` 15 min
  - `places.py` 6 h, `stale.py` 20 min and 6 h
  - `dispatcher/rooms.py` 60 min and 96 h
  - `superseded.py` 24 h
  - `oh-conversation-monitor` 25 min
  - `canvas-watch` 30 and 120 min
  - `rig-idle-alarm` 24 h

**Status tuples.** At least 11 hand-written ones:
- `states.LIVE_STATUSES` and `BUSY_STATUSES`; `places.HOLD_STATES` and `WORKING_STATES`
- `roomadmission.ACTIVE_ROOM`, `panel/rooms.ROOM_ALIVE`, `inbox.ROOM_ON`, `knobs.BUSY_STATES`
- `config.REGATE_BUSY_STATES`, `merge/policy._BUSY_STATES`
- literals in `finish.py:336` and `review-server:658,2679`

**How they differ.**
- A `running` room silent for 15 min is dead to `states.room_dead` and to the state model's invariant, but `working` to `state/roles.live_of`.
- `room-failures` uses a `stopped` status that nothing else uses.

**What (2) needs.** One `ACTIVE`/`BUSY`/`HOLDS_PLACE` set exported by `rigcore/state/` and imported everywhere. It also needs a decision on "running but silent" before the shadow ends. Hand the thresholds to (3).

## F19. Dangerous-command vocabulary. S3

**Implementations.** `HS/room-failures` `UNSAFE` flags commands after the fact: composer `--no-dev`, migrate:fresh, force push, git clean, compose down `-v`, rm `-rf` outside the worktree. The prevention side is the canvas hooks: `CW/deny-db-reset.py`, `deny-git-writes.py`, `git-guard.py`, `deny-canonical-tree-writes.py` and `deny-project-root-ops.py`. Two vocabularies drift, so a refused command can be reported as done, or an allowed one can go unreported.

**Owner.** One rule table in `CW/` that the hooks use and `room-failures` imports. Low priority.

---

## What to fix first

1. **F1 step 1**: a missing branch is not "merged".
   - It is one function in `merge/finish.py` and is S1. It can fire whenever a canvas-view path or mount is off (F11), or a sweep force-deleted a branch.
   - Do F10 step 1 in the same change (result codes from `git_finish_branch`).
2. **F2 step 1**: `litellm_tiers` derives `paid` from the stamped `model_info.price_class`.
   - It is one function and fixes five money guards at once (automatic ladder, heir, reviewer, agent switch, Telegram).
   - Then delete the prefix rule.
3. **F3 step 1**: `run_still_valid` fails closed on non-docs extensions and on an empty `test_head`.
   - It is one function, against a measured near-miss (a049dad).
4. **F4 step 1**: replace `DISPLAY_OFFSET_HOURS=3` with the zone before Kyiv leaves summer time on **2026-10-25**.
   - Then point `model-guard` and the `model-daily-cap` pauses at `day_window` (measured quota overshoots).
5. **F5 steps 1-2**: shape masking in the panel's last guard and in `rig-notify`.
6. **F8 step 1-2**: one infra classifier, because it feeds the ladder's climb toward the paid rung and the dispatch breaker.
7. **F6 step 1**: correct `state/inputs._base_name` before the state model leaves shadow, so it does not ship a ninth base rule.

Ask the owner on F9 (does a project hold stop auto-merge?) before any code there.

Hand F7 step 5, F10 (the panel side) and F18 to the state-model work (2).
Hand F13 (the 6 h family), F18 thresholds and F4 step 3 to the "when" inventory (3).
Hand F14 and F17 to identity (1).
Hand F16 to ladder (4) and client access (5).
