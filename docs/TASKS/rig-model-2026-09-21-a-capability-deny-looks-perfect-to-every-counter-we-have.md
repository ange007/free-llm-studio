---
severity: moderate
priority: P1
estimate_h: 6
triage: "Built, not installed (2026-10-19, core branch fix/capability-deny-counted cb6ddf01): the capability re-check exists (model-daily-cap recheck_capability + model-context-bench --tools-at) and is tested offline; still open is the live run of codestral-2508, nemotron-3-nano-omni and muse-glimmer-30b, which needs the install"
---

# A capability deny looks perfect to every counter we have, and nothing is scheduled to re-decide it

Filed 2026-09-21, out of the work that gave denies a lifetime
(`rig/.a-deny-that-never-expires-is-a-rig-that-forgets.py`). That change makes a `structural` deny
re-measure itself and lift when the route earns it. It deliberately does **not** touch `capability`
denies, and this is the gap that leaves.

## The measurement

Run the new evidence bar (`model-daily-cap`'s `scope_evidence` + `lift_verdict`, 7 days of
`LiteLLM_SpendLogs`) over every entry in `/etc/litellm/providers.yaml` on 2026-09-21. Three `capability`
entries clear it outright:

| entry | successes / calls, 7 days | what the entry says it is denied for |
|---|---|---|
| `codestral-2508` | 198 / 198 (100%) | "prose at agent request size (2026-09-08)" |
| `nemotron-3-nano-omni` | 122 / 128 (95%) | "answers with non-text tokens on agent work (2026-09-07); invented namespaces" |
| `muse-glimmer-30b` | 28 / 28 (100%) | "does not call tools, 1/2 correct at 30k (2026-08-13)" |

A success counter says all three are perfect. They are denied precisely because they are not. The cause is
already written down in this policy, in `model-guard`'s own note on `poolside/laguna-xs-2.1`:

> The gateway counts such a call as a success, so nothing that measures failures can see it.

So `LIFT_KINDS = (KIND_STRUCTURAL,)` — a capability deny cannot be lifted by this evidence and is not.

## The gap

There are **13 capability entries** in the live policy. Every one carries `recheck_after: 2026-10-07`,
and on that date `model-daily-cap --recheck` will print, for each:

    <name> (capability): a re-check has been due since 2026-10-07 - it needs a tool-call bench,
    not a liveness probe, so nothing was spent on it here

and do nothing further. The instrument that *can* re-decide them is `model-context-bench --tools-only`
(three requests per route), and `model-widen` owns it — but nothing calls it for a denied model, and a
denied model has no deployment for it to find. So the capability half of the policy has the exact defect
this whole line of work was opened against: a ban nothing can ever lift.

Between them the 13 cover `nim`, `llm7`, `mistral` and OpenRouter, and several are large models the
agent lanes would want back if they now call tools.

## What to build

A capability equivalent of the structural re-check, in `model-widen` or a new `model-tools-recheck`:

* on `recheck_after`, for a `kind: capability` deny, run `model-context-bench --tools-only` against the
  route the deny's own `providers:` scope names (`scoped_route_for` already does this resolution
  correctly — it exists because `route_for` resolved `mistral-large-2512` to a *different vendor's*
  copy);
* the verdict is the tool-call rate at the lane's real request size (`request_tokens: 70000`), not a
  liveness answer. `min_tool_rate: 1.0` for a head, `min_tool_rate_tail: 0.6` for a fallback — the
  policy already states both;
* lift by the same ladder the structural path uses: into `agent_unfit` first (a fallback, never a lane
  head), with a `deny_lifted` record, and `check_relapse` already watching it. Reuse `lift_deny`; do not
  write a second one.
* bound the spend. Three requests per entry, at most one or two entries a night, oldest first — the same
  shape as `--recheck-max`.

## Acceptance

* a `capability` deny whose model now passes `--tools-only` at 70k is lifted into `agent_unfit`, with the
  bench's own numbers in its `deny_lifted` record;
* a `capability` deny whose model still fails the bench is not lifted, and its `recheck_after` moves out;
* `codestral-2508`, `nemotron-3-nano-omni` and `muse-glimmer-30b` are each run through it once and the
  outcome recorded — they are the three the passive bar would wrongly have freed, so they are the test
  set;
* demonstrated the way the structural path was: a lift shown, a refusal shown, idempotence shown.

## Also left open from the same session

1. **`opencode-go` may still head agent lanes.** This is item 3 of
   `rig-model-2026-09-21-a-dead-lane-stays-dead-for-an-hour-and-nothing-rolls-it-back.md` and is still the
   owner's call. The provider recovered completely on 2026-09-21 (847 calls, 847 successes, after
   09-15..09-20 at 0 of 209), so the case for pausing it is weaker than it was that morning — but the
   recovery is one day old.
