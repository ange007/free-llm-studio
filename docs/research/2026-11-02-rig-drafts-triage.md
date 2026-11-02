# Triage of docs/TASKS/proposed, 2026-11-02

Base: branch bridge-rename-1026 (the live line). 208 drafts examined (front matter, evidence and body opening of each, not every line). Method: for most drafts the code path, function or file it names was grepped in this tree (core/, devtools-stacks/, rig/, tests/), the earlier triage docs/research/triage-2026-10-13/ was consulted, and commits were looked up with git log. No test, python or WSL command was run. Drafts written by the owner were never rejected.

Finding: the 2026-10-13 triage verdicts of done and obsolete had mostly been applied already (those drafts are gone from proposed/). Six rows it called done or obsolete are still here: two are closed as done below, one is unsure, three stay as keep because the residual it noted is still open. What is left in proposed/ is mostly that triage keep set plus the drafts filed since.

## Counts

| verdict | n |
|---|---|
| obsolete | 0 |
| done | 13 |
| duplicate | 0 |
| keep | 177 (P1 7, P2 32, P3 138) |
| unsure | 18 |

Why no obsolete or duplicate: every old draft whose code I grepped still had its problem in the tree, or needs the owner or a live host to settle; with the conservative rule none qualified. The one candidate for rejection (rig-model-2026-09-23-the-plan-lane-answers-empty...) is flagged in the keep table. Keep rows whose evidence says "not re-read" were matched to a code path only.

## Done (moved to docs/TASKS/done/, status: done, outcome: line)

| id | evidence |
|---|---|
| core-planner-2026-10-27-the-chain-module-is-over-its-own-size-limit | core/litellm/modelplan/chain.py is 720 lines (limit 800); last changed by 81a82a14 (core: pin 91597afc). Closed by the triage of 2026-11-02. |
| free-llm-core-2026-10-31-a-head-that-refuses-temperature-fails-every-call | core/litellm/param_refusal.py learns a refused parameter from the 400 answer and drops or coerces it per deployment; test core/tests/param-refusal.py; landed in b7805142 (core: pin e0644a1b). Triage 2026-11-02. |
| free-llm-core-2026-10-31-the-chain-walks-on-after-the-caller-hung-up | core/litellm/chain_deadline.py reads the caller's x-rig-deadline header (DEADLINE_HEADER, caller_deadline) and bounds the chain clock by it; landed in b7805142 (core: pin e0644a1b). Triage 2026-11-02. |
| free-llm-2026-11-01-a-402-for-one-model-outside-the-plan-closes-the-whole-account | core/litellm/quota_gate.py:28-31 holds one model a 402 says is outside the plan and keeps the account; test core/tests/model-outside-plan-402.py; landed in 81a82a14 (core: pin 91597afc). Triage 2026-11-02. |
| free-llm-2026-11-01-a-held-low-fallback-takes-the-newcomer-slot-of-a-strong-head | core/litellm/plan_gate.py:89-93 hold_members lets only the live head take a head slot back, a held fallback under the floor no longer displaces a newcomer; tests core/tests/held-fallback-takes-no-head-slot.py and hold-member-identity.py; landed in 7e1f3c0d (core: pin 63d0a5e2). Triage 2026-11-02. |
| rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app | devtools-stacks/studio-bridge/bridge.py is a 186-line entry point over the rigcore package (devtools-stacks/rig-core/rigcore); landed in 966cec7e (rigcore: the bridge, rooms, reviews and merges). Triage 2026-11-02. |
| rig-repo-2026-10-23-the-agent-repo-is-free-llm-studio-and-the-core-is-free-llm | Phase B done: this repository is free-llm-studio (665380a2 rename: this repository is free-llm-studio, 062863db phase B target); the core takes the name free-llm in the later window. Triage 2026-11-02. |
| rig-repo-2026-10-26-the-bridge-is-studio-bridge | devtools-stacks/studio-bridge/ is the stack, container and default name; landed in a2aad91b (the bridge is studio-bridge: default name, every live literal, the stack folder). Triage 2026-11-02. |
| rig-repo-2026-10-25-free-llm-and-free-llm-studio-update-themselves-from-release-tags | The asked design doc exists: docs/design/2026-10-25-self-update-from-release-tags.md (47522d8b); its build tasks are filed separately (e065b3cb, free-llm-core-2026-10-26-release-lib-and-tools-release). Triage 2026-11-02. |
| rig-panel-2026-09-24-a-rooms-ending-decisions-exist-only-as-telegram-buttons | The panel carries the ending decisions without Telegram: devtools-stacks/rig-core/rigcore/panel/decisions.py and ending.py; landed in 966cec7e (rigcore: the bridge, rooms, reviews and merges). Earlier triage docs/research/triage-2026-10-13/panel-review-gate.md also said done. Triage 2026-11-02. |
| rig-apphost-2026-09-29-sk-run-is-1500-lines-of-bash-behind-a-forced-ssh-command | devtools-stacks/app-host-scripts/sk-run is 678 lines and sources sk-run-base/deps/e2e/host/newapp/stacks/tools/verbs.sh by verb group; landed in 7a2d03e3 (hosts: the host scripts). Triage 2026-11-02. |
| rig-panel-2026-10-06-the-panel-reads-and-writes-the-lane-setting-the-gateway-now-understands | devtools-stacks/rig-core/rigcore/panel/lane_setting.py reads the lanes block (tests/test_lane_setting.py, tests/test_lane_setting_parity.py), providers.html shows it, and devtools-stacks/litellm/providers.yaml holds `lanes:` and no paid:/lead:/last_chance: block; landed in 966cec7e. Triage 2026-11-02. |
| rig-model-2026-09-22-discovery-calls-groqs-free-models-paid-and-provider-apply-writes-that | core/litellm/provider-discover:411-455 (free_account, reachable_rows with free=True) no longer drops a free-tier key's priced listing and still drops usage_based_only rows; first carried by dd86dc80 (core: the pinned free-llm-core). Triage 2026-11-02. |

