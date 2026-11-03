# Second-level review: model-plan-replay of inst (76c4f85) vs s2s4 (048b20e) — 2026-11-04 (read-only)

Sources: plan_replay.py / model-plan-replay / tests at 3ac0c1a; S4 = 94497ff+048b20e, S2 = 587a085+92c4ddc; the four result JSONs;
live CT 104 at 23:28 UTC (md5 of quota_gate.py and latency_plan.py equal 048b20e; S4 live since 21:58 UTC; "a failing mark moved →
replan" journal lines are 20:15/21:05/21:35 UTC, i.e. before the ship). SQL below is the spend log 10-27T17..11-03T17 unless said.

## Q1 Metrics — mostly computed as written, but three of them do not measure what the conclusion needs
- failed-link hours (plan_replay.py:249-298): a request's rig_failed_links whose route == head-at-start-time, plus a "final" link with
  seconds = endTime-startTime. In the log 1222 of 1245 failed rows have endTime == startTime (0.00 s), so the final attempt adds nothing:
  the docstring's "a request that failed outright counts its own seconds" is false; no double count (chain_deadline.py:395 stamps only
  attempts followed by another), but a last-link failure is invisible. Symmetric between trees. 63 of 71.7 h are Timeout links.
- 7-day inst JSON has no `observations`/`hold_aware`/`effective_heads` keys: it was produced by an older build than the s2s4 JSON.
  The "78 holds / 360 h / 4320 probes" therefore have no 7-day inst counterpart; in the 1-day pair both trees show 16 hold events
  (74.5 h vs 69.2 h): holds count the planner's failing marks (lp.failing(cfg), plan_replay.py:621), which both trees set. They
  measure the mark rule, not S4. trickle_probes = held_seconds // 300 assumes a call in every slot (live: review 15 of 19 slots, lead 5).
- "config head changes 270 → 197": every s2s4 config transition in review/strong/code is at :00 — the `--replan-every 60` stand-in
  timer (model-plan-replay:629), because S4's adapt never asks for a plan (172 plan runs = 168 hourly + 4). inst's 270 includes 120
  adapt-triggered replans. The number compares the synthetic timer with the old step-off, not S4 with inst.
- A>B>A (plan_replay.py:217) counts a return after 3 days the same as after 10 min; `changes` counts the warm-start switch from the
  real config at the window start. Agreement (plan_replay.py:560) is an unweighted lane mean: strong (35 % of calls) agrees 23.5 %, code 63 %.

## Q2 "S4 worse on failed-link hours" — not supported; the sign is an artefact of exposure
- Failed-head hours are inherited from real traffic: a tree earns them only when its head equals the route the real gateway sent
  calls to. Real heads carry 48.5 h, the replayed inst 10.7 h, s2s4 config 26.6 h — inst's head share is 0.43, real 0.77. The replay
  of the installed tree misses 78 % of the real failed-head hours; that is the noise floor, and the inst/s2s4 effective delta (2.6 h) is
  inside it. 1-day the sign flips (4.12 → 3.54).
- Review alone is +9.9 h of the +15.9 h config delta: s2s4 keeps step-5-preview as config head 65.5 % of the week, the real head was
  there 41 % (real review failed-head 13.7 h, s2s4 12.6 h, inst 2.7 h because inst's replayed head sat on gemini-* that the real
  gateway did not use as head). inst looks clean because its heads were untested, exactly the owner's objection.
- The effective-head delta (+2.6 h) is code +1.8 h and strong +1.1 h, where s2s4's effective head follows the same routes with a
  different timing (strong: 14 effective changes vs inst 5); strong's agreement with reality is 0.23 in both trees — no signal.
- Real signal that survives: S2 removes the Qwen3.8-27B spelling pair from planned chains after the first hourly replan (dup lane-hours
  114 → 29, the 1 h per lane is the warm-start config); S4 reduces step-offs by design (that is what the hourly-only transitions show).

## Q3 The proposed fix (planner steps off a head held > ~60 min) — not the smallest, and it reintroduces what S4 removed
- Live cost of the trickle, measured 21:58-23:29 UTC: probes on held links time out at the full head timeout — review step-5-preview
  9 probes × 151 s = 22.6 min, reasoning Qwen3.8-27B 8 × 120 s = 16 min, lead 2 × 119 s — in 91 min. One probe per 5 min at 120-150 s
  means a caller waits on a dead link 40-50 % of wall-clock per held link per lane; at the replay's 360 held h that is ~100 caller-hours
  a week, more than the 48.5 h of failed-head time the hold is meant to save. step-5-preview is held on 5 lanes at once = 5 probe streams.
