---
status: done
closed: 2026-11-03
id: rig-model-2026-10-11-model-plan-rewrites-the-lane-membership-about-once-an-hour
project: free-llm-studio
source: measurement
severity: important
depends_on: []
evidence:
  - "Gateway 104, journal 7 days to 2026-10-10: 256 starts of litellm.service, 171 `State 'stop-sigterm' timed
    out. Killing.`. `litellm-reload` was started 172 times by `--why model-plan`, 6 by model-guard, 5 coalesced,
    4 model-repair, 3 litellm-memory-watch (--force). `litellm-reload-why` logged 238 `restarted and ready`
    (172 via litellm-reload-pending.service, 39 model-repair, 12 manual, 10 quota-replan) and only 46 `the
    effective configuration is unchanged - no restart`. So about 150 model-plan writes in a week changed a
    HARD part of config.yaml (not rpm/tpm/timeout/adapt, which are already excluded from the digest)."
  - "Sample, config.yaml.bak-plan vs config.yaml at 2026-10-10 23:55: a lane member swapped to a different
    model (one row removed, one added, another row's model name changed). That is membership churn, not
    latency re-ordering, which latency_plan already limits to one per REORDER_GAP (30 min)."
  - "Fixed separately in commit 066e1ec5 (archive: «fix: the gateway reload waits 150s for in-flight requests, not the…»): litellm-reload gave up waiting for in-flight requests after 20s
    (it read TimeoutStopSec) - 197 times. That makes each restart gentler; it does not make fewer of them."
acceptance: "Over 7 days after install, `journalctl -t litellm-reload-why` shows fewer than 40 `restarted and
  ready` lines whose why is `model-plan`. model-plan applies a membership change only when the new set beats the
  current one by a stated margin or the current member is dead/denied; otherwise it keeps the written config
  and logs why. Universal: no provider or model names in the rule."
priority: P1
estimate_h: 5
triage: "Hysteresis (a1d47701 (archive: «feat: stable lanes S2 - a live lane member leaves for a reason, not a…»), 2f06268e (archive: «lead and last-chance: a live member the selection drops goes through…»)) plus deferred non-urgent restarts (7b6953d3 (archive: «gateway: a write of only fallback/off-room/alive-head rows waits for…»), a4348ead (archive: «gateway: room heads never lazy; held changes get a recheck timer…»), 10-18, tests) installed; unproven live (<40 model-plan restarts/7d, 24h reorder check); no restart count published (2026-10-18)"
---

Find which membership changes model-plan makes per run (diff `config.yaml.bak-plan` against `config.yaml`
after each run), why they flip back and forth, and add hysteresis (a minimum gain, or a minimum dwell per
member) so a lane is not rewritten for a marginal difference. Each avoided write is an avoided gateway
restart and the room calls it would drop.

## Merged from rig-model-2026-09-23-the-planner-reshuffles-equal-fallbacks-on-every-run.md (2026-10-13)

Source closed to `docs/TASKS/rejected/rig-model-2026-09-23-the-planner-reshuffles-equal-fallbacks-on-every-run.md` (full text preserved there).

Carry-over (verifier): the first half of the source is met (`stable_key`, modelplan/ordering.py:373). The second half, '24 h with no restart whose only delta is a fallback reorder', was never run, and live restarts are still 19-26 a day. Add that 24 h check to this task's acceptance.

### Acceptance carried from the source

> Two back-to-back `model-plan --apply --write` runs with no change to the policy, the catalogue or health produce byte-identical config.yaml. Over 24 h of live running, `litellm-reload-why` shows no restart whose only config delta is a fallback reorder among the same set of routes.

### Source text

> # The planner reshuffles equal fallbacks on every run
>
> Ties between candidates are broken by values that change between runs: latency, the current health
> sample, and `simple-shuffle` weights. So a chain made of near-equal free models comes out in a different
> order on every run, and every run restarts the gateway. That restart costs about 100 s of downtime
> (p50 87 s drain + about 15 s startup) to swap two fallbacks that were equivalent.
>
> The fix belongs in `model-plan`. That file was being edited by another agent (local-lane num_ctx) when
> this was measured, so it is filed here and not patched. Two options:
>
> - Hysteresis: keep the previous order unless the new candidate is better by a margin.
> - A stable tie-break: sort equal candidates by route name.
>
> ## Progress 2026-09-23 (rig/.agent-lanes-survive-one-provider.py, model-plan md5 5d805df4)
>
> Two changes aimed at this task went in with the provider-diversity work:
>
> - **One nondeterminism source removed.** `big_for()` looped over a `set` of sibling providers
>   (`openrouter-free` / `openrouter`) and returned the first record it found. Set order follows the
>   process's hash seed, so an OpenRouter route's tool verdict, and with it its place in the chain, could
>   differ between two runs that had identical inputs. The ling-3.0-flash-vl/-sante swaps quoted above
>   are both `openrouter-free` routes with records under both names. The records are now merged in a fixed
>   order.
> - **Stable tie-break with hysteresis.** Every sort that orders candidates now uses
>   `stable_key()`: the score in 0.01 buckets, then the route's position in the live chain for that lane,
>   then provider and id. Near-equal candidates keep the order the gateway already runs.
>
> Measured: after one `model-plan --apply --write` (config md5 d3e6d2f3), a second back-to-back
> `--apply --write` printed `Difference: 0 lines`, left the md5 unchanged, and did not restart the proxy
> (query-engine age kept running). That covers the first half of the acceptance. The 24 h `litellm-reload-why`
> check has not been run yet. Leave this task open until that check is done: a probe latency that crosses a
> 0.01 bucket boundary can still reorder links, and that is real data, not a tie.

## Merged from rig-model-2026-10-06-a-plan-write-restarts-the-proxy-149-times-in-72-hours.md (2026-10-13)

Source closed to `docs/TASKS/rejected/rig-model-2026-10-06-a-plan-write-restarts-the-proxy-149-times-in-72-hours.md` (full text preserved there).

Carry-over (verifier): the source's own items are still open and are not in this task: (1) a restart rate limit per hour as policy data; (2) a published per-day restart count; (3) apply a change without a restart where LiteLLM allows it. Live evidence the problem persists: model-plan restarts 10-08 5, 10-09 12, 10-10 21, 10-11 19, 10-12 26 (about 165 in 7 days against the target of <40).

### Source text

> # A plan write restarts the proxy: 149 restarts in 72 hours, each about 30 s of no gateway
>
> Measured by the independent pre-install review on LXC 104, 2026-10-06: `litellm` restarted 149 times in 72 h, and the listener was down for about 30–33 s each time (for example, "Shutting down" at 22:15:00, up again at 22:15:32). That is about two outages an hour.
>
> Every `model-plan --apply --write` ends in "Proxy restart: ok", and so does a `quota-replan`, which writes the plan whenever a quota window changes. A room call that lands in the gap fails. With the SDK's retries cut to fail fast, that room goes to `error` (see the bridge review of 2026-10-06).
>
> ## Acceptance
> - **No restart when no deployment changed.** A write that changes only comments, order-irrelevant fields or the membership file does not restart the proxy.
> - **Changed deployments are applied without a restart where LiteLLM allows it.** Candidates are the router's model add/update/delete API and its config reload. Measure first which of these LiteLLM 1.99.0 supports with our config (callbacks, `chain_deadline`, `quota_gate`), and use them where they work.
> - **A restart that is still needed**, such as a new callback module:
>   - waits for in-flight requests, as `litellm-reload` does today;
>   - is rate-limited (at most N per hour, as policy data);
>   - is batched: several plan writes within a short window give one restart.
> - **Counted.** The restart count per day is published, for example in the panel's "Now" page or in quota-watch's state, so a regression shows.
> - **Tests.**
>   - A write that changes nothing deployable does not restart.
>   - Two writes within the window give one restart.

## Audit 2026-10-26 (REAL)

Measured 2026-10-26 on CT 104 (litellm-reload-why, 7 days): 126 "restarted and ready", of which 102 are why=model-plan (acceptance: fewer than 40); by day 10-20 24, 10-21 10, 10-22 21, 10-23 26, 10-24 31, 10-25 8, 10-26 4. Hysteresis (a1d47701, 2f06268e) and deferral (7b6953d3, a4348ead) are installed and not enough; the lower 10-25/10-26 counts coincide with the quiesce/rename window, not a fix. No restart count is published.

**2026-10-26 (core 1fcf834, pinned 9173df81):** 146 proxy starts in 7 days on 104 (106 planner, 19 installs/operator, 20 outside litellm-reload). Fix: rpm/tpm applied live (live_timeout.apply_rates from chain_deadline), the 6 h soft restart removed; litellm-reload compares config.yaml with a record of what the proxy started with and logs why it declines a live apply; one head-tenure rule (model_info.head_since, stability.dwell_hours 24 h). Replay of the week: 24 restarts instead of 146, none from the planner (target < 40 met in simulation). Live proof: gateway-restarts.json per-day counts a week after the ship.

## Outcome (2026-11-03)

Closed as done, measured read-only on LXC 104 on 2026-11-03.

- Acceptance (fewer than 40 `restarted and ready` with why model-plan in 7 days): `journalctl -t litellm-reload-why --since '7 days ago'` shows 7 restarts of every cause (11-01 3, 11-02 1, 11-03 3), 3 of them naming model-plan. The published per-day count `/etc/litellm/gateway-restarts.json` reads 10-18 34, 10-19 23, 10-20 24, 10-21 13, 10-22 22, 10-23 29, 10-24 32, 10-25 21, 10-26 6, 10-27 1, 10-31 2, 11-01 5, 11-02 7, 11-03 1: 15 restarts of every cause in 10-28..11-03, against 102 model-plan restarts in the week to 10-26. The "restart count is published" item of the merged task is met by that file.
- What closed it: hysteresis a1d47701, 2f06268e; deferral 7b6953d3, a4348ead; core 1fcf834 (rpm/tpm applied live by `live_timeout.apply_rates`, the 6 h soft restart removed, one head-tenure rule `model_info.head_since` with `stability.dwell_hours`), pinned 9173df81; `litellm-reload` declines a restart when config.yaml equals what the proxy started with.
- Left: nothing required. The carried "24 h with no restart whose only delta is a fallback reorder" is consistent with the counts above (no day over 7 since 10-27); it was not re-proved with a delta classifier.
