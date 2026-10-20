# Triage 2026-10-13: panel / review / gate / merge / room proposals (55 files)

Counts: done 12, obsolete 11, merge 1, duplicate 0, keep 31.
Method: code read at HEAD plus live read-only curl on devtools:8099. "unverified" means no live or code proof either way. Hours include tests, review, install.
File names are shortened: the slug is abridged, the prefix `rig-<area>-` and date kept.

| file | verdict | P | h | evidence | target |
|---|---|---|---|---|---|
| gate-2026-10-04-check-on-a-component-never-measured | done | - | - | sk-run:1320 allows `unit` for a component; tests/test_stage_check_gate.py. Live green on a pie-js card not re-measured | - |
| merge-2026-10-12-merge-leaves-no-record-of-its-gate | keep | P1 | 3 | merge/finish.py:301-325 gates and logs to the journal only; no goal-record gate state, no nightly merge-vs-record cross-check. Gate holes themselves closed (464c2d7d (archive: «gate: layer for basebroken, validate re-looks after restoring the…»)) | - |
| panel-2026-09-15-saved-provider-that-can-never-answer | obsolete | - | - | Copilot got discovery + quota (2c7ad228 (archive: «feat: GitHub Copilot as the rig's last hope - discovery, quota from…»)); provider_state reasons (off_by_choice/not_supported/stale_mark). Result-age rendering unverified | - |
| panel-2026-09-15-deny-list-does-not-say-what-kind-of-ban | merge | P2 | - | what is left is "owner edits the ban from the panel"; no `deny_model`/`allow_model` anywhere in provider-apply or panel | settings-s06 |
| panel-2026-09-16-adding-a-provider-never-checks-it-routes | keep | P2 | 2 | no post-apply "routes > 0" check in litellm/provider-apply (only line 268 on/off derivation). Unverified live | - |
| panel-2026-09-22-panel-asked-reviewer-inherits-writers-toolset | obsolete | - | - | dispatch.profile_for role reviewer/resolver -> `roles` of worker-tool-profiles (dispatch.py:140, canvas-worker-profiles) | - |
| panel-2026-09-22-per-task-lane-cannot-be-expressed | obsolete | - | - | lane is now chosen by the rejected-task ladder, by role not profile (common/ladder.py, 2026-10-12 decision) | - |
| panel-2026-09-22-profile-chosen-by-where-code-lives | obsolete | - | - | profile_for: task file `tools:`, project shape, `served`, `.rig/deploy` (dispatch.py:127-168); libs get worker-lib | - |
| panel-2026-09-23-room-without-branch-tag-never-reaches-ending | keep | P1 | 1.5 | dispatch half fixed (own Progress). goal-watch.py:245 `adopt_panel_rooms` still skips a room with no `branch` tag, no git fallback | - |
| panel-2026-09-24-rooms-ending-decisions-only-telegram | done | - | - | panel/decisions.py, panel/ending.py, taskpage.decide_of; task.html decide row | - |
| panel-2026-09-24-agents-outbox-only-telegram | keep | P2 | 3 | no `outbox` route in review-server | - |
| panel-2026-09-24-owner-permissions-only-chat-command | keep | P2 | 3 | `dbreset` only in bridge/hook/config, no panel route; guard tells the agent to ask for /dbreset | - |
| panel-2026-09-24-work-can-start-only-from-task-file-or-chat | obsolete | - | - | `/api/dash/add-task` (review-server:8047, projects.html:321) writes a task file the panel dispatches; policy is task-file-only | - |
| panel-2026-09-27-owner-can-read-and-decide-proposals | keep | P2 | 5 | no proposals route or page (PAGE_PATHS review-server:7602); only rig-ops MCP | - |
| panel-2026-09-29-icon-only-buttons-no-accessible-label | obsolete | - | - | `/tasks` page no longer exists (PAGE_PATHS has no /tasks) | - |
| panel-2026-09-29-live-apps-and-demos-have-no-page | obsolete | - | - | site-watch (+timer) notices a down site; demos tab dash.html:1468 with up/down. No probe table, accepted | - |
| panel-2026-09-29-small-polish-favicon-and-mixed-language | keep | P2 | 1 | no `rel=icon` or favicon handler anywhere in review-server or pages | - |
| panel-2026-09-29-tasks-load-slowly-one-call-per-room | obsolete | - | - | live: /api/dash/tasks 0.001 s, 59 KB; no `/api/dirty` caller left in review-panel | - |
| panel-2026-09-29-notices-block-no-triage | done | - | - | notices_mark_read by `keys` (panel/notices.py:245), NOTICE_TIER/RANK, dash.html:745 | - |
| panel-2026-09-29-panel-server-carries-front-end-as-python-strings | done | - | - | 0 html in review-server; pages/*.html served from files (review-server:3904) | - |
| panel-2026-09-29-settings-payload-refetched-every-page | obsolete | - | - | live /api/dash/settings is 62 KB (not 151 KB); only settings.html and projects.html fetch it | - |
| panel-2026-09-29-why-not-merged-only-from-python-shell | done | - | - | taskpage.merge_line_of/checklist; merge_why shown in rooms rows | - |
| panel-2026-09-29-why-nothing-dispatched-only-in-journal | done | - | - | panel/now.py why_line/dispatch_queue read autodispatch's last-decision file | - |
| panel-2026-09-30-hourly-overseer-says-how-work-is-going | keep | P2 | 6 | rig-overseer is a daily 20:40 audit, no hourly fact-set digest or dedupe; Now page covers part | - |
| panel-2026-10-03-panel-shows-which-model-serves-each-lane | done | - | - | dash.html:903,1826 `modelCell(row.served)`; guard degraded in providers.html | - |
| panel-2026-10-04-refused-from-scratch-dispatch-resets-branch | keep | P1 | 1 | review-server:5825 `reset_task_branch` runs before `dispatch_project_guard` and `room_preflight` (5834+) | - |
| panel-2026-10-04-room-question-without-telegram-topic-no-inbox-card | keep | P2 | 1.5 | inbox.py reads bridge bindings; `room:<cid>` pseudo-bindings exist (notify.py) but not proven to reach inbox. Unverified | - |
| panel-2026-10-04-stopped-or-parked-room-holds-task-six-hours | done | - | - | 3f22bde9 (archive: «rig: only a working room holds its project») + bd592181 (archive: «rig: fix the review's defects in 'only a working room holds its…») only a working room holds its project (places.stale, test_only_a_working_room_holds_its_project) | - |
| panel-2026-10-04-dash-main-says-what-is-burning-first | keep | P2 | 2 | dash.html still 2096 lines, eleven blocks; Now page covers health but not the trim. Unverified live | - |
| panel-2026-10-04-live-review-3-leftovers | keep | P2 | 3 | leftovers listed in task; not re-checked item by item. Unverified | - |
| panel-2026-10-04-one-vocabulary-and-phone-nav | keep | P2 | 3 | unverified | - |
| panel-2026-10-04-projects-follow-ups | keep | P2 | 3 | unverified | - |
| panel-2026-10-04-provider-map-s09-adapter-visible | keep | P2 | 2.5 | rigcore/gateway.py:53 still guesses paid from `openrouter/`/`mistral/` prefix (policy violation); providers.html has no adapter chips | - |
| panel-2026-10-04-providers-press-save-cannot-work | done | - | - | provider_state._empty_catalogue_reason; its own Status sections say done; tests/test_panel_batch_5.py | - |
| panel-2026-10-04-review-buttons-wait-for-pick-and-gate | done | - | - | review.js d_gate_off / d_gate_open / d_no_room (lines 25-33), gate shown on decide row | - |
| panel-2026-10-04-room-rows-carry-steps-and-last-action | keep | P2 | 1.5 | now.py reads `row.run_steps`; review-server room row never emits `run_steps` or `last_action`, so the ring is empty | - |
| panel-2026-10-04-settings-s04-review-merge-knobs | keep | P2 | 4 | keys absent from common/settings.py; AUTO_FIX_ROUNDS_MAX, AUTOMERGE_DELAY_MINUTES still in config.py:412,517 | - |
| panel-2026-10-04-settings-s05-daily-money-limit | keep | P1 | 4 | per-provider `usd_day` still in provider-apply:223-270 and providers-registry.json; no `money.paid_usd_day` | - |
| panel-2026-10-04-settings-s06-pause-provider-ban-model | keep | P2 | 4 | no pause/deny_model/allow_model in provider-apply. Absorbs deny-list task | - |
| panel-2026-10-04-settings-s07-one-switch-silences-telegram | keep | P2 | 1.5 | notify.py:31 still reads `TELEGRAM_OFF` env and flag file; registry `platform` exists | - |
| panel-2026-10-04-settings-s08-room-language | keep | P2 | 2.5 | DEFAULT_LANG still in rig.conf, compose, bridge; RIG_CONF_KEYS and rig_conf_write alive (panel/settings.py:90) | - |
| panel-2026-10-04-settings-s09-dead-duplicate-knobs | keep | P2 | 3 | WATCH_DEBOUNCE, THINK_EDIT_SECONDS, OH_BASE_URL, MAX_PER_DAY, MIN_GAP_MIN all still present; `filter` setting still in registry | - |
| panel-2026-10-04-settings-s10-page-grouped-by-decision | keep | P2 | 4 | registry has sections work/notify/look/operator only; the specified groups not verified. Unverified | - |
| panel-2026-10-04-settings-s11-secret-never-in-clear | keep | P1 | 1 | messenger_apply (panel/settings.py:389-404) checks token shape only, no TLS check | - |
| panel-2026-10-04-stage-files-name-no-evidence-path | done | - | - | review-server task_evidence_paths -> taskfile.evidence_paths reads `files:` and inherits parent's (9eb6cf0c (archive: «fix: git writes stay refused when the guard cannot judge; split…»)) | - |
| panel-2026-10-04-decision-row-names-no-stage | keep | P2 | 2 | no `decision.stage` writer in bridge or panel | - |
| panel-2026-10-04-task-page-cannot-show-lead-spend | keep | P2 | 2 | model-usage-json lead_section (465-515) groups by kind/provider, no task | - |
| panel-2026-10-05-work-settings-tier3-tests-fail-on-main | keep | P2 | 0.5 | tests/tier3/test_settings_work_page.py vs registry; not run (no local test runs). Unverified | - |
| panel-2026-10-06-panel-reads-writes-lane-setting | keep | P2 | 1 | reader, writer, two rows done (panel/lane_setting.py, providers.html:970, provider-apply set_lanes). Left: step 4, `paid:` block in providers.example.yaml:161 and model-setup:173 | - |
| panel-2026-10-07-room-shows-which-model-answered-each-step | keep | P1 | 4 | no SpendLogs per-room reader in panel or review-server | - |
| panel-settings-candidates-2026-09-15 | obsolete | - | - | survey; registry built (common/settings.py, 22 keys). Open knobs live in s04-s09 | - |
| review-2026-10-04-converge-by-fresh-attempts | obsolete | - | - | replaced by the rejected-task ladder (common/ladder.py, research 2026-10-12). N-candidates-plus-picker is not built and costs calls | - |
| review-2026-10-04-dedupe-reads-reset-after-condensation | done | - | - | canvas-workspace/dedupe-reads.py:105 `condensed_after`, used at :230 | - |
| review-2026-10-04-merge-why-says-asked-for-changes-no-fix-ran | keep | P2 | 2.5 | merge/policy.py:322-329 still emits the "review asked for changes" line from review_rounds alone | - |
| room-2026-10-13-system-prompt-without-unused-sections | keep | P1 | 4 | open by its own text (needs A/B on one profile); 10c5ae90 (archive: «file: the prefix trim is not installed - live skill and sub-agent…») says the prefix trim is not yet installed | - |

## Recent installs checked (2026-10-13)
Cool-off by cause, working-room hold, hook false positives, hang timeout, per-route health window, no review on red check, call ceiling, sub-agent key, restart recovery: only "working-room hold" (3f22bde9 (archive: «rig: only a working room holds its project»)) touches this set, and it closes the stopped/parked task. None of the others cover an open file here.

## Top keeps
1. merge-leaves-no-record-of-its-gate (P1, 3h): a broken base reached master once; only a journal line remains.
2. settings-s11 secret over plain HTTP (P1, 1h): cheapest security fix.
3. from-scratch dispatch resets the branch before guards (P1, 1h): the destructive step runs first, then the dispatch can be refused.
4. room without branch tag, goal-watch fallback (P1, 1.5h): a room never reaches its ending.
5. settings-s05 daily money limit (P1, 4h): owner-set limit not enforced from one source.
6. room-system-prompt trim (P1, 4h): largest remaining fixed per-request block.
7. room shows which model answered each step (P1, 4h): data exists in SpendLogs, no reader.
8. provider-map s09 (P2, 2.5h): the provider-name guess left in rigcore/gateway.py:53 (policy violation).
9. merge_why wording (P2, 2.5h): misleads the owner on rooms that never had a fix round.
10. lane-setting step 4 (P2, 1h): delete the old `paid:` blocks after the migration.