2. **`nvidia_nim/moonshotai/kimi-k3` still carries no `kind`**, which under `permanent_deny()` means
   nothing will ever re-examine it. Its reason ("16 requests a day is the measured allowance and it took
   169 - spent, and it answers 0 of them") reads `temporal`, but it has no traffic in the log to confirm
   that from, and guessing a kind is exactly what this rig must not do. It wants one measurement and then
   a `kind`.
3. **`model-plan`'s pruner change is installed and not yet applied.** A tier-scoped deny now removes the
   deployments of the lanes it names
   (`rig/.a-tier-scoped-deny-still-forbids-the-tiers-it-names.py`), which drops the orphan alias
   `reasoning-paid-value` (0 calls in 30 days, serving a route with 1 success in 7). It reaches
   `config.yaml` at the next `model-plan --apply --write` that any timer runs; nobody needs to do
   anything, but until then `policy-drift` will keep reporting that one divergence.

## Progress (2026-10-19, core branch `fix/capability-deny-counted` at `cb6ddf01`, not installed)

**Measured live first** (read-only, LXC 104, 2026-10-19). `providers.yaml` holds 37 deny entries: 15 `capability`,
14 `structural`, 5 `policy`, 3 with no `kind`. All 15 capability entries are due (`recheck_after` 2026-10-02..07)
and have printed "a re-check has been due" every night since, spending nothing. The counters show those models
like this: `muse-glimmer-30b` 114 of 114 over 8 days (it clears the passive bar outright), `nvidia/nemotron-3-ultra`
3307 of 3342 and `poolside/laguna-xs-2.1` 183 of 184 (denied only on the code lanes, still served elsewhere),
`nemotron-3-nano-omni` 14 of 15, `kimi-k3` 344 of 422; the other nine have no traffic. `bench-big.json` says
`tools_ok: true` for 12 of the 15 at the 200-token fixture (`codestral` only 0.34, forced), so the small bench
cannot re-decide them either: they were denied at 30-60k tokens. Two further findings:

* `scope_evidence` matched a `vendor/model` deny key as a whole string against the bare model name, which can
  never contain a slash. `poolside/laguna-xs-2.1` and `nvidia/nemotron-3-ultra-550b-a55b` read **0 calls** while
  the log held 184 and 5735, and `check_relapse` reads through the same function, so a lifted entry named that
  way could never have relapsed. Fixed (the bare name, as the docstring always said).
* five of the fifteen denies are about time (24-130 s answers, a 362 s hang), not about the call; a tool-call
  verdict that ignores the clock would lift them.

**The change.** `model-context-bench --tools-at TOKENS` asks the provider's own endpoint for a tool call at the
lanes' request size (three attempts and a forced fourth) and files it under `tools_sized_*`, never over
`tools_ok*`, with the slowest answer's time. `model-daily-cap --recheck` puts each due `capability` deny to it
(`recheck_capability`): the route from the deny's `providers:` scope, else from the route prefix in its key, else
the shortest catalogue id containing the fragment; the size is the smallest `request_tokens` among the agent
lanes the deny covers (70000 for all but the arbiter-only entry); the bar is `min_tool_rate_tail` and
`tool_probe.SLOW_SECONDS`. A pass goes through `lift_deny` (into `agent_unfit`, `deny_lifted` carrying the bench
numbers); a refusal moves `recheck_after` out 30 days; a bench that could not ask (a limit, a timeout) 7 days. At
most `--recheck-tools-max` (default 2) entries a night, oldest first; a route with no catalogue entry costs no
slot. `check_relapse` still re-denies a capability lift on failures but never confirms one on the spend log.
No provider or model name appears in the code. Tests: `tests/capability-recheck.py` in the core (lift, refusals
by no-call / low rate / slow answer / no verdict, idempotence, budget, dry-run, size and floor, family route,
relapse, the bare-name evidence, the sized record) - 48 checks, plus the other six core tests, `private-refs.sh`
and `smoke-install.sh` on CT 109; rig side 156 tests (`test_notify_hook_timer_tools_a` stub takes the new
keyword). `rig/core-pin --rehearse --allow-unmerged cb6ddf01`: 4 host files (`tool_probe.py`,
`model-context-bench`, `model-daily-cap`, the unit) and `/etc/litellm/CORE_PIN`, live == base for each.

**Read-only dry run of the new code on the live policy** (nothing written): the two oldest due entries a night
would be asked first; `nemotron-3-nano-omni` resolves to `nim:nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`,
`muse-glimmer-30b` to `nim:meta/muse-glimmer-30b`, `codestral-2508` (unscoped) to
`openrouter:mistralai/codestral-2508` - a different account from the one the deny was written about - and five
entries have no route in the catalogue at all.

**Still open.**

* the three test-set models have not yet been run through it: that spends 3-4 requests of ~70k tokens each per
  route and writes `bench-big.json`, so it waits for the install. After it:
  `model-daily-cap --recheck --recheck-tools-max 3 --dry-run`, then the real run, then read `recheck:` on each entry.
* a capability lift lands in `agent_unfit` and nothing promotes it to a head (filed:
  `proposed/rig-model-2026-10-19-a-lifted-capability-deny-is-never-promoted-to-a-head.md`).
* the three items under "Also left open" are untouched, except that `nvidia_nim/moonshotai/kimi-k3` now carries
  `kind: capability` on the live policy, so item 2 is answered.

## Audit 2026-10-26 (REAL)

Still open (2026-10-18 read, no commit touches model-daily-cap LIFT_KINDS or model-widen --tools-only since): capability denies are only reported as due and never re-tested.
