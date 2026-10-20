# rig/ scripts inventory, 2026-10-05

Slice 1, part B of `2026-10-05-structural-review.md`: delete the spent one-off scripts in `rig/`. Measured on origin/main 38f0ae4 (archive: «docs: an independent structural review of the rig's size, and the…»). The version history is the archive of everything deleted here (`git log --follow -- <path>`).

## Method

* Inventory: every tracked file under `rig/` (963 files, 166259 lines, including `rig/applied/`). Dates come from the commit log (added / last touched).
* Keep, by rule: reusable tools and assets (`rigcore-move*`, `run-tests`, `mcp/`, `skills/`, `notes/`, builders, panel assets, docs); anything touched since 2026-10-02; anything whose file name appears in `tests/`, in non-doc code, in `.claude/skills`, or in an open `docs/TASKS/proposed/` file (`docs/plans/` does not exist); and anything referenced by a kept `rig/` file.
* spent-a: the script was run unchanged, unable to write outside a temp tree, against COPIES of the origin/main mirror of its target (absolute host paths redirected into the temp tree, subprocess and network blocked; none of these scripts has an `--apply` flag, they write directly, which is why the sandbox was needed). It exited 0, wrote nothing, and printed its own "already installed / nothing to do" line. The mirror was then compared by md5 with the live file on the host (devtools 109, gateway 104, app host 105, read-only `md5sum`): equal for every target the script touched, so the mirror result stands for the live file.
* spent-b: same run, but the script refused with an anchor or "from" md5 that is not in the current mirror ("anchor missing", "matches 0 times", "matches neither the from nor the to md5", "not what this patch expects"), and the mirror equals live by md5. The anchor version no longer exists, so it can never apply again. Evaluated against origin/main; the split branch is made of the same files moved into modules, so it cannot contain an anchor that main lacks.
* spent-companion: a `.patch` input used only by a spent script.
* unsure: everything else. The reason is on each row. Nothing unsure is deleted.
* The harness was a throwaway in `.scratch/` (not committed). It ran only on the operator workstation against temp copies; no host file was written and no test was run there. Tier 1 ran in a 109 slot (see the commit message / report).

## Counts

| class | files | lines |
|---|---|---|
| spent-a | 180 | 27192 |
| spent-b | 108 | 16799 |
| spent-companion | 2 | 731 |
| keep | 166 | 61207 |
| unsure | 503 | 60260 |
| pending | 4 | 70 |
| total | 963 | 166259 |

Deleted: 290 files, 44722 lines. (`pending` = the `rig/applied/` READMEs, kept with the directory.)

## Per file

Columns: name (under `rig/`), added, last touched, lines, evidence or reason.

### spent-a (180)

| name | added | last | lines | evidence / reason |
|---|---|---|---|---|
| .a-closed-plan-is-not-a-question-yet.py | 2026-09-12 | 2026-09-12 | 221 | own check says installed on mirror==live: bridge.py |
| .a-closed-task-says-what-was-done-bridge.py | 2026-09-29 | 2026-09-29 | 89 | own check says installed on mirror==live: bridge.py |
| .a-closed-task-says-what-was-done-review-server.py | 2026-09-29 | 2026-09-29 | 95 | own check says installed on mirror==live: review-server |
| .a-crlf-only-tree-refuses-a-mergeable-project.py | 2026-09-27 | 2026-09-27 | 242 | own check says installed on mirror==live: bridge.py |
| .a-deferred-reload-cancels-itself.py | 2026-09-29 | 2026-09-29 | 173 | own check says installed on mirror==live: litellm-reload |
| .a-demo-named-app-hijacks-the-live-apps-nginx.py | 2026-09-29 | 2026-09-29 | 280 | own check says installed on mirror==live: sk-demo.py,sk-run |
| .a-fatal-mark-that-can-hear-the-lane-come-back.py | 2026-09-22 | 2026-09-22 | 171 | own check says installed on mirror==live: room-outcome-audit |
| .a-fim-only-model-headed-the-fast-chat-lane.py | 2026-09-27 | 2026-09-27 | 96 | own check says installed on mirror==live: model-plan |
| .a-gateway-restart-kills-the-rooms-it-was-serving-canvas-lane-follow.py | 2026-09-28 | 2026-09-28 | 193 | own check says installed on mirror==live: canvas-lane-follow |
| .a-gateway-restart-kills-the-rooms-it-was-serving-litellm-reload.py | 2026-09-28 | 2026-09-28 | 129 | own check says installed on mirror==live: litellm-reload |
| .a-gateway-restart-kills-the-rooms-it-was-serving-rig-autodispatch.py | 2026-09-28 | 2026-09-28 | 189 | own check says installed on mirror==live: rig-autodispatch |
| .a-held-room-is-not-a-plain-error.py | 2026-09-16 | 2026-09-16 | 252 | own check says installed on mirror==live: review-server |
| .a-lane-wait-outlives-its-own-hour.py | 2026-09-27 | 2026-09-27 | 129 | own check says installed on mirror==live: bridge.py |
| .a-missing-key-cannot-succeed-so-skip-the-call.py | 2026-09-28 | 2026-09-28 | 156 | own check says installed on mirror==live: canvas_ui_tool.py |
| .a-model-capacity-entry-may-be-a-mapping.py | 2026-09-29 | 2026-09-29 | 55 | own check says installed on mirror==live: model-usage-json |
| .a-pin-past-its-own-until-never-lifts.py | 2026-09-27 | 2026-09-27 | 146 | own check says installed on mirror==live: model-repair |
| .a-policy-comment-is-not-a-durable-record.py | 2026-09-13 | 2026-09-13 | 359 | own check says installed on mirror==live: litellm-snapshot,provider-apply |
| .a-project-without-a-test-suite-can-never-merge.py | 2026-09-27 | 2026-09-27 | 374 | own check says installed on mirror==live: bridge.py |
| .a-provider-basket-pause-with-no-probe-never-lifts.py | 2026-09-27 | 2026-09-27 | 114 | own check says installed on mirror==live: model-daily-cap |
| .a-reset-breaker-re-trips-on-the-same-rooms.py | 2026-09-29 | 2026-09-29 | 84 | own check says installed on mirror==live: rig-autodispatch |
| .a-resume-announced-before-its-own-result.py | 2026-09-15 | 2026-09-15 | 351 | own check says installed on mirror==live: room-outcome-audit |
| .a-reviewer-is-created-idle-and-never-runs.py | 2026-09-27 | 2026-09-27 | 212 | own check says installed on mirror==live: bridge.py |
| .a-room-can-write-into-the-live-project-tree.py | 2026-09-29 | 2026-09-29 | 69 | own check says installed on mirror==live: hooks-dispatch.py |
| .a-room-cut-off-mid-call-stays-running.py | 2026-09-21 | 2026-09-21 | 117 | own check says installed on mirror==live: bridge.py |
| .a-room-read-too-early-is-read-again.py | 2026-09-26 | 2026-09-26 | 71 | own check says installed on mirror==live: bridge.py |
| .a-room-speaks-with-its-own-voice-audit.py | 2026-09-13 | 2026-09-13 | 176 | own check says installed on mirror==live: room-outcome-audit |
| .a-room-speaks-with-its-own-voice-carry.py | 2026-09-13 | 2026-09-13 | 85 | own check says installed on mirror==live: stacks-backup |
| .a-room-speaks-with-its-own-voice-dispatch.py | 2026-09-13 | 2026-09-13 | 359 | own check says installed on mirror==live: review-server |
| .a-room-speaks-with-its-own-voice-keep.py | 2026-09-13 | 2026-09-13 | 229 | own check says installed on mirror==live: room_keys.py |
| .a-room-speaks-with-its-own-voice-panel.py | 2026-09-13 | 2026-09-13 | 312 | own check says installed on mirror==live: review-server |
| .a-room-speaks-with-its-own-voice-tier.py | 2026-09-13 | 2026-09-13 | 103 | own check says installed on mirror==live: review-server |
| .a-room-that-runs-out-of-steps-can-be-given-more.py | 2026-09-27 | 2026-09-27 | 508 | own check says installed on mirror==live: review-server |
| .a-running-room-is-alive-whatever-the-audit-concluded.py | 2026-09-22 | 2026-09-22 | 105 | own check says installed on mirror==live: review-server |
| .a-running-rooms-uncommitted-edits-escape-the-overlap-guard-autodispatch.py | 2026-09-27 | 2026-09-27 | 161 | own check says installed on mirror==live: rig-autodispatch |
| .a-running-rooms-uncommitted-edits-escape-the-overlap-guard-server.py | 2026-09-27 | 2026-09-27 | 151 | own check says installed on mirror==live: review-server |
| .a-stale-pause-releases-its-project.py | 2026-09-27 | 2026-09-27 | 84 | own check says installed on mirror==live: rig-autodispatch |
| .a-tasks-branch-carries-its-work.py | 2026-09-27 | 2026-09-27 | 73 | own check says installed on mirror==live: review-server |
| .backup-review.py | 2026-09-10 | 2026-09-10 | 33 | own check says installed on mirror==live: stacks-backup |
| .bench-asks-probe.py | 2026-09-10 | 2026-09-10 | 84 | own check says installed on mirror==live: model-context-bench,model-probe |
| .canvas-watch-never-restarts-under-running-rooms.py | 2026-09-30 | 2026-09-30 | 44 | own check says installed on mirror==live: canvas-watch |
| .changed-files-gate-sk-validate.py | 2026-09-29 | 2026-09-29 | 231 | own check says installed on mirror==live: sk-validate.py |
| .clearing-the-mark-must-also-clear-it-by-task-name.py | 2026-09-22 | 2026-09-22 | 141 | own check says installed on mirror==live: review-server |
| .copilot-signin-needs-the-litellm-venvs-interpreter.py | 2026-09-14 | 2026-09-14 | 51 | own check says installed on mirror==live: copilot-signin |
| .every-room-is-supervised.py | 2026-09-26 | 2026-09-26 | 379 | own check says installed on mirror==live: bridge.py |
| .fallbacks-dangles-and-duplicates.py | 2026-09-15 | 2026-09-15 | 241 | own check says installed on mirror==live: model-plan |
| .fb-suffix.py | 2026-09-10 | 2026-09-10 | 35 | own check says installed on mirror==live: canvas-lane-follow |
| .gateway-automation-was-flapping-dailycap.py | 2026-09-15 | 2026-09-15 | 82 | own check says installed on mirror==live: model-daily-cap |
| .gateway-automation-was-flapping-unpin.py | 2026-09-13 | 2026-09-13 | 75 | own check says installed on mirror==live: litellm-unpin |
| .gateway-automation-was-flapping-watch.py | 2026-09-13 | 2026-09-13 | 73 | own check says installed on mirror==live: model-watch |
| .guards-speak.py | 2026-09-10 | 2026-09-10 | 104 | own check says installed on mirror==live: model-daily-cap,model-guard,model-refusals,model-repair |
| .insufficient-balance-is-the-wrong-door-probe.py | 2026-09-13 | 2026-09-13 | 137 | own check says installed on mirror==live: provider-state |
| .language-drift-mid-task.py | 2026-09-13 | 2026-09-13 | 98 | own check says installed on mirror==live: oh-suffix-patch.py,review-server |
| .last-chance-covers-the-priced-band-only-gateway.py | 2026-09-30 | 2026-09-30 | 266 | own check says installed on mirror==live: last_chance.py |
| .llm-verify-asks-about-the-plan-lane.py | 2026-09-15 | 2026-09-15 | 80 | own check says installed on mirror==live: llm-verify |
| .model-info-decrypts-the-key-too.py | 2026-09-22 | 2026-09-22 | 164 | own check says installed on mirror==live: canvas_ui_tool.py |
| .motd-eats-the-live-traffic.py | 2026-09-15 | 2026-09-15 | 102 | own check says installed on mirror==live: model-guard,model-repair |
| .nemotrons-plain-text-reasoning-preamble-leaks-past-strip-thinking.py | 2026-09-27 | 2026-09-27 | 75 | own check says installed on mirror==live: strip_thinking.py |
| .one-store-for-the-tool-verdict-bench.py | 2026-09-15 | 2026-09-15 | 129 | own check says installed on mirror==live: model-context-bench |
| .one-store-for-the-tool-verdict-guard.py | 2026-09-15 | 2026-09-15 | 214 | own check says installed on mirror==live: model-guard |
| .one-store-for-the-tool-verdict-module.py | 2026-09-15 | 2026-09-15 | 161 | own check says installed on mirror==live: tool_probe.py |
| .overlap-detector-not-a-lock.py | 2026-09-14 | 2026-09-14 | 205 | own check says installed on mirror==live: goal-watch.py |
| .panel-rooms-gate.py | 2026-09-13 | 2026-09-13 | 200 | own check says installed on mirror==live: review-server |
| .php-demo-image.py | 2026-09-10 | 2026-09-10 | 38 | own check says installed on mirror==live: sk-run |
| .plan-check.py | 2026-09-10 | 2026-09-10 | 54 | own check says installed on mirror==live: model-plan |
| .plan-paid-five-hundred-dailycap.py | 2026-09-12 | 2026-09-12 | 138 | own check says installed on mirror==live: model-daily-cap |
| .plan-refuses-a-key-nobody-has.py | 2026-09-15 | 2026-09-15 | 313 | own check says installed on mirror==live: model-plan |
| .planner-adjacency-keeps-unfit-below-fit.py | 2026-09-15 | 2026-09-15 | 177 | own check says installed on mirror==live: model-plan |
| .planner-batch-one.py | 2026-09-10 | 2026-09-10 | 159 | own check says installed on mirror==live: model-plan |
| .probe-io.py | 2026-09-10 | 2026-09-10 | 35 | own check says installed on mirror==live: model-probe |
| .provider-limits-model-plan.py | 2026-09-24 | 2026-09-24 | 388 | own check says installed on mirror==live: model-plan |
| .provider-remove.py | 2026-09-10 | 2026-09-10 | 160 | own check says installed on mirror==live: provider-apply |
| .refused-dispatch-names-its-holder.py | 2026-09-14 | 2026-09-14 | 107 | own check says installed on mirror==live: review-server |
| .release-worktree-repairs-a-link-that-does-not-point-back.py | 2026-09-28 | 2026-09-28 | 55 | own check says installed on mirror==live: review-server |
| .release-worktree-speaks-c-locale.py | 2026-09-27 | 2026-09-27 | 44 | own check says installed on mirror==live: review-server |
| .repair-asks-only-a-quiet-lane.py | 2026-09-15 | 2026-09-15 | 203 | own check says installed on mirror==live: model-repair |
| .requests-by-purpose.py | 2026-09-15 | 2026-09-15 | 175 | own check says installed on mirror==live: model-health |
| .rig-apphost-2026-09-28-e2e-in-a-worktree-hits-an-empty-database-skrun.py | 2026-09-28 | 2026-09-28 | 151 | own check says installed on mirror==live: sk-run |
| .rig-autodispatch-2026-09-27-timer-3min.py | 2026-09-27 | 2026-09-27 | 97 | own check says installed on mirror==live: rig-autodispatch.timer |
| .rig-bridge-2026-09-28-owner-uncommitted-work-no-longer-blocks-merges.py | 2026-09-28 | 2026-09-28 | 108 | own check says installed on mirror==live: bridge.py |
| .rig-host-2026-09-29-the-notice-feed-repeats-itself-audit.py | 2026-09-29 | 2026-09-29 | 230 | own check says installed on mirror==live: room-outcome-audit |
| .rig-host-2026-09-29-the-notice-feed-repeats-itself-autodispatch.py | 2026-09-29 | 2026-09-29 | 108 | own check says installed on mirror==live: rig-autodispatch |
| .rig-host-2026-09-29-the-notice-feed-repeats-itself-notify.py | 2026-09-29 | 2026-09-29 | 238 | own check says installed on mirror==live: rig-notify |
| .rig-overseer-escape-markdown.py | 2026-09-21 | 2026-09-21 | 137 | own check says installed on mirror==live: rig-overseer |
| .rig-panel-2026-09-28-the-dashboard-shows-throughput.py | 2026-09-28 | 2026-09-28 | 84 | own check says installed on mirror==live: review-server |
| .rig-panel-2026-09-29-dash-css-notices-separation.py | 2026-09-29 | 2026-09-29 | 66 | own check says installed on mirror==live: dash.css |
| .rig-panel-2026-09-29-mobile-nav-disappears-on-the-review-page.py | 2026-09-29 | 2026-09-29 | 75 | own check says installed on mirror==live: panel.css |
| .rig-panel-confirm.py | 2026-09-27 | 2026-09-27 | 122 | own check says installed on mirror==live: bridge.py |
| .rig-run-copilot-login-maps-to-start-not-login.py | 2026-09-14 | 2026-09-14 | 58 | own check says installed on mirror==live: rig-run |
| .security-batch.py | 2026-09-10 | 2026-09-10 | 155 | own check says installed on mirror==live: model-refusals,provider-apply |
| .sk-worktree-gc-dry-run-is-read-only.py | 2026-09-30 | 2026-09-30 | 45 | own check says installed on mirror==live: sk-worktree |
| .sk-worktree-gc-glob-stacks.py | 2026-09-23 | 2026-09-23 | 80 | own check says installed on mirror==live: sk-worktree |
| .stacks-backup-carries-what-it-missed.py | 2026-09-13 | 2026-09-13 | 88 | own check says installed on mirror==live: stacks-backup |
| .subscription-routes-leave-with-the-purse.py | 2026-09-23 | 2026-09-23 | 235 | own check says installed on mirror==live: model-plan |
| .the-backup-refuses-key-material.py | 2026-09-10 | 2026-09-10 | 67 | own check says installed on mirror==live: stacks-backup |
| .the-budget-gate-refuses-per-lane.py | 2026-09-22 | 2026-09-22 | 440 | own check says installed on mirror==live: rig-autodispatch |
| .the-config-is-rewritten-under-a-reader.py | 2026-09-22 | 2026-09-22 | 187 | own check says installed on mirror==live: litellm-unpin,model-guard,model-prune,model-watch |
| .the-gateway-leaks-memory-and-a-deferred-reload-never-fires-memmax.py | 2026-09-29 | 2026-09-29 | 82 | own check says installed on mirror==live: 92-memory-max.conf |
| .the-guard-counts-what-is-in-flight.py | 2026-09-22 | 2026-09-22 | 245 | own check says installed on mirror==live: litellm-reload |
| .the-missing-lane-bypass-never-fired.py | 2026-09-22 | 2026-09-22 | 159 | own check says installed on mirror==live: litellm-reload |
| .the-nightly-bench-is-counted-by-the-wrong-stamp.py | 2026-09-15 | 2026-09-15 | 159 | own check says installed on mirror==live: rig-overseer |
| .the-panel-hands-its-settings-to-the-bridge.py | 2026-09-24 | 2026-09-24 | 97 | own check says installed on mirror==live: review-server |
| .the-panel-shows-every-notice.py | 2026-09-24 | 2026-09-24 | 486 | own check says installed on mirror==live: review-server |
| .the-planner-heads-room-lanes-with-weak-or-unrated-models.py | 2026-10-01 | 2026-10-01 | 508 | own check says installed on mirror==live: model-plan |
| .the-planner-reads-a-heads-latency-tail.py | 2026-09-26 | 2026-09-26 | 477 | own check says installed on mirror==live: model-plan,model-reliability |
| .the-quality-index-has-no-artificial-analysis-scores.py | 2026-10-01 | 2026-10-01 | 514 | own check says installed on mirror==live: quality-index-build,rating_match.py |
| .the-room-half-of-the-panel-is-gated.py | 2026-09-14 | 2026-09-14 | 561 | own check says installed on mirror==live: panel.js,review-server |
| .the-settings-page-drops-the-providers-pointer.py | 2026-09-24 | 2026-09-24 | 55 | own check says installed on mirror==live: review-server |
| .tools-ok-through-the-proxy-bench.py | 2026-09-10 | 2026-09-10 | 231 | own check says installed on mirror==live: model-context-bench |
| .tools-ok-through-the-proxy-guard.py | 2026-09-10 | 2026-09-10 | 128 | own check says installed on mirror==live: model-guard |
| .tools-ok-through-the-proxy-plan.py | 2026-09-10 | 2026-09-10 | 104 | own check says installed on mirror==live: model-plan |
| .two-more-wordings-for-a-lane-that-cannot-answer.py | 2026-09-22 | 2026-09-22 | 128 | own check says installed on mirror==live: bridge.py |
| .unroute-keeps-the-aliases.py | 2026-09-15 | 2026-09-15 | 118 | own check says installed on mirror==live: provider-apply |
| .verify-remedies-and-contract.py | 2026-09-10 | 2026-09-10 | 113 | own check says installed on mirror==live: model-daily-cap |
| .work-loop-starts-before-the-topic-prune.py | 2026-09-28 | 2026-09-28 | 51 | own check says installed on mirror==live: bridge.py |
| .workstation-key-lane.py | 2026-09-10 | 2026-09-10 | 38 | own check says installed on mirror==live: workstation-key |
| .worktree-removal-gets-ten-minutes.py | 2026-09-28 | 2026-09-28 | 30 | own check says installed on mirror==live: review-server |
| a-project-declares-that-it-wants-to-be-deployed-shapes.py | 2026-09-22 | 2026-09-22 | 303 | own check says installed on mirror==live: oh-apply-config,project-shapes |
| a-room-writes-into-the-shared-checkout.py | 2026-09-21 | 2026-09-21 | 63 | own check says installed on mirror==live: hooks-dispatch.py |
| a-stray-directory-no-longer-shadows-a-library-skrun.py | 2026-09-22 | 2026-09-22 | 204 | own check says installed on mirror==live: sk-run |
| applied/2026-09/.a-dead-room-does-not-hold-a-task.py | 2026-09-10 | 2026-09-29 | 113 | own check says installed on mirror==live: review-server |
| applied/2026-09/.a-lane-is-never-one-deployment.py | 2026-09-10 | 2026-09-29 | 66 | own check says installed on mirror==live: model-plan |
| applied/2026-09/.allowances.py | 2026-09-10 | 2026-09-29 | 109 | own check says installed on mirror==live: model-usage-json |
| applied/2026-09/.atomic-config-install.py | 2026-09-10 | 2026-09-29 | 81 | own check says installed on mirror==live: model-plan |
| applied/2026-09/.basket-match-any.py | 2026-09-10 | 2026-09-29 | 78 | own check says installed on mirror==live: model-plan |
| applied/2026-09/.callback-ack.py | 2026-09-10 | 2026-09-29 | 57 | own check says installed on mirror==live: bridge.py |
| applied/2026-09/.caps-by-allowance.py | 2026-09-10 | 2026-09-29 | 75 | own check says installed on mirror==live: provider-apply |
| applied/2026-09/.chain-diversity.py | 2026-09-10 | 2026-09-29 | 121 | own check says installed on mirror==live: model-plan |
| applied/2026-09/.check-names-the-provider.py | 2026-09-10 | 2026-09-29 | 42 | own check says installed on mirror==live: model-plan |
| applied/2026-09/.discover-without-a-key.py | 2026-09-10 | 2026-09-29 | 89 | own check says installed on mirror==live: provider-discover |
| applied/2026-09/.discovery-reads-markers.py | 2026-09-10 | 2026-09-29 | 196 | own check says installed on mirror==live: provider-discover |
| applied/2026-09/.discovery-writes-free.py | 2026-09-10 | 2026-09-29 | 81 | own check says installed on mirror==live: provider-discover |
| applied/2026-09/.enable-reads-the-file.py | 2026-09-10 | 2026-09-29 | 148 | own check says installed on mirror==live: provider-apply |
| applied/2026-09/.every-link-has-a-tail.py | 2026-09-10 | 2026-09-29 | 53 | own check says installed on mirror==live: model-plan |
| applied/2026-09/.gateway-automation-was-flapping-autoroute.py | 2026-09-13 | 2026-09-29 | 169 | own check says installed on mirror==live: model-autoroute |
| applied/2026-09/.gateway-automation-was-flapping-repair.py | 2026-09-15 | 2026-09-29 | 224 | own check says installed on mirror==live: model-repair |
| applied/2026-09/.guards-batch-two.py | 2026-09-10 | 2026-09-29 | 202 | own check says installed on mirror==live: model-guard,model-plan,model-refusals |
| applied/2026-09/.health-attribute-by-host.py | 2026-09-10 | 2026-09-29 | 86 | own check says installed on mirror==live: model-health |
| applied/2026-09/.health-notify.py | 2026-09-15 | 2026-09-29 | 140 | own check says installed on mirror==live: model-health |
| applied/2026-09/.key-out-of-llm-verify.py | 2026-09-10 | 2026-09-29 | 57 | own check says installed on mirror==live: llm-verify |
| applied/2026-09/.limits-generic.py | 2026-09-10 | 2026-09-29 | 137 | own check says installed on mirror==live: model-usage-json |
| applied/2026-09/.one-store-for-the-tool-verdict-plan.py | 2026-09-15 | 2026-09-29 | 89 | own check says installed on mirror==live: model-plan |
| applied/2026-09/.outbox-fix.py | 2026-09-10 | 2026-09-29 | 63 | own check says installed on mirror==live: bridge.py |
| applied/2026-09/.pause-in-utc.py | 2026-09-10 | 2026-09-29 | 75 | own check says installed on mirror==live: model-plan,policy-drift |
| applied/2026-09/.pin-by-model-id.py | 2026-09-10 | 2026-09-29 | 42 | own check says installed on mirror==live: model-plan |
| applied/2026-09/.plan-drops-failing-providers.py | 2026-09-10 | 2026-09-29 | 81 | own check says installed on mirror==live: model-plan |
| applied/2026-09/.plan-reads-health.py | 2026-09-10 | 2026-09-29 | 111 | own check says installed on mirror==live: model-plan |
| applied/2026-09/.plan-reads-probe-verdicts.py | 2026-09-10 | 2026-09-29 | 101 | own check says installed on mirror==live: model-plan |
| applied/2026-09/.plan-respects-unfit.py | 2026-09-10 | 2026-09-29 | 94 | own check says installed on mirror==live: model-plan |
| applied/2026-09/.probe-at-work-size.py | 2026-09-10 | 2026-09-29 | 57 | own check says installed on mirror==live: model-guard |
| applied/2026-09/.probe-from-registry.py | 2026-09-10 | 2026-09-29 | 85 | own check says installed on mirror==live: model-probe |
| applied/2026-09/.provenance-and-check.py | 2026-09-10 | 2026-09-29 | 117 | own check says installed on mirror==live: model-plan,provider-apply |
| applied/2026-09/.provider-audit-asks-the-installed-litellm.py | 2026-09-14 | 2026-09-29 | 199 | own check says installed on mirror==live: provider-audit |
| applied/2026-09/.provider-save-now.py | 2026-09-10 | 2026-09-29 | 160 | own check says installed on mirror==live: provider-apply |
| applied/2026-09/.read-the-branch-not-the-tag.py | 2026-09-10 | 2026-09-29 | 87 | own check says installed on mirror==live: review-server |
| applied/2026-09/.refresh-runs-discovery.py | 2026-09-10 | 2026-09-29 | 34 | own check says installed on mirror==live: model-refresh |
| applied/2026-09/.refusal-storm-rule.py | 2026-09-10 | 2026-09-29 | 192 | own check says installed on mirror==live: model-daily-cap |
| applied/2026-09/.remove-really-removes.py | 2026-09-10 | 2026-09-29 | 151 | own check says installed on mirror==live: policy-drift,provider-apply |
| applied/2026-09/.rig-canvas-71-origin-current.py | 2026-09-14 | 2026-09-29 | 127 | own check says installed on mirror==live: review-server |
| applied/2026-09/.routes-purposes-and-demos-staleness.py | 2026-09-15 | 2026-09-29 | 200 | own check says installed on mirror==live: review-server |
| applied/2026-09/.say-why-a-worktree-cannot-exist.py | 2026-09-10 | 2026-09-29 | 77 | own check says installed on mirror==live: review-server |
| applied/2026-09/.size-fault-is-not-a-window.py | 2026-09-10 | 2026-09-29 | 92 | own check says installed on mirror==live: model-health |
| applied/2026-09/.skrun-demo-port.py | 2026-09-10 | 2026-09-29 | 56 | own check says installed on mirror==live: sk-run |
| applied/2026-09/.ssr-restart-after-build.py | 2026-09-10 | 2026-09-29 | 53 | own check says installed on mirror==live: sk-run |
| applied/2026-09/.stale-pin-alias.py | 2026-09-10 | 2026-09-29 | 78 | own check says installed on mirror==live: model-plan |
| applied/2026-09/.standby-after-the-filters.py | 2026-09-10 | 2026-09-29 | 98 | own check says installed on mirror==live: model-plan |
| applied/2026-09/.state-attributes-by-config.py | 2026-09-10 | 2026-09-29 | 113 | own check says installed on mirror==live: provider-state |
| applied/2026-09/.state-local-probe.py | 2026-09-10 | 2026-09-29 | 84 | own check says installed on mirror==live: provider-state |
| applied/2026-09/.unfit-hold.py | 2026-09-10 | 2026-09-29 | 108 | own check says installed on mirror==live: canvas-lane-follow,model-guard |
| applied/2026-09/.usage-and-tiny-fix.py | 2026-09-10 | 2026-09-29 | 127 | own check says installed on mirror==live: model-health,model-plan |
| applied/2026-09/.verdict-card-buttons-explain-nothing.py | 2026-09-13 | 2026-09-29 | 94 | own check says installed on mirror==live: bridge.py |
| autoroute-refuses-an-unreadable-registry.py | 2026-09-13 | 2026-09-13 | 241 | own check says installed on mirror==live: model-autoroute,model-refresh |
| bridge-allowed-users-live.py | 2026-09-13 | 2026-09-13 | 151 | own check says installed on mirror==live: bridge.py |
| bridge-check-now.py | 2026-09-13 | 2026-09-13 | 197 | own check says installed on mirror==live: bridge.py |
| bridge-refresh-state-merges.py | 2026-09-13 | 2026-09-13 | 227 | own check says installed on mirror==live: bridge.py |
| bridge-user-auth.py | 2026-09-13 | 2026-09-13 | 210 | own check says installed on mirror==live: bridge.py |
| serverkit-says-which-apps-it-serves-panel.py | 2026-09-22 | 2026-09-22 | 225 | own check says installed on mirror==live: review-server |
| serverkit-says-which-apps-it-serves-shapes.py | 2026-09-22 | 2026-09-22 | 271 | own check says installed on mirror==live: project-shapes |
| skills-lint-a-path-rule-dies-at-the-first-condensation.py | 2026-09-13 | 2026-09-13 | 125 | own check says installed on mirror==live: oh-skills-lint |
| the-paid-switch-is-jammed-by-its-own-comment.py | 2026-09-22 | 2026-09-22 | 183 | own check says installed on mirror==live: opencode-usage |
| the-suffix-stops-baking-a-language.py | 2026-09-13 | 2026-09-13 | 205 | own check says installed on mirror==live: oh-suffix-patch.py,system-suffix.md |

### spent-b (108)

| name | added | last | lines | evidence / reason |
|---|---|---|---|---|
| .a-dead-room-record-is-retired-not-restarted.py | 2026-09-22 | 2026-09-22 | 306 | anchor gone from mirror==live: bridge.py / hunk 1: anchor appears 0 times, refusing to guess |
| .a-demo-gets-a-name-a-resolver-asks-for.py | 2026-09-23 | 2026-09-23 | 320 | anchor gone from mirror==live: sk-run,sk-traefik-route.py / sk-traefik-route.py: anchor missing: the add confirmation - the file h |
| .a-fix-that-failed-once-goes-to-a-smarter-model.py | 2026-09-29 | 2026-09-29 | 340 | anchor gone from mirror==live: bridge.py / anchor miss (0 matches): '    Returns True when it ran. False for any  |
| .a-lane-wait-sized-against-a-deleted-constant.py | 2026-09-22 | 2026-09-22 | 125 | anchor gone from mirror==live: bridge.py / FAILED: the anchor was found 0 time(s), expected 1 - refusing to guess |
| .a-library-is-named-by-its-own-directory-skrun.py | 2026-09-23 | 2026-09-23 | 186 | anchor gone from mirror==live: sk-run / anchor missing: the room-tree read-only volume - sk-run has changed si |
| .a-project-ships-its-own-demo-skill.py | 2026-09-23 | 2026-09-23 | 85 | anchor gone from mirror==live: 01-workspace.md.tmpl / anchor missing: the `.rig/deploy` section is not where it was measured |
| .a-project-ships-its-own-demo-skrun.py | 2026-09-23 | 2026-09-23 | 570 | anchor gone from mirror==live: sk-demo.py,sk-run,sk-traefik-route.py / anchor component verbs: found 0 times in sk-run, expected 1 - it chang |
| .a-room-may-send-bulk-reading-to-a-subagent.py | 2026-09-22 | 2026-09-22 | 103 | anchor gone from mirror==live: review-server / FAILED: the anchor was not found - refusing to guess |
| .a-room-speaks-with-its-own-voice-bridgeroom.py | 2026-09-13 | 2026-09-13 | 315 | anchor gone from mirror==live: bridge.py / EXC AssertionError hoist anchor is not unique |
| .a-room-speaks-with-its-own-voice-callers.py | 2026-09-13 | 2026-09-13 | 250 | anchor gone from mirror==live: bridge.py /   last:  'TRANSCRIBE_MODEL = os.environ.get("TRANSCRIBE_MODEL", "trans |
| .a-room-waits-out-a-missing-lane.py | 2026-09-22 | 2026-09-22 | 325 | anchor gone from mirror==live: bridge.py / hunk 1: anchor appears 0 times, refusing to guess |
| .a-room-whose-topic-died-never-says-so.py | 2026-09-14 | 2026-09-14 | 254 | anchor gone from mirror==live: bridge.py / anchor missing for hunk 1 |
| .a-room-with-no-branch-in-its-own-record.py | 2026-09-14 | 2026-09-14 | 127 | anchor gone from mirror==live: bridge.py / anchor missing |
| .a-room-works-in-slices-and-lands-the-first-one-early.py | 2026-09-22 | 2026-09-22 | 131 | anchor gone from mirror==live: review-server / FAILED: the DISPATCH_BRIEF anchor was not found - refusing to guess |
| .a-service-is-named-by-its-endpoint-not-its-protocol.py | 2026-09-22 | 2026-09-22 | 178 | anchor gone from mirror==live: model-usage-json / FAILED: anchor for PROVIDER_SQL not found - refusing to guess |
| .an-unknown-percent-is-not-full-headroom.py | 2026-09-22 | 2026-09-22 | 78 | anchor gone from mirror==live: rig-autodispatch / FAILED: the headroom-computation anchor was not found - refusing to gu |
| .ceilings-off-the-lanes.py | 2026-09-10 | 2026-09-10 | 89 | anchor gone from mirror==live: model-plan / EXC AssertionError the allocation loop is not as expected |
| .changed-files-gate-goalwatch.py | 2026-09-29 | 2026-09-29 | 270 | anchor gone from mirror==live: goal-watch.py / live /opt/stacks/oh-telegram/data/tools/goal-watch.py md5 b7a23781 mat |
| .changed-files-gate-oh-skills.py | 2026-09-29 | 2026-09-29 | 204 | anchor gone from mirror==live: 01-workspace.md.tmpl / live /usr/local/share/oh-skills/01-workspace.md.tmpl md5 3c466a77 matc |
| .changed-files-gate-sk-run.py | 2026-09-29 | 2026-09-29 | 465 | anchor gone from mirror==live: sk-run / live /usr/local/bin/sk-run md5 e38d6045 matches neither the known pre- |
| .claim-agrees-with-panel-on-finish.py | 2026-09-14 | 2026-09-14 | 94 | anchor gone from mirror==live: bridge.py / anchor missing |
| .conflict-key-and-outbox-override.py | 2026-09-13 | 2026-09-13 | 81 | anchor gone from mirror==live: bridge.py / anchor missing for hunk 1 |
| .dash-blocks.py | 2026-09-10 | 2026-09-10 | 153 | anchor gone from mirror==live: review-server / [!!] the rooms table head is not what this patch expects |
| .dash-topbar.py | 2026-09-10 | 2026-09-10 | 139 | anchor gone from mirror==live: review-server / [!!] the room row is not what this patch expects |
| .demo-local.py | 2026-09-10 | 2026-09-10 | 114 | anchor gone from mirror==live: sk-traefik-route.py / [!!] the add branch of the route helper is not what this patch expects |
| .demo-url-that-resolves.py | 2026-09-10 | 2026-09-10 | 69 | anchor gone from mirror==live: review-server / EXC AssertionError the demo URL choice is not as expected |
| .deny-kind-rendering-on-the-policy-card.py | 2026-09-16 | 2026-09-16 | 311 | anchor gone from mirror==live: review-server /                 reason = str(rule.get("reason") or "") or note.get("in |
| .dryrun-and-poison.py | 2026-09-10 | 2026-09-10 | 116 | anchor gone from mirror==live: provider-apply / EXC AssertionError the request loop is not as expected |
| .fixpin.py | 2026-09-10 | 2026-09-10 | 58 | anchor gone from mirror==live: model-repair / [!!] the pin() body is not what this patch expects - nothing changed |
| .gateway-automation-was-flapping-notify-testchats.py | 2026-09-12 | 2026-09-12 | 187 | anchor gone from mirror==live: rig-notify / [!!] hunk 1 matches 0 times, expected exactly 1 - nothing was written |
| .gateway-automation-was-flapping-notify.py | 2026-09-15 | 2026-09-15 | 307 | anchor gone from mirror==live: rig-notify / [!!] hunk 3 matches 0 times, expected exactly 1 - nothing was written |
| .goal-watch-branch-tag-fallback.py | 2026-09-14 | 2026-09-14 | 83 | anchor gone from mirror==live: goal-watch.py / anchor missing |
| .goal-watch-i18n-redrive-note.py | 2026-09-22 | 2026-09-22 | 77 | anchor gone from mirror==live: goal-watch.py / anchor missing |
| .health-flags-empty-answers.py | 2026-09-10 | 2026-09-10 | 130 | anchor gone from mirror==live: model-health / EXC AssertionError the query columns are not as expected |
| .health-no-penalty-for-throttling.py | 2026-09-10 | 2026-09-10 | 56 | anchor gone from mirror==live: model-health / EXC AssertionError the health function is not as expected |
| .health-records-ceiling.py | 2026-09-10 | 2026-09-10 | 125 | anchor gone from mirror==live: model-health / EXC AssertionError the query is not as expected |
| .hold-order.py | 2026-09-10 | 2026-09-10 | 58 | anchor gone from mirror==live: canvas-lane-follow / EXC AssertionError the pause-clearing branch moved |
| .last-chance-covers-the-priced-band-only-devtools.py | 2026-09-30 | 2026-09-30 | 170 | anchor gone from mirror==live: providers.html / /usr/local/share/review-panel/pages/providers.html: a hunk's context w |
| .model-score-devtools-host-rigconf.py | 2026-09-23 | 2026-09-23 | 158 | anchor gone from mirror==live: model-score / anchor(s) missing: imports, probe, run (want 2, found 0) |
| .notes-metachar.py | 2026-09-10 | 2026-09-10 | 32 | anchor gone from mirror==live: review-server / EXC AssertionError the dispatch notes moved |
| .notify-plain-fallback.py | 2026-09-10 | 2026-09-10 | 62 | anchor gone from mirror==live: model-watch-notify / EXC AssertionError the sender is not as expected |
| .outbox-override-still-leaked.py | 2026-09-13 | 2026-09-13 | 55 | anchor gone from mirror==live: bridge.py / anchor missing for hunk 1 |
| .panel-labels.py | 2026-09-10 | 2026-09-10 | 50 | anchor gone from mirror==live: review-server / [!!] not found: verdict:"�������", noFiles:"����� � ���� ����"} |
| .panel-noop.py | 2026-09-10 | 2026-09-10 | 48 | anchor gone from mirror==live: review-server /   [!!] not found: mode:"����� �����"} |
| .panel-path-confine.py | 2026-09-13 | 2026-09-13 | 62 | anchor gone from mirror==live: review-server / anchor not found - review-server has changed shape, patch not applied |
| .plan-drops-denied-and-unfit-pins.py | 2026-09-10 | 2026-09-10 | 94 | anchor gone from mirror==live: model-plan / EXC AssertionError the pin call is not as expected |
| .pushing-a-room-by-hand-clears-the-audit-mark.py | 2026-09-22 | 2026-09-22 | 153 | anchor gone from mirror==live: review-server / FAILED: anchor for the run handler not found - refusing to guess |
| .raise-means-make-it-serve.py | 2026-09-10 | 2026-09-10 | 55 | anchor gone from mirror==live: review-server / EXC AssertionError the demo refusal branch is not as expected |
| .refusals-429-fix.py | 2026-09-10 | 2026-09-10 | 104 | anchor gone from mirror==live: model-refusals / EXC AssertionError the query is not as expected |
| .refusals-not-429.py | 2026-09-10 | 2026-09-10 | 90 | anchor gone from mirror==live: model-refusals / EXC AssertionError the failure count is not where this patch expects i |
| .reload-carry-force.py | 2026-09-10 | 2026-09-10 | 58 | anchor gone from mirror==live: litellm-reload / EXC AssertionError schedule is not as expected |
| .reload-schedule-fix.py | 2026-09-10 | 2026-09-10 | 42 | anchor gone from mirror==live: litellm-reload / EXC AssertionError the schedule guard is not as expected |
| .retire-a-goal-record-the-canvas-no-longer-has.py | 2026-09-21 | 2026-09-21 | 156 | anchor gone from mirror==live: bridge.py / the active_tasks block is not where it was expected - aborting |
| .review-server-dispatch-brief-heading-lang.py | 2026-09-23 | 2026-09-23 | 122 | anchor gone from mirror==live: review-server / anchor missing: DISPATCH_BRIEF heading |
| .reviewholdoff.py | 2026-09-13 | 2026-09-13 | 229 | anchor gone from mirror==live: bridge.py /   REVIEW_MIN_SECONDS             ANCHOR 0 times - stopping, nothing wr |
| .rig-bridge-2026-09-28-apply-conflict-patch-safe-worktree.py | 2026-09-28 | 2026-09-28 | 95 | anchor gone from mirror==live: bridge.py / [!!] apply_conflict_patch_rewrite: anchor miss (0 matches): 'def apply |
| .rig-host-2026-09-29-the-notice-feed-repeats-itself-panel.py | 2026-09-29 | 2026-09-29 | 135 | anchor gone from mirror==live: review-server / anchor miss (0 matches): '_NOTICE_CACHE = {}\nNOTICE_FILE_MAX = 2 * 10 |
| .rig-panel-2026-09-27-a-merged-task-leaves-the-open-list.py | 2026-09-27 | 2026-09-27 | 126 | anchor gone from mirror==live: bridge.py / anchor miss (0 matches): 'def git_finish_branch(cid, projects, branch, |
| .rig-panel-2026-09-29-closed-and-open-project-groups-look-like-duplicates.py | 2026-09-29 | 2026-09-29 | 130 | anchor gone from mirror==live: review-server / anchor miss (0 matches): 'main{max-width:980px;padding:14px 18px 48px} |
| .rig-panel-2026-09-29-nested-clickable-rows-trigger-the-wrong-action.py | 2026-09-29 | 2026-09-29 | 158 | anchor gone from mirror==live: review-server / anchor miss (0 matches): 'function wireSettingsToggles(root){\n  root. |
| .rig-panel-2026-09-29-the-same-project-shows-three-different-counts-with-no-unit.py | 2026-09-29 | 2026-09-29 | 143 | anchor gone from mirror==live: review-server / anchor miss (0 matches): '       reviews:"���\'�: {n}", ahead:"+{n} �� |
| .rig-panel-61-tree-collapse-and-noise-group.py | 2026-09-13 | 2026-09-13 | 302 | anchor gone from mirror==live: review-server / refused: /usr/local/bin/review-server has 0 place(s) matching the anch |
| .rooms-are-told-about-code-index.py | 2026-09-22 | 2026-09-22 | 142 | anchor gone from mirror==live: review-server / FAILED: anchor for DISPATCH_NOTES not found - refusing to guess |
| .share-provider-rate.py | 2026-09-10 | 2026-09-10 | 137 | anchor gone from mirror==live: model-plan / EXC AssertionError the limit lookup is not as expected |
| .skrun-subdir.py | 2026-09-10 | 2026-09-10 | 55 | anchor gone from mirror==live: sk-run / [!!] the argument parsing is not what this patch expects |
| .state-local-strict.py | 2026-09-10 | 2026-09-10 | 62 | anchor gone from mirror==live: provider-state / EXC ValueError substring not found |
| .subagents-load-from-disk-not-from-the-request.py | 2026-09-22 | 2026-09-22 | 134 | anchor gone from mirror==live: bridge.py /         defs = canvas_agent_definitions() |
| .tell-chat.py | 2026-09-10 | 2026-09-10 | 131 | anchor gone from mirror==live: canvas-lane-follow / EXC AssertionError the chat line in /usr/local/bin/canvas-lane-follow  |
| .tell-direct.py | 2026-09-10 | 2026-09-10 | 81 | anchor gone from mirror==live: canvas-lane-follow / EXC AssertionError the outbox writer in /usr/local/bin/canvas-lane-fol |
| .the-bridges-own-mirrored-chatter-is-info-not-warn.py | 2026-09-29 | 2026-09-29 | 107 | anchor gone from mirror==live: bridge.py / anchor miss (0 matches): '    return {"v": 1, "id": nid, "at": round(n |
| .the-card-does-not-repeat-the-page-buttons.py | 2026-09-24 | 2026-09-24 | 55 | anchor gone from mirror==live: review-server / anchor miss (0 matches) |
| .the-drain-outlasts-a-turn.py | 2026-09-22 | 2026-09-22 | 176 | anchor gone from mirror==live: 90-timeout-stop.conf / FAILED: anchor '\nTimeoutStopSec=15\n' not found in /etc/systemd/syste |
| .the-panel-sees-a-compose-demo.py | 2026-09-24 | 2026-09-24 | 107 | anchor gone from mirror==live: review-server / anchor miss (0 matches): '            for root in roots:\n             |
| .the-proxy-does-not-restart-under-a-working-room.py | 2026-09-21 | 2026-09-21 | 183 | anchor gone from mirror==live: litellm-reload / the state update is not where it was expected (0 matches) - aborting |
| .the-purse-only-blocks-when-free-capacity-is-gone-too.py | 2026-09-22 | 2026-09-22 | 153 | anchor gone from mirror==live: rig-autodispatch / FAILED: the budget_ok anchor was not found - refusing to guess |
| .the-stall-rule-counts-source-changes-not-any-write.py | 2026-09-22 | 2026-09-22 | 108 | anchor gone from mirror==live: review-server / FAILED: the stall-rule anchor was not found - refusing to guess |
| .thirty-steps-then-one-asked-for-extension.py | 2026-09-22 | 2026-09-22 | 133 | anchor gone from mirror==live: review-server / FAILED: the stall-rule anchor was not found - refusing to guess |
| .unstarted-task-reads-queued.py | 2026-09-27 | 2026-09-27 | 42 | anchor gone from mirror==live: panel.js,review-server / anchor miss in /usr/local/bin/review-server (0): '� ���� ������� �� �� |
| .watch-split.py | 2026-09-10 | 2026-09-10 | 87 | anchor gone from mirror==live: model-watch / EXC AssertionError the reporting section is not as expected |
| .worktree-release-when-goal-record-forgot-it.py | 2026-09-13 | 2026-09-13 | 153 | anchor gone from mirror==live: bridge.py / /opt/stacks/oh-telegram/bridge.py: anchor 1 found 0 time(s), expected  |
| a-project-declares-that-it-wants-to-be-deployed-bridge.py | 2026-09-22 | 2026-09-22 | 150 | anchor gone from mirror==live: bridge.py / anchor missing: project_shape's docstring opening |
| a-project-declares-that-it-wants-to-be-deployed-panel.py | 2026-09-22 | 2026-09-22 | 293 | anchor gone from mirror==live: review-server / anchor missing: agent_profile_for's body as 8064682 (archive: «fix: a task chooses its own agent profile, and a roomkey profile does…») installed it |
| a-project-declares-that-it-wants-to-be-deployed-skill.py | 2026-09-22 | 2026-09-22 | 131 | anchor gone from mirror==live: 01-workspace.md.tmpl / anchor missing: the 'never the end of a task' line closing the ServerK |
| a-project-declares-that-it-wants-to-be-deployed-skrun.py | 2026-09-22 | 2026-09-22 | 256 | anchor gone from mirror==live: sk-run / anchor missing: the unknown-verb refusal |
| applied/2026-09/.a-denial-is-not-a-success.py | 2026-09-10 | 2026-09-29 | 70 | anchor gone from mirror==live: review-server / EXC AssertionError the mcp_call verdict is not as expected |
| applied/2026-09/.a-goal-gets-a-real-budget.py | 2026-09-10 | 2026-09-29 | 51 | anchor gone from mirror==live: bridge.py / EXC AssertionError push_goal is not as expected |
| applied/2026-09/.allowances2.py | 2026-09-10 | 2026-09-29 | 113 | anchor gone from mirror==live: model-usage-json / [!!] the allowances body is not what this patch expects |
| applied/2026-09/.canvas-watch-a-hang-does-not-wait-for-the-clock.py | 2026-09-14 | 2026-09-29 | 109 | anchor gone from mirror==live: canvas-watch / EXC AssertionError the decision block is not where this patch expects  |
| applied/2026-09/.gateway-automation-was-flapping-guard.py | 2026-09-13 | 2026-09-29 | 150 | anchor gone from mirror==live: model-guard / [!!] hunk 1 matches 0 times, expected exactly 1 - nothing was written |
| applied/2026-09/.guard-429.py | 2026-09-10 | 2026-09-29 | 84 | anchor gone from mirror==live: model-guard / EXC AssertionError the settle sleep moved |
| applied/2026-09/.merge-conflict-gets-a-proposal.py | 2026-09-13 | 2026-09-29 | 91 | anchor gone from mirror==live: bridge.py / anchor missing for hunk 1 |
| applied/2026-09/.no-room-on-a-fallback.py | 2026-09-10 | 2026-09-29 | 99 | anchor gone from mirror==live: bridge.py / EXC AssertionError next_tier_link is not as expected |
| applied/2026-09/.panel-actions.py | 2026-09-10 | 2026-09-29 | 213 | anchor gone from mirror==live: review-server / [!!] the dashboard routes are not what this patch expects |
| applied/2026-09/.plan-honours-pause-and-unfit.py | 2026-09-10 | 2026-09-29 | 105 | anchor gone from mirror==live: model-plan / EXC AssertionError the pin body is not as expected |
| applied/2026-09/.replace-stranded.py | 2026-09-10 | 2026-09-29 | 113 | anchor gone from mirror==live: room-outcome-audit / EXC AssertionError the main sequence is not as expected |
| applied/2026-09/.result-file-robust.py | 2026-09-10 | 2026-09-29 | 54 | anchor gone from mirror==live: review-server / EXC AssertionError the results reader is not as expected |
| applied/2026-09/.resume-after-hold.py | 2026-09-10 | 2026-09-29 | 88 | anchor gone from mirror==live: canvas-lane-follow / EXC AssertionError the pause-clearing branch is not as expected |
| applied/2026-09/.toolfields.py | 2026-09-10 | 2026-09-29 | 45 | anchor gone from mirror==live: 01-workspace.md.tmpl / [!!] the anchor line is gone - not guessing where this belongs |
| bridge-a-room-tree-is-registered-where-it-stands.py | 2026-09-13 | 2026-09-13 | 205 | anchor gone from mirror==live: bridge.py / /opt/stacks/oh-telegram/bridge.py: anchor 1 found 0 time(s), expected  |
| bridge-a-span-name-the-canvas-accepts.py | 2026-09-13 | 2026-09-13 | 126 | anchor gone from mirror==live: bridge.py /   span_name helper       ANCHOR 0 times - stopping |
| bridge-retry-resume-fallback.py | 2026-09-15 | 2026-09-15 | 183 | anchor gone from mirror==live: bridge.py / refused: anchor(s) not found in /opt/stacks/oh-telegram/bridge.py - AN |
| bridge-starting-instruction.py | 2026-09-15 | 2026-09-15 | 131 | anchor gone from mirror==live: bridge.py / refused: anchor(s) not found in /opt/stacks/oh-telegram/bridge.py - AN |
| bridge-the-brief-names-the-room-own-directory.py | 2026-09-13 | 2026-09-13 | 206 | anchor gone from mirror==live: bridge.py / /opt/stacks/oh-telegram/bridge.py: anchor not found exactly once - ref |
| bridge-worktree-remove-matches-the-registration.py | 2026-09-13 | 2026-09-13 | 252 | anchor gone from mirror==live: bridge.py / /opt/stacks/oh-telegram/bridge.py: anchor 1 found 0 time(s), expected  |
| panel-a-verdict-closes-the-task.py | 2026-09-13 | 2026-09-13 | 542 | anchor gone from mirror==live: bridge.py,review-server /   close in the sweep             ANCHOR 0 times - stopping, nothing wr |
| panel-room-reports-its-outcome.py | 2026-09-13 | 2026-09-13 | 481 | anchor gone from mirror==live: review-server / anchor missing: DISPATCH_NOTES tail |
| panel-who-may-act-and-default-lang.py | 2026-09-13 | 2026-09-13 | 506 | anchor gone from mirror==live: review-server /   wanted exactly one: def settings_read(): |
| serverkit-says-which-apps-it-serves-skrun.py | 2026-09-22 | 2026-09-22 | 198 | anchor gone from mirror==live: sk-run / anchor missing: the verb list in the unknown-verb refusal |

