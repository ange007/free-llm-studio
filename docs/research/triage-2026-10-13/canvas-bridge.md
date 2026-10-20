# Triage 2026-10-13: canvas, bridge, delegation, skills (57 task files in docs/TASKS/proposed/)

Counts: done 11, obsolete 5, duplicate 0, merge 4, keep 37 (total 57).

Method: each file's acceptance read against current code (bridge.py is now ~10.5k lines, much moved to rigcore/; old line numbers in the files are stale). Commit hashes are often missing because the history is squashed; evidence is file:line or symbol. "unverified" means kept under the unsure-means-keep rule. Hours are estimates including tests, review, install. No task file was touched.

| file | verdict | P | h | evidence | target |
|---|---|---|---|---|---|
| canvas-2026-10-05-a-confirmation-answered-after-a-reload-ends-the-room-in-an-sdk-keyerror | keep | P2 | 3 | SDK 1.49.3 still in canvas container; no workaround in repo; rare thanks to auto_confirm_up_to | - |
| rig-bridge-2026-09-21-telegram-chats-for-oh-telegrams-own-interactive-gate-are-still-empty | obsolete | - | - | pairing replaced the allowlist: bridge.py:10431-10434, rigcore/notify.py:30; live state.json has 2 paired chats | pairing |
| rig-bridge-2026-09-22-a-reviewer-is-watched-by-nothing | done | - | - | reviewer_watch() bridge.py:3979-4003; rigcore/review/reviewer.py:1526 reviewer_watchdog; silence detection for reviewers unverified | done/rig-review-2026-10-04-the-reviewer-watchdog-ignores-stuck-reviewers |
| rig-bridge-2026-09-22-telegram-room-cards-carry-no-lane-verdict-or-cause | keep | P2 | 3 | room_lane/room_fail/room_verdict only in review-server 2301-2867; card_footer bridge.py:5847 shows no lane or fail_code | - |
| rig-bridge-2026-09-23-a-component-rooms-run-can-never-be-measured | done | - | - | component_gate_run rigcore/gate/tests.py:561, fallback :519 use leaf name; test_unmeasured on card bridge.py:5871 | done/rig-apphost-2026-09-23-four-pie-js-text-tests-fail-in-the-runner-image-so-its-gate-can-never-be-green |
| rig-bridge-2026-09-24-the-bridge-does-no-room-work-without-a-bot-token | done | - | - | bridge.py:10421-10431 main() calls start_work_loops() (:9859) without token; stale-decision display (item 5) unverified | - |
| rig-bridge-2026-09-27-a-handed-over-room-cannot-mint-its-own-gateway-key | keep | P1 | 3 | handover.py:807 only records key_state; compose mounts neither token nor room_keys for oh-telegram | - |
| rig-bridge-2026-09-27-a-room-that-ends-triggers-the-next-dispatch | keep | P1 | 2 | no trigger path found in bridge/rigcore/host-scripts; dispatch still timer-driven | - |
| rig-bridge-2026-09-28-a-branch-that-breaks-the-build-passes-review | done | - | - | rigcore/gate/validate.py:140 validate_gate_run (tsc/syntax) feeds reviewer.py:837, static.py:377; full front-end build not run (type-check only) | - |
| rig-bridge-2026-09-29-a-room-cannot-see-the-syntax-error-that-keeps-its-run-red | done | - | - | same mechanism validate.py:140; actions/result.py:25,75 names files that failed to load; verbatim first error unconfirmed | overlaps rig-bridge-2026-09-28 |
| rig-bridge-2026-09-29-two-git-wrapper-families-duplicate-git-safety-logic | merge | - | - | review-server git_in/git_ok_in/git_ok (77-110) still separate; design note only | rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app |
| rig-bridge-2026-09-30-a-room-paused-with-no-recorded-reason-stays-paused | keep | P1 | 3 | only own-message pause undone (rigcore/room.py:185,220); no paused_by/paused_why, no unknown-caller resume | - |
| rig-bridge-2026-09-30-the-workspace-test-run-cannot-be-scoped-to-one-package | done | - | - | gate/tests.py:464 verdict_for_each_package passes package; serverkit-mcp/server.py:403,410; sk-run:829-832 NPM_PACKAGE | - |
| rig-bridge-2026-10-03-the-reviewer-is-the-authors-model | keep | P1 | 4 | s1 delivered (review/independence.py, done twin 10-10); s2 anchors exist; s3 convergence/arbiter and 15-room measurement open | partial twin done/rig-review-2026-10-10-the-reviewer-is-still-the-authors-model |
| rig-bridge-2026-10-04-a-room-restarts-from-a-progress-file-not-an-heir | keep | P2 | 12 | handover.py (980 lines) still the heir path; no progress.md anywhere; depends on rig-review-2026-10-04-converge-by-fresh-attempts-selected-by-the-check | - |
| rig-bridge-2026-10-04-a-scout-plans-the-task-before-anyone-writes-code | keep | P2 | 3 | items 1-3 shipped (2fa2b1dd, 4fa6ab4e, 3ee6ee7e, rigcore/scout.py); open: review compares with plan, estimate-vs-actual, one live task per route | - |
| rig-bridge-2026-10-04-escalation-to-strong-never-fires-and-would-not-help | keep | P2 | 3 | ladder done (lanes.switch_and_verify lanes.py:296); open: proof switch sticks on a started room, skip throttled-head lane; absorbs switch_llm file | - |
| rig-bridge-2026-10-04-seven-php-foundation-rooms-in-eight-hours-wrote-no-code | done | - | - | d2753a98 common/handover_hold.py + roomburn.py; no openhands/* branches left in php-foundation; "left open" items (heir checkout failure, goal-watch 404) not fixed | - |
| rig-bridge-2026-10-04-the-mcp-check-warns-about-servers-a-room-was-never-given | keep | P2 | 1.5 | rigcore/dispatch.py:419 mcp_tools_missing still compares all settings servers; warning sent bridge.py:7660,8626 | - |
| rig-bridge-2026-10-04-two-doors-still-wake-a-room-without-the-start-gate | keep | P2 | 1 | oh-pending-flush:85 posts run:true ungated; room.py:131-135 exempts inject(via=); review-server:8202 not checked | - |
| rig-bridge-2026-10-05-one-topic-per-task-through-one-function | done | - | - | 11a27f3d rigcore/topics.py:139 topic_for; live "bind() got" 0 in 24h; "still open" items (close/delete topics, measurement) not done | - |
| rig-bridge-2026-10-05-telegram-becomes-an-adapter-not-a-second-panel | keep | P2 | 12 | handle() bridge.py:7477-8726 (~1250 lines), notify.py 779 lines; no command counter, s1 not started | - |
| rig-canvas-2026-09-15-the-canvas-model-info-probe-fails-254-times-a-day-and-says-nothing | done | - | - | 94e7cf6a, feb7f8e1 _apply_model_info_cipher canvas_ui_tool.py:184; 0 model/info lines in 24h agent-canvas logs | - |
| rig-canvas-2026-09-16-forward-the-no-commit-ladder-to-the-panel | keep | P2 | 2 | resume_counts only set in room-outcome-audit; not read by review-server or rigcore/panel | - |
| rig-canvas-2026-09-22-a-deleted-worktree-500s-every-event-route-for-its-room | obsolete | - | - | cause was permission on /workspace/.worktrees; now mode 757, events/count answers for all 71 conversations; oh-provision:312-335 provisions it | - |
| rig-canvas-2026-09-22-a-room-cannot-see-how-much-budget-it-has-left | keep | P1 | 4 | no step-count injection in canvas-workspace or hooks.json; related but different done/rig-bridge-2026-09-26-a-room-that-runs-out-of-steps-can-be-given-more | - |
| rig-canvas-2026-09-22-a-skill-triggers-on-the-rigs-own-boilerplate | done | - | - | live self-infrastructure SKILL.md triggers no longer include sandbox; rig/.a-trigger-word-lives-in-the-rigs-own-boilerplate.py | - |
| rig-canvas-2026-09-22-nothing-notices-if-the-subagent-cipher-shim-stops-loading | keep | P2 | 2 | no shim-load check in host-scripts; shim is canvas-workspace/rig-tools/canvas_ui_tool.py | - |
| rig-canvas-2026-09-22-switch-llm-answers-200-and-does-nothing | merge | - | - | bridge side done (lanes.switch_and_verify reads model back); canvas-side question same as escalation acceptance 1 | rig-bridge-2026-10-04-escalation-to-strong-never-fires-and-would-not-help |
| rig-canvas-2026-09-23-rooms-outside-bridge-and-panel-keep-the-vendored-base | keep (unverified) | P2 | 1.5 | BASE_RULE_SH in rigcore/git.py ~594 used only by bridge and panel; pilot-created rooms not checked | - |
| rig-canvas-2026-09-24-a-sub-agent-cannot-run-php-tests | obsolete | - | - | oh-subagents/test_runner.md carries mcp_servers: serverkit and calls run_tests/run_phpunit | done room-delegation-02/04 |
| rig-canvas-2026-09-24-a-subtask-with-a-fresh-context-and-its-own-test-loop | keep (unverified) | P2 | 4 | piloted, 0 of 9 finished; owner 2026-09-28 defers re-pilot until trimming measured; trim now default (settings.py ~137), no re-pilot | - |
| rig-canvas-2026-09-24-the-implementer-fills-its-context-in-five-calls | keep (unverified) | P2 | 3 | oh-subagents/implementer.md:34 still relies on ignored tail -40; obs trim now default; no re-run | merge candidate with fresh-context file |
| rig-canvas-2026-09-27-half-a-rooms-steps-go-to-re-reading-files-it-already-read | merge | - | - | dedupe-reads.py live since 2026-09-21; remaining acceptance (re-measured view share) is the sixteen-million file's | rig-canvas-2026-09-29-a-room-resends-sixteen-million-tokens-per-fix-round |
| rig-canvas-2026-09-27-one-tool-observation-can-blow-past-the-context-window | obsolete | - | - | SDK caps one observation at 30k chars; obs_trim.py/obs-cap-guard.py trim to 4000 by default; spikes came from accumulation around condensation | sixteen-million + mask-old-observations carry the cause |
| rig-canvas-2026-09-27-pilot-trim-observations-and-cache-reads | done | - | - | trim default since 2026-10-06 (rooms.trim_terminal_output, settings.py ~137); obs-cap-guard.py header says pilot marker gates nothing; dedupe-reads live | - |
| rig-canvas-2026-09-29-a-room-reads-whole-large-files-into-a-small-models-context | keep (unverified) | P1 | 2 | outline.py + big-read-guard.py + deny-generated-reads.py done; open: gate lint warning for source files >600 lines, measured p50 drop | - |
| rig-canvas-2026-09-29-a-room-resends-sixteen-million-tokens-per-fix-round | keep (unverified) | P1 | 3 | mechanisms built (obs_trim.py, obs-cap.py); token-saving acceptance never measured; absorbs re-reads file | - |
| rig-canvas-2026-09-29-two-timers-carry-an-identical-canvas-api-helper | obsolete | - | - | both scripts call docker exec openhands-app (legacy container not running); installed on no host per docs/research/2026-10-03-independent-orchestration-review.md:357; delete dead scripts | dead-units cleanup |
| rig-canvas-2026-09-30-every-canvas-restart-re-inits-every-released-room-tree | keep (unverified) | P2 | 2 | rig-tree-skeletons exists but no call from canvas restart or canvas-watch found | - |
| rig-canvas-2026-10-03-a-finished-conversation-keeps-a-revoked-key-and-every-load-asks-the-gateway-with-it | keep (unverified) | P2 | 2 | no revoked-key denylist in room_keys.py/canvas_ui_tool.py; done sibling fixed only the hourly reads | - |
| rig-canvas-2026-10-03-a-resume-and-a-new-room-share-no-prefix | keep (low value) | P2 | 1.5 | own measurement says under 1% of prompt tokens; do only if cold-start share exceeds 1% | related rig-room-2026-10-13-shrink-the-fixed-prompt-prefix |
| rig-canvas-2026-10-04-mask-old-observations-instead-of-summarising-them | keep (unverified) | P1 | 8 | no masking condenser class; still LLM summarizer; dedupe-reads.py still carries the load; needs SDK View check first | absorbs one-observation premise |
| rig-canvas-2026-10-04-the-memory-index-tells-every-room-a-false-serverkit-fact | keep | P2 | 1 | live MEMORY.md 1,779 chars (cap 1,000); the "NO worktree field" line is softened, not gone | - |
| rig-canvas-2026-10-04-the-weakest-model-decides-what-the-room-remembers | keep | P1 | 6 | condenser still llm_summarizing with no own llm; goal_after_condense bridge.py:3016 does not check the summary | - |
| rig-canvas-2026-10-05-canvas-configuration-is-one-file | keep | P2 | 16 | no canvas.yaml or canvas-apply; the 16 config scripts still in host-scripts | - |
| rig-canvas-2026-10-06-a-conversation-the-canvas-cannot-load-cannot-be-deleted | keep | P1 | 3 | salvage_broken_worktree exists (review-server:4510) but no fallback for failed canvas DELETE; example room gone | absorbs 10-11 file |
| rig-canvas-2026-10-06-tools-on-demand-a-room-asks-for-a-tool-set-and-rare-tools-sit-behind-one-proxy | keep | P1 | 10 | need_tools and _find/_call proxy absent from devtools-stacks; profiles fixed | - |
| rig-canvas-2026-10-07-one-short-window-lane-blinds-every-room | keep (partly done) | P1 | 3 | canvas_min_window done (modelplan/settings.py:219, lane_rules.py:150); missing: health check for /conversations/search 500, live re-plan | - |
| rig-canvas-2026-10-11-one-conversation-with-a-missing-event-prefix-500s-every-events-route | merge | - | - | conversation 8d342789 gone, 0 "Event index gap" lines in 24h; generic part (mark unreadable room once) equals the cannot-be-deleted file | rig-canvas-2026-10-06-a-conversation-the-canvas-cannot-load-cannot-be-deleted |
| rig-overseer-2026-09-19-reconcile-fault-counter-13-today-vs-0-in-rolling-window | keep (unverified) | P2 | 1 | overseer digest draft; client_fault metric in litellm/model-health:144; consistency of counters not checked | - |
| rig-overseer-2026-09-20-connect-panel-task-cards-to-the-task-file-ledger | keep (unverified) | P2 | 2 | no code links panel card transitions to task files; evidence is one digest line | - |
| rig-overseer-2026-09-20-investigate-failure-cluster-in-long-tail-deployments | keep (unverified) | P2 | 1 | one-off 09-20 digest; needs fresh gateway stats before it counts | - |
| rig-skills-2026-09-24-the-skill-renderer-never-refreshes-the-stored-snapshot | keep | P2 | 0.5 | /usr/local/lib/oh-skills-snapshot-patch.py still -rw-r--r--; oh-workspace-skill:89 tests [ -x ]; script exits 1 | - |
| room-delegation-00-a-lane-has-a-seat-count | keep (deferred) | P2 | 8 | no per-lane seat count in rig-autodispatch; owner deferred 2026-09-28 until trimming measured | - |
| room-delegation-01-a-room-may-hand-work-to-a-subagent | keep (partly done) | P1 | 6 | 1671d34c enabled task_tool_set and oh-subagents definitions; acceptance (measured delegated run vs control) has no done twin | depends room-delegation-02 |
| room-delegation-03-the-reviewer-stays-a-separate-conversation | keep | P2 | 2 | decision record; remaining: retry when reviewer creation fails on a briefly unavailable lane (not checked) | - |

## Top keeps

1. rig-bridge-2026-09-27-a-room-that-ends-triggers-the-next-dispatch (P1, 2h): cheap, no trigger exists, speeds the whole queue.
2. rig-bridge-2026-09-30-a-room-paused-with-no-recorded-reason-stays-paused (P1, 3h): an unknown pause blocks a slot and dispatch for hours; only pauses that follow our own message are undone.
3. rig-bridge-2026-09-27-a-handed-over-room-cannot-mint-its-own-gateway-key (P1, 3h): heirs run unattributed in spend; oh-telegram lacks the token/room_keys mount.
4. rig-canvas-2026-10-04-mask-old-observations-instead-of-summarising-them (P1, 8h) with the sixteen-million file (3h): main token/context cost, never re-measured since trimming became default.
5. rig-canvas-2026-10-04-the-weakest-model-decides-what-the-room-remembers (P1, 6h): condenser still summarises with the room's own model.
6. rig-canvas-2026-10-06-a-conversation-the-canvas-cannot-load-cannot-be-deleted (P1, 3h, absorbs 10-11): a stuck conversation keeps its lock.
7. rig-canvas-2026-10-07-one-short-window-lane-blinds-every-room (P1, 3h): only the health check and live re-plan remain; one bad lane blinded every room.
8. rig-bridge-2026-10-03-the-reviewer-is-the-authors-model (P1, 4h): s3 convergence/arbiter and measurement remain.
9. rig-canvas-2026-09-22-a-room-cannot-see-how-much-budget-it-has-left (P1, 4h): rooms die on max iterations with no warning.
10. rig-canvas-2026-10-06-tools-on-demand... (P1, 10h): about 16.5k tokens of tool schemas in every call; larger but real.

Caveats: the file-by-file checks were done by four sub-agents and assembled here; the git history is squashed, so commit hashes are scarce. Items marked unverified need a live re-measure before action.