- Alternatives: (a) planner step-off after a bound: a reorder again (flaps, planner reads gateway hold age — new coupling); the probes
  on the held link continue anyway, so it saves nothing by itself. (b) hold measured per lane vs per deployment: the mark stays per lane,
  but key `_TRICKLE` (quota_gate.py 048b20e) by deployment_key(model) instead of (lane, model): one probe stream per dead deployment.
  (c) exponential trickle: 300 s × 2 per failed probe, cap 3600 s, reset on a success; the clear rule already works on a streak of 2
  answered calls (settings.HEAD_FAILING_STREAK = 2), so it does not starve the clearing. (d) step off only with a healthy alternative:
  already the chain's own behaviour at call time plus the last-live-link rule. Smallest and safest = (b)+(c): two dict-key/interval
  changes inside failing_filter, no planner change. Proof: probes per held link-hour from the log (head-group failed links with Timeout,
  at most one per 5-min slot) before vs after, expected ~12/h → ≤ 3/h; time from first answered probe to mark clearing ≤ dwell;
  tests/failing-head-hold.py cases for interval growth and reset.

## Q4 Honest head quality in the replay, and the 24 h live check
- Score the head by exposure, not by inheritance: per (route, hour) take from ALL lanes' calls the failure share and mean failed seconds
  (per-lane evidence when ≥ 5 calls that hour, all-lane otherwise, label which); expected failed hours of a timeline = Σ_h lane calls(h)
  × p(head,h) × s(head,h); head-hours with no evidence are "unknown", never 0, and the unknown share is the confidence.
- Also report: (1) grounded hours only on steps where replayed head == real head, as a rate per grounded hour, with the grounded share;
  (2) |replay(inst) − real| per metric as the resolution — a tree delta inside it is "unresolved"; (3) agreement weighted by calls;
  (4) config-head changes with --replan-every 0 (or the real guard cadence) so the timer does not author S4's "fewer changes".
- 24 h live check: not "failed share on the lane's head" — after the ship the held head sees only probes, so that number is worse by
  construction. Compare per lane, same clock hours day-before vs day-after: caller-facing failed share and p50/p95 latency; failed-link
  seconds per call split head-group / fallback-group and by error class (Timeout vs 429 vs BadRequest); probe count and cost; head changes
  and A>B>A from config snapshots; and per-provider failure rate over all lanes as the covariate. 1.5 h so far: code 4.6 → 17.4 % failed
  (head Qwen3.8-27B, unmarked, 17 timeouts × 60 s), review 11.1 → 4.8 %, plan 7.0 → 0.7 % — too thin and the mix differs; not a verdict.

## Q5 S2 — two things look wrong live
- At 23:28 UTC the live config holds review (line 1942) and review-fb1 (line 1818) both = openai/Qwen/Qwen3.8-27B, same api_base
  (hetzner), identical api_key line, both marked failing: two routes of one deployment in a planned chain, under S2. Either review has
  not been fully replanned since 21:58 (the dup is inherited) or a writer step after `_one_per_model` (last in chain.py PASSES) puts the
  row back. Verify after the next full replan of review; if it persists, S2's pass is bypassed.
- snippet: rows snippet and snippet-fb1 are both openai/codestral-latest at llm7 with the same key; 0 changes in every tree and in real,
  config.yaml.bak-snippet-lane exists: the lane is hand-written and never planned, so S2 cannot fix it — fix the lane by hand/policy.
- deployment_key misses org words longer than the family (`mistralai/mistral-large` vs `mistral-large`): conservative, but "canonical"
  is overstated. S2 × S4: one deployment under 3 keys = 3 links = 3 holds + 3 probe streams per lane; (b) above removes the multiplier.

## What to do, in order
1. Stop citing 10.7 → 26.6 (and 13.3); report exposure-normalised cost with unknown share, and the inst-vs-real gap as resolution.
2. Ship (b)+(c): trickle keyed by deployment, interval doubling to 60 min, reset on success; prove with probes per held hour from the log.
3. Do not add the planner step-off bound.
4. Re-run both trees on one tool build with --replan-every 0 (then with the guard cadence) before any head-change claim.
5. Check review/review-fb1 after the next full replan; fix the snippet lane by hand; extend deployment_key or document the miss.
6. Run the 24 h check as in Q4 at 2026-11-04 22:00 UTC, same clock hours, per lane, with the provider covariate.