### spent-companion (2)

| name | added | last | lines | evidence / reason |
|---|---|---|---|---|
| .a-closed-task-says-what-was-done-bridge.patch | 2026-09-29 | 2026-09-29 | 261 | input of .a-closed-task-says-what-was-done-bridge.py (spent) |
| .a-closed-task-says-what-was-done-review-server.patch | 2026-09-29 | 2026-09-29 | 470 | input of .a-closed-task-says-what-was-done-review-server.py (spent) |

### unsure (503)

| name | added | last | lines | evidence / reason |
|---|---|---|---|---|
| .a-canvas-restart-leaves-every-running-room-paused-for-hours.py | 2026-09-29 | 2026-09-29 | 441 | target not in repo mirror (live-only file) |
| .a-closed-task-says-what-was-done-backfill.py | 2026-09-29 | 2026-09-29 | 175 | needs arguments |
| .a-component-gate-can-go-green-deps.py | 2026-09-24 | 2026-09-24 | 220 | needs subprocess/network, not sandboxable |
| .a-crashing-usage-generator-stops-every-room-without-a-word.py | 2026-09-30 | 2026-09-30 | 241 | sandbox run inconclusive: FAIL: anchor miss: serv1's rig-notify@.service template is m |
| .a-deny-list-splice-that-only-works-once-something-is-already-denied.py | 2026-09-13 | 2026-09-13 | 353 | script verdict A but live parity not proven (live path unmapped: litellm-unpin,model-daily-cap,model-guard,model-refusals) |
| .a-dropin-must-not-hang-a-tool-on-itself.py | 2026-09-13 | 2026-09-13 | 111 | script verdict A but live parity not proven (live path unmapped: ) |
| .a-fallback-chain-that-resolves-back-to-its-own-head.py | 2026-09-13 | 2026-09-13 | 205 | script verdict A but live parity not proven (live path unmapped: ) |
| .a-fresh-rig-names-its-own-host.py | 2026-09-13 | 2026-09-13 | 230 | script verdict A but live parity not proven (live path unmapped: ) |
| .a-fresh-rig-never-dials-this-rigs-app-host.py | 2026-09-13 | 2026-09-13 | 203 | sandbox run inconclusive:   [!!] devtools-stacks\host-scripts\review-server: cannot pa |
| .a-gateway-restart-kills-the-rooms-it-was-serving-infra-fault.py | 2026-09-28 | 2026-09-28 | 69 | sandbox run inconclusive: expected \\wsl.localhost\Ubuntu-24.04\home\ange007\Domains\f |
| .a-key-nobody-has-unroute-and-mark.py | 2026-09-15 | 2026-09-15 | 215 | target not in repo mirror (live-only file) |
| .a-lane-with-a-twin-head-is-not-probed-twice.py | 2026-09-21 | 2026-09-21 | 150 | needs subprocess/network, not sandboxable |
| .a-lane-with-no-budget-waits-its-turn.py | 2026-09-14 | 2026-09-14 | 183 | sandbox run inconclusive: [!!] \\wsl.localhost\Ubuntu-24.04\home\ange007\Domains\free- |
| .a-merged-or-superseded-room-still-holds-and-tasks-that-need-a-person.py | 2026-09-27 | 2026-09-27 | 91 | needs arguments |
| .a-merged-room-tree-is-removed-dereg.py | 2026-09-24 | 2026-09-24 | 96 | sandbox run inconclusive:     got = sk_call("remove_room_tree", |
| .a-merged-room-tree-is-removed.py | 2026-09-24 | 2026-09-24 | 237 | needs subprocess/network, not sandboxable |
| .a-no-verdict-review-sends-no-card.py | 2026-09-24 | 2026-09-24 | 84 | sandbox run inconclusive:             log("???'?:", "??????? ?? ???????: %s" |
| .a-panel-merge-says-what-happened.py | 2026-09-24 | 2026-09-24 | 299 | sandbox run inconclusive: post-install check failed: bridge.py lacks 'def decide_merge |
| .a-policy-comment-is-not-a-durable-record-repro.py | 2026-09-13 | 2026-09-13 | 87 | target not in repo mirror (live-only file) |
| .a-project-ships-its-own-demo-mcp.py | 2026-09-23 | 2026-09-23 | 132 | target not in repo mirror (live-only file) |
| .a-project-ships-its-own-demo-shapes.py | 2026-09-23 | 2026-09-23 | 100 | sandbox run inconclusive: post-install check failed: not executable |
| .a-re-dispatched-task-inherits-the-broken-branch.py | 2026-09-30 | 2026-09-30 | 248 | script verdict A but live parity not proven (live path unmapped: ) |
| .a-refused-dispatch-should-not-hold-back-a-task-nothing-was-wrong-with.py | 2026-09-27 | 2026-09-27 | 86 | needs arguments |
| .a-room-cut-off-mid-call-stays-running-test.py | 2026-09-21 | 2026-09-21 | 186 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .a-room-ends-with-a-card-the-owner-can-open-exit.py | 2026-09-24 | 2026-09-24 | 123 | sandbox run inconclusive:         return {"state": "up", "urls": urls, "expires": expi |
| .a-room-ends-with-a-card-the-owner-can-open-keep.py | 2026-09-24 | 2026-09-24 | 81 | script verdict A but live parity not proven (live path unmapped: ) |
| .a-room-is-not-dispatched-into-a-project-that-cannot-hold-one.py | 2026-09-21 | 2026-09-21 | 216 | needs subprocess/network, not sandboxable |
| .a-room-key-is-not-swept-in-its-first-minutes.py | 2026-09-15 | 2026-09-15 | 158 | target not in repo mirror (live-only file) |
| .a-room-speaks-with-its-own-voice-lib.py | 2026-09-13 | 2026-09-13 | 454 | sandbox run inconclusive: EXC ModuleNotFoundError No module named 'room_keys' |
| .a-room-speaks-with-its-own-voice-mcptier.py | 2026-09-13 | 2026-09-13 | 169 | target not in repo mirror (live-only file) |
| .a-room-tree-path-resolves-on-every-host.py | 2026-09-23 | 2026-09-23 | 201 | needs arguments |
| .a-room-with-no-key-of-its-own-is-not-left-running.py | 2026-09-21 | 2026-09-21 | 161 | needs subprocess/network, not sandboxable |
| .a-spend-read-is-not-the-measurement.py | 2026-09-13 | 2026-09-13 | 112 | script verdict A but live parity not proven (live path unmapped: ) |
| .a-sweep-weighs-its-cost-against-the-day-before-it-spends.py | 2026-09-21 | 2026-09-21 | 200 | needs subprocess/network, not sandboxable |
| .a-task-too-big-for-one-room-is-split-before-code.py | 2026-09-29 | 2026-09-29 | 131 | needs subprocess/network, not sandboxable |
| .a-trigger-word-lives-in-the-rigs-own-boilerplate.py | 2026-09-22 | 2026-09-22 | 163 | target not in repo mirror (live-only file) |
| .a-verdict-from-the-model-we-asked-about-void.py | 2026-09-13 | 2026-09-13 | 107 | sandbox run inconclusive: EXC ModuleNotFoundError No module named 'tool_probe' |
| .accepted-writes-log-their-caller.py | 2026-09-15 | 2026-09-15 | 228 | script verdict A but live parity not proven (live path unmapped: ) |
| .admin54-inventory.py | 2026-09-10 | 2026-09-10 | 69 | target not in repo mirror (live-only file) |
| .agent-request-size.sql | 2026-09-10 | 2026-09-10 | 23 | one-off non-python probe/asset (no installed-check possible) |
| .agent-unfit-ling-family.py | 2026-09-15 | 2026-09-15 | 88 | script verdict A but live parity not proven (providers.yaml) |
| .agentprofileactive.py | 2026-09-13 | 2026-09-13 | 112 | script verdict A but live parity not proven (live path unmapped: ) |
| .agents-to-plan.py | 2026-09-10 | 2026-09-10 | 61 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .allow-lintfix.py | 2026-09-10 | 2026-09-10 | 38 | needs subprocess/network, not sandboxable |
| .an-alert-without-telegram-is-kept.py | 2026-09-24 | 2026-09-24 | 180 | needs arguments |
| .anthropic-front.py | 2026-09-10 | 2026-09-10 | 63 | needs subprocess/network, not sandboxable |
| .apibase-truth.sql | 2026-09-10 | 2026-09-10 | 12 | one-off non-python probe/asset (no installed-check possible) |
| .apphost-stanza.py | 2026-09-13 | 2026-09-13 | 177 | script verdict A but live parity not proven (live path unmapped: ) |
| .applylines.cjs | 2026-09-10 | 2026-09-10 | 18 | one-off non-python probe/asset (no installed-check possible) |
| .authorize-hv-pull.py | 2026-09-15 | 2026-09-15 | 42 | target not in repo mirror (live-only file) |
| .badgespec.ts | 2026-09-10 | 2026-09-10 | 63 | one-off non-python probe/asset (no installed-check possible) |
| .batchcheck.py | 2026-09-10 | 2026-09-10 | 79 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .bench-gateway-from-rigconf.py | 2026-09-13 | 2026-09-13 | 200 | script verdict A but live parity not proven (live path unmapped: ) |
| .bootstrap-spreads-and-pays-nothing.py | 2026-09-13 | 2026-09-13 | 348 | needs arguments |
| .bridge-gets-a-real-language-switch.py | 2026-09-15 | 2026-09-15 | 216 | target not in repo mirror (live-only file) |
| .brief.py | 2026-09-10 | 2026-09-10 | 121 | sandbox run inconclusive: EXC IndexError list index out of range |
| .build-refuses-empty-files.py | 2026-09-10 | 2026-09-10 | 104 | target not in repo mirror (live-only file) |
| .buildx-floor.py | 2026-09-12 | 2026-09-12 | 178 | script verdict A but live parity not proven (live path unmapped: ) |
| .buttons-possible.py | 2026-09-10 | 2026-09-10 | 77 | target not in repo mirror (live-only file) |
| .canvas-27-pin-the-digest.py | 2026-09-13 | 2026-09-13 | 165 | diagnostic/reporting script, no installed-check |
| .canvas-27-pin-traefik.py | 2026-09-13 | 2026-09-13 | 72 | script verdict A but live parity not proven (live path unmapped: ) |
| .canvas-27-rig-notify-on-109.py | 2026-09-13 | 2026-09-13 | 105 | script verdict A but live parity not proven (live path unmapped: ) |
| .canvas-27-stack-update-says-what-it-changed.py | 2026-09-13 | 2026-09-13 | 188 | needs subprocess/network, not sandboxable |
| .canvas-room-detail.py | 2026-09-10 | 2026-09-10 | 81 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .canvas-rooms.py | 2026-09-10 | 2026-09-10 | 87 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .canvas-status-now.py | 2026-09-15 | 2026-09-15 | 30 | needs subprocess/network, not sandboxable |
| .canvasheader-mcp.py | 2026-09-13 | 2026-09-13 | 124 | sandbox run inconclusive:        [ ? ] would write (1000 -> 1252 bytes) |
| .canvasheader-provision.py | 2026-09-13 | 2026-09-13 | 149 | script verdict A but live parity not proven (live path unmapped: ) |
| .canvasheader.py | 2026-09-13 | 2026-09-13 | 264 | sandbox run inconclusive:         import json |
| .canvassession.py | 2026-09-15 | 2026-09-15 | 144 | diagnostic/reporting script, no installed-check |
| .caps-on-a-copy.py | 2026-09-10 | 2026-09-10 | 38 | target not in repo mirror (live-only file) |
| .carrier-health-own-file.py | 2026-09-10 | 2026-09-10 | 31 | script verdict B but live parity not proven (live path unmapped: provider-request-carry) |
| .carry-health-and-note-capacity.py | 2026-09-10 | 2026-09-10 | 115 | diagnostic/reporting script, no installed-check |
| .carry-nologin.py | 2026-09-10 | 2026-09-10 | 38 | script verdict A but live parity not proven (live path unmapped: provider-request-carry) |
| .carry-provider-state.py | 2026-09-10 | 2026-09-10 | 41 | would still change the mirror: maybe not installed, or later drift |
| .chain-rows-hold-steady.py | 2026-09-15 | 2026-09-15 | 104 | diagnostic/reporting script, no installed-check |
| .changed-files-gate-serverkit-mcp.py | 2026-09-29 | 2026-09-29 | 190 | target not in repo mirror (live-only file) |
| .chip-arithmetic-check.py | 2026-09-10 | 2026-09-10 | 61 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .chip-truth-table.py | 2026-09-10 | 2026-09-10 | 70 | target not in repo mirror (live-only file) |
| .classify.cjs | 2026-09-10 | 2026-09-10 | 20 | one-off non-python probe/asset (no installed-check possible) |
| .close-lint-tasks.py | 2026-09-10 | 2026-09-10 | 84 | diagnostic/reporting script, no installed-check |
| .close-piejs01.py | 2026-09-10 | 2026-09-10 | 65 | target not in repo mirror (live-only file) |
| .close-three-tasks.py | 2026-09-10 | 2026-09-10 | 161 | target not in repo mirror (live-only file) |
| .close52.py | 2026-09-10 | 2026-09-10 | 109 | target not in repo mirror (live-only file) |
| .close53.py | 2026-09-10 | 2026-09-10 | 57 | target not in repo mirror (live-only file) |
| .closetasks.py | 2026-09-10 | 2026-09-10 | 106 | target not in repo mirror (live-only file) |
| .code-stays-in-small-cohesive-modules.py | 2026-09-29 | 2026-09-29 | 52 | sandbox run inconclusive: EXC IndexError list index out of range |
| .commit-guard-and-resume-limit.py | 2026-09-16 | 2026-09-16 | 53 | target not in repo mirror (live-only file) |
| .commit-piejs-on-app-host.sh | 2026-09-15 | 2026-09-15 | 77 | one-off non-python probe/asset (no installed-check possible) |
| .commit-the-rig.sh | 2026-09-10 | 2026-09-10 | 42 | one-off non-python probe/asset (no installed-check possible) |
| .componenttasks.py | 2026-09-10 | 2026-09-10 | 94 | target not in repo mirror (live-only file) |
| .config-history.py | 2026-09-10 | 2026-09-10 | 135 | needs subprocess/network, not sandboxable |
| .contract-version-on-the-three-readers.py | 2026-09-13 | 2026-09-13 | 205 | script verdict A but live parity not proven (live path unmapped: ) |
| .contract-version.py | 2026-09-10 | 2026-09-10 | 62 | needs subprocess/network, not sandboxable |
| .convaudit.py | 2026-09-10 | 2026-09-10 | 151 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .convaudit2.py | 2026-09-10 | 2026-09-10 | 177 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .cooldown-429b.py | 2026-09-10 | 2026-09-10 | 58 | script verdict B but live parity not proven (config.yaml) |
| .core-is-really-clean.py | 2026-09-15 | 2026-09-15 | 60 | diagnostic/reporting script, no installed-check |
| .critic-off.py | 2026-09-10 | 2026-09-10 | 50 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .crlf-task.py | 2026-09-10 | 2026-09-10 | 69 | diagnostic/reporting script, no installed-check |
| .cross-project-work-triggers-uk-audit.py | 2026-09-22 | 2026-09-22 | 86 | target not in repo mirror (live-only file) |
| .cyr.cjs | 2026-09-10 | 2026-09-10 | 8 | one-off non-python probe/asset (no installed-check possible) |
| .dash-info-only.py | 2026-09-10 | 2026-09-10 | 122 | would still change the mirror: maybe not installed, or later drift |
| .dash-v2.py | 2026-09-10 | 2026-09-10 | 84 | target not in repo mirror (live-only file) |
| .dashfix.py | 2026-09-10 | 2026-09-10 | 161 | target not in repo mirror (live-only file) |
| .dashusage.py | 2026-09-10 | 2026-09-10 | 103 | target not in repo mirror (live-only file) |
| .dedup-policy.py | 2026-09-10 | 2026-09-10 | 66 | sandbox run inconclusive:   [!!] expected exactly two copies - stopping rather than gu |
| .demo-up.py | 2026-09-10 | 2026-09-10 | 21 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .deny-agent-unfit-ling-sante.py | 2026-09-15 | 2026-09-15 | 61 | script verdict A but live parity not proven (providers.yaml) |
| .deny-drops-a-vendor-prefixed-name-measure.py | 2026-09-15 | 2026-09-15 | 140 | target not in repo mirror (live-only file) |
| .deny-gemma-or.py | 2026-09-10 | 2026-09-10 | 32 | would still change the mirror: maybe not installed, or later drift |
| .deny-keeps-one-copy.py | 2026-09-13 | 2026-09-13 | 101 | script verdict A but live parity not proven (providers.yaml) |
| .deny-kinds-and-recovery-2026-09-16.py | 2026-09-16 | 2026-09-16 | 400 | sandbox run inconclusive: REFUSING: /root/model-daily-cap.deny-kinds-and-recovery-2026 |
| .deny-nano.py | 2026-09-10 | 2026-09-10 | 51 | script verdict A but live parity not proven (providers.yaml) |
| .dispatch-piejs.py | 2026-09-10 | 2026-09-10 | 80 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .dispatch-rooms.py | 2026-09-10 | 2026-09-10 | 36 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .dispatch-survives-a-worktree-timeout.py | 2026-09-21 | 2026-09-21 | 210 | needs subprocess/network, not sandboxable |
| .dispatch2.py | 2026-09-10 | 2026-09-10 | 115 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .dispatch3.py | 2026-09-10 | 2026-09-10 | 124 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .dispatch4.py | 2026-09-10 | 2026-09-10 | 131 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .dispatch5.py | 2026-09-10 | 2026-09-10 | 104 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .dispatch6.py | 2026-09-10 | 2026-09-10 | 84 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .dispatch7.py | 2026-09-10 | 2026-09-10 | 116 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .docs.cjs | 2026-09-10 | 2026-09-10 | 37 | one-off non-python probe/asset (no installed-check possible) |
| .does-the-chain-catch.py | 2026-09-10 | 2026-09-10 | 74 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .does-the-mcp-still-answer.sh | 2026-09-10 | 2026-09-10 | 23 | one-off non-python probe/asset (no installed-check possible) |
| .drop-health-check-denies.py | 2026-09-10 | 2026-09-10 | 66 | would still change the mirror: maybe not installed, or later drift |
| .drop-the-bad-pin.py | 2026-09-10 | 2026-09-10 | 73 | script verdict A but live parity not proven (providers.yaml) |
| .drop-the-leaked-serverkit-key.py | 2026-09-10 | 2026-09-10 | 55 | target not in repo mirror (live-only file) |
| .dryrun-truth.py | 2026-09-10 | 2026-09-10 | 58 | needs subprocess/network, not sandboxable |
| .e2e-gives-the-persistent-stack-back.py | 2026-09-21 | 2026-09-21 | 508 | sandbox run inconclusive: refusing on \\wsl.localhost\Ubuntu-24.04\home\ange007\Domain |
| .efibadge.py | 2026-09-10 | 2026-09-10 | 113 | target not in repo mirror (live-only file) |
| .efimode.py | 2026-09-10 | 2026-09-10 | 37 | target not in repo mirror (live-only file) |
| .efimode2.py | 2026-09-10 | 2026-09-10 | 100 | target not in repo mirror (live-only file) |
| .enable-block-form.py | 2026-09-10 | 2026-09-10 | 78 | sandbox run inconclusive:     ^ |
| .enable-on-apply.py | 2026-09-10 | 2026-09-10 | 96 | diagnostic/reporting script, no installed-check |
| .fill-documented-rates.py | 2026-09-10 | 2026-09-10 | 63 | script verdict A but live parity not proven (providers-registry.json,providers.yaml) |
| .finished-verdict-reads-the-branch.py | 2026-09-21 | 2026-09-21 | 82 | target not in repo mirror (live-only file) |
| .first-run-gaps.py | 2026-09-10 | 2026-09-10 | 93 | script verdict B but live parity not proven (live path unmapped: install.sh,model-bootstrap,workstation-key) |
| .fix-cap-units.py | 2026-09-10 | 2026-09-10 | 70 | would still change the mirror: maybe not installed, or later drift |
| .fix-gemma-key.py | 2026-09-10 | 2026-09-10 | 37 | script verdict A but live parity not proven (providers.yaml) |
| .fix-globalsettings-imports.py | 2026-09-10 | 2026-09-10 | 64 | needs subprocess/network, not sandboxable |
| .fix-guard-comment.py | 2026-09-10 | 2026-09-10 | 90 | script verdict A but live parity not proven (providers.yaml) |
| .fix-refusal-yaml.py | 2026-09-10 | 2026-09-10 | 53 | would still change the mirror: maybe not installed, or later drift |
| .fix-samba-wandb.py | 2026-09-10 | 2026-09-10 | 85 | would still change the mirror: maybe not installed, or later drift |
| .fix-serv1-known-hosts.py | 2026-09-15 | 2026-09-15 | 62 | needs subprocess/network, not sandboxable |
| .fix-the-clock-everywhere.py | 2026-09-10 | 2026-09-10 | 77 | would still change the mirror: maybe not installed, or later drift |
| .fix-vicus-provider.py | 2026-09-10 | 2026-09-10 | 45 | target not in repo mirror (live-only file) |
| .fixassets.py | 2026-09-10 | 2026-09-10 | 50 | target not in repo mirror (live-only file) |
| .fixbackup.py | 2026-09-10 | 2026-09-10 | 84 | sandbox run inconclusive: EXC IndexError list index out of range |
| .fixcomment.py | 2026-09-10 | 2026-09-10 | 18 | script verdict B but live parity not proven (providers.yaml) |
| .fixnodeflags.py | 2026-09-10 | 2026-09-10 | 28 | sandbox run inconclusive: EXC IndexError list index out of range |
| .fixpaid.py | 2026-09-10 | 2026-09-10 | 60 | diagnostic/reporting script, no installed-check |
| .floor-60.py | 2026-09-10 | 2026-09-10 | 52 | sandbox run inconclusive: [!!] no `min_quality: 70` found under the agent tiers |
| .floor-70-revert.py | 2026-09-13 | 2026-09-13 | 131 | would still change the mirror: maybe not installed, or later drift |
| .floor-70.py | 2026-09-13 | 2026-09-13 | 126 | would still change the mirror: maybe not installed, or later drift |
| .floors-back-60.py | 2026-09-10 | 2026-09-10 | 58 | would still change the mirror: maybe not installed, or later drift |
| .foundation-fix-all-configs.py | 2026-09-10 | 2026-09-10 | 70 | needs subprocess/network, not sandboxable |
| .four-orphans-answer-410-probe.py | 2026-09-15 | 2026-09-15 | 70 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .four-orphans-answer-410.py | 2026-09-15 | 2026-09-15 | 164 | script verdict A but live parity not proven (config.yaml) |
| .free-the-dead-rooms.py | 2026-09-10 | 2026-09-10 | 54 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .freshenv.py | 2026-09-13 | 2026-09-13 | 631 | script verdict A but live parity not proven (live path unmapped: ) |
| .gateway-automation-was-flapping-notify-testchatsproof.py | 2026-09-12 | 2026-09-12 | 124 | target not in repo mirror (live-only file) |
| .gateway-automation-was-flapping-notifyproof.py | 2026-09-15 | 2026-09-15 | 124 | target not in repo mirror (live-only file) |
| .gemma-why.sql | 2026-09-10 | 2026-09-10 | 58 | one-off non-python probe/asset (no installed-check possible) |
| .git-writes-stop-at-git-itself.py | 2026-09-23 | 2026-09-23 | 264 | target not in repo mirror (live-only file) |
| .group-traffic.sql | 2026-09-10 | 2026-09-10 | 9 | one-off non-python probe/asset (no installed-check possible) |
| .gtt-beside-guest-memory-gateway.py | 2026-09-23 | 2026-09-23 | 131 | needs subprocess/network, not sandboxable |
| .iconsprobe.py | 2026-09-10 | 2026-09-10 | 36 | target not in repo mirror (live-only file) |
| .init-the-rig-repository.sh | 2026-09-10 | 2026-09-10 | 44 | one-off non-python probe/asset (no installed-check possible) |
| .install-gateway-watch.py | 2026-09-10 | 2026-09-10 | 176 | target not in repo mirror (live-only file) |
| .install-litellm-reload.py | 2026-09-10 | 2026-09-10 | 259 | would still change the mirror: maybe not installed, or later drift |
| .install-prisma.py | 2026-09-10 | 2026-09-10 | 108 | script verdict B but live parity not proven (live path unmapped: install.sh) |
| .install-rig-notify.py | 2026-09-10 | 2026-09-10 | 178 | sandbox run inconclusive:   no chat id at /tmp/tg-chat - the .env is left alone |
| .install-ships-registry.py | 2026-09-10 | 2026-09-10 | 149 | target not in repo mirror (live-only file) |
| .install-tool-carrier.py | 2026-09-10 | 2026-09-10 | 105 | target not in repo mirror (live-only file) |
| .installer-enable-timers.py | 2026-09-10 | 2026-09-10 | 37 | would still change the mirror: maybe not installed, or later drift |
| .insufficient-balance-is-the-wrong-door-registry.py | 2026-09-13 | 2026-09-13 | 165 | script verdict A but live parity not proven (providers-registry.json) |
| .is-the-panel-holding-the-master-key.py | 2026-09-10 | 2026-09-10 | 47 | sandbox run inconclusive: EXC IndexError list index out of range |
| .keyless-listing-measure.py | 2026-09-10 | 2026-09-10 | 70 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .keys-off-the-mirror.py | 2026-09-10 | 2026-09-10 | 103 | target not in repo mirror (live-only file) |
| .lang.cjs | 2026-09-10 | 2026-09-10 | 27 | one-off non-python probe/asset (no installed-check possible) |
| .langratio.py | 2026-09-10 | 2026-09-10 | 46 | diagnostic/reporting script, no installed-check |
| .langspec.ts | 2026-09-10 | 2026-09-10 | 63 | one-off non-python probe/asset (no installed-check possible) |
| .langspec2.ts | 2026-09-10 | 2026-09-10 | 47 | one-off non-python probe/asset (no installed-check possible) |
| .langtask.py | 2026-09-10 | 2026-09-10 | 59 | target not in repo mirror (live-only file) |
| .langtask2.py | 2026-09-10 | 2026-09-10 | 71 | target not in repo mirror (live-only file) |
| .langtask3.py | 2026-09-10 | 2026-09-10 | 100 | target not in repo mirror (live-only file) |
| .lazy-leaflet.py | 2026-09-10 | 2026-09-10 | 98 | target not in repo mirror (live-only file) |
| .lazy-realtime.py | 2026-09-10 | 2026-09-10 | 220 | target not in repo mirror (live-only file) |
| .left-work-is-committed-only-for-a-task-branch.py | 2026-09-23 | 2026-09-23 | 69 | script verdict A but live parity not proven (live path unmapped: ) |
| .lift-429-denies.py | 2026-09-10 | 2026-09-10 | 68 | needs subprocess/network, not sandboxable |
| .lift-ultra-deny.py | 2026-09-10 | 2026-09-10 | 38 | needs subprocess/network, not sandboxable |
| .lint-hand-fixes.py | 2026-09-10 | 2026-09-10 | 162 | target not in repo mirror (live-only file) |
| .list-offset-fix.py | 2026-09-10 | 2026-09-10 | 86 | diagnostic/reporting script, no installed-check |
| .liveness-one-voice.py | 2026-09-15 | 2026-09-15 | 99 | script verdict A but live parity not proven (config.yaml) |
| .llm7-429.sql | 2026-09-10 | 2026-09-10 | 12 | one-off non-python probe/asset (no installed-check possible) |
| .llm7-cap-fix.py | 2026-09-10 | 2026-09-10 | 44 | would still change the mirror: maybe not installed, or later drift |
| .llm7-caps.py | 2026-09-10 | 2026-09-10 | 54 | would still change the mirror: maybe not installed, or later drift |
| .llm7-not-free.py | 2026-09-10 | 2026-09-10 | 61 | would still change the mirror: maybe not installed, or later drift |
| .llm7-size.py | 2026-09-10 | 2026-09-10 | 63 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .llm7-tier-measured.py | 2026-09-10 | 2026-09-10 | 61 | would still change the mirror: maybe not installed, or later drift |
| .llmprofiles.py | 2026-09-13 | 2026-09-13 | 360 | script verdict A but live parity not proven (live path unmapped: ) |
| .locales-task.py | 2026-09-10 | 2026-09-10 | 73 | diagnostic/reporting script, no installed-check |
| .log-guard.py | 2026-09-10 | 2026-09-10 | 119 | target not in repo mirror (live-only file) |
| .log-the-rig-session.py | 2026-09-13 | 2026-09-13 | 99 | needs subprocess/network, not sandboxable |
| .log-the-split-so-far.py | 2026-09-15 | 2026-09-15 | 83 | target not in repo mirror (live-only file) |
| .mcpservers.py | 2026-09-13 | 2026-09-13 | 196 | script verdict A but live parity not proven (live path unmapped: ) |
| .megaweight.sh | 2026-09-10 | 2026-09-10 | 26 | one-off non-python probe/asset (no installed-check possible) |
| .memblock.cjs | 2026-09-10 | 2026-09-10 | 29 | one-off non-python probe/asset (no installed-check possible) |
| .merge-dash.py | 2026-09-10 | 2026-09-10 | 120 | target not in repo mirror (live-only file) |
| .mint-retry-window-survives-a-gateway-restart.py | 2026-09-21 | 2026-09-21 | 105 | needs subprocess/network, not sandboxable |
| .mirror-drift-is-loud.py | 2026-09-13 | 2026-09-13 | 203 | target not in repo mirror (live-only file) |
| .model-daily-cap-updates-in-place.py | 2026-09-13 | 2026-09-13 | 117 | sandbox run inconclusive: refusing: add_block() is not the body this patch was measure |
| .model-health-v2 | 2026-09-10 | 2026-09-10 | 468 | one-off non-python probe/asset (no installed-check possible) |
| .no-retry-on-429.py | 2026-09-10 | 2026-09-10 | 58 | diagnostic/reporting script, no installed-check |
| .no-self-switch.py | 2026-09-10 | 2026-09-10 | 46 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .nologin-apply.py | 2026-09-10 | 2026-09-10 | 24 | diagnostic/reporting script, no installed-check |
| .nothing-reboots-the-hypervisor-mount-retry.py | 2026-09-13 | 2026-09-13 | 750 | needs subprocess/network, not sandboxable |
| .nothing-reboots-the-hypervisor-nfs-audit.py | 2026-09-13 | 2026-09-13 | 416 | needs subprocess/network, not sandboxable |
| .notify-on-failure.py | 2026-09-10 | 2026-09-23 | 70 | target not in repo mirror (live-only file) |
| .nudge-piejs.py | 2026-09-10 | 2026-09-10 | 57 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .nudge.py | 2026-09-10 | 2026-09-10 | 72 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .oh-model-bench-litellm-rigconf.py | 2026-09-23 | 2026-09-23 | 121 | target not in repo mirror (live-only file) |
| .one-429-is-not-a-fault.py | 2026-09-10 | 2026-09-10 | 79 | target not in repo mirror (live-only file) |
| .one-report-one-version.py | 2026-09-13 | 2026-09-13 | 304 | script verdict A but live parity not proven (live path unmapped: ) |
| .one-store-for-the-tool-verdict-preflight.py | 2026-09-15 | 2026-09-15 | 32 | sandbox run inconclusive: EXC ModuleNotFoundError No module named 'tool_probe' |
| .one-store-for-the-tool-verdict-race.py | 2026-09-15 | 2026-09-15 | 151 | sandbox run inconclusive: EXC ModuleNotFoundError No module named 'tool_probe' |
| .orprobe.py | 2026-09-10 | 2026-09-10 | 80 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .orwatch.py | 2026-09-10 | 2026-09-10 | 81 | sandbox run inconclusive: EXC IndexError list index out of range |
| .orwatch2.py | 2026-09-10 | 2026-09-10 | 89 | sandbox run inconclusive: EXC IndexError list index out of range |
| .overhead.py | 2026-09-10 | 2026-09-10 | 58 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .overseer-reads-what-it-already-filed.py | 2026-09-21 | 2026-09-21 | 250 | needs subprocess/network, not sandboxable |
| .ownertasks.py | 2026-09-10 | 2026-09-10 | 109 | target not in repo mirror (live-only file) |
| .page-actions.py | 2026-09-10 | 2026-09-10 | 163 | target not in repo mirror (live-only file) |
| .paid-fallback-only-is-a-gate-not-a-report.py | 2026-09-22 | 2026-09-22 | 135 | needs subprocess/network, not sandboxable |
| .panel-demos2.py | 2026-09-10 | 2026-09-10 | 66 | target not in repo mirror (live-only file) |
| .panel-js-tasks-that-need-a-person.py | 2026-09-27 | 2026-09-27 | 83 | needs arguments |
| .panel-six-fixes.py | 2026-09-10 | 2026-09-10 | 185 | script verdict B but live parity not proven (live path unmapped: dash-page.html) |
| .panel-v3-page.py | 2026-09-10 | 2026-09-10 | 231 | target not in repo mirror (live-only file) |
| .panel-v3-server.py | 2026-09-10 | 2026-09-10 | 208 | target not in repo mirror (live-only file) |
| .parallel-resettable-test-slots-sk-run-nm-cache.py | 2026-09-30 | 2026-09-30 | 185 | needs subprocess/network, not sandboxable |
| .paused-null-fix.py | 2026-09-10 | 2026-09-10 | 63 | script verdict A but live parity not proven (providers.yaml) |
| .phase1-deployhook-probe.py | 2026-09-15 | 2026-09-15 | 82 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .pie-js-rooms-get-the-trim-cache-pilot-automatically.py | 2026-09-29 | 2026-09-29 | 143 | needs arguments |
| .piejs-demo-task.py | 2026-09-10 | 2026-09-10 | 79 | diagnostic/reporting script, no installed-check |
| .piejs-headless.html | 2026-09-10 | 2026-09-10 | 243 | one-off non-python probe/asset (no installed-check possible) |
| .piejs-p1-wip.py | 2026-09-10 | 2026-09-10 | 105 | target not in repo mirror (live-only file) |
| .piejs-replay-finding.py | 2026-09-10 | 2026-09-10 | 144 | target not in repo mirror (live-only file) |
| .piejsdemo.spec.ts | 2026-09-10 | 2026-09-10 | 73 | one-off non-python probe/asset (no installed-check possible) |
| .piejsgit.sh | 2026-09-10 | 2026-09-10 | 72 | one-off non-python probe/asset (no installed-check possible) |
| .piejsgit2.sh | 2026-09-10 | 2026-09-10 | 97 | one-off non-python probe/asset (no installed-check possible) |
| .piejsplan.py | 2026-09-10 | 2026-09-10 | 204 | diagnostic/reporting script, no installed-check |
| .pin-probe.py | 2026-09-10 | 2026-09-10 | 34 | target not in repo mirror (live-only file) |
| .pin-proven-heads.py | 2026-09-10 | 2026-09-10 | 67 | sandbox run inconclusive: no standalone deployment serves nvidia_nim/nvidia/nemotron-3 |
| .plan-chain-end-to-end.py | 2026-09-15 | 2026-09-15 | 101 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .plan-refuses-a-key-nobody-has-probe.py | 2026-09-15 | 2026-09-15 | 62 | target not in repo mirror (live-only file) |
| .poison-test.py | 2026-09-10 | 2026-09-10 | 46 | needs subprocess/network, not sandboxable |
| .postergen-followup.py | 2026-09-10 | 2026-09-10 | 42 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .postergen-task.py | 2026-09-10 | 2026-09-10 | 65 | diagnostic/reporting script, no installed-check |
| .probe-spec.ts | 2026-09-10 | 2026-09-10 | 101 | one-off non-python probe/asset (no installed-check possible) |
| .probe.py | 2026-09-10 | 2026-09-10 | 48 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .prove-the-old-key-is-dead.sh | 2026-09-10 | 2026-09-10 | 23 | one-off non-python probe/asset (no installed-check possible) |
| .provider-limits-policy.py | 2026-09-24 | 2026-09-24 | 175 | script verdict A but live parity not proven (providers.yaml) |
| .provider-limits-stream-deadline.py | 2026-09-24 | 2026-09-24 | 66 | sandbox run inconclusive: EXC IndexError list index out of range |
| .provider-money-safety.py | 2026-09-10 | 2026-09-10 | 89 | sandbox run inconclusive:     ^ |
| .provider-states-in-panel.py | 2026-09-10 | 2026-09-10 | 126 | sandbox run inconclusive: EXC AssertionError dash_providers is not as expected |
| .provider-tags-and-access.py | 2026-09-10 | 2026-09-10 | 210 | sandbox run inconclusive: [!!] no access recorded for: modelscope, freeinference |
| .providers-from-upstream.py | 2026-09-10 | 2026-09-10 | 281 | would still change the mirror: maybe not installed, or later drift |
| .prune-dead-has-none-of-model-prunes-guards-proof.py | 2026-09-13 | 2026-09-13 | 303 | sandbox run inconclusive: EXC ModuleNotFoundError No module named 'prune_guard' |
| .prune-dead-has-none-of-model-prunes-guards.py | 2026-09-13 | 2026-09-13 | 384 | would still change the mirror: maybe not installed, or later drift |
| .push-the-rig-mirror.sh | 2026-09-15 | 2026-09-15 | 16 | one-off non-python probe/asset (no installed-check possible) |
| .rates-by-demand.py | 2026-09-10 | 2026-09-10 | 136 | would still change the mirror: maybe not installed, or later drift |
| .readme-demo.py | 2026-09-10 | 2026-09-10 | 55 | target not in repo mirror (live-only file) |
| .reasoning-429.sql | 2026-09-10 | 2026-09-10 | 13 | one-off non-python probe/asset (no installed-check possible) |
| .record-the-failed-gate-fixture.py | 2026-09-15 | 2026-09-15 | 82 | sandbox run inconclusive: EXC ModuleNotFoundError No module named 'tool_probe' |
| .record-the-failed-gate.py | 2026-09-15 | 2026-09-15 | 99 | target not in repo mirror (live-only file) |
| .refresh-the-oldest-measurements.py | 2026-09-10 | 2026-09-13 | 130 | target not in repo mirror (live-only file) |
| .refusals-sql-comment.py | 2026-09-10 | 2026-09-10 | 38 | needs subprocess/network, not sandboxable |
| .registry-allowance.py | 2026-09-10 | 2026-09-10 | 66 | sandbox run inconclusive: EXC AssertionError the provider loop is not as expected |
| .registry-bases.py | 2026-09-10 | 2026-09-10 | 43 | would still change the mirror: maybe not installed, or later drift |
| .reliability-by-deployment-and-recency.py | 2026-09-13 | 2026-09-13 | 525 | script verdict A but live parity not proven (live path unmapped: ) |
| .rename-lane-alias.py | 2026-09-10 | 2026-09-10 | 57 | needs subprocess/network, not sandboxable |
| .resume-with-budget.py | 2026-09-10 | 2026-09-10 | 64 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .review-button-waits-for-the-room-to-actually-finish.py | 2026-09-14 | 2026-09-14 | 84 | sandbox run inconclusive: EXC AssertionError gateBits() is not where this patch expect |
| .review-ux-task.py | 2026-09-10 | 2026-09-10 | 85 | diagnostic/reporting script, no installed-check |
| .rig-autodispatch-busy-is-not-spending-a-lane.py | 2026-09-26 | 2026-09-26 | 111 | needs subprocess/network, not sandboxable |
| .rig-autodispatch-clears-an-audit-mark.py | 2026-09-21 | 2026-09-21 | 95 | needs subprocess/network, not sandboxable |
| .rig-autodispatch-quiet-hours-move-to-notify.py | 2026-09-21 | 2026-09-21 | 94 | needs subprocess/network, not sandboxable |
| .rig-health-16-notify-never-fires-and-a-parse-cannot-catch-why.py | 2026-09-15 | 2026-09-15 | 172 | sandbox run inconclusive: EXC AssertionError no template to copy from: /etc/systemd/sy |
| .rig-health-chain-audit-ask-the-endpoint-not-the-primary.py | 2026-09-22 | 2026-09-22 | 123 | needs subprocess/network, not sandboxable |
| .rig-host-2026-09-14-worktree-admin-gitdir.py | 2026-09-15 | 2026-09-15 | 469 | needs arguments |
| .rig-host-56-mirror-path-shared.py | 2026-09-13 | 2026-09-13 | 62 | script verdict A but live parity not proven (live path unmapped: ) |
| .rig-host-68-worktree-source-for-components.py | 2026-09-14 | 2026-09-14 | 327 | sandbox run inconclusive: refusing: worktree path confined to the trees root; prep ski |
| .rig-hv-pull-notify-ct-override.py | 2026-09-23 | 2026-09-23 | 131 | script verdict B but live parity not proven (live path unmapped: rig-hv-pull) |
| .rig-model-67-deny-codestral-latest-small-context.py | 2026-09-14 | 2026-09-14 | 36 | diagnostic/reporting script, no installed-check |
| .rig-model-68-tier-context-floor.py | 2026-09-14 | 2026-09-14 | 321 | script verdict A but live parity not proven (providers.yaml) |
| .rig-model-91-close-the-check-then-act-race.py | 2026-09-15 | 2026-09-15 | 92 | sandbox run inconclusive: [!!] \\wsl.localhost\Ubuntu-24.04\home\ange007\Domains\free- |
| .rig-notify-quiet-hours-queue.py | 2026-09-21 | 2026-09-21 | 101 | needs subprocess/network, not sandboxable |
| .rig-overseer-18-install.py | 2026-09-15 | 2026-09-15 | 152 | sandbox run inconclusive: EXC FileExistsError [WinError 183] Cannot create a file when |
| .rig-overseer-18-log.md | 2026-09-15 | 2026-09-15 | 440 | one-off non-python probe/asset (no installed-check possible) |
| .rig-overseer-18.py | 2026-09-15 | 2026-09-15 | 1002 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .rig-panel-2026-09-27-install-with-parity.py | 2026-09-27 | 2026-09-27 | 52 | needs arguments |
| .rig-panel-2026-09-27-tasks-settings-readable-on-mobile.py | 2026-09-27 | 2026-09-27 | 84 | needs arguments |
| .room-dirty-reads-its-own-tree.py | 2026-09-13 | 2026-09-13 | 734 | sandbox run inconclusive: MISS: tracked_dirty / full_status keyed by directory - neith |
| .room-last-steps.py | 2026-09-10 | 2026-09-10 | 68 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .room-outcome-audit-marks-carry-a-timestamp.py | 2026-09-21 | 2026-09-21 | 92 | needs subprocess/network, not sandboxable |
| .room-report.py | 2026-09-10 | 2026-09-10 | 74 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .room-state-compact.py | 2026-09-15 | 2026-09-15 | 14 | needs subprocess/network, not sandboxable |
| .room-state-full.py | 2026-09-15 | 2026-09-15 | 15 | needs subprocess/network, not sandboxable |
| .rotate-the-serverkit-key.sh | 2026-09-10 | 2026-09-10 | 38 | one-off non-python probe/asset (no installed-check possible) |
| .router-refusals.sql | 2026-09-10 | 2026-09-10 | 12 | one-off non-python probe/asset (no installed-check possible) |
| .rows-by-purpose.py | 2026-09-15 | 2026-09-15 | 53 | target not in repo mirror (live-only file) |
| .scan.cjs | 2026-09-10 | 2026-09-10 | 24 | one-off non-python probe/asset (no installed-check possible) |
| .settings-after-state.py | 2026-09-13 | 2026-09-13 | 77 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .settings-group-by-class.py | 2026-09-10 | 2026-09-10 | 59 | target not in repo mirror (live-only file) |
| .settings-proofs.py | 2026-09-13 | 2026-09-13 | 178 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .settings-schema-adds-one.py | 2026-09-13 | 2026-09-13 | 107 | sandbox run inconclusive: EXC AssertionError run .settings-one-schema.py first |
| .sevcheck.py | 2026-09-10 | 2026-09-10 | 39 | target not in repo mirror (live-only file) |
| .share-account-rates.py | 2026-09-10 | 2026-09-10 | 175 | sandbox run inconclusive: EXC AssertionError the pass is already there |
| .share-trees-and-canvas-watch.py | 2026-09-13 | 2026-09-13 | 251 | script verdict A but live parity not proven (live path unmapped: ) |
| .sixfix.spec.ts | 2026-09-10 | 2026-09-10 | 73 | one-off non-python probe/asset (no installed-check possible) |
| .skill-own-host-heading.py | 2026-09-13 | 2026-09-13 | 93 | script verdict A but live parity not proven (live path unmapped: ) |
| .skrun-allow.py | 2026-09-10 | 2026-09-10 | 31 | sandbox run inconclusive: EXC IndexError list index out of range |
| .skrun-dyn.py | 2026-09-10 | 2026-09-10 | 149 | sandbox run inconclusive: EXC IndexError list index out of range |
| .skrun-libs.py | 2026-09-10 | 2026-09-10 | 96 | sandbox run inconclusive: EXC IndexError list index out of range |
| .skrun-libs2.py | 2026-09-10 | 2026-09-10 | 100 | sandbox run inconclusive: EXC IndexError list index out of range |
| .skrun-node.py | 2026-09-10 | 2026-09-10 | 64 | sandbox run inconclusive: EXC IndexError list index out of range |
| .skrun-nodekit.py | 2026-09-10 | 2026-09-10 | 103 | sandbox run inconclusive: EXC IndexError list index out of range |
| .skrun-vol.py | 2026-09-10 | 2026-09-10 | 32 | sandbox run inconclusive: EXC IndexError list index out of range |
| .stacks-list-multiline.py | 2026-09-13 | 2026-09-13 | 130 | script verdict A but live parity not proven (live path unmapped: ) |
| .state-probes-waiting.py | 2026-09-10 | 2026-09-10 | 122 | would still change the mirror: maybe not installed, or later drift |
| .subagents-inherit-the-rooms-key-until-the-profile-path-decrypts.py | 2026-09-22 | 2026-09-22 | 114 | diagnostic/reporting script, no installed-check |
| .switch-llm-schema.py | 2026-09-10 | 2026-09-10 | 54 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .task-detail2.py | 2026-09-10 | 2026-09-10 | 32 | would still change the mirror: maybe not installed, or later drift |
| .tasknotes.py | 2026-09-10 | 2026-09-10 | 76 | target not in repo mirror (live-only file) |
| .testpin.py | 2026-09-10 | 2026-09-10 | 48 | target not in repo mirror (live-only file) |
| .testunpin.py | 2026-09-10 | 2026-09-10 | 54 | sandbox run inconclusive: EXC ModuleNotFoundError No module named 'fcntl' |
| .tg-chat-read.py | 2026-09-10 | 2026-09-10 | 38 | sandbox run inconclusive: no chat id found in the bridge's own configuration |
| .tg-key-and-git.py | 2026-09-15 | 2026-09-15 | 63 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .tg-model06-and-panel.py | 2026-09-13 | 2026-09-13 | 53 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .tg-panel-write-path.py | 2026-09-10 | 2026-09-10 | 53 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .tg-piejs-phase3.py | 2026-09-15 | 2026-09-15 | 53 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .tgmsg.txt | 2026-09-10 | 2026-09-10 | 19 | one-off non-python probe/asset (no installed-check possible) |
| .tgmsg2.txt | 2026-09-10 | 2026-09-10 | 27 | one-off non-python probe/asset (no installed-check possible) |
| .tgmsg3.txt | 2026-09-10 | 2026-09-10 | 31 | one-off non-python probe/asset (no installed-check possible) |
| .tgmsg4.txt | 2026-09-10 | 2026-09-10 | 25 | one-off non-python probe/asset (no installed-check possible) |
| .tgsay.py | 2026-09-10 | 2026-09-10 | 32 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .the-bridge-speaks-through-the-one-gate.py | 2026-09-24 | 2026-09-24 | 364 | sandbox run inconclusive: MISS gate + tg: occurs 0 times: 'def tg(method, **params):\n |
| .the-ceiling-nothing-has-hit-yet.py | 2026-09-21 | 2026-09-21 | 193 | script verdict B but live parity not proven (live path unmapped: big-read-guard.py) |
| .the-clearing-signal-never-reaches-the-scheduler.py | 2026-09-22 | 2026-09-22 | 144 | needs subprocess/network, not sandboxable |
| .the-generator-failure-is-not-silent.py | 2026-09-22 | 2026-09-22 | 92 | script verdict A but live parity not proven (live path unmapped: litellm-usage-push) |
| .the-guard-does-not-watch-an-idle-rig-every-twenty-minutes.py | 2026-09-21 | 2026-09-21 | 188 | needs subprocess/network, not sandboxable |
| .the-guard-was-blind-to-a-write-into-someone-elses-project.py | 2026-09-21 | 2026-09-21 | 222 | needs subprocess/network, not sandboxable |
| .the-mirror-carries-the-catalogue-measure.py | 2026-09-15 | 2026-09-15 | 26 | sandbox run inconclusive: EXC IndexError list index out of range |
| .the-mirror-carries-the-catalogue.py | 2026-09-15 | 2026-09-15 | 76 | target not in repo mirror (live-only file) |
| .the-notices-block-folds-and-pages.py | 2026-09-24 | 2026-09-24 | 396 | sandbox run inconclusive: MISS backend: region 'def notice_rows():\n' .. 'def dash_hea |
| .the-ollama-address-is-one-variable.py | 2026-09-23 | 2026-09-23 | 204 | script verdict B but live parity not proven (live path unmapped: model-bootstrap,model-catalog,model-plan) |
| .the-overseer-report-is-prose-not-markdown.py | 2026-09-21 | 2026-09-21 | 163 | needs subprocess/network, not sandboxable |
| .the-panel-has-no-link-to-litellm.py | 2026-09-14 | 2026-09-14 | 93 | sandbox run inconclusive: \\wsl.localhost\Ubuntu-24.04\home\ange007\Domains\free-llm\. |
| .the-pre-split-watch-is-retired.py | 2026-09-13 | 2026-09-13 | 110 | script verdict A but live parity not proven (live path unmapped: ) |
| .the-refresh-timer-reaches-ten-of-188-records.py | 2026-09-13 | 2026-09-13 | 137 | target not in repo mirror (live-only file) |
| .the-registry-says-how-a-provider-is-routed.py | 2026-09-14 | 2026-09-14 | 180 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .the-report-reaches-the-notifier.py | 2026-09-13 | 2026-09-13 | 241 | script verdict A but live parity not proven (live path unmapped: ) |
| .the-reviews-switch-names-the-bridge.py | 2026-09-24 | 2026-09-24 | 45 | sandbox run inconclusive: MISS: the notify_reviews reads line occurs 0 times |
| .the-three-local-lanes-move-to-the-model-that-can-do-the-job.py | 2026-09-23 | 2026-09-23 | 97 | script verdict A but live parity not proven (config.yaml) |
| .the-topology-skill-names-this-host.py | 2026-09-13 | 2026-09-13 | 193 | script verdict A but live parity not proven (live path unmapped: ) |
| .three-retired-tools-stop-shipping.py | 2026-09-13 | 2026-09-13 | 174 | script verdict A but live parity not proven (live path unmapped: ) |
| .throttle-windows.sql | 2026-09-10 | 2026-09-10 | 22 | one-off non-python probe/asset (no installed-check possible) |
| .token-per-day-limit.py | 2026-09-10 | 2026-09-10 | 93 | sandbox run inconclusive:     ^ |
| .toolprobe.py | 2026-09-10 | 2026-09-10 | 58 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .tools-ok-through-the-proxy-diag.py | 2026-09-10 | 2026-09-10 | 88 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .tools-ok-through-the-proxy-fixture-ab.py | 2026-09-10 | 2026-09-10 | 122 | sandbox run inconclusive: EXC ModuleNotFoundError No module named 'tool_probe' |
| .tools-ok-through-the-proxy-lanecheck.py | 2026-09-10 | 2026-09-10 | 86 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .tools-ok-through-the-proxy-legacy-stamp.py | 2026-09-10 | 2026-09-10 | 58 | script verdict A but live parity not proven (bench-big.json) |
| .tools-ok-through-the-proxy-migrate.py | 2026-09-10 | 2026-09-10 | 132 | script verdict A but live parity not proven (bench-big.json) |
| .tools-ok-through-the-proxy-module.py | 2026-09-10 | 2026-09-10 | 562 | sandbox run inconclusive: EXC ModuleNotFoundError No module named 'tool_probe' |
| .tools-ok-through-the-proxy-proof.py | 2026-09-10 | 2026-09-10 | 128 | sandbox run inconclusive: EXC ModuleNotFoundError No module named 'tool_probe' |
| .tools-ok-through-the-proxy-shortlabel.py | 2026-09-10 | 2026-09-10 | 56 | diagnostic/reporting script, no installed-check |
| .tools-ok-through-the-proxy-stamp.py | 2026-09-10 | 2026-09-10 | 130 | script verdict A but live parity not proven (bench-big.json) |
| .tools-ok-through-the-proxy-timercheck.py | 2026-09-10 | 2026-09-10 | 90 | sandbox run inconclusive: EXC ModuleNotFoundError No module named 'tool_probe' |
| .toolschemas.py | 2026-09-10 | 2026-09-10 | 57 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .toolusage.py | 2026-09-10 | 2026-09-10 | 64 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .two-dead-deployments.py | 2026-09-15 | 2026-09-15 | 48 | target not in repo mirror (live-only file) |
| .two-guards-exist-only-on-the-live-host.py | 2026-09-23 | 2026-09-23 | 81 | needs arguments |
| .two-guards-key-their-state-on-the-literal-word-session.py | 2026-09-21 | 2026-09-21 | 144 | needs subprocess/network, not sandboxable |
| .two-hundred-rated-models-are-lost-to-name-matching.py | 2026-09-23 | 2026-09-23 | 228 | needs arguments |
| .unjunk-chunks.py | 2026-09-10 | 2026-09-10 | 34 | target not in repo mirror (live-only file) |
| .unpin-note.py | 2026-09-10 | 2026-09-10 | 30 | diagnostic/reporting script, no installed-check |
| .unpin-room.py | 2026-09-10 | 2026-09-10 | 83 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .unroute-keeps-the-aliases-dryrun.py | 2026-09-15 | 2026-09-15 | 80 | diagnostic/reporting script, no installed-check |
| .validate-code-in-the-project-runtime-mcp.py | 2026-09-24 | 2026-09-24 | 138 | sandbox run inconclusive: missing \opt\stacks\serverkit-mcp\server.py |
| .validate-code-in-the-project-runtime-skill.py | 2026-09-24 | 2026-09-24 | 117 | target not in repo mirror (live-only file) |
| .validate-code-in-the-project-runtime.py | 2026-09-24 | 2026-09-24 | 255 | script verdict B but live parity not proven (live path unmapped: sk-validate-ts.cjs) |
| .vendor-core.py | 2026-09-10 | 2026-09-10 | 40 | target not in repo mirror (live-only file) |
| .verify-audit-f1-f2.py | 2026-09-10 | 2026-09-10 | 79 | target not in repo mirror (live-only file) |
| .verify-cache-last-ok.py | 2026-09-15 | 2026-09-15 | 95 | target not in repo mirror (live-only file) |
| .verify-liveness-and-keys.py | 2026-09-15 | 2026-09-15 | 98 | needs subprocess/network, not sandboxable |
| .verify-model13-bridge.py | 2026-09-15 | 2026-09-15 | 15 | needs subprocess/network, not sandboxable |
| .verify-model13-clauses.py | 2026-09-15 | 2026-09-15 | 16 | needs subprocess/network, not sandboxable |
| .verify-planner-audit.py | 2026-09-10 | 2026-09-10 | 83 | diagnostic/reporting script, no installed-check |
| .verify-repo05-probe.py | 2026-09-15 | 2026-09-15 | 14 | needs subprocess/network, not sandboxable |
| .verify-room-keys.py | 2026-09-15 | 2026-09-15 | 38 | needs subprocess/network, not sandboxable |
| .verify-room-keys2.py | 2026-09-15 | 2026-09-15 | 19 | needs subprocess/network, not sandboxable |
| .verify-tools-ok-guard.py | 2026-09-15 | 2026-09-15 | 15 | needs subprocess/network, not sandboxable |
| .vicus-barrel.py | 2026-09-10 | 2026-09-10 | 97 | target not in repo mirror (live-only file) |
| .vicus-chromeicons.py | 2026-09-10 | 2026-09-10 | 55 | target not in repo mirror (live-only file) |
| .vicus-chunkcomments.py | 2026-09-10 | 2026-09-10 | 29 | target not in repo mirror (live-only file) |
| .vicus-expiry-diagnose.sh | 2026-09-10 | 2026-09-10 | 65 | one-off non-python probe/asset (no installed-check possible) |
| .vicus-icons.py | 2026-09-10 | 2026-09-10 | 120 | target not in repo mirror (live-only file) |
| .vicus54-scope.py | 2026-09-10 | 2026-09-10 | 45 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .what-the-health-checks-cost.py | 2026-09-10 | 2026-09-10 | 66 | needs subprocess/network, not sandboxable |
| .who-spends-under-which-key.py | 2026-09-10 | 2026-09-10 | 46 | needs subprocess/network, not sandboxable |
| .why-not-llm7.py | 2026-09-10 | 2026-09-10 | 46 | sandbox run inconclusive: EXC ModuleNotFoundError No module named 'provider_map' |
| .wireform.py | 2026-09-10 | 2026-09-10 | 194 | target not in repo mirror (live-only file) |
| .workstation-key.py | 2026-09-10 | 2026-09-10 | 71 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| .worktree-node-modules-link.py | 2026-09-21 | 2026-09-21 | 312 | sandbox run inconclusive: refusing: the hourly gc backfills every tree, gc unpins cont |
| .worktree-overlay-for-persistent-services.py | 2026-09-21 | 2026-09-21 | 185 | sandbox run inconclusive: refusing: e2e wakes the persistent stack with the worktree o |
| a-nineteen-day-cooldown-is-bounded-and-seen.py | 2026-09-22 | 2026-09-22 | 266 | needs arguments |
| applied/2026-09/.a-ban-with-no-marker-is-a-ban-forever.py | 2026-09-15 | 2026-09-29 | 394 | script verdict A but live parity not proven (providers.yaml) |
| applied/2026-09/.a-chain-has-no-wall-clock.py | 2026-09-26 | 2026-09-29 | 215 | target not in repo mirror (live-only file) |
| applied/2026-09/.a-header-decided-by-the-endpoint.py | 2026-09-13 | 2026-09-29 | 258 | target not in repo mirror (live-only file) |
| applied/2026-09/.a-verdict-from-the-model-we-asked-about.py | 2026-09-13 | 2026-09-29 | 185 | sandbox run inconclusive: EXC ModuleNotFoundError No module named 'tool_probe' |
| applied/2026-09/.agent-alias.py | 2026-09-10 | 2026-09-29 | 83 | diagnostic/reporting script, no installed-check |
| applied/2026-09/.agent-unfit.py | 2026-09-10 | 2026-09-29 | 105 | script verdict A but live parity not proven (providers.yaml) |
| applied/2026-09/.apply-completes-flow.py | 2026-09-10 | 2026-09-29 | 92 | diagnostic/reporting script, no installed-check |
| applied/2026-09/.audit-facts.py | 2026-09-10 | 2026-09-29 | 85 | diagnostic/reporting script, no installed-check |
| applied/2026-09/.best-lane-by-quality.py | 2026-09-10 | 2026-09-29 | 104 | script verdict A but live parity not proven (providers.yaml) |
| applied/2026-09/.browser-setting-is-also-the-default.py | 2026-09-13 | 2026-09-29 | 71 | sandbox run inconclusive: EXC AssertionError found 0 copies of the block to replace, n |
| applied/2026-09/.canonical-model-names.py | 2026-09-10 | 2026-09-29 | 70 | diagnostic/reporting script, no installed-check |
| applied/2026-09/.close-core-10.py | 2026-09-10 | 2026-09-29 | 97 | target not in repo mirror (live-only file) |
| applied/2026-09/.cooldown-429.py | 2026-09-10 | 2026-09-29 | 57 | script verdict A but live parity not proven (config.yaml) |
| applied/2026-09/.daily-cap-tokens.py | 2026-09-10 | 2026-09-29 | 133 | diagnostic/reporting script, no installed-check |
| applied/2026-09/.dash-inuse-only.py | 2026-09-10 | 2026-09-29 | 107 | script verdict B but live parity not proven (live path unmapped: dash-page.html) |
| applied/2026-09/.discovery-inherits-quality.py | 2026-09-10 | 2026-09-29 | 120 | would still change the mirror: maybe not installed, or later drift |
| applied/2026-09/.discovery-merges-markers.py | 2026-09-10 | 2026-09-29 | 133 | diagnostic/reporting script, no installed-check |
| applied/2026-09/.enable-on-a-copy.py | 2026-09-10 | 2026-09-29 | 53 | target not in repo mirror (live-only file) |
| applied/2026-09/.gateway-automation-was-flapping-capproof.py | 2026-09-15 | 2026-09-29 | 83 | target not in repo mirror (live-only file) |
| applied/2026-09/.guard-cheaper.py | 2026-09-10 | 2026-09-29 | 145 | diagnostic/reporting script, no installed-check |
| applied/2026-09/.guards-batch-one.py | 2026-09-10 | 2026-09-29 | 216 | script verdict A but live parity not proven (config.yaml,providers.yaml) |
| applied/2026-09/.installer-fixes.py | 2026-09-10 | 2026-09-29 | 109 | diagnostic/reporting script, no installed-check |
| applied/2026-09/.installer-key-note.py | 2026-09-10 | 2026-09-29 | 38 | script verdict A but live parity not proven (live path unmapped: install.sh) |
| applied/2026-09/.load-crash-no-conversation-id.py | 2026-09-15 | 2026-09-29 | 101 | script verdict A but live parity not proven (state.json) |
| applied/2026-09/.move-provider-post.py | 2026-09-10 | 2026-09-29 | 50 | would still change the mirror: maybe not installed, or later drift |
| applied/2026-09/.mw-throttle.py | 2026-09-10 | 2026-09-29 | 130 | script verdict A but live parity not proven (live path unmapped: model-watch) |
| applied/2026-09/.pause-guard.py | 2026-09-10 | 2026-09-29 | 70 | diagnostic/reporting script, no installed-check |
| applied/2026-09/.pin-agent-tiers.py | 2026-09-10 | 2026-09-29 | 57 | would still change the mirror: maybe not installed, or later drift |
| applied/2026-09/.pin-plan-minimax.py | 2026-09-10 | 2026-09-29 | 80 | would still change the mirror: maybe not installed, or later drift |
| applied/2026-09/.pin-under-an-empty-key.py | 2026-09-10 | 2026-09-29 | 128 | needs subprocess/network, not sandboxable |
| applied/2026-09/.plan-never-empties.py | 2026-09-10 | 2026-09-29 | 73 | script verdict A but live parity not proven (live path unmapped: install.sh) |
| applied/2026-09/.plan-paid-five-hundred-floor.py | 2026-09-12 | 2026-09-29 | 114 | script verdict A but live parity not proven (providers.yaml) |
| applied/2026-09/.planner-knows-new-providers.py | 2026-09-10 | 2026-09-29 | 95 | would still change the mirror: maybe not installed, or later drift |
| applied/2026-09/.policy-shows-provider.py | 2026-09-10 | 2026-09-29 | 114 | would still change the mirror: maybe not installed, or later drift |
| applied/2026-09/.providers-page-wire.py | 2026-09-10 | 2026-09-29 | 114 | target not in repo mirror (live-only file) |
| applied/2026-09/.providers-section.py | 2026-09-10 | 2026-09-29 | 169 | would still change the mirror: maybe not installed, or later drift |
| applied/2026-09/.refusals-loop.py | 2026-09-10 | 2026-09-29 | 52 | needs subprocess/network, not sandboxable |
| applied/2026-09/.resume-transient.py | 2026-09-10 | 2026-09-29 | 103 | would still change the mirror: maybe not installed, or later drift |
| applied/2026-09/.retry429.py | 2026-09-10 | 2026-09-29 | 35 | script verdict A but live parity not proven (config.yaml) |
| applied/2026-09/.review-filter-from-settings.py | 2026-09-13 | 2026-09-29 | 69 | sandbox run inconclusive: EXC AssertionError expected the 5943-line review-server this |
| applied/2026-09/.rig-model-63-raise-max-active-tasks-to-measure.py | 2026-09-14 | 2026-09-29 | 62 | target not in repo mirror (live-only file) |
| applied/2026-09/.serverkit-demo.py | 2026-09-10 | 2026-09-29 | 57 | target not in repo mirror (live-only file) |
| applied/2026-09/.settings-one-schema.py | 2026-09-13 | 2026-09-29 | 550 | sandbox run inconclusive: EXC AssertionError half-patched review-server |
| applied/2026-09/.settings-server.py | 2026-09-10 | 2026-09-29 | 146 | would still change the mirror: maybe not installed, or later drift |
| applied/2026-09/.setup-pc-endtoend.py | 2026-09-10 | 2026-09-29 | 66 | script verdict A but live parity not proven (live path unmapped: SETUP-PC.md) |
| applied/2026-09/.setup-pc-windows.py | 2026-09-10 | 2026-09-29 | 116 | script verdict A but live parity not proven (live path unmapped: SETUP-PC.md) |
| applied/2026-09/.smoke-says-why.py | 2026-09-10 | 2026-09-29 | 59 | diagnostic/reporting script, no installed-check |
| applied/2026-09/.split-settings-page.py | 2026-09-10 | 2026-09-29 | 59 | target not in repo mirror (live-only file) |
| applied/2026-09/.state-no-key-no-traffic.py | 2026-09-10 | 2026-09-29 | 65 | would still change the mirror: maybe not installed, or later drift |
| applied/2026-09/.task-detail.py | 2026-09-10 | 2026-09-29 | 90 | diagnostic/reporting script, no installed-check |
| applied/2026-09/.task-dispatch.py | 2026-09-10 | 2026-09-29 | 182 | diagnostic/reporting script, no installed-check |
| applied/2026-09/.task-dispatch2.py | 2026-09-10 | 2026-09-29 | 64 | diagnostic/reporting script, no installed-check |
| applied/2026-09/.the-bench-measures-the-deployment-it-names.py | 2026-09-23 | 2026-09-29 | 209 | sandbox run inconclusive: EXC ModuleNotFoundError No module named 'tool_probe' |
| applied/2026-09/.the-opencode-go-deny-was-written-against-the-nim-routes-numbers.py | 2026-09-21 | 2026-09-29 | 156 | target not in repo mirror (live-only file) |
| applied/2026-09/.the-topology-backup-leaves-the-skills-tree.py | 2026-09-13 | 2026-09-29 | 102 | sandbox run inconclusive: [!!] \\wsl.localhost\Ubuntu-24.04\home\ange007\Domains\free- |
| applied/2026-09/.twin-first-fallback.py | 2026-09-10 | 2026-09-29 | 91 | diagnostic/reporting script, no installed-check |
| applied/2026-09/.two-deny-gaps-closed-2026-09-16.py | 2026-09-16 | 2026-09-29 | 99 | script verdict A but live parity not proven (providers.yaml) |
| applied/2026-09/.verify-tools-ok-claims.py | 2026-09-15 | 2026-09-29 | 77 | needs subprocess/network, not sandboxable |
| applied/2026-09/.why-enable-breaks.py | 2026-09-10 | 2026-09-29 | 55 | diagnostic/reporting script, no installed-check |
| applied/2026-09/.working-room-not-merged.py | 2026-09-10 | 2026-09-29 | 275 | sandbox run inconclusive: EXC AssertionError half-patched: git_ok=True CHIPS=True |
| applied/2026-09/.worktree-gc-a-deletion-loses-nothing.py | 2026-09-22 | 2026-09-29 | 131 | needs subprocess/network, not sandboxable |
| applied/2026-09/.worktree-gc-a-dry-run-writes-nothing.py | 2026-09-22 | 2026-09-29 | 105 | needs subprocess/network, not sandboxable |
| applied/2026-09/.worktree-gc-a-tree-newer-than-its-roster.py | 2026-09-22 | 2026-09-29 | 148 | needs subprocess/network, not sandboxable |
| bootstrap-default-lang-empty.py | 2026-09-13 | 2026-09-13 | 159 | script verdict A but live parity not proven (live path unmapped: ) |
| bridge-a-dropped-binding-stays-dropped.py | 2026-09-13 | 2026-09-13 | 114 | diagnostic/reporting script, no installed-check |
| canvas-dispatch.py | 2026-09-10 | 2026-09-10 | 121 | sandbox run inconclusive: EXC TypeError function() argument 'code' must be code, not s |
| core-now-port-01-model-watch.patch | 2026-09-14 | 2026-09-14 | 11 | one-off non-python probe/asset (no installed-check possible) |
| core-now-port-02-litellm-unpin.patch | 2026-09-14 | 2026-09-14 | 11 | one-off non-python probe/asset (no installed-check possible) |
| core-now-port-03-model-guard.patch | 2026-09-14 | 2026-09-14 | 66 | one-off non-python probe/asset (no installed-check possible) |
| core-now-port-04-model-autoroute.patch | 2026-09-14 | 2026-09-14 | 72 | one-off non-python probe/asset (no installed-check possible) |
| dash-page-sync.py | 2026-09-10 | 2026-09-10 | 14 | sandbox run inconclusive:     python3 install.py        # from this directory |
| fix-verify-infra.py | 2026-09-10 | 2026-09-10 | 42 | script verdict B but live parity not proven (live path unmapped: oh-verify-infra) |
| language-rule-neutral.py | 2026-09-10 | 2026-09-10 | 73 | script verdict B but live parity not proven (live path unmapped: rig.conf) |
| make-example-policy.py | 2026-09-10 | 2026-09-10 | 95 | diagnostic/reporting script, no installed-check |
| profiles-carry-the-rendered-suffix.py | 2026-09-13 | 2026-09-13 | 133 | script verdict A but live parity not proven (live path unmapped: ) |
| registry-limits.py | 2026-09-10 | 2026-09-10 | 116 | would still change the mirror: maybe not installed, or later drift |
| room-kept-its-rules-across-condensation.py | 2026-09-13 | 2026-09-13 | 119 | needs arguments |
| scope-denies-by-provider.py | 2026-09-10 | 2026-09-10 | 113 | script verdict A but live parity not proven (providers.yaml) |
| serverkit-serves-a-project-for-a-while-mcp.py | 2026-09-22 | 2026-09-22 | 161 | sandbox run inconclusive: no serverkit MCP server at \opt\stacks\serverkit-mcp\server. |
| serverkit-serves-a-project-for-a-while-skrun.py | 2026-09-22 | 2026-09-22 | 375 | needs subprocess/network, not sandboxable |
| strip-thinking-deepseek-markup.py | 2026-09-22 | 2026-09-22 | 174 | diagnostic/reporting script, no installed-check |
| strip-thinking-half-is-dead-code.py | 2026-09-13 | 2026-09-13 | 254 | diagnostic/reporting script, no installed-check |
| strip-thinking-hook-facts.py | 2026-09-12 | 2026-09-12 | 164 | diagnostic/reporting script, no installed-check |
| user-agent-everywhere.py | 2026-09-10 | 2026-09-10 | 105 | target not in repo mirror (live-only file) |

### keep (166)

| name | added | last | lines | evidence / reason |
|---|---|---|---|---|
| .a-budget-warning-that-could-never-fire.py | 2026-09-15 | 2026-09-15 | 239 | referenced by code:config.py |
| .a-class-name-is-not-a-cause.py | 2026-09-15 | 2026-09-15 | 108 | referenced by proposed:rig-canvas-2026-09-15-the-canvas-model-info-probe-fails-254-times-a-day-and-says-nothing.md |
| .a-collapsed-group-said-only-live-and-a-cards-title-was-review-prose-panel.py | 2026-09-27 | 2026-09-27 | 144 | referenced by test:test_patch_scripts.py |
| .a-collapsed-group-said-only-live-and-a-cards-title-was-review-prose-server.py | 2026-09-27 | 2026-09-27 | 153 | referenced by test:test_patch_scripts.py |
| .a-component-gate-can-go-green.py | 2026-09-24 | 2026-09-24 | 314 | referenced by proposed:rig-apphost-2026-09-24-the-node20-and-node24-toolchains-still-have-no-fonts.md |
| .a-deny-that-never-expires-is-a-rig-that-forgets.py | 2026-09-21 | 2026-09-21 | 162 | referenced by proposed:rig-model-2026-09-21-a-capability-deny-looks-perfect-to-every-counter-we-have.md |
| .a-failed-preview-offers-no-retry-on-the-same-code.py | 2026-09-24 | 2026-09-24 | 73 | referenced by skilldoc:SKILL.md |
| .a-failed-round-moves-the-worker-along-a-ladder.py | 2026-09-30 | 2026-09-30 | 251 | referenced by test:test_worker_ladder.py |
| .a-failed-unit-on-devtools-tells-nobody.py | 2026-10-03 | 2026-10-03 | 133 | touched in last 3 days (2026-10-03) |
| .a-finished-room-commits-what-it-left.py | 2026-09-23 | 2026-09-23 | 624 | referenced by skilldoc:log.md |
| .a-gone-room-keeps-its-record-until-asked.py | 2026-09-23 | 2026-09-23 | 109 | referenced by skilldoc:log.md |
| .a-prisma-engine-is-photographed-while-it-grows.py | 2026-09-23 | 2026-09-23 | 160 | referenced by proposed:rig-model-2026-09-22-a-prisma-engine-grew-to-six-gigabytes-in-ten-minutes-and-nobody-knows-why.md |
| .a-project-can-be-set-to-review-and-merge-its-rooms-server.py | 2026-09-27 | 2026-09-27 | 337 | referenced by proposed:rig-panel-2026-09-26-a-project-can-be-set-to-review-and-merge-its-rooms-by-itself.md |
| .a-repair-probes-what-cannot-carry-the-lane.py | 2026-09-23 | 2026-09-23 | 318 | referenced by proposed:rig-model-2026-09-23-a-repair-pin-outranks-the-deny-the-daily-cap-writes.md |
| .a-room-ends-with-a-card-the-owner-can-open.py | 2026-09-24 | 2026-09-24 | 1091 | referenced by proposed:rig-bridge-2026-09-23-a-component-rooms-run-can-never-be-measured.md |
| .a-room-is-cut-from-the-working-branch.py | 2026-09-23 | 2026-09-23 | 470 | referenced by skilldoc:log.md |
| .a-room-speaks-with-its-own-voice-mgmt.py | 2026-09-13 | 2026-09-13 | 193 | referenced by code:room_keys.py |
| .a-room-the-canvas-stored-no-guard-for-does-not-run.py | 2026-09-24 | 2026-09-24 | 396 | referenced by proposed:rig-panel-2026-09-23-a-panel-room-can-start-without-its-branch-tag-and-then-never-reaches-its-ending.md |
| .a-runaway-engine-wedges-the-whole-gateway-container.py | 2026-09-22 | 2026-09-22 | 79 | referenced by proposed:rig-model-2026-09-22-a-prisma-engine-grew-to-six-gigabytes-in-ten-minutes-and-nobody-knows-why.md |
| .a-spent-allowance-is-planned-as-a-dead-provider.py | 2026-10-04 | 2026-10-04 | 1038 | touched in last 3 days (2026-10-04) |
| .a-sub-agent-runs-with-the-rooms-guard.py | 2026-09-24 | 2026-09-24 | 156 | referenced by skilldoc:subagent-lane-pilot-2026-09-24.md |
| .a-tier-scoped-deny-still-forbids-the-tiers-it-names.py | 2026-09-21 | 2026-09-21 | 102 | referenced by proposed:rig-model-2026-09-21-a-capability-deny-looks-perfect-to-every-counter-we-have.md |
| .a-vhost-worker-in-nfs-reclaim-deadlocks-the-app-host.py | 2026-09-22 | 2026-09-22 | 1681 | referenced by proposed:rig-host-2026-09-23-the-hypervisor-guard-lives-in-an-installer-string-not-in-the-pull.md |
| .agent-lanes-survive-one-provider.py | 2026-09-23 | 2026-09-23 | 663 | referenced by proposed:rig-model-2026-09-23-the-bench-cannot-measure-an-openrouter-free-route-by-its-own-name.md |
| .an-alias-route-has-a-window-the-lookup-can-read.py | 2026-09-26 | 2026-09-26 | 321 | referenced by code:local_window.py |
| .an-auto-merge-project-merges-a-rooms-branch-by-itself.py | 2026-09-27 | 2026-09-27 | 535 | referenced by proposed:rig-panel-2026-09-26-a-project-can-be-set-to-review-and-merge-its-rooms-by-itself.md |
| .an-outage-switch-is-recorded-and-starts-a-clean-round.py | 2026-10-04 | 2026-10-04 | 65 | touched in last 3 days (2026-10-04) |
| .an-unquoted-root-breaks-on-a-backslash-path.py | 2026-09-27 | 2026-09-27 | 121 | referenced by skilldoc:SKILL.md |
| .backup-failures-name-the-error-and-storage-guard.py | 2026-09-30 | 2026-09-30 | 81 | referenced by proposed:rig-host-2026-09-30-backups-failed-for-two-days-and-nobody-saw.md |
| .canvashealth.py | 2026-09-10 | 2026-09-10 | 99 | referenced by skilldoc:log.md |
| .check-measurable-before-dispatch-2026-10-04.py | 2026-10-04 | 2026-10-04 | 193 | touched in last 3 days (2026-10-04) |
| .cloudflare-basket-limits.py | 2026-09-30 | 2026-09-30 | 65 | referenced by proposed:rig-model-2026-09-30-provider-request-cap-means-two-things.md, test:test_provider_fields.py |
| .copilot-last-chance-keeps-verified-models.py | 2026-10-04 | 2026-10-04 | 197 | touched in last 3 days (2026-10-04) |
| .copilot-models-are-verified-by-a-call.py | 2026-10-04 | 2026-10-04 | 461 | touched in last 3 days (2026-10-04) |
| .core-manifest-v2.py | 2026-09-10 | 2026-09-10 | 133 | referenced by code:rig-hv-pull |
| .deferring-a-repair-is-backwards.py | 2026-09-21 | 2026-09-21 | 178 | referenced by proposed:rig-model-2026-09-21-a-dead-lane-stays-dead-for-an-hour-and-nothing-rolls-it-back.md |
| .deny-generated-reads-hook.py | 2026-09-30 | 2026-09-30 | 52 | referenced by proposed:rig-canvas-2026-09-29-a-room-reads-whole-large-files-into-a-small-models-context.md |
| .deny-lifetime-demo.py | 2026-09-21 | 2026-09-21 | 280 | referenced by kept rig file .a-deny-that-never-expires-is-a-rig-that-forgets.py |
| .deploy-refuses-a-no-op.py | 2026-09-15 | 2026-09-15 | 50 | referenced by kept rig file .a-class-name-is-not-a-cause.py |
| .fetch-events-filters-kinds-itself.py | 2026-09-27 | 2026-09-27 | 39 | referenced by test:test_patch_scripts.py |
| .fewer-gateway-restarts.py | 2026-09-23 | 2026-09-23 | 509 | referenced by proposed:rig-host-2026-09-23-every-gateway-restart-is-a-full-outage-for-its-whole-drain.md |
| .gateway-chains-overrun-and-strong-repeats-the-room-model.py | 2026-10-03 | 2026-10-03 | 195 | touched in last 3 days (2026-10-03) |
| .gateway-no-stall-lane-wait-and-latency-plan.py | 2026-10-04 | 2026-10-04 | 1806 | touched in last 3 days (2026-10-04) |
| .github-copilot-last-hope.py | 2026-10-04 | 2026-10-04 | 1224 | touched in last 3 days (2026-10-04) |
| .goal-watch-keeps-measuring-dead-rooms-skrun.py | 2026-10-03 | 2026-10-03 | 139 | touched in last 3 days (2026-10-03) |
| .lane-never-empty.py | 2026-09-21 | 2026-09-21 | 213 | referenced by proposed:rig-model-2026-09-21-a-dead-lane-stays-dead-for-an-hour-and-nothing-rolls-it-back.md |
| .lanebench.py | 2026-09-10 | 2026-09-10 | 78 | referenced by skilldoc:log.md |
| .litellm-timeout-stop-shrink.py | 2026-09-14 | 2026-09-14 | 61 | referenced by kept rig file .prisma-write-engine-attribute-fix.py |
| .llm-stats-agrees-with-the-policy.py | 2026-09-22 | 2026-09-22 | 206 | referenced by proposed:rig-model-2026-09-22-the-spend-log-has-four-answers-for-who-served-this-call.md |
| .mistral-prompt-cache-key.py | 2026-10-03 | 2026-10-03 | 113 | touched in last 3 days (2026-10-03) |
| .nothing-reboots-the-hypervisor-pvestatd-probe.py | 2026-09-13 | 2026-09-13 | 598 | referenced by code:rig-hv-pull |
| .nothing-reboots-the-hypervisor-watchdog.py | 2026-09-13 | 2026-09-13 | 584 | referenced by code:rig-hv-pull, proposed:rig-host-2026-09-21-the-only-tool-that-can-start-vm-105-runs-on-vm-105.md |
| .one-project-limit-2026-10-04.py | 2026-10-04 | 2026-10-04 | 195 | touched in last 3 days (2026-10-04) |
| .paid-money-is-spent-only-by-an-explicit-last-rung-devtools.py | 2026-09-30 | 2026-09-30 | 498 | referenced by test:test_last_chance_patch.py |
| .paid-money-is-spent-only-by-an-explicit-last-rung-gateway.py | 2026-09-30 | 2026-09-30 | 1318 | referenced by test:test_last_chance_patch.py |
| .panel-batch-5-2026-10-04.py | 2026-10-04 | 2026-10-04 | 394 | touched in last 3 days (2026-10-04) |
| .panel-live-review-1-2026-10-04.py | 2026-10-04 | 2026-10-04 | 285 | touched in last 3 days (2026-10-04) |
| .panel-live-review-2-2026-10-04.py | 2026-10-04 | 2026-10-04 | 322 | touched in last 3 days (2026-10-04) |
| .panel-live-review-3-2026-10-04.py | 2026-10-04 | 2026-10-04 | 376 | touched in last 3 days (2026-10-04) |
| .panel-now-2026-10-04.py | 2026-10-04 | 2026-10-04 | 495 | touched in last 3 days (2026-10-04) |
| .panel-now-carrier-2026-10-04.py | 2026-10-04 | 2026-10-04 | 156 | touched in last 3 days (2026-10-04) |
| .panel-projects-2026-10-04.py | 2026-10-04 | 2026-10-04 | 371 | touched in last 3 days (2026-10-04) |
| .panel-providers-settings-2026-10-04.py | 2026-10-04 | 2026-10-04 | 156 | touched in last 3 days (2026-10-04) |
| .panel-task-2026-10-04.py | 2026-10-04 | 2026-10-04 | 543 | touched in last 3 days (2026-10-04) |
| .per-model-capacity-beats-a-blended-provider-figure.py | 2026-09-27 | 2026-09-27 | 328 | referenced by proposed:rig-model-2026-09-22-the-allowance-counter-cannot-see-a-real-quota-refusal.md |
| .pilot-trim-and-cache-hooks.py | 2026-09-27 | 2026-09-27 | 101 | referenced by proposed:rig-canvas-2026-09-27-pilot-trim-observations-and-cache-reads.md |
| .presiding-service-for-planning-and-review-devtools.py | 2026-10-04 | 2026-10-04 | 285 | touched in last 3 days (2026-10-04) |
| .presiding-service-for-planning-and-review-gateway.py | 2026-10-04 | 2026-10-04 | 1040 | touched in last 3 days (2026-10-04) |
| .preview-state-words.py | 2026-09-27 | 2026-09-27 | 31 | referenced by test:test_patch_scripts.py |
| .prisma-write-engine-attribute-fix.py | 2026-09-14 | 2026-09-14 | 91 | referenced by proposed:rig-model-2026-09-23-two-local-litellm-fixes-block-the-next-upgrade.md |
| .quota-gate-holds-a-throttled-model.py | 2026-10-04 | 2026-10-04 | 389 | touched in last 3 days (2026-10-04) |
| .reviewer-respawn-cap.py | 2026-09-22 | 2026-09-22 | 284 | referenced by proposed:rig-bridge-2026-09-22-a-reviewer-is-watched-by-nothing.md |
| .rig-bridge-2026-09-27-the-topic-liveness-probe-logs-its-own-success-as-an-error.py | 2026-09-27 | 2026-09-27 | 181 | referenced by proposed:rig-bridge-2026-09-27-the-topic-liveness-probe-logs-its-own-success-as-an-error.md |
| .rig-host-2026-09-14-install-application-via-compose.py | 2026-09-15 | 2026-09-15 | 153 | referenced by proposed:rig-host-2026-09-14-sk-run-install-for-an-application-runs-npm-ci-in-an-empty-directory.md |
| .rig-host-2026-09-29-the-notice-feed-repeats-itself-cleanup.py | 2026-09-29 | 2026-09-29 | 129 | referenced by proposed:rig-host-2026-09-29-the-notice-feed-repeats-itself.md, test:test_the_notice_feed_repeats_itself.py |
| .rig-prompts-2026-10-04-devtools.py | 2026-10-04 | 2026-10-04 | 229 | touched in last 3 days (2026-10-04) |
| .rig-stale-holds-exits-zero-after-a-report.py | 2026-10-03 | 2026-10-03 | 88 | touched in last 3 days (2026-10-03) |
| .rig-update.py | 2026-09-23 | 2026-09-24 | 168 | referenced by code:rig-update, proposed:rig-host-2026-09-23-rig-update-reaches-the-hypervisor-by-hand.md, skilldoc:SETUP-NEW-RIG.md |
| .room-burn-2026-10-04.py | 2026-10-04 | 2026-10-04 | 145 | touched in last 3 days (2026-10-04) |
| .room-lanes-collapsed-to-one-deployment.py | 2026-10-04 | 2026-10-04 | 606 | touched in last 3 days (2026-10-04) |
| .room-list-reads-at-a-glance.py | 2026-09-22 | 2026-09-22 | 811 | referenced by proposed:rig-bridge-2026-09-22-telegram-room-cards-carry-no-lane-verdict-or-cause.md |
| .router-rate-limit-errors-drop-their-own-name.py | 2026-09-16 | 2026-09-16 | 166 | referenced by proposed:rig-model-2026-09-15-the-routers-own-pre-call-check-races-across-a-fallback-chain.md |
| .settings-s01-s03-2026-10-04.py | 2026-10-04 | 2026-10-04 | 666 | touched in last 3 days (2026-10-04) |
| .snippet-lane-config.py | 2026-09-23 | 2026-09-24 | 199 | referenced by proposed:rig-canvas-2026-09-24-a-subtask-with-a-fresh-context-and-its-own-test-loop.md, skilldoc:implementer.md |
| .snippet-lane-model-plan.py | 2026-09-23 | 2026-09-23 | 91 | referenced by proposed:rig-model-2026-09-23-small-jobs-go-to-small-providers.md |
| .the-daily-evidence-run-overwrites-the-usage-file.py | 2026-09-23 | 2026-09-23 | 214 | referenced by proposed:rig-model-2026-09-23-the-four-task-bench-is-measured-weekly-and-kept-by-nobody.md |
| .the-fixed-prefix-fits-the-condenser-window.py | 2026-10-04 | 2026-10-04 | 442 | touched in last 3 days (2026-10-04) |
| .the-local-model-has-one-window.py | 2026-09-23 | 2026-09-23 | 415 | referenced by code:local_window.py |
| .the-local-model-moves-out-of-the-gateway-container.py | 2026-09-22 | 2026-09-22 | 154 | referenced by proposed:rig-host-2026-09-22-the-local-model-shares-a-container-with-the-proxy-every-room-needs.md |
| .the-panel-is-where-a-card-lives.py | 2026-09-24 | 2026-09-24 | 780 | referenced by proposed:rig-bridge-2026-09-24-the-bridge-does-no-room-work-without-a-bot-token.md |
| .the-review-to-fix-loop-runs-by-itself.py | 2026-09-27 | 2026-09-27 | 268 | referenced by proposed:rig-panel-2026-09-26-a-project-can-be-set-to-review-and-merge-its-rooms-by-itself.md, test:test_patch_scripts.py |
| .worktree-gc-can-finish.py | 2026-09-22 | 2026-09-22 | 441 | referenced by code:sk-worktree, proposed:rig-host-2026-09-21-the-only-tool-that-can-start-vm-105-runs-on-vm-105.md |
| AGENTS.md | 2026-09-10 | 2026-09-10 | 44 | reusable tool/asset/doc |
| README-mega-sync.md | 2026-09-10 | 2026-09-21 | 139 | reusable tool/asset/doc |
| a-cooled-out-lane-is-not-dispatched-onto.py | 2026-09-22 | 2026-09-22 | 124 | referenced by proposed:rig-model-2026-09-22-the-allowance-counter-cannot-see-a-real-quota-refusal.md |
| a-guessed-allowance-pauses-a-provider-gateway.py | 2026-10-04 | 2026-10-04 | 451 | touched in last 3 days (2026-10-04) |
| a-roomkey-profile-does-not-outlive-its-room.py | 2026-09-22 | 2026-09-22 | 222 | referenced by code:review-server |
| a-stale-refusal-ends-devtools.py | 2026-10-04 | 2026-10-04 | 496 | touched in last 3 days (2026-10-04) |
| a-task-chooses-its-own-agent-profile.py | 2026-09-22 | 2026-09-22 | 412 | referenced by code:review-server |
| a-write-and-the-preview-after-it-plan-the-same-lanes-gateway.py | 2026-10-04 | 2026-10-04 | 278 | touched in last 3 days (2026-10-04) |
| applied/2026-09/.gtt-beside-guest-memory-hypervisor.py | 2026-09-23 | 2026-09-29 | 174 | referenced by proposed:rig-host-2026-09-23-the-hypervisor-guard-lives-in-an-installer-string-not-in-the-pull.md |
| applied/2026-09/.the-weekly-score-dies-on-a-service-it-does-not-list.py | 2026-09-23 | 2026-09-29 | 145 | referenced by proposed:rig-model-2026-09-23-the-four-task-bench-is-measured-weekly-and-kept-by-nobody.md |
| bridge-outcome-reaches-the-topic.py | 2026-09-13 | 2026-09-13 | 330 | referenced by code:reviewer.py |
| bridge-task-outcome.py | 2026-09-13 | 2026-09-13 | 248 | referenced by code:bridge.py |
| canvas-followup.py | 2026-09-10 | 2026-09-10 | 116 | referenced by code:canvas-dispatch-19d.py |
| condenser-lives-on-the-agent-profile.py | 2026-09-13 | 2026-09-13 | 167 | referenced by proposed:rig-canvas-2026-09-29-a-room-resends-sixteen-million-tokens-per-fix-round.md, skilldoc:agent-rules.md |
| core-manifest.py | 2026-09-10 | 2026-09-22 | 167 | reusable tool/asset/doc |
| critical-notices-and-daily-health-devtools.py | 2026-10-05 | 2026-10-05 | 513 | touched in last 3 days (2026-10-05) |
| critical-notices-and-daily-health-gateway.py | 2026-10-05 | 2026-10-05 | 368 | touched in last 3 days (2026-10-05) |
| critical-notices-and-daily-health-hypervisor.py | 2026-10-05 | 2026-10-05 | 1017 | touched in last 3 days (2026-10-05) |
| dash.css | 2026-09-10 | 2026-09-10 | 49 | reusable tool/asset/doc |
| install.py | 2026-09-10 | 2026-09-29 | 19 | reusable tool/asset/doc |
| learn-each-models-real-limit-from-its-429-devtools.py | 2026-10-04 | 2026-10-04 | 340 | touched in last 3 days (2026-10-04) |
| learn-each-models-real-limit-from-its-429-gateway.py | 2026-10-04 | 2026-10-04 | 845 | touched in last 3 days (2026-10-04) |
| learn-each-models-real-limit-from-its-429-hypervisor.py | 2026-10-04 | 2026-10-04 | 315 | touched in last 3 days (2026-10-04) |
| make-core.sh | 2026-09-10 | 2026-09-14 | 217 | reusable tool/asset/doc |
| make-public.sh | 2026-09-10 | 2026-09-10 | 138 | reusable tool/asset/doc |
| make-rig.sh | 2026-09-14 | 2026-09-14 | 308 | reusable tool/asset/doc |
| mcp/README.md | 2026-09-27 | 2026-10-04 | 163 | reusable tool/asset/doc |
| mcp/hosts.toml | 2026-09-27 | 2026-10-04 | 242 | reusable tool/asset/doc |
| mcp/rig_ops.py | 2026-09-27 | 2026-10-04 | 1216 | reusable tool/asset/doc |
| messenger.py | 2026-09-10 | 2026-09-10 | 234 | referenced by code:review-server |
| model-lane-smoke | 2026-09-27 | 2026-09-30 | 232 | reusable tool/asset/doc |
| notes/kontrl-shift-deviations-travelTo-variant.patch | 2026-09-10 | 2026-09-10 | 24 | reusable tool/asset/doc |
| notes/review-server.py | 2026-09-10 | 2026-09-10 | 598 | reusable tool/asset/doc |
| notes/visual/header-crop.png | 2026-09-10 | 2026-09-10 | 9 | reusable tool/asset/doc |
| notes/visual/header-expected-over-actual.png | 2026-09-10 | 2026-09-10 | 3449 | reusable tool/asset/doc |
| notes/visual/landing-actual.png | 2026-09-10 | 2026-09-10 | 2078 | reusable tool/asset/doc |
| notes/visual/landing-diff.png | 2026-09-10 | 2026-09-10 | 1664 | reusable tool/asset/doc |
| notes/visual/landing-expected.png | 2026-09-10 | 2026-09-10 | 2071 | reusable tool/asset/doc |
| one-start-gate-devtools.py | 2026-10-04 | 2026-10-04 | 446 | touched in last 3 days (2026-10-04) |
| panel-smoke | 2026-09-27 | 2026-09-27 | 162 | reusable tool/asset/doc |
| panel.css | 2026-09-10 | 2026-09-10 | 204 | reusable tool/asset/doc |
| panel.js | 2026-09-10 | 2026-09-10 | 578 | reusable tool/asset/doc |
| panelauth.py | 2026-09-10 | 2026-09-10 | 73 | referenced by proposed:rig-host-2026-09-29-five-scripts-read-the-panel-token-file-by-hand.md |
| parameterise-compose.py | 2026-09-10 | 2026-09-13 | 77 | referenced by code:compose.yaml |
| piejs-headless-demo.html | 2026-09-10 | 2026-09-10 | 237 | reusable tool/asset/doc |
| pilot-obs-measure.py | 2026-09-27 | 2026-10-04 | 150 | touched in last 3 days (2026-10-04) |
| pilot-room-flag.py | 2026-09-27 | 2026-09-27 | 86 | referenced by code:dedupe-reads.py, proposed:rig-canvas-2026-09-27-pilot-trim-observations-and-cache-reads.md |
| prefix-measure.py | 2026-10-04 | 2026-10-04 | 222 | touched in last 3 days (2026-10-04) |
| provider-map-s01-s03.py | 2026-10-04 | 2026-10-04 | 267 | touched in last 3 days (2026-10-04) |
| providers-page.html | 2026-09-10 | 2026-09-10 | 465 | reusable tool/asset/doc |
| publish-audit-language-directive-rule.py | 2026-09-13 | 2026-09-13 | 208 | reusable tool/asset/doc |
| publish-audit.py | 2026-09-10 | 2026-09-15 | 719 | reusable tool/asset/doc |
| publish-audit.sh | 2026-09-10 | 2026-09-10 | 42 | reusable tool/asset/doc |
| quota-gate-holds-every-429.py | 2026-10-04 | 2026-10-04 | 386 | touched in last 3 days (2026-10-04) |
| registry-v2.py | 2026-09-10 | 2026-09-10 | 160 | referenced by kept rig file publish-audit.py |
| review-page.html | 2026-09-10 | 2026-09-10 | 563 | reusable tool/asset/doc |
| review.css | 2026-09-10 | 2026-09-10 | 146 | reusable tool/asset/doc |
| rig-manifest.py | 2026-09-14 | 2026-09-23 | 431 | reusable tool/asset/doc |
| rigcore-move | 2026-09-29 | 2026-09-30 | 63 | reusable tool/asset/doc |
| rigcore-move-check | 2026-09-29 | 2026-09-29 | 57 | reusable tool/asset/doc |
| routehealth.py | 2026-09-10 | 2026-09-10 | 75 | referenced by kept rig file install.py |
| run-tests | 2026-09-27 | 2026-10-04 | 124 | reusable tool/asset/doc |
| settings-page.html | 2026-09-10 | 2026-09-10 | 256 | reusable tool/asset/doc |
| skills/fix-serverkit-db-fact.py | 2026-09-10 | 2026-09-10 | 38 | reusable tool/asset/doc |
| skills/fix-ws-tests-db.py | 2026-09-10 | 2026-09-10 | 37 | reusable tool/asset/doc |
| skills/ws-grounding-SKILL.md | 2026-09-10 | 2026-09-10 | 119 | reusable tool/asset/doc |
| split-inventory.py | 2026-09-10 | 2026-09-10 | 107 | reusable tool/asset/doc |
| test-slots-clean-up-after-themselves-devtools.py | 2026-10-05 | 2026-10-05 | 804 | touched in last 3 days (2026-10-05) |
| the-dispatch-gate-reads-the-gateways-holds-devtools.py | 2026-10-04 | 2026-10-04 | 877 | touched in last 3 days (2026-10-04) |
| the-dispatch-gate-reads-the-gateways-holds-gateway.py | 2026-10-04 | 2026-10-04 | 432 | touched in last 3 days (2026-10-04) |
| the-test-slot-knobs-leave-the-work-card-devtools.py | 2026-10-05 | 2026-10-05 | 236 | touched in last 3 days (2026-10-05) |
| thought-signature-400-gateway.py | 2026-10-04 | 2026-10-04 | 400 | touched in last 3 days (2026-10-04) |
| topic-cleanup-20260929.py | 2026-09-29 | 2026-09-29 | 401 | referenced by proposed:rig-bridge-2026-09-29-a-task-gets-many-telegram-topics.md |
| widening-takes-only-links-with-evidence-gateway.py | 2026-10-04 | 2026-10-04 | 343 | touched in last 3 days (2026-10-04) |

### pending (4)

| name | added | last | lines | evidence / reason |
|---|---|---|---|---|
| applied/2026-09/changed-files-gate-bridge.README.md | 2026-09-29 | 2026-09-29 | 17 | applied README/index |
| applied/2026-09/changed-files-gate-review-server.README.md | 2026-09-29 | 2026-09-29 | 17 | applied README/index |
| applied/2026-09/rig-autodispatch-2026-09-27-breaker-replaces-cap-and-gap.README.md | 2026-09-29 | 2026-09-29 | 19 | applied README/index |
| applied/2026-09/validate-refused-is-not-a-fail.README.md | 2026-09-29 | 2026-09-29 | 17 | applied README/index |
