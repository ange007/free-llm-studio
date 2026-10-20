# Triage of docs/TASKS/proposed/rig-model* (81 files), 2026-10-13

Base: HEAD = branch `installed`. Verdicts come from reading each task and checking the current code. Rows marked "unverified" were not fully confirmed. Evidence was gathered by four read-only passes; the lead spot-checked provider-audit, the master_key copies, the model-repair flock, the kimi re-measure commit 2561f95b and that merge targets exist.

Columns: file | verdict | P (keep) | hours (keep) | evidence | target.

| file | verdict | P | h | evidence | target |
|---|---|---|---|---|---|
| rig-model-01-head-ignores-ranking.md | obsolete | | | 2026-09-04 measurement stale; heads now chosen by `head_order` modelplan/ordering.py:90 (e17bff5d); cited chains gone | |
| rig-model-04-provider-candidates-2026-09-14.md | merge | | | Research deliverable for rig-model-04; providers-registry.json:307-325 cerebras correction never applied | docs/TASKS/rig-model-04-more-free-capacity.md |
| rig-model-2026-09-15-a-fallback-tails-calls-count-is-our-own-health-check-not-real-traffic.md | keep | P2 | 1.5 | provider-state `spend_today()` ~222-262 does not exclude/label master-key llm-verify rows | |
| rig-model-2026-09-15-a-resumed-room-on-plan-makes-no-tool-calls-at-all.md | obsolete | | | Single-room incident; observability covered by `hold_stranded_lane` room-outcome-audit:979; tool-failing models excluded modelplan/eligibility.py:329 | |
| rig-model-2026-09-15-a-route-that-no-longer-exists-should-leave-the-catalogue-not-live-in-the-policy.md | keep | P2 | 3 | providers.yaml:537-546,654-660 still carry structural denies of retired routes; model-prune handles aliases only | |
| rig-model-2026-09-15-declared-tool-support-past-openrouter.md | keep | P2 | 3 | `tools_declared` only from openrouter-tools-declared; provider-discover:168-172 writes separate `tools_claimed` (unverified for nim/opencode-go) | |
| rig-model-2026-09-15-seven-tables-agree-on-nothing-about-a-prefix.md | done | | | provider_map.py (b525c8bc); PROVIDER_ALIAS gone; twin done/rig-model-2026-10-04-provider-map-s02-delete-the-other-copies.md | |
| rig-model-2026-09-15-the-coding-axis-is-the-thinnest-slice-of-the-quality-index.md | keep | P2 | 4 | quality-index.json 258/544 entries have `coding`; only coverage half remains (imputed marker exists) | |
| rig-model-2026-09-15-the-routers-own-pre-call-check-races-across-a-fallback-chain.md | obsolete | | | rpm_gate.py deleted, replaced by lane_wait.py:45; race only over-admits; quota_gate.py filters held deployments | |
| rig-model-2026-09-15-widening-the-pool-is-a-nightly-habit-not-an-answer-to-a-collapse.md | keep | P2 | 4 | modelplan/stability.py `widen_lane` relaxes rules, no on-demand probe; marginal, conflicts with no-probes-on-idle (unverified) | |
| rig-model-2026-09-21-a-capability-deny-looks-perfect-to-every-counter-we-have.md | keep | P1 | 6 | model-daily-cap:299 `LIFT_KINDS=(KIND_STRUCTURAL,)`; capability denies only listed as due; 15 `capability` entries in providers.yaml | |
| rig-model-2026-09-21-a-dead-lane-stays-dead-for-an-hour-and-nothing-rolls-it-back.md | done | | | Items 1-2 shipped (task Done section), `DEFER_MAX` litellm-reload:280 = 150 s; item 3 stale (providers.yaml:433-448) | |
| rig-model-2026-09-21-a-probe-asks-a-model-that-just-answered-a-real-request.md | keep | P2 | 2 | model-guard `live_traffic` (639) covers lane level; model-context-bench/model-widen lack per-route "served ok" skip. Residual only | |
| rig-model-2026-09-21-health-probes-burn-a-third-of-the-daily-quota-on-an-idle-rig.md | done | | | model-guard `rig_is_idle` :672-735 (ed6316d1); budget_gate.py used by model-guard:77, model-context-bench:49 | |
| rig-model-2026-09-22-a-fresh-gateway-gets-two-of-the-three-callbacks.md | keep | P2 | 2 | install.sh:211 copies all *.py, but model-bootstrap:424-437 wires 2 callbacks while config.yaml:945-951 lists six; needs clean-box run | |
| rig-model-2026-09-22-a-half-hour-cap-cannot-guard-a-twenty-a-day-quota.md | obsolete | | | quota_gate.py:36,110 holds model after first 429 incl. PerDay quotaId, in memory, no restart | |
| rig-model-2026-09-22-a-prisma-engine-grew-to-six-gigabytes-in-ten-minutes-and-nobody-knows-why.md | keep | P1 | 3 | Bound (92-memory-max.conf), catcher (litellm-engine-watch:23,138) installed; culprit query still unnamed; 8500 MB cap waits on local-model move | |
| rig-model-2026-09-22-discovery-calls-groqs-free-models-paid-and-provider-apply-writes-that.md | keep | P2 | 2 | provider-discover:418-431 `reachable_rows` has no free-basket check; provider-apply:575 still `--write` (full replace) | |
| rig-model-2026-09-22-each-service-has-its-own-limit-shape-and-the-policy-has-one.md | obsolete | | | quota-watch + quota_state.py carry per-provider windows (`kind`,`unit` from registry adapter.quota), 6640a5f3 | |
| rig-model-2026-09-22-the-allowance-counter-cannot-see-a-real-quota-refusal.md | done | | | rig-autodispatch:38-40 refuses on `cooldowns.holds`; quota_gate.py holds pool after any 429 (ee022b60) | |
| rig-model-2026-09-22-the-spend-log-has-four-answers-for-who-served-this-call.md | keep | P1 | 3 | `coalesce(nullif(model_group,''),model)` in model-usage-json:47, model-repair:254, model-guard:650, litellm-reload:422; model-reliability:39,62 group on custom_llm_provider | |
| rig-model-2026-09-22-where-the-days-66-million-tokens-went.md | obsolete | | | One-day measurement, no fix attached; levers have own tasks; re-measure if needed | |
| rig-model-2026-09-23-google-flash-lite-for-small-requests-is-unmeasured.md | obsolete | | | Asks hand bench of one named model for hand-written `snippet` lane (config.yaml:286); policy forbids hand-tuned model names | |
| rig-model-2026-09-23-only-two-providers-can-lead-an-agent-lane.md | keep | P1 | 4 | M1,M2 done; M3,M4 on branch `feat/lanes-m3-m4`, not installed; acceptance (3 heading providers) unmet | |
| rig-model-2026-09-23-small-jobs-go-to-small-providers.md | obsolete | | | Pilot failed acceptance; hand-written lane (config.yaml:286-313 `hand_lane: snippet`) breaks universal-logic rule | |
| rig-model-2026-09-23-the-bench-cannot-measure-an-openrouter-free-route-by-its-own-name.md | keep | P2 | 2 | tool_probe.py:318-335 `litellm_model_for` maps openrouter to paid key via `store_key_of` (bench-big split unverified) | |
| rig-model-2026-09-23-the-four-task-bench-is-measured-weekly-and-kept-by-nobody.md | keep | P2 | 2 | bench.json still read (modelplan/chain.py:130,611-614; scoring.py:94); model-score:89 only writer; unverified | |
| rig-model-2026-09-23-the-local-fallback-is-a-thinking-model-told-not-to-think.md | merge | | | config.yaml:512 still fb row `ollama_chat/qwen3:4b` think:false; lanes now granite (config.yaml:107-135,365); same leftover as target | rig-model-2026-09-24-the-catalogue-does-not-know-about-the-model-that-replaced-qwen3.md |
| rig-model-2026-09-23-the-local-lanes-serve-models-that-cannot-call-a-tool.md | done | | | code-local/fast-local/agent rows serve granite4:tiny-h (config.yaml:107,119,131,365); leftover fb rows tracked in the 09-24 catalogue task | |
| rig-model-2026-09-23-the-measured-agentic-scale-tops-out-under-the-floor-model-guard-sets.md | keep | P2 | 2 | `measured_agentic()` modelplan/scoring.py:60 ceiling 70; owner decision on floor open (cap value unverified) | |
| rig-model-2026-09-23-the-plan-lane-answers-empty-and-a-room-finishes-having-edited-nothing.md | keep | P0 | 3 | No code stops a room after N consecutive empty replies, no done twin; evidence = two 09-23 rooms; re-check against current rooms (unverified) | |
| rig-model-2026-09-23-the-planner-never-sees-a-heads-real-latency-tail.md | done | | | latency_plan.py:54,328; modelplan/evidence.py:187 `slow_tail`/`head_p95_limit`; marked.py:239; c315256f, 30da1f02 | |
| rig-model-2026-09-23-the-planner-reshuffles-equal-fallbacks-on-every-run.md | done | | | `stable_key()` modelplan/ordering.py:373 (S7, a9dba523); only the 24h check open | |
| rig-model-2026-09-23-the-two-best-rated-nim-models-time-out-on-the-gateway-tool-check.md | obsolete | | | Single afternoon timeout of two named models; transient; head_gaps/audition mechanisms cover it | rig-model-2026-09-23-only-two-providers-can-lead-an-agent-lane.md |
| rig-model-2026-09-23-the-watchdog-restarts-ollama-under-a-long-request.md | keep | P1 | 2 | ollama-watchdog:39-40 `systemctl restart ollama` on failed `curl -m 90`; no /api/ps busy check | |
| rig-model-2026-09-23-three-probes-still-ask-ollama-on-the-gateways-loopback.md | keep | P2 | 1 | localhost:11434 at model-probe:108, model-score:100, model-setup:98,326 | |
| rig-model-2026-09-23-two-local-litellm-fixes-block-the-next-upgrade.md | done | | | litellm-local-fixes exists; aa381228; task Result 2026-09-24 | |
| rig-model-2026-09-24-a-chain-has-no-wall-clock.md | done | | | chain_deadline.py `CHAIN_DEADLINE_SECONDS`, wired in config.yaml + lane_wait.py (30da1f02) | |
| rig-model-2026-09-24-the-catalogue-does-not-know-about-the-model-that-replaced-qwen3.md | keep | P2 | 2 | `grep granite4 model-catalog.json` = 0; config.yaml:512 generated fb row on qwen3:4b; model-catalog:204 | |
| rig-model-2026-09-27-a-router-cooldown-still-has-no-success-based-early-lift.md | obsolete | | | File's own `superseded_by` = the target; cooldown_bound.py caps at 900 s | rig-model-2026-10-04-gateway-p2-an-exhausted-lane-waits-for-its-earliest-return.md |
| rig-model-2026-09-27-observation-and-test-log-compressors-have-no-lane-to-run-on.md | keep | P2 | 6 | Proposal only; no helper/compressor lane in modelplan/; 20k-token failure not re-measured (unverified) | |
| rig-model-2026-09-29-escalation-has-no-model-stronger-than-the-one-that-failed.md | merge | | | Ladder in rig-core/rigcore/lanes.py:355; "stronger model" goal covered by the target | rig-model-2026-10-03-lanes-serve-their-weakest-model.md |
| rig-model-2026-09-29-master-key-is-retyped-seven-times-and-disagrees-with-itself.md | keep | P2 | 2 | `def master_key` still copied 6-8x (model-prune:72, tool_probe.py:255, model-repair:135, litellm-reload:290, rig-api:195, model-autoroute:100); no gateway_auth.py | |
| rig-model-2026-09-29-model-plan-is-4500-lines-in-one-script.md | done | | | model-plan now 230 lines; logic in modelplan/ (22cd4f8f, S6) | |
| rig-model-2026-09-29-the-rig-does-not-rate-models-by-what-their-rooms-achieve.md | keep | P1 | 5 | host-scripts/model-outcomes + service exist; modelplan/lane_rules.py:117 `outcomes_evidence` reads it; per-room usage, panel table, fix-round record open (unverified) | |
| rig-model-2026-09-29-three-gateway-scripts-bypass-rigconf-for-the-projects-root.md | keep | P2 | 1 | model-context-bench:55 `PROJECTS="/mnt/mega"`; model-budget:34, rig-inventory-local:25 hardcode; 3 of 4 remain | |
| rig-model-2026-09-30-bifrost-versus-litellm-measured.md | obsolete | | | LiteLLM stays; modelplan, gateway_store.py, chain_deadline built on it; no Bifrost code; the task's own port-is-small condition fails | |
| rig-model-2026-09-30-more-capacity-from-the-providers-we-already-have.md | keep | P1 | 4 | Item 1 (cache hit rate) done not installed; items 2-5 open; candidate list unverified | |
| rig-model-2026-09-30-nobody-draws-conclusions-from-the-failure-data.md | merge | | | Outcome term already wired (lane_rules.py:117); weekly model-written summary is a small remainder | rig-model-2026-09-29-the-rig-does-not-rate-models-by-what-their-rooms-achieve.md |
| rig-model-2026-09-30-room-traces-in-langfuse.md | keep | P2 | 4 | Evaluation only; no langfuse in devtools-stacks; low priority (unverified) | |
| rig-model-2026-09-30-worker-harness-ab-openhands-opencode-goose.md | keep | P2 | 8 | A/B experiment, nothing implemented; low priority | |
| rig-model-2026-10-03-a-room-talks-to-three-models.md | keep | P1 | 8 | No `served_models`/`model_switches` in rigcore/lanes.py; s2 overlaps lane-is-a-role task (merge candidate) | |
| rig-model-2026-10-03-five-policy-writers-share-no-lock.md | keep | P0 | 4 | No policy_io.py / plan_lock; only gateway_store.py, modelplan-install and model-repair:438 (flock) lock; `shutil.copy2` still in model-repair, model-autoroute; partly addressed | |
| rig-model-2026-10-03-gateway-chains-overrun-and-strong-repeats-the-room-model.md | keep | P1 | 2 | Item 1 installed (4d4508c0 chain_deadline); planner half held for 7-day proof; `is_auto_router` absent from modelplan | |
| rig-model-2026-10-03-kimi-k3s-hang-denial-may-have-been-the-sdk-retry.md | done | | | Re-measured 10-04 after 4d4508c0 (commit 2561f95b): denials stand, nothing left | |
| rig-model-2026-10-03-lanes-serve-their-weakest-model.md | keep | P1 | 6 | s1-s3 built, planner half not installed; auto-router head ban must not install as written; rated-head re-check needed | |
| rig-model-2026-10-04-a-lane-is-a-role-and-a-variant-is-a-model.md | keep | P1 | 8 | Built on branch and held (dry run gives one variant per lane); no `variant` in modelplan/rigcore; install condition unmet (unverified) | |
| rig-model-2026-10-04-do-small-models-finish-a-concrete-stage.md | keep | P2 | 6 | Pure measurement task, no results (unverified) | |
| rig-model-2026-10-04-lane-rows-carry-rpm-now-that-a-lane-waits.md | keep | P2 | 3 | `lane_rpm` absent in devtools-stacks; `share_account_rates` in modelplan/limits.py, write.py:440 | |
| rig-model-2026-10-04-provider-map-s02-delete-the-other-copies.md | done | | | Acceptance grep returns nothing; provider_map.py exists (fixture diff not checked) | |
| rig-model-2026-10-04-provider-map-s05-serving-headers-in-one-place.md | keep | P1 | 3 | `x-opencode-session` written separately in model-catalog:337, model-score:225, provider-state:332, model-probe:169, modelplan/rows.py:34; no serving_headers in provider_map.py | |
| rig-model-2026-10-04-provider-map-s06-body-quirks-are-settings.md | keep | P2 | 4 | Name tuples still in strip_thinking.py:61,241,252,291 (provider/family names in code, violates policy) | |
| rig-model-2026-10-04-provider-map-s07-cli-endpoints-from-the-registry.md | keep | P2 | 5 | URL/key tables hand-written: model-probe:100-104, model-score:92-96, nim-triage:30-33, model-setup:114, model-catalog:203-253 | |
| rig-model-2026-10-04-provider-map-s08-signin-and-copilot-in-the-adapter.md | keep | P2 | 4 | `SIGNIN_AUTH_PROVIDER` copied in provider-apply:68 and provider-state:423 | |
| rig-model-2026-10-04-the-panel-shows-paused-providers-with-a-return-time.md | done | | | rigcore/panel/allowance.py:53,70-79 reads quota-replan.json `waiting` (a6b8b937); fixture test not seen | |
| rig-model-2026-10-04-the-planner-reads-the-deployments-that-refuse-the-signature-placeholder.md | keep | P2 | 3 | strip_thinking.py:349,384 write/read `placeholder_rejected`; nothing in modelplan/ reads continuation-signatures.json | |
| rig-model-2026-10-04-two-planners-and-the-weekly-one-always-rolls-back.md | keep | P2 | 3 | model-autoroute and model-repair + timers still exist; whether weekly run still rolls back unverified | |
| rig-model-2026-10-05-a-model-with-no-rating-is-measured-on-our-own-stages.md | keep | P1 | 12 | No `measured-on-rig` rating_source in devtools-stacks | |
| rig-model-2026-10-05-a-used-up-subscription-cannot-be-probed-until-its-window-resets.md | obsolete | | | Watch item, "nothing to write"; window reset 2026-10-11 22:24Z has passed | |
| rig-model-2026-10-05-one-lane-setting-per-price-class.md | done | | | `lanes: {free, paid}` (all/strong_last/last/off) provider-apply:489,1045, providers.yaml:127-152; panel a6b8b937 (old-key readers not fully audited) | |
| rig-model-2026-10-05-one-policy-loop-on-the-routers-own-features.md | keep | P2 | 40 | No model-policy script; config.yaml:889 `enable_health_check_routing:false`, :957 `background_health_checks:false`; big, split before taking | |
| rig-model-2026-10-05-openrouter-is-one-provider-with-one-key.md | keep | P2 | 8 | `openrouter-free` and `openrouter` still separate baskets (209 refs) | |
| rig-model-2026-10-05-read-the-account-kind-where-a-provider-states-it.md | keep | P2 | 6 | `kinds` learned only from refusals (quota_state.py:543,577); no plan/credits meter for Mistral or NIM | |
| rig-model-2026-10-06-a-plan-write-restarts-the-proxy-149-times-in-72-hours.md | duplicate | | | Fixed by 82e0b304, a1d47701, 0f47c782; same problem as target; hard-digest no-restart litellm-reload:42-119 | rig-model-2026-10-11-model-plan-rewrites-the-lane-membership-about-once-an-hour.md |
| rig-model-2026-10-06-models-get-roles-by-capability-class-and-sub-agents-a-runner-lane.md | keep | P1 | 12 | No `runner` lane in modelplan/; S3 (e61143a8) added role table but not capability classes | |
| rig-model-2026-10-06-providers-state-carries-when-a-mark-was-made-and-that-discovery-came-back-empty.md | keep | P2 | 3 | provider-state has no `marked_at`/`last_error_at`; provider-discover:631 writes only on success | |
| rig-model-2026-10-07-allocation-wave-2-no-hand-written-names.md | merge | | | Hand-written names remain: `agent_unfit` eligibility.py:320-322, `exclude_providers` :131,281; wave 2 of the target | rig-model-2026-10-07-models-are-allocated-by-measured-need-and-supply.md |
| rig-model-2026-10-07-models-are-allocated-by-measured-need-and-supply.md | keep | P1 | 24 | Large; partly addressed by S1-S3 (82e0b304, a1d47701, e61143a8); purse pacing/per-provider booking unconfirmed; split before taking | |
| rig-model-2026-10-11-model-plan-rewrites-the-lane-membership-about-once-an-hour.md | done | | | Hysteresis modelplan/stability.py:259-319 (margin, dwell_hours, member_dead) + plan_gate.py (a1d47701); "<40 restarts/7d" figure unmeasured, check live | |
| rig-model-2026-10-12-a-plan-preview-writes-and-probes.md | keep | P1 | 3 | modelplan/preview.py:286 `asking=(apply or verify) and not check` still probes without --write; no per-provider probe-share cap | |
| rig-model-2026-10-12-provider-audit-reads-a-name-model-plan-no-longer-has.md | keep | P1 | 1 | provider-audit:136-142 greps PLANNER source for `KEY_ENV = {`; absent from model-plan, so `planner_keys()` silently returns {} (audit tool only, not runtime) | |

## Top keeps

1. five-policy-writers-share-no-lock (P0, 4h): concurrent policy writers can corrupt config; model-repair has a flock, the others do not.
2. the-plan-lane-answers-empty... (P0, 3h): a room finishes with nothing edited; no empty-reply stop exists. Re-measure first.
3. a-plan-preview-writes-and-probes (P1, 3h): preview burns quota and probes; cheap fix.
4. provider-audit-reads-a-name... (P1, 1h): silent empty result, trivial fix.
5. lanes-serve-their-weakest-model (P1, 6h), with escalation-has-no-stronger-model merged in: room quality; code built, install blocked.
6. only-two-providers-can-lead-an-agent-lane (P1, 4h): M3/M4 built on a branch, not installed.
7. a-capability-deny-looks-perfect... (P1, 6h): denied models are never re-checked.
8. watchdog-restarts-ollama-under-a-long-request (P1, 2h): kills real requests.
9. the-rig-does-not-rate-models-by-what-their-rooms-achieve (P1, 5h), with nobody-draws-conclusions merged in.
10. provider-map-s05 / s06 (P1/P2): remaining hand-written provider names in code (policy breach).
