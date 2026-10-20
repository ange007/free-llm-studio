# Triage 2026-10-13: rig-core, self-repair, other-project drafts and open top-level tasks

Read-only. Checked against HEAD of the worktree and (read-only) the live devtools host.
Refactor state at HEAD: `bridge.py` 10469 lines (was 22836 on 2026-09-29), `review-server` 8451 lines (was 15339).
`rigcore/` holds common, gate, merge, review, actions, panel (20 modules), canvas, dispatch, lanes, handover, records, notify, outcome, scout and more. It does NOT hold cards, supervise, decide, telegram or loop. The `_legacy.py` and `_legacy_panel.py` shims are still there. Steps 00-13 and 30 are in `done/`.
Hours = agent-hours including tests, review and install. P0 correctness/stability, P1 speed/quality, P2 architecture/cleanup.

## Table A: proposed/ (not in the excluded prefixes)

| file | verdict | P | hours | evidence | target |
|---|---|---|---|---|---|
| README.md | keep (one fix) | P2 | 0.2 | Short and true: nothing reads proposed/. Fix: it says only rig-overseer writes there; 268 files now, many from agents and measurement. | - |
| TRIAGE-2026-09-14.md | obsolete | - | 0 | One-off triage of 30 drafts from 2026-09-14; 268 files now; its buckets name files moved or closed since. Keep as history in docs/research or delete. | - |
| foundation-2026-10-06-...hardcode-an-absolute-consumer-path | move-to-project | - | 2 | Four vitest configs in libs/@foundation; `libs/` is not in this repo. | @foundation |
| foundation-2026-10-10-...stops-at-the-first-red-package | move-to-project | - | 0.5 | `done/rig-2026-10-11-foundation-workspace-test-script-stops-at-the-first-red-package.md` was closed as a duplicate of this file; the fix is `\|\| rc=1` in libs/@foundation/package.json, not in this repo. | @foundation |
| kontrl-2026-10-06-the-lockfile-no-npm-can-install-and-ssr-is-down | move-to-project | - | 2 | kontrl package-lock.json and SSR container; no free-llm code. Whether it is still down: unverified. | kontrl |
| pie-js-2026-09-23-the-examples-link-to-pages-outside-the-served-directory | move-to-project | - | 1 | Four 404 links in pie-js examples; compose.demo.yaml is pie-js's. | components/pie-js |
| free-llm-self-repair-00-can-a-room-fix-this-rig | obsolete | - | 0 | Premise "free-llm never dispatched, /workspace/free-llm is not git" is false. Live: `git -C /workspace/free-llm rev-parse --abbrev-ref HEAD` in agent-canvas = `main`; `grep -c free-llm /var/lib/review-server/actions.log` = 811. Umbrella only. | superseded by 02 (one piece still true) |
| free-llm-self-repair-01-a-sandbox-that-is-not-the-owners-tree | obsolete | - | 0 | Its core fact (no .git, no history) is false now (see above). Whether a room's tree is isolated from the MEGA mirror was not re-measured: unverified; file a narrow new task if it matters. | - |
| free-llm-self-repair-02-a-verdict-a-machine-can-read | keep (narrowed) | P2 | 4 | Repo: `host-scripts/canvas-verify` has 0 `exit`; `llm-verify` and `oh-verify-infra` have 1 each. Live `/usr/local/bin/oh-verify-infra` and `canvas-verify`: 0 `exit`. Narrow to: each verifier exits non-zero when any row fails. | - |
| free-llm-self-repair-03-the-gate-for-infra-work | merge | P2 | 0 (inside 02) | Depends on 02; its other dependency rig-canvas-24 is in done/. A red-before-green gate is only worth building once 02 exists and an infra room needs it. | free-llm-self-repair-02 |
| rig-core-2026-09-23-a-fresh-gateway-is-missing-half-of-what-the-live-one-runs | done (residual unverified) | - | 1 if wanted | f6a54213 (archive: «fix: install.sh builds a working gateway from nothing again, and…») (2026-09-23, install.sh builds a working gateway), 6ec00362 (archive: «drill: the gateway rebuilds from zero plus state; fix install.sh and…») (2026-10-05 drill: `install.sh --rebuild`, version pin, callback modules, unit drop-ins, `migrate deploy` for the ledger, install.sh:124-151). install.sh has no timezone or git install (grep): residual unverified. | - |
| rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app | keep (umbrella, shrinking) | P2 | 0 (tracks steps) | bridge.py 22836 -> 10469 lines, 212 top-level defs. Still holds telegram (`handle` l.7477, `handle_callback` l.8726) and `events_loop` l.9894. Close it with step 20. | - |
| rig-core-2026-09-29-step-14-cards-move-to-rigcore-cards | keep | P2 | 3 | `send_card` l.5913, `card_facts` l.4872, `drive_cards` l.6118 still in bridge.py; no rigcore/cards.py. | - |
| rig-core-2026-09-29-step-15-room-supervision-moves-to-rigcore-supervise | keep | P2 | 5 | `stall_watch` l.3873 and the nudges still in bridge.py; no rigcore/supervise. | - |
| rig-core-2026-09-29-step-16-owner-decisions-move-to-rigcore-decide | keep | P2 | 4 | `take_reviews` l.5274, `card_act` l.5037, `auto_merge_pass` l.4950 in bridge.py; no rigcore/decide.py. | - |
| rig-core-2026-09-29-step-17-the-telegram-adapter-moves-to-rigcore-telegram | keep | P2 | 8 | `handle` and `handle_callback` (about 1900 lines) still in bridge.py; no rigcore/telegram. Largest remaining block. | - |
| rig-core-2026-09-29-step-18-the-events-loop-moves-and-bridge-py-becomes-an-entry-point | keep | P2 | 5 | `events_loop` l.9894; `_legacy.py` still present. Ends with bridge.py under 80 lines. | - |
| rig-core-2026-09-29-step-19-tests-and-goal-watch-import-rigcore-directly | keep | P2 | 6 | Depends on 18; tests still patch bridge by attribute. | - |
| rig-core-2026-09-29-step-20-the-container-is-renamed-rig-core | merge | P2 | 0.5 | Pure rename touching 48 files that say oh-telegram; value is low. Fold into step 19's install, or drop the alias period. | step-19 |
| rig-core-2026-09-29-step-31-the-panel-imports-the-outcome-code-instead-of-copying-it | done (one item deferred) | - | 0.5 left | Its status section: the OUTCOME copy is deleted, review-server imports from rigcore.outcome. Only `crlf_only_dirt` stays local (needs `_CRLF_ALLOWLISTED_UNTRACKED` moved to a host-safe module). Close it, and carry the leftover into step 33. | step-33 |
| rig-core-2026-09-29-step-32-the-panels-side-areas-move-to-rigcore-panel | keep (4 of 6 areas done) | P2 | 5 | notices, mcp_demos, providers, settings moved (3bca737 (archive: «refactor: rig-core step 32 - the panel's notice feed moves to…»), d0ed4bb (archive: «refactor: rig-core step 32 - the panel's MCP/demo client moves to…»), d287420 (archive: «refactor: rig-core step 32 - the provider registry and key box move…»), ecf7e33 (archive: «refactor: rig-core step 32 - settings, rig.conf, project policy and…»)). `dash_*` (review-server l.3100-6669) and `cached` (l.128) remain. | - |
| rig-core-2026-09-29-step-33-the-panels-core-areas-move-and-review-server-becomes-an-entry-point | keep | P2 | 14 | review-server 8451 lines, 230 defs; rooms, tasks, close and http still there (dispatch shrank in 4a43fca8 (archive: «rooms: one builder, one lane owner, one key and one spend header for…»)). | - |
| rig-core-2026-09-29-step-34-host-scripts-share-helpers-through-rigcore | keep (unverified count) | P2 | 4 | Copied helpers (`rig_notify`, panel token read, UTC Z parse) were measured 09-29; not re-grepped today. | - |
| rig-core-2026-09-30-user-facing-text-is-hardcoded-ukrainian | keep | P2 | 12 | Cyrillic lines: bridge.py 1146 (was 981 on 09-30), goal-watch.py 197, review-server 119. `rigcore/common/i18n.py` and a model-text ratchet exist; no catalogue or ratchet for user text. Growing. Do it module by module with steps 14-17. | - |
| rig-core-2026-10-05-incident-history-leaves-the-code | keep | P2 | 10 | No lint test for long or dated comment blocks in tests/. Stage s4 (delete spent patch scripts in rig/) is cheap. The premise "bridge and review-server became thin entries" is only half true (10k and 8k lines). | - |
| rig-core-2026-10-07-a-worktree-test-fails-only-in-the-full-suite | keep (unverified) | P2 | 1.5 | The test is still at tests/test_task_branches.py:404; the related done task `rig-tests-2026-10-11-the-suite-fails-differently-on-every-run` does not mention it. | - |
| rig-core-2026-10-07-every-flow-has-one-builder | done (residual: sub-agents) | - | 2 left | 4a43fca8 (archive: «rooms: one builder, one lane owner, one key and one spend header for…») (one room builder, lane owner, room key, spend header), 21c72db1 (archive: «config: one resolver, one name per setting…») (one config resolver), ede8175d (archive: «tests: flow-builders ratchet guard (create bodies, spend headers…») plus tests/test_flow_builders_ratchet.py and test_one_room_builder*.py. Residual: two sub-agent dirs (`devtools-stacks/oh-subagents`, `devtools-stacks/openhands/oh-subagents`) and repo-vs-live drift. | fold residual into rig-room-2026-10-13-shrink-the-fixed-prompt-prefix |
| rig-core-2026-10-07-every-store-gets-one-entry-and-exit-point | keep (steps 0-5 done) | P2 | 16 | `rigcore/common/filestore.py`, tests/test_store_entry_and_exit.py, 8a3b12c0 (archive: «stores wave 2: one state merge, settings accessors, mailbox…») (stores wave 2), 21f97fc0 (archive: «fix: a mailbox claim renames under the lock post_note holds, so a…») (mailbox), ratchets persisted-writes/reads. Left: steps 6-11 (gateway stores, task files, env, sandbox, panel reads, strict guard). | - |

## Table B: open top-level docs/TASKS/*.md (11 files; rig-model-63 was moved to done/ while I worked, commit 2057a24a (archive: «file: rig-model-63 closed (no longer happens); a link that cannot…»))

| file | verdict | P | hours | evidence | target |
|---|---|---|---|---|---|
| rig-core-2026-10-13-one-goal-watch-pass-takes-thirty-minutes | keep | P1 | 8 | Live: `goal-watch` is `activating` (a pass is running). Filed today, not fixed. Stalls every rigcore install (quiesce waits 11-15 min). | - |
| rig-dispatch-2026-10-13-split-before-the-first-dispatch-by-default | keep (narrowed) | P2 | 6 | Its follow-up rejects the default (Fisher p=0.37). The narrow rule (split only with no runnable check; release later stages after the stage-0 check; split after about 600 calls with no merge candidate) is not built. Blocked on the merged-flag task. | after rig-records merged-flag |
| rig-host-32-nothing-reboots-the-hypervisor | keep (owner-blocked) | P0 | 1 agent + owner reboots | `blocked_on`: two deliberate serv1 reboots only the owner can schedule, plus `pct reboot 101/109`. Watchdog, pvestatd probe and mount guard installed 2026-09-13. Not re-verified live. | - |
| rig-merge-2026-10-13-a-merge-that-adds-a-dependency-leaves-the-canonical-vendor-stale | keep | P1 | 4 | sk-run now refuses a tree whose composer.lock differs from the canonical one (sk-run l.397-419) but nothing refreshes the canonical vendor after a merge. Unverified whether a refresh was added today. | - |
| rig-model-04-more-free-capacity | keep (unverified) | P1 | 3 | Cerebras (10 refs) and sambanova are in model-catalog.json now; the acceptance (two baskets pass the guard at 8k with a tool call, no 429 on code/review while a room runs, two days) is not shown. Measure, then close or shrink. | - |
| rig-model-2026-10-13-a-link-that-cannot-finish-in-the-time-left-is-not-opened | keep | P1 | 4 | Filed today; 38 `chain_deadline` ends on `strong` in 6 h. Not built. | - |
| rig-model-2026-10-13-rate-author-routes-by-first-round-review-verdicts | merge | P2 | 0 | Its own text: do not rank yet; step 1 is the label task. | rig-review-2026-10-13-author-model-label-is-wrong-in-20-of-27-rounds |
| rig-records-2026-10-13-room-outcome-audit-reads-only-the-newest-event | keep | P0 | 1.5 | Still true: `last_error_event` in host-scripts/room-outcome-audit (l.633-649) returns at the first event of the list. | - |
| rig-records-2026-10-13-the-merged-flag-misses-merges-made-outside-the-merge-step | keep | P1 | 3 | No git-derived "merged" function in rigcore. Prerequisite of the split and rating tasks. | - |
| rig-review-2026-10-13-author-model-label-is-wrong-in-20-of-27-rounds | keep | P1 | 5 | No served-share field recorded anywhere I could grep. Feeds the rating task. | - |
| rig-room-2026-10-13-shrink-the-fixed-prompt-prefix | keep | P1 | 4 | ac77da0a (archive: «fix: the fixed room prefix repeats what the tool schemas already say») committed, not installed; repo template md5 (9d953f8d now) differs from live (c535c123 per the task); the drift cause is not found. | - |

## Counts (37 rows)

- done: 3 (fresh-gateway, step-31, every-flow-one-builder)
- obsolete: 3 (TRIAGE, self-repair-00, self-repair-01)
- duplicate: 0
- merge: 3 (self-repair-03, step-20, rate-author-routes)
- move-to-project: 4 (foundation x2, kontrl, pie-js)
- keep: 24 (including README)

## Top keeps

1. room-outcome-audit reads only the newest event (P0, 1.5 h): confirmed in code; tiny; an errored room looks like it ended on nothing.
2. goal-watch pass takes thirty minutes (P1, 8 h): confirmed live; delays every install by 11-30 min.
3. A link that cannot finish in the time left is not opened (P1, 4 h): 38 deadline kills in 6 h; a universal rule from latency stats.
4. Merged flag from git (P1, 3 h), then author-model label (P1, 5 h): the measurement base for the split and rating decisions; both unbuilt.
5. Shrink the fixed prompt prefix (P1, 4 h): 14-18k of 31-34k tokens per turn; resolve the repo-vs-live drift first.
6. Dependency merge leaves the canonical vendor stale (P1, 4 h): the operator fixed it by hand last time.
7. rig-host-32 (P0): only the owner's reboots remain; ask for a window.
8. Store steps 6-11 (P2, 16 h) and refactor steps 14-19, 32-34 (P2, about 55 h): large, steady; do one step per session, cards (step 14, 3 h) first.
9. User-facing Ukrainian text (P2, 12 h): Cyrillic in bridge.py grew 981 -> 1146 in two weeks; do it with each move step.