## Obsolete / duplicate

None moved to docs/TASKS/rejected/.

## Unsure (left in proposed/)

| id | the question that decides it |
|---|---|
| rig-panel-2026-09-15-a-saved-provider-that-can-never-answer | Owner-request. The 2026-10-13 triage called it obsolete (Copilot got discovery and quota, provider_state reasons exist) but left "result-age rendering" unverified. Does a provider card today say when each of its results was produced and that an old sign-in failure is old? Needs one look at the live /providers card. |
| rig-model-2026-09-23-the-four-task-bench-is-measured-weekly | The KeyError is fixed (core/litellm/model-score:172-178) and model-score writes bench.json through gateway_store (:456). Does the weekly model-autoroute --apply run the scoring and persist it? Decided by /etc/litellm/bench.json mtime on 104 after a weekly run. |
| rig-model-2026-09-30-room-traces-in-langfuse | Owner draft (analysis only, no install). Does the owner still want the Langfuse evaluation now that the panel carries room spend and steps? |
| rig-model-2026-09-30-worker-harness-ab | Owner draft, gated "after s1-s3 are live". Does the owner still want the OpenCode/Goose trial? |
| rig-model-2026-09-27-one-code-index | Owner request (semantic code index at the free-llm level). Wanted, deferred, or dropped? |
| rig-canvas-2026-09-24-a-subtask-with-a-fresh-context | Owner draft, "wait for the write_code pilot numbers". Were the pilot numbers (measurements/subagent-lane-pilot-2026-09-24.md) read and did they settle it? Overlaps room-delegation-00 and -03. |
| rig-panel-2026-09-30-an-hourly-overseer | Owner, severity important. rig-overseer now runs daily at 20:40 (devtools-stacks/systemd/rig-overseer.timer). Does the owner want the hourly small-model overseer in addition, or is the daily pass the answer? |
| rig-host-2026-10-05-back-up-what-cannot-be-rebuilt | Owner request. Manifests (devtools-stacks/rig-backup.d/*.toml) and rig-backup exist and run. Were acceptance 8 (full rebuild drill) and 9 (the vzdump option A/B/B2 and fstrim) done and recorded? Only the owner or the operator knows. |
| rig-skills-2026-09-24-the-skill-renderer | The repo file devtools-stacks/host-scripts/oh-skills-snapshot-patch.py is 100755. Is /usr/local/lib/oh-skills-snapshot-patch.py on CT 109 executable now (ls -l)? If yes, close as done. |
| rig-apphost-2026-09-23-owner-commits-the-demo-files | pie-js has compose.demo.yaml and .freellm/ (no .rig/) in the working tree, but git could not be read over the share. Are compose.demo.yaml and the rename committed in pie-js and poster-gen (git status there)? |
| free-llm-self-repair-00-can-a-room-fix-this-rig | Owner request: a written owner decision on three sub-proposals. The rig repo is itself a dispatchable project today; is the decision made and where is it recorded? |
| free-llm-self-repair-02-a-verdict-a-machine-can-read | Owner request. devtools-stacks/litellm/llm-verify moved to core/litellm/llm-verify; does a single verdict-returning command in a sandbox exist now, or is this still wanted? |
| rig-panel-2026-10-05-the-work-settings-tier3-tests | Tier-3 test state cannot be read without running the suite (not allowed here). Does tests/tier3/test_settings_work_page.py pass in a 109 slot on the installed line? |
| rig-repo-2026-09-27-rooms-can-use-the-owners-shared-mcp | Owner rule on consuming agent-toolkit by address. Is the toolkit consumed that way today, or is the task still open? |
| rig-repo-2026-09-27-test-hygiene-finds-nothing | Windows checkout only; cannot be shown without running the test. Does the owner still develop on a Windows checkout that needs it? |
| rig-host-2026-09-21-twelve-directories | Owner-visible project tree. components/PosterGen is now components/poster-gen and ep-builder still has no .git; auctia and piaro-online have no .git. Classify each directory (repo, remove, excluded) - owner decision. |
| rig-host-2026-09-21-two-safe-first-commits | Owner decision on .gitignore and redaction list for auctia and piaro-online (both still without .git). |
| rig-host-2026-09-23-pie-js-workspace-links | The links under components/pie-js/node_modules/@pie-js return an I/O error over the share; are they relative and valid on VM 105 (readlink there)? |

## Keep, sorted by suggested priority

Evidence is one current check against this tree; entries marked "not re-read" were only matched to an existing code path. The generated_by column is the draft's own value.

### P1

| id | generated_by | current evidence |
|---|---|---|
| free-llm-2026-10-27-finish-the-identity-cutover-c6-to-c8c | ? | owner rule 2026-10-21 (one identity layer); per the draft C6-C8c have no task and identity-shadow still shows diffs (not re-run) |
| rig-bridge-2026-11-02-after-an-unclean-host-stop-the-rig-resumes-where-it-stood | ? | filed today (4d14acc0), serv1 stopped uncleanly 3 times on 2026-11-01 |
| rig-dispatch-2026-10-31-a-budget-cut-stage-of-a-stage-gets-one-heir-before-the-owner | ? | filed 2026-10-31 with 5 parked stages as evidence (inbox of that day); handover heir path not re-read |
| rig-gate-2026-10-31-consumer-checks-mount-and-unreadable-red | ? | 304c89a9 (2026-10-31) switched consumer_checks off because every red is the mechanism; the acceptance is that fix |
| rig-review-2026-10-27-a-finding-carries-its-fix | ? | owner request 2026-10-27; per the draft reviewer findings carry text only (not re-read) |
| rig-sandbox-2026-10-31-a-room-tree-resolves-workspace-packages-to-the-canonical-tree | ? | filed 2026-10-31; evidence is a pie-js room tree linking @pie-js/* to the canonical tree (not re-read) |
| rig-split-2026-10-31-stage-paths-must-exist-and-tests-sit-where-the-runner-collects | ? | filed 2026-10-31; rigcore/common/taskready.py has no existence check on files: entries by grep (not re-read in full) |

### P2

| id | generated_by | current evidence |
|---|---|---|
| core-planner-2026-10-24-a-lane-head-that-fails-every-room-call-stays-head | agent | filed 2026-10-24 from a measured review round; no head-demotion by room-call failure share in core/litellm/modelplan (see stability.may_lead) |
| free-llm-core-2026-10-26-contract-md-carries-the-level-table | operator | core/docs/contract.md:12 still says version 1 for usage.json while core/litellm/model-usage-json:49 writes CONTRACT_VERSION = 2 |
| free-llm-core-2026-10-26-release-lib-and-tools-release | operator | core/lib has no release.py; the library is still rig/releaselib.py |
| rig-apphost-2026-10-24-a-room-tree-borrows-a-node-modules-built-for-another-path | operator | devtools-stacks/app-host-scripts/slotenv.py:662-686 nm_cache_put/get do not refuse an absolute symlink (detector at :531 only reports) |
| rig-bridge-2026-10-27-a-rooms-checkpoint-commits-are-kept-by-no-ref | agent | no refs/rig/checkpoint writer anywhere in rigcore or tests (grep empty) |
| rig-bridge-2026-10-31-the-bridges-tree-lease-is-a-file-only-it-sees | operator | rigcore/common/treelease.py:47 target(root) exists; the bridge container still mounts no projects tree (draft evidence) |
| rig-bridge-2026-11-01-a-resumed-room-gets-a-fresh-300-and-the-chain-ceiling-does-not-hold | ? | docs/research/2026-11-01-calls-per-merge.md section 9: 3 chains reached 684-940 calls |
| rig-canvas-2026-10-13-the-canvas-session-key-shows-in-the-process-list | ? | secret in the process list of the agent-canvas container; devtools-stacks/agent-canvas/compose.yaml still passes it as an argument (not re-read) |
| rig-dispatch-2026-11-01-a-task-later-split-into-stages-was-first-tried-whole | ? | measurement task; evidence docs/research/2026-11-01-calls-per-merge.md section 5 exists |
| rig-gate-2026-10-27-a-check-cannot-run-a-spec-of-a-second-vitest-config | agent | no --config handling in rigcore/gate or common/checkplan.py (grep empty) |
| rig-gate-2026-10-31-a-spec-the-room-never-wrote-is-not-an-uncollected-check | ? | rigcore/gate/rounds.py:326 already lists the head tree with ls-tree; the "never written" reason is not separated |
| rig-gate-2026-10-31-fail-to-pass-overlays-product-files-under-a-tests-directory | ? | rigcore/gate/base.py:90 still overlays every ADDED file that rounds.is_test_path accepts |
| rig-gate-2026-10-31-the-round-guard-keeps-a-reconcile-and-a-deletion-the-task-asks-for | ? | rigcore/gate/rounds.py:145 worse_reasons exists; no reconcile exemption found in it |
| rig-host-2026-10-25-three-host-only-scripts-name-the-kit-and-live-in-no-repository | operator | sk-backup-copies and app-stacks-backup are in no repository (only host-scripts/model-audit-report is) |
| rig-host-2026-10-25-timers-written-by-install-scripts-have-no-repo-file | operator | no rig-gateway-watch, rig-carry-tools or rig-pvestatd-probe unit under devtools-stacks/systemd |
| rig-merge-2026-10-27-one-commit-per-task-and-a-diff-scope-refusal-at-merge | agent | needs an owner decision first (squash vs --no-ff, refuse vs warn on out-of-scope files); gate/rounds.py outside_task is the scope rule to reuse |
| rig-model-2026-09-15-a-route-that-no-longer-exists-should-leave-the-catalogue-not-live-in-the-policy | owner-request | devtools-stacks/litellm/providers.yaml:289,537-541,654 still carry denies and capacities for retired kimi-k2.6, dots-3-note-preview, llama-3.3-70b |
| rig-model-2026-10-19-lane-demand-latency-is-the-requests-not-the-links | ? | core/litellm/latency_plan.py reads the link's own seconds; lane_demand.py request_duration_ms still reads the whole request |
| rig-model-2026-10-19-read-the-minute-peak-and-the-cut-rate-after-the-time-box-ships | ? | follow-up of the time-box (modelplan.evidence.timebox); needs the 2026-10-19 rehearsal re-read now the time-box ships |
| rig-model-2026-10-21-a-lane-that-times-out-moves-to-its-next-link | operator | 93581c9b made every lane's client wait as long as its links; the room's move to the next link after two timeouts is not in core/litellm/lane_wait.py |
| rig-model-2026-10-22-unstamped-gateway-rows-read-as-money | operator | core/litellm/modelplan/writer.py stamps price_class on planner rows; the draft's own 2026-10-25 note: hand-written rows and ai_command (3) wait for the image rebuild |
| rig-panel-2026-09-16-adding-a-provider-says-success-and-never-checks-it-routes | owner-request | no post-apply "routes > 0" check in core/litellm/provider-apply (earlier triage, re-grepped) |
| rig-panel-2026-10-25-storages-live-proof-with-a-drive-and-an-sftp-storage | operator | needs the owner at the browser and a Drive client id (draft); panel/storages.py exists |
| rig-panel-2026-10-27-the-current-attempt-flips-with-a-record-write | operator | devtools-stacks/rig-core/rigcore/common/attemptrank.py:52 pick_recommended_attempt tie-break still reads a bookkeeping time |
| rig-panel-2026-11-02-a-changelog-page-reads-the-merged-tasks-from-git | ? | filed today (4d14acc0); no changelog page in rigcore/panel or review-panel/pages |
| rig-panel-2026-11-02-the-rigs-own-drafts-have-no-door-on-the-panel | ? | filed today (812f9287); this triage exists because the panel has no door for the rig's own drafts |
| rig-projectmap-2026-10-31-a-generated-project-map-breaks-tests-that-read-it | ? | PROJECT-MAP.md is written by rigcore/merge/finish.py and read by panel/brief.py; no task-writing rule about generated files yet |
| rig-room-2026-10-27-the-rooms-own-memory-file-is-loaded-whole-into-every-room | rig-room-2026-10-13-shrink-the-fixed-prefix | 11 % of the first call (draft, room 5c3ef7b1); no index wrapper in the canvas launch patches found |
| rig-ship-2026-10-25-a-single-file-bind-mount-keeps-the-old-file-after-a-ship | operator | serverkit-mcp/compose.yaml:23 binds one file (draft); rig-ship writes by rename; no baked-files list found |
| rig-state-2026-10-27-cutover-step-4-the-inbox-reads-the-snapshot | operator | precondition is 24 h at 0 standing in journalctl -u rig-state; cutover not done |
| rig-state-2026-10-31-the-models-holder-reads-the-current-attempt | operator | rigcore/state/model.py roles.pick_holder vs taskrows.current_attempts; cutover not done |
| rig-tasks-2026-10-31-checks-green-on-the-base-by-construction-are-refused | ? | rigcore/common/taskready.py has CHECK_COMMANDS but no whole-suite refusal found; rigcore/panel/improvefile.py still writes the improvement task |

### P3

| id | generated_by | current evidence |
|---|---|---|
| canvas-2026-10-05-a-confirmation-answered-after-a-reload-ends-the-room-in-an-sdk-keyerror | measurement | upstream SDK bug in agent-server 1.49.3 (the draft); the fix is an image bump, nothing in the repo changes it |
| core-planner-2026-10-27-a-route-that-never-caches-is-paid-in-full-on-every-room-call | rig-room-2026-10-13-shrink-the-fixed-prefix | measurement-first task; cache_held_class is tie-break only by rule |
| core-planner-2026-10-27-the-interactive-lane-is-counted-as-a-room-lane-in-pacing-and-cache-share | operator | core/litellm/cache_share.py:67 agent_lanes still returns lane_roles.loop_lanes, not lane_served.room_lanes() (lane_served.py:58); quota-watch step_lanes at :325 reads tools:true roles |
| free-llm-2026-11-01-lanes-whose-bound-is-their-own-cut-read-a-per-lane-first-token-p95 | ? | no test core/tests/per-lane-first-token-bound.py yet; interactive bound compared with whole-call p95 |
| free-llm-2026-11-01-opencode-zen-free-models-answer-only-inside-the-opencode-app | ? | core/litellm/providers-registry.json:865,934,976 free_marker "-free" still in place; no core/tests/zen-free-marker.py |
| free-llm-core-2026-10-22-a-measured-pass-is-no-rating | the | measurement policy question; planner still reads passed-only models as unrated |
| free-llm-core-2026-10-22-a-model-one-word-short-of-its-rating-key-is-not-merged | the | needs an owner decision per case (draft says so); none is a served lane model |
| free-llm-core-2026-10-22-measured-rating-spends-calls-on-ids-that-are-not-chat-models | the | core/litellm/measured_rating.py has no not_chat word list yet (model_words.not_chat absent from the registry) |
| free-llm-core-2026-10-25-why-none-carries-a-code-for-its-sub-reason | operator | no WHY_NOT_IN_LANE_CODES anywhere in core or devtools-stacks |
| free-llm-panel-2026-10-20-the-models-table-follow-ups | the | follow-ups of rigcore/panel/allmodels.py (exists) |
| free-llm-panel-2026-10-21-the-inbox-classification-follow-ups | the | follow-ups of rigcore/panel/inbox.py (exists) |
| project-libs-mark-rarely-used-claude-sections-on-demand | rig | owner action in libs/@foundation and php-foundation; same rig-side branch p1-repoctx |
| project-vicus-mark-rarely-used-agents-and-claude-sections-on-demand | rig | owner action in the vicus repo; rig side (on-demand sections in the room context) is on branch p1-repoctx per the draft; marker not checked in the vicus repo |
| rig-apphost-2026-09-23-sk-run-export-serverkit-template | ? | no export verb in devtools-stacks/app-host-scripts/sk-run*.sh (grep export finds only env exports) |
| rig-apphost-2026-10-25-a-packs-superseded-image-waits-two-days-on-a-full-disk | operator | rig-apphost-gc keeps unused images 2 days (draft) |
| rig-apphost-2026-10-25-node-and-php-suites-run-with-no-network-and-no-capabilities | operator | owner kept network and caps for node/php runners (draft); hardening is this task |
| rig-apphost-2026-10-25-the-npm-script-allow-list-has-one-owner | operator | rigcore/common/checkplan.py:18 NPM_SCRIPTS still one of three lists (sk-run verb_npm, deny hook) |
| rig-apphost-2026-10-25-toolchain-packs-s9-what-is-left | operator | .freellm/toolchain and docs/design/2026-10-25-toolchain-packs.md exist |
| rig-apphost-2026-10-25-webdav-allow-list-must-see-the-client-address | operator | needs the first live WebDAV enable; sk-traefik-route.py:65-71 has the ipAllowList |
| rig-bridge-2026-09-22-telegram-room-cards-carry-no-lane-verdict-or-cause | ? | draft names devtools-stacks/oh-telegram/bridge.py, which is gone (now rigcore/telegram); the panel half is installed per the draft, no lane verdict in a Telegram card found |
| rig-bridge-2026-10-04-a-room-restarts-from-a-progress-file-not-an-heir | rig-research | no <task>.progress.md writer in rigcore (grep progress.md finds only readers) |
| rig-bridge-2026-10-04-a-scout-plans-the-task-before-anyone-writes-code | owner | rigcore/dispatcher/scouting.py and tests/test_scout.py exist; the draft's own "Not done" list (line 72) remains |
| rig-bridge-2026-10-04-escalation-to-strong-never-fires-and-would-not-help | ? | partly done by the ladder (draft status 2026-10-12); open: switch proof on a started room, skip a throttled head provider |
| rig-bridge-2026-10-04-the-mcp-check-warns-about-servers-a-room-was-never-given | rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window | rigcore/dispatch.py:560 mcp_tools_missing still compares against every configured server |
| rig-bridge-2026-10-04-two-doors-still-wake-a-room-without-the-start-gate | ? | rigcore/room.py inject(via=...) named by the draft; not re-read for may_resume |
| rig-bridge-2026-10-05-telegram-becomes-an-adapter-not-a-second-panel | independent-review | rigcore/telegram/ still carries the full command set (commands*.py, ask.py, poller.py); no 14-day usage counter found |
| rig-bridge-2026-10-27-leftovers-of-the-owner-fix-triage | operator | filed 2026-10-27; readers of task files in the bridge not re-audited |
| rig-canvas-2026-09-16-forward-the-no-commit-ladder-to-the-panel | claude-sonnet-5 | ladder rung is on the task page (ladder_state) but resume_counts/commit_progress_recover on the Rooms tab not found in review-panel |
| rig-canvas-2026-09-22-nothing-notices-if-the-subagent-cipher-shim-stops-loading | measurement | no scheduled cipher-shim check in devtools-stacks/host-scripts or systemd (grep cipher finds only provisioning) |
| rig-canvas-2026-09-23-rooms-outside-bridge-and-panel-keep-the-vendored-base | measurement | measured 2026-09-23 (pilot rooms); not re-measured |
| rig-canvas-2026-09-24-the-implementer-fills-its-context-in-five-calls | measurement | measurements/subagent-lane-pilot-2026-09-24.md; not re-measured |
| rig-canvas-2026-09-30-every-canvas-restart-re-inits-every-released-room-tree | overseer | canvas restart re-init of released trees; rig-tree-skeletons dry run is the acceptance, not run here |
| rig-canvas-2026-10-03-a-finished-conversation-keeps-a-revoked-key-and-every-load-asks-the-gateway-with-it | claude | room_keys.revoke leaves the key in base_state.json (draft); not re-measured |
| rig-canvas-2026-10-03-a-resume-and-a-new-room-share-no-prefix | measurement | draft says under 1 % of prompt tokens; do it with any agent-settings change |
| rig-canvas-2026-10-04-the-memory-index-tells-every-room-a-false-serverkit-fact | rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window | agent-written memory file on the canvas host; not checkable in the repo |
| rig-canvas-2026-10-05-canvas-configuration-is-one-file | independent-review | no canvas.yaml anywhere; the 16 canvas scripts remain (devtools-stacks/host-scripts/canvas-*) |
| rig-canvas-2026-10-15-every-bash-call-scans-all-bash-events | operator-audit | upstream bash_service scan; measured on CT 109; image-level fix |
| rig-canvas-2026-10-19-the-browser-set-and-the-conversation-tools-are-the-biggest-tool-block-left | rig | follow-up of tools-on-demand; measured 2026-10-19 |
| rig-canvas-2026-10-25-ai-command-reads-the-price-class-after-an-image-rebuild | operator | waits for a sandbox image rebuild (rig-ship does not do it) |
| rig-canvas-2026-10-27-bridge-and-host-readers-still-read-one-page-of-rooms | operator | places.every_room exists for panel and state model; bridge readers still page once (draft) |
| rig-core-2026-09-23-a-fresh-gateway-is-missing-half-of-what-the-live-one-runs | measurement | callbacks, drop-ins, units done; timers' timezone (a) still unmet per the draft's 2026-10-13 note |
| rig-core-2026-09-29-step-19-tests-and-goal-watch-import-rigcore-directly | measurement | 11 places in tests still assign onto the bridge module |
| rig-core-2026-09-29-step-32-the-panels-side-areas-move-to-rigcore-panel | measurement | rigcore/panel has settings.py, providers.py, notices.py, mcp_demos.py, dash_rooms.py, dash_tables.py but no hostgit.py; review-server still holds git helpers (:76-257) |
| rig-core-2026-09-29-step-33-the-panels-core-areas-move-and-review-server-becomes-an-entry-point | measurement | devtools-stacks/host-scripts/review-server is still 3182 lines with 67 top-level defs |
| rig-core-2026-09-29-step-34-host-scripts-share-helpers-through-rigcore | measurement | no rig_notify / panel_token / parse_iso_z in rigcore/common (only canvas_session_key at config.py:188) |
| rig-core-2026-09-30-user-facing-text-is-hardcoded-ukrainian | owner | rigcore/i18n has en.json and uk.json; hard-coded Ukrainian text still outside it (draft evidence goal-watch) |
| rig-core-2026-10-05-incident-history-leaves-the-code | independent-review | rig/ still holds 144 entries; no tier-1 test on long comment blocks found |
| rig-core-2026-10-07-every-flow-has-one-builder | measurement | steps 1-5 done (4a43fca8, 21c72db1, ede8175d per the draft); worker_brief is no longer in review-server (now rigcore/panel/brief.py), steps 7-8 not re-read |
| rig-core-2026-10-07-every-store-gets-one-entry-and-exit-point | measurement | rigcore/common/filestore.py and core/lib/filestore.py exist; the draft lists steps 10-11 (panel reads, strict guard) as open |
| rig-dispatch-2026-10-14-preflight-reports-hook-drift-and-dispatches-anyway | operator-audit | rigcore/panel/worktrees.py:221 still only warns on hooks.json drift |
| rig-docs-2026-09-24-setup-skills-and-verify-call-telegram-mandatory | claude-opus-5.5 | SETUP-NEW-RIG.md:44 still marks the Telegram bot "yes" (required) |
| rig-gate-2026-10-25-scratch-trees-are-left-on-disk | operator | 57 f2p- trees on VM 105 at filing; not re-counted |
| rig-host-2026-09-14-kontrl-npm-ci-arborist-loadvirtual-crash | measurement | app-host bug found 2026-09-14; kontrl lives on VM 105, not re-run here |
| rig-host-2026-09-22-the-worktree-gc-cannot-see-that-a-trees-task-is-already-done | measurement | sk-worktree gc report is host-only (/usr/local/bin); not re-read |
| rig-host-2026-09-24-a-rollback-from-pypi-drops-the-local-litellm-fixes | reading | rig-update --post-install exists (host-scripts/rig-update); draft filed from a 2026-10-25 dry run |
| rig-host-2026-09-27-devtools-keeps-12gb-of-images-nothing-runs | ? | host-scripts/stack-update.sh:87 prunes dangling images only |
| rig-host-2026-09-29-eight-scripts-hand-roll-the-same-utc-z-timestamp-parse | measurement | replace("Z", "+00:00") still in 6 host scripts (rig-update, rig-overseer, room-failures, oh-sandbox-reap, oh-conversation-monitor, shared-checkout-write-watch) |
| rig-host-2026-09-29-five-scripts-read-the-panel-token-file-by-hand | measurement | def panel_token still in review-server, rig-autodispatch and rig/panelauth.py |
| rig-host-2026-09-29-the-same-notify-wrapper-is-retyped-in-four-timers | measurement | def rig_notify still in host-scripts/model-watch-notify, sk-worktree-rooms, canvas-lane-follow |
| rig-host-2026-09-29-the-shared-python-modules-install-to-three-different-places | measurement | oh-provision installs infra_fault.py, rig_origin.py, room_keys.py, rigconf.py to different places (draft); not re-read |
| rig-host-2026-10-05-canvas-llm-profiles-waits-minutes-for-an-unreachable-gateway | ? | host-scripts/canvas-llm-profiles still exists; not re-read for the existing-profile skip |
| rig-host-2026-10-05-six-audits-become-one-outcome-record-and-one-report | independent-review | model-outcomes, room-failures and room-outcome-audit all still exist as separate tools |
| rig-host-2026-10-23-the-stale-node-modules-of-libs-foundation-are-vue-2-and-a-safe-one-off-cleanup | agent | operator doc change in docs/OPERATOR.md; one-off cleanup is by hand |
| rig-merge-2026-10-22-the-task-close-route-reads-an-attempt-merged-whose-work-never-landed | review | read-only count first; common/mergetruth.py exists |
| rig-merge-2026-10-25-a-reconcile-merge-the-rig-cannot-start-leaves-the-room-without-a-round | operator | edge cases of the 2026-10-25 reconcile change (b02640b1) that no live room has hit yet (draft); not re-read |
| rig-model-2026-09-15-a-fallback-tails-calls-count-is-our-own-health-check-not-real-traffic | owner-report | core/litellm/provider-state:231 spend_today() still has no master-key / llm-verify exclusion |
| rig-model-2026-09-15-declared-tool-support-past-openrouter | measurement | core/litellm/model-bootstrap:115 says tools_claimed is written by only 2 of 7 baskets; no declaration source for nim / opencode-go |
| rig-model-2026-09-15-the-coding-axis-is-the-thinnest-slice-of-the-quality-index | measurement | data coverage of quality-index.json (coding axis); not checkable from code, last count 258/544 |
| rig-model-2026-09-15-widening-the-pool-is-a-nightly-habit-not-an-answer-to-a-collapse | owner-request | core/litellm/modelplan/stability.py:49 widen_lane exists; no on-demand widening on a collapse |
| rig-model-2026-09-21-a-probe-asks-a-model-that-just-answered-a-real-request | owner-report | core/litellm/model-guard:665 live_traffic skips at lane level only; model-context-bench has no per-route served-ok skip |
| rig-model-2026-09-23-the-bench-cannot-measure-an-openrouter-free-route-by-its-own-name | measurement | core/lib/tool_probe.py:399 litellm_model_for resolves from the config; the bench-big split key is unverified |
| rig-model-2026-09-23-the-measured-agentic-scale-tops-out-under-the-floor-model-guard-sets | measurement | core/litellm/modelplan/scoring.py:60 measured_agentic still capped; floor min_quality 60 at devtools-stacks/litellm/providers.yaml:197 |
| rig-model-2026-09-23-the-plan-lane-answers-empty-and-a-room-finishes-having-edited-nothing | measurement | the draft itself re-measured 2026-10-13 "not reproducing" (longest empty run 2, was 81); the guard is still absent; candidate to reject once the owner agrees |
| rig-model-2026-09-23-three-probes-still-ask-ollama-on-the-gateways-loopback | measurement | localhost:11434 still hard-coded at core/litellm/model-probe:112, model-score:105, model-setup:98 |
| rig-model-2026-09-27-observation-and-test-log-compressors-have-no-lane-to-run-on | measurement | proposal only; no helper lane in core/litellm/modelplan |
| rig-model-2026-09-29-master-key-is-retyped-seven-times-and-disagrees-with-itself | measurement | def master_key still copied in core/litellm/model-prune:73, model-repair:137, litellm-reload:418, model-autoroute:115, llm-verify:17, core/lib/tool_probe.py:258 and devtools-stacks/litellm/rig-api:195 |
| rig-model-2026-10-04-do-small-models-finish-a-concrete-stage | owner | pure measurement task; no result file in docs/research |
| rig-model-2026-10-04-provider-map-s06-body-quirks-are-settings | ? | core/litellm/strip_thinking.py:237,248,286 still hold REASONING_PREAMBLE_FAMILIES, CACHE_KEY_PROVIDERS, EMPTY_TURN_PROVIDERS tuples |
| rig-model-2026-10-04-provider-map-s07-cli-endpoints-from-the-registry | ? | core/litellm/model-probe:106-112 ENDPOINTS still typed by hand (registry fills the rest) |
| rig-model-2026-10-04-provider-map-s08-signin-and-copilot-in-the-adapter | ? | SIGNIN_AUTH_PROVIDER still copied at core/litellm/provider-apply:73 and provider-state:494 |
| rig-model-2026-10-04-the-planner-reads-the-deployments-that-refuse-the-signature-placeholder | claude | placeholder_rejected is read only by core/litellm/strip_thinking.py and gateway_store.py, nothing in modelplan/ |
| rig-model-2026-10-05-one-policy-loop-on-the-routers-own-features | independent-review | about 40 h; no model-policy script in the tree; split before taking |
| rig-model-2026-10-05-read-the-account-kind-where-a-provider-states-it | ? | account kinds are learned only from refusals (core/litellm/quota_state.py) |
| rig-model-2026-10-06-providers-state-carries-when-a-mark-was-made-and-that-discovery-came-back-empty | ? | no marked_at / last_error_at in core/litellm/provider-state or provider-discover |
| rig-model-2026-10-14-three-planner-tests-are-red-on-the-installed-line | operator-audit | docs/research/2026-10-27-test-suite-health.md:146 fixed the stale count in test_model_repair_asks_the_planner; tests/test_litellm_reload_names_the_rows_it_restarts_for.py:37 still reads time.strftime (date-dependent) |
| rig-model-2026-10-19-a-declared-model-capacity-follows-the-model-name-to-every-provider | measurement | devtools-stacks/litellm/providers.yaml:285-293 model_capacity entries still bare; unscoped_deny_spread (core/litellm/modelplan/limits.py:431) covers denies only |
| rig-model-2026-10-19-a-goal-record-says-nothing-about-commits | ? | commits_ahead exists (rigcore/dispatcher/branches.py:29) but goal records do not carry it |
| rig-model-2026-10-19-a-lifted-capability-deny-is-never-promoted-to-a-head | ? | no promotion path from agent_unfit to head found in core/litellm/model-daily-cap; not re-read in depth |
| rig-model-2026-10-19-a-money-ceiling-holds-what-costs-money-and-holds-at-once | measurement | item 1 present (paid_only in core/litellm/quota_gate.py:18-19, modelplan/quota.py:241); items 2 (response_cost accounting) and 3 (last-chance cap) absent |
| rig-model-2026-10-19-every-change-of-a-rooms-served-model-is-a-room-event | measurement | model_switches exists in rigcore/common/attempts.py but no kind "served" stamp from a spend-log pass |
| rig-notify-2026-10-20-a-host-notice-rings-at-every-severity-and-only-the-bridge-has-a-rule-table | operator | devtools-stacks/litellm/rig-notify exists; the per-sender severity rule table is not in the tree |
| rig-ops-2026-10-26-room-tool-takes-a-review-packet-file-for-the-worktree | ? | rig/mcp/rig_ops.py room() still picks the first entry of the room's .worktrees/<cid>/ directory |
| rig-panel-2026-09-24-an-agents-outbox-reaches-only-a-telegram-topic | claude-opus-5.5 | "outbox" has no reference in rigcore/panel or devtools-stacks/review-panel (only telegram/media.py, loop.py, dispatch.py) |
| rig-panel-2026-09-24-owner-permissions-only-a-chat-command-can-grant | claude-opus-5.5 | dbreset appears only in rigcore/telegram/commands.py and common/config.py, no panel route |
| rig-panel-2026-09-29-small-polish-favicon-and-mixed-language-labels | measurement | no favicon reference anywhere under devtools-stacks |
| rig-panel-2026-10-03-the-panel-shows-which-model-serves-each-lane | measurement | devtools-stacks/review-panel/pages/dash.html:916 shows row.served in the lanes table; the share, 7-day figure and degraded badge are absent |
| rig-panel-2026-10-04-a-room-question-without-a-telegram-topic-has-no-inbox-card | follow-up | rigcore/panel/inbox.py:109-113 reads ask_open from per-topic bindings only |
| rig-panel-2026-10-04-dash-main-says-what-is-burning-first | claude-opus-5.5 | panel redesign follow-up; devtools-stacks/review-panel/pages/dash.html still carries the long tabs |
| rig-panel-2026-10-04-live-review-3-leftovers | ? | docs/research/panel-redesign-2026-10-04/live-review-3.md exists; leftovers not re-checked |
| rig-panel-2026-10-04-one-vocabulary-and-a-phone-nav-that-shows-it-scrolls | claude-opus-5.5 | panel dictionaries not re-read for the word 'смуга'/'доріжка' split |
| rig-panel-2026-10-04-projects-follow-ups-dash-hand-over-and-what-projects-left-out | claude-opus-5.5 | dash.html still has its own Tasks block (grep Задачі not re-run) |
| rig-panel-2026-10-04-provider-map-s09-adapter-visible-in-the-panel | ? | rigcore/gateway.py guesses paid from the prefix (draft); adapter table not visible on /providers |
| rig-panel-2026-10-04-room-rows-carry-this-runs-steps-and-the-last-action | follow-up | rigcore/panel/now.py:250-253 reads run_steps "when the room row carries it"; dash_rooms.py does not set it |
| rig-panel-2026-10-04-settings-s04-review-and-merge-knobs-leave-the-env | ? | no fix-rounds / auto-merge pace / arbiter keys in rigcore/panel/settings.py; bridge env constants remain |
| rig-panel-2026-10-04-settings-s06-the-owner-pauses-a-provider-and-bans-a-model | ? | no deny_model / allow_model / pause action in core/litellm/provider-apply or the panel |
| rig-panel-2026-10-04-settings-s07-one-switch-silences-telegram | ? | rigcore/notify.py:38-41 telegram_off() still reads the token, TELEGRAM_OFF and the flag file |
| rig-panel-2026-10-04-settings-s08-room-language-reaches-the-bridge | ? | no rooms.language key anywhere under devtools-stacks |
| rig-panel-2026-10-04-settings-s09-dead-and-duplicate-knobs-removed | ? | rigcore/panel/settings.py:232-233 still documents the filter and refresh keys |
| rig-panel-2026-10-04-settings-s10-the-page-is-grouped-by-what-the-owner-decides | ? | devtools-stacks/review-panel/pages/settings.html:86-97 groups are still Work / Appearance / Messenger / Rig, not the owner-decision groups |
| rig-panel-2026-10-04-the-decision-row-names-no-stage | ? | rigcore/panel/decisions.py exists; stage not recorded between .decision.json and .decision.result (draft evidence) |
| rig-panel-2026-10-04-the-task-page-cannot-show-lead-spend-and-review-server-keeps-the-old-lists-reasons | claude-opus-5.5 | devtools-stacks/host-scripts/review-server:658-697 still defines working_reason() and reason_of() |
| rig-panel-2026-10-19-a-new-project-is-not-ready-for-rooms-until-three-more-things-are-done | owner | rigcore/panel/projectnew.py:29 NOT_DONE still lists hooks, suite, stack, automation |
| rig-panel-2026-10-19-the-mcp-hold-tools-cannot-pause-without-an-end | owner | rig/mcp/rig_ops.py has no indefinite parameter |
| rig-panel-2026-10-21-a-new-device-sign-in-and-a-run-of-wrong-passwords-are-visible-to-the-owner | agent | rigcore/panel/auth.py:187 issues a device token; no notice on a new device or throttle step |
| rig-panel-2026-10-22-close-task-on-verdict-runs-git-on-every-dash-render-for-mergedgit-rooms | review | measure-first task; devtools-stacks/rig-core/rigcore/panel/taskwrite.py close_task_on_verdict reads mergetruth |
| rig-panel-2026-10-23-a-task-filed-by-an-agent-says-so | review | rigcore/panel/taskwrite.py:148 still writes generated_by owner by default |
| rig-panel-2026-10-25-sites-reach-the-gateway-through-a-panel-proxy | owner | no /api/ai/v1 route in rigcore; owner said "IDE key now, proxy later" |
| rig-records-2026-10-13-readers-of-merged-move-to-the-git-truth | ? | common/mergetruth.py merged_in_git exists; the readers listed in the draft not all moved |
| rig-repo-2026-09-27-three-projects-have-no-gitattributes-line-ending-policy | measurement | core/.gitattributes and .gitattributes exist; components/pie-js has no .gitattributes (checked on the Domains tree) |
| rig-repo-2026-09-29-rig-ops-defines-the-same-shell-wrapper-eight-times | measurement | rig/mcp/rig_ops.py still has 8 def sh( closures |
| rig-repo-2026-09-29-the-task-backlogs-own-severity-field-has-drifted | measurement | docs/TASKS/proposed severities today: minor 99, moderate 40, major 25, low 13, important 9, normal 4, high 2, medium 2 |
| rig-repo-2026-10-14-stale-skill-copies-get-edited-instead-of-the-template | operator-audit | devtools-stacks/oh-skills/01-workspace.md.tmpl is the source of the live skill; the extra copies the draft names not re-listed |
| rig-review-2026-10-04-merge-why-says-review-asked-for-changes-when-no-fix-ever-ran | rig-triage | rigcore/merge/policy.py:471 still prints "рев'ю просило правки (кіл: N)" without the fix-round facts |
| rig-review-2026-10-22-a-cheap-per-file-pass-finds-the-improvements-so-the-agent-reviewer-keeps-its-calls-for-blocking-questions | operator | build-only-if-measured (draft); the measurement of kept improvements over 14 days not made |
| rig-review-2026-10-22-a-retired-reviewer-leaves-no-account-of-its-steps | measurement | retire_reviewer drops the conversation and goal record; no review_account line found |
| rig-review-2026-10-22-improvement-tasks-may-fill-an-empty-queue | operator | rigcore/review/improvements.py writes improvement tasks to proposed/; no per-project setting to dispatch them found |
| rig-review-2026-10-26-a-static-second-read-that-never-lands-is-retried-every-five-minutes | agent | measure-first (draft); the static review log lines for 1e09d3a4 and aa54c740 not re-read |
| rig-room-2026-10-19-a-tree-refusal-loses-its-reason-behind-a-long-path | agent | the RIG_TREE:refused branch the draft names was not found by grep in rigcore/git.py (only unrelated [:200] cuts at :978,:1030); needs a re-read before promoting |
| rig-room-2026-11-01-repeat-reads-are-a-quarter-of-all-room-actions | ? | research-first (draft); docs/research/2026-11-01-calls-per-merge.md section 7 holds the evidence |
| rig-settings-2026-10-22-the-knobs-f13-left-and-the-core-empty-value-rule | the | core/lib/env.py exists; empty-value rule and the test-cap check not re-read |
| rig-ship-2026-10-24-a-deleted-file-is-removed-from-its-hosts | agent | rig/rig-ship:906 DELETED_REFUSAL still refuses every deletion |
| rig-state-2026-10-22-the-error-readers-the-one-table-did-not-reach | the | scrub.fail_kind and infraend.infra_error are the one table; stall.py still carries its own markers (draft) |
| rig-state-2026-10-22-the-rest-of-the-task-file-readers-share-taskfile | ? | taskfile.place_of / depends_ids landed 2026-10-22; acceptance() and is_task_file readers not all moved (draft) |
| rig-state-2026-10-27-the-model-keeps-a-copy-of-work-pending | operator | rigcore/state/model.py _look_pending still copies records.work_pending (draft) |
| rig-tests-2026-10-19-a-no-stall-router-test-fails-on-a-half-second-margin | measurement | tests/test_gateway_no_stall_router.py:168 still asserts 1.5 < elapsed < 6 |
| rig-tests-2026-10-19-tier-3-takes-ten-minutes-on-one-worker | operator | measure -n 2 inside the 4.5G test cap; no result recorded |
| room-delegation-00-a-lane-has-a-seat-count | owner-request | only OH_MAX_CONCURRENT_RUNS in devtools-stacks/agent-canvas/compose.yaml (global, lane-blind) |
| room-delegation-03-the-reviewer-stays-a-separate-conversation | measurement | design decision that the reviewer stays separate; closes by a written decision, not by code |
