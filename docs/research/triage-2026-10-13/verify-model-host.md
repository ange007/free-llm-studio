# Verification of the non-keep rows in rig-model.md and host-apphost.md (2026-10-13)

Independent check of every row whose verdict is done, obsolete, duplicate or merge (41 rows: 33 in
`rig-model.md`, 8 in `host-apphost.md`). Method: each task's acceptance read in full, the cited code read at
HEAD (0bd5d75e (archive: «gateway: a link that cannot finish in the time left is not opened…»)), and live read-only checks on gateway, devtools, apphost and hypervisor. Repo/live md5 parity
was checked for the gateway files these verdicts rest on: provider_map.py, model-daily-cap, model-usage-json,
provider-state, lane_wait.py, quota_gate.py, plan_gate.py, strip_thinking.py, litellm-reload, model-guard,
lane_policy.py and all of modelplan/*.py are identical to the live copies. chain_deadline.py and latency_plan.py
differ because HEAD's chain-skip commit is not installed yet. The live modelplan release is ee15276df613 (archive: «Merge commit '14884233' into fix/flaky-tests»), from
2026-10-12. rigcore/panel/allowance.py on devtools matches the repo.

## rig-model.md

| file | triage verdict | call | corrected verdict | reason |
|---|---|---|---|---|
| rig-model-01-head-ignores-ranking | obsolete | confirm | | The 2026-09-04 measurement and the model names are stale. Heads now come from `head_order` (ordering.py:90), and `lead_reasons`/`floor_reason` give the reason the acceptance asks for. |
| rig-model-04-provider-candidates-2026-09-14 | merge → rig-model-04-more-free-capacity | confirm | | The target exists in docs/TASKS/. The merge must carry the Cerebras correction: providers-registry.json:314-325 still says "free tier, 14.4k/day", while the research says it is a card-required $5 trial. |
| 09-15 a-resumed-room-on-plan-makes-no-tool-calls | obsolete | confirm | | The observability half is met by `hold_stranded_lane`. A measured tool failure now excludes a model from every room or decisive lane (eligibility.py `capability_barred`). The empty-reply case lives on in the kept P0 plan-lane-answers-empty task. |
| 09-15 seven-tables-agree-on-nothing-about-a-prefix | done | confirm | | provider_map.py exists and is live. `PROVIDER_ALIAS`, `ROUTER_PREFIXES` and `BUCKET` are gone. The s02 acceptance grep returns nothing outside the registry. |
| 09-15 routers-own-pre-call-check-races | obsolete | confirm | | rpm_gate.py is deleted. lane_wait.py re-walks an exhausted chain inside its deadline, so a straggler that hits "no deployment" now waits instead of failing. That satisfies option (b) of the acceptance. |
| 09-21 a-dead-lane-stays-dead-for-an-hour | done | confirm | | Items 1 and 2 were shipped and proven. Item 3's premise was wrong: providers.yaml shows the 100% failure belonged to the NIM route. policy-drift:120-123 now honours `tiers:` scope, the same as model-plan. |
| 09-21 health-probes-burn-a-third-of-the-daily-quota | done | confirm | | `rig_is_idle` (model-guard:683/729) is live. model-health reads the spend log and does not probe. widen, deny-recheck and guard-sweep run once a night. The <5% Gemini idle-day figure was not re-measured. |
| 09-22 a-half-hour-cap-cannot-guard-a-twenty-a-day-quota | obsolete | confirm | | quota_gate.py holds a model on its first 429 (a PerDay quota until its reset) and learns per-day limits into model-limits.json. That replaces the cap mechanism this task was about. |
| 09-22 each-service-has-its-own-limit-shape | obsolete | confirm | | quota-watch/quota_state now carry each provider's own windows (live: opencode-go rolling/weekly/monthly). The panel quota block skips a provider with no window, so it never shows a false "plenty". Showing "unknown" for unmetered providers is left to the kept read-the-account-kind task. |
| 09-22 the-allowance-counter-cannot-see-a-real-quota-refusal | done | confirm | | rig-autodispatch's budget gate reads `cooldowns.holds` and names the held link. The live journal for 2026-10-13 shows "5 of 5 link(s) can take a room now (gemini-3.1-flash-lite (google); a hold shorter than 3 min...)". |
| 09-22 where-the-days-66-million-tokens-went | obsolete | confirm | | A one-day measurement. The per-room token metric is part of the kept rate-by-outcomes task. |
| 09-23 google-flash-lite-for-small-requests-is-unmeasured | obsolete | confirm | | It asks for a bench of one named model on a hand-made lane. Allowances are now learned from 429s (quota_gate `limits_from_429`). Small-request routing is in the kept allocation task. |
| 09-23 small-jobs-go-to-small-providers | obsolete | confirm | | The pilot failed its own acceptance. The leftover hand lane (config.yaml:286-349 `snippet`*, `hand_lane` in modelplan/limits.py:210-217, the stopped /opt/stacks/snippet-mcp) is still there, but the kept allocation task names it ("The hand-written `snippet` lane is planned like the others"). |
| 09-23 the-local-fallback-is-a-thinking-model | merge → 09-24 catalogue task | confirm | | config.yaml:512/597/618 still hold the `ollama_chat/qwen3:4b` fallback rows. The catalogue task replaces them with granite, which removes this problem. |
| 09-23 the-local-lanes-serve-models-that-cannot-call-a-tool | done | confirm | | code-local, fast-local and agent serve granite4:tiny-h (config.yaml:107/119/131/365). The three fallback rows that are left belong to the kept catalogue task. |
| 09-23 the-planner-never-sees-a-heads-real-latency-tail | done | confirm | | evidence.py:167-221 has `latency_record`, `head_p95_limit`, `slow_tail` and the "p50 .. p95 .." text, and it is live. |
| 09-23 the-planner-reshuffles-equal-fallbacks-on-every-run | done | **reject** | merge into 10-11 rewrites task (kept) | The first half is met (`stable_key`, ordering.py:373). The second half, "24 h with no restart whose only delta is a fallback reorder", was never run, and live restarts are still 19-26 a day (see the 10-11 row). It belongs with the restart-churn task. |
| 09-23 the-two-best-rated-nim-models-time-out | obsolete | confirm | | A transient that names two models. The tool probe now treats a timeout on a head that was seen answering as slow (tool_probe.py:659 comment). Kimi/glm slowness was re-measured on 10-04. |
| 09-23 two-local-litellm-fixes-block-the-next-upgrade | done | confirm | | The acceptance is met: litellm-local-fixes is installed on the hypervisor (/usr/local/lib/rig-update/), and rig-update accepts `--post-install` and was proven on a throwaway. The actual upgrade is the owner's run. |
| 09-24 a-chain-has-no-wall-clock | done | confirm | | chain_deadline (240 s budget, per-attempt timeout capped) and lane_wait are wired in the live config.yaml:1821-1826. |
| 09-27 a-router-cooldown-has-no-success-based-early-lift | obsolete | confirm | | The file itself says "reject it at triage if P2 is installed". lane_wait.py is installed (md5 matches). |
| 09-29 escalation-has-no-model-stronger | merge → 10-03 lanes-serve-their-weakest-model | confirm | | The target covers escalation that re-serves the same model, and it is kept P1. |
| 09-29 model-plan-is-4500-lines-in-one-script | done | confirm | | model-plan is now 230 lines. The logic lives in modelplan/ (21 modules, live, md5 parity). |
| 09-30 bifrost-versus-litellm-measured | obsolete | confirm | | The real reason is docs/research/2026-10-04-gateway-replacement-options.md §5, which answered the go/no-go: stay on LiteLLM. A Bifrost shadow, if ever wanted, attaches to the kept gateway-front task. |
| 09-30 nobody-draws-conclusions-from-the-failure-data | merge → 09-29 rate-by-outcomes | confirm | | Part A overlaps the target: model-outcomes uses a Wilson bound with infra excluded, read by lane_rules.py:117. The merge must append Part B (the weekly analyst) and the shadow period with "collecting (n/10)". Neither is in the target text today. |
| 10-03 kimi-k3s-hang-denial-may-have-been-the-sdk-retry | done | confirm | | 2561f95b (archive: «docs: kimi-k3 and glm-5.3 re-measured without SDK retries - still too…») re-measured without SDK retries. The denial stands, with the numbers in the file. |
| 10-04 provider-map-s02-delete-the-other-copies | done | confirm | | The acceptance grep finds nothing outside the registry, and the files are live. The fixture before/after diff was not re-run. |
| 10-04 the-panel-shows-paused-providers-with-a-return-time | done | confirm | | allowance.py (live) lists quota-replan `waiting` as spent until a time, and tests/test_panel_allowance.py exists. Gaps left: `next_check`, `why` and the `permanent` rows are not shown. These are cosmetic. |
| 10-05 a-used-up-subscription-cannot-be-probed | obsolete | confirm | | Verified live, not just by date. The opencode-go monthly window reads 12% after the reset, and the provider is now paced ("today's pace: 4 of 3.07 percent", plan-membership `quota_spent`). The reset path worked. |
| 10-05 one-lane-setting-per-price-class | done | confirm | | Live providers.yaml has only `lanes:` and none of paid/lead/last_chance/last_hope. lane_policy.py is live and matches the repo. |
| 10-06 a-plan-write-restarts-the-proxy-149-times | duplicate → 10-11 | **reject** | merge into 10-11 (kept P1) | The target is not done (next row), so marking this one a duplicate throws both away. Its separate items are still open: a restart rate limit per hour as policy data, a published per-day restart count, and applying changes without a restart where LiteLLM allows it. |
| 10-07 allocation-wave-2-no-hand-written-names | merge → 10-07 allocated-by-measured-need | confirm | | `agent_unfit` (eligibility.py:319-325) and `exclude_providers` remain. Wave 2 is part of the kept target. |
| 10-11 model-plan-rewrites-the-lane-membership-about-once-an-hour | done | **reject** | keep P1 | The hysteresis (a1d47701 (archive: «feat: stable lanes S2 - a live lane member leaves for a reason, not a…»), 2026-10-11) is live, but the acceptance is unmet. Live `journalctl -t litellm-reload-why` "restarted and ready" lines with why=model-plan: 10-08 5, 10-09 12, 10-10 21, 10-11 19, 10-12 26, and 10-13 already ≥3 by 11:38. That is about 165 in the last 7 days and rising after the install, against the target of fewer than 40 per 7 days. The cause is still unknown. |

## host-apphost.md

| file | triage verdict | call | corrected verdict | reason |
|---|---|---|---|---|
| apphost 09-23 a-demo-rebuilds-on-change-only-if-measured | merge → 09-28 merge-leaves-the-demo-stale | confirm | | The target states it is "the measured need the watcher task asked for", and it is kept P1. |
| apphost 09-23 bridge-and-panel-still-read-only-rig-deploy | done | confirm | | `grep .rig/deploy` finds nothing in bridge.py. The two review-server hits (5356, 5874) are comments. The behaviour comes from project-shapes. |
| apphost 09-23 owner-commits-the-demo-files-in-pie-js-and-poster-gen | done | **reject** | keep P2 (poster-gen only) | The pie-js half is done (no `.rig`/`.freellm`/compose.demo.yaml entries), and poster-gen's `.freellm/deploy` is committed. Acceptance 3 is unmet. Live /opt/stacks/poster-gen-demo mounts only `poster-gen/demo:/app`, while demo.php and ajax.php `require_once '../src/...'`, so they still die. No poster-gen-demo container is running, and poster-gen has no compose.demo.yaml. |
| host 09-14 sk-run-install-for-an-application-runs-npm-ci-in-an-empty-directory | done | confirm | | Routing goes through the app's compose (sk-run:1874-1882). The live libs/vicus and libs/kontrl strays are gone. The "real package count" proof is blocked by kontrl's arborist crash, which is a separate kept task, not a sk-run fault. |
| host 09-22 the-local-model-shares-a-container-with-the-proxy | done | confirm | | CT 110 is running. On the gateway, ollama is inactive, ollama-remote.socket holds :11434, and open-webui and the models were removed (09-23). The only gap is a latency proof taken during a real room turn rather than via /health/liveliness. That is low value. |
| host 09-23 every-gateway-restart-is-a-full-outage | merge → host 10-04 front on the gateway port | confirm | | The front task's text says it "absorbs Option A of the restart-outage task". Live litellm still listens directly on 0.0.0.0:4000. |
| host 10-05 back-up-what-cannot-be-rebuilt-not-the-whole-guest | done | **reject** | keep P2 (narrowed to acceptance 8-9) | rig-backup is installed and runs nightly on hypervisor, gateway and apphost; snapshots exist, offsite-watch runs on apphost, and SETUP-NEW-RIG.md §4a-5 is written. Still open: (8) the rebuild drill repeated with restic as the source, which the file itself says "still has to be repeated"; (9) the vzdump change. `rig-nightly` still dumps 110,104,109,105 every night next to the new `rig-weekly`, the drop step "guarded, not run" was never run, the 192 h stale-check limit is not set, and the pool is at 69.8%. That is the 52 GB this task exists to remove. |
| host 10-11 docker-runs-out-of-address-pools-at-31-networks | done | confirm | | Already in docs/TASKS/done/. Live daemon.json has `default-address-pools 10.200.0.0/16 size 24`, and there are 22 networks. |

## Counts

- Verified: 41 (rig-model 33, host-apphost 8).
- Confirmed: 36.
- Rejected: 5.
  - rig-model-2026-10-11-model-plan-rewrites-the-lane-membership-about-once-an-hour: done → keep P1.
  - rig-model-2026-10-06-a-plan-write-restarts-the-proxy-149-times-in-72-hours: duplicate → merge into the kept 10-11 task, with its rate-limit and restart-count items.
  - rig-model-2026-09-23-the-planner-reshuffles-equal-fallbacks-on-every-run: done → merge into the kept 10-11 task.
  - rig-apphost-2026-09-23-owner-commits-the-demo-files-in-pie-js-and-poster-gen: done → keep P2, poster-gen demo only.
  - rig-host-2026-10-05-back-up-what-cannot-be-rebuilt-not-the-whole-guest: done → keep P2, acceptance 8-9 only (restic drill, vzdump drop).
- Merge notes for confirmed rows: the provider-candidates merge must carry the Cerebras registry correction, and the nobody-draws merge must append Part B (the weekly analyst) and the shadow period to its target.
