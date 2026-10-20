---
id: rig-model-27-the-refresh-timer-reaches-ten-of-188-records
project: free-llm
source: measurement
severity: minor
evidence:
  - "2026-09-13, LXC 104: `model-bench-refresh.service` runs `model-context-bench --from-config --stale 14 --limit 12 --tools-only`; `routes_from_config()` returns 11 routes (tier primaries and fb1/fb2 only), which intersect `bench-big.json`'s 188 records in exactly 10. 177 records can never be picked by the timer, at any age."
  - "three consecutive unattended nights drained 2, 1 and 2 routes, not the 12 the unit's own comment promises: `journalctl -u model-bench-refresh` for 2026-09-10, -11 and -12 each print the `N route(s) whose measurement is 14 days old or more` line with N of 2, 1, 2"
  - "the staleness clock is `last_checked`, which every run resets - including a `--tools-only` run that writes no gateway verdict at all. Measured: `mistral|codestral-2508` still carries `tools_path: direct (legacy, pre-2026-09-09)` while `age_of()` scores it 7 days and skips it as fresh"
  - "of 112 records still on a legacy direct path, 7 are reachable by the timer and 105 are not; the 105 are in no deployment, so `unrouted` is the honest verdict for them and the direct call is the only measurement available"
  - "the unit comment states the intent that is not met: `# Twelve routes a night, tool call only: three small requests each. Every deployment in the config is re-measured inside a week`"
acceptance: "either the refresh timer reaches every deployment in `config.yaml` (not only tier primaries and fb1/fb2) within a stated number of nights, or the unit's comment and `rig-model-06`'s closing note are corrected to state the reach it actually has; and a record whose `tools_path` is still a legacy direct one is not counted as fresh by `age_of()` merely because some other measurement touched `last_checked`"
generated_by: measurement
---

# The refresh timer re-measures ten records out of 188

`rig-model-06` closed on the strength of a corrected measurement path. It left behind an assumption that
turned out to be false and is worth its own file rather than a footnote: that the nightly timer would
work through the store "inside a week".

It will not, for three separate reasons, each measured on 2026-09-13:

1. **Reach.** `routes_from_config()` deliberately yields only "what actually serves the tiers: each tier's
   primary and its first two fallbacks" - 11 routes tonight. `bench-big.json` holds 188 records. The
   intersection is 10. The other 177 are not stale, they are *unreachable*: no age makes them eligible.

2. **Rate.** Of those 10, `--stale 14` admits only the ones untouched for a fortnight, so the observed
   drain is 2, 1 and 2 routes on three consecutive nights against a `--limit 12` that never binds.

3. **The clock measures the wrong thing.** `age_of()` reads `last_checked`/`when` - the size-benchmark
   stamp - not `tools_when`. A `--tools-only` run updates `last_checked` through `merge_record` whether or
   not it obtained a gateway verdict, so a record can be marked fresh for another fortnight while its
   `tools_path` still says `direct (legacy, pre-2026-09-09)`.

## What is and is not a problem here

The 105 legacy records with no gateway address are **not** a defect. They are models in no deployment;
`tool_probe.proxy_address` returns `unrouted` for them by design, and the direct call is the only thing
that can be measured about a candidate that is not deployed. That distinction is the point of
`tools_ok` versus `tools_ok_direct` and it works.

The problem is narrower: deployments that *are* in `config.yaml` but are not a tier primary or fb1/fb2
never get a gateway verdict from the timer, and nothing else measures them either.

## Why it was not just fixed

Widening `routes_from_config()` is a cost decision, not a bug fix. It multiplies the nightly request count
by the number of deployments added, against a fleet where `rig-model-12` measured background health checks
at 56% of all request rows and turned them off for insufficient value. Whoever picks this up should decide
the budget first and say what it buys, rather than widening the query and discovering the bill.

The cheapest honest option is the second half of the acceptance: leave the reach as it is and correct the
unit comment, which currently promises something the tool does not do.

## Execution log, 2026-09-13 (investigate-and-recommend, no code changed)

**LXC 104 was unreachable for the whole of this pass.** `ssh root@192.168.1.152 "pct exec 104 -- hostname"`
and the Proxmox API (`get_nodes`) both hung: TCP connects on 22 and 8006 (`Test-NetConnection` succeeded,
ICMP did not), then nothing — `ssh` gave up with "Connection timed out during banner exchange" on four
separate attempts over ~15 minutes, one held open 100 s without even printing that message first. This is
not the VM-105 NFS deadlock ([[nfs-hard-deadlock]] is about 192.168.1.247, not the hypervisor's own sshd),
and it was not chased further — it is orthogonal to this task and worth its own look, but it means **item 1's
request for a live, real-time widened run could not be done**. Everything below is instead measured against
the repo's own MEGA-mirrored copies of `config.yaml`, `bench-big.json`, `model-context-bench` and
`tool_probe.py` (`devtools-stacks/litellm/`, mtimes 2026-09-13 00:13–01:22 — a few hours old, same day the
task was written) and against the real request counts already logged by `rig-model-06`'s own execution log
for this exact code path, rather than a fresh live measurement. If the owner wants a live number before
deciding, that still needs doing once the gateway answers ssh again.

### Reach, measured fresh (drifted from the task's own evidence, as expected — `model-plan` replans nightly)

`routes_from_config()` re-run by hand against the mirrored `config.yaml`: **7** routes today (tier primaries
and fb1/fb2), not 11 — the tier chains had already moved on since this file's evidence was written a few
hours earlier. Store still holds **188** records; all 7 of today's routes intersect it (nothing new since the
last refresh). The shape the task opened with is unchanged: single digits out of 188.

`config.yaml` carries **85** `model_name` blocks (81 distinct names — 4 tiers, `code`/`plan`/`review`/
`reasoning`, each get a second weighted member at the primary position, which is normal LiteLLM load-split,
not a bug). Of those, 47 belong to the seven recognised tiers' own primary+fbN chains (`bulk` through fb6,
`plan` through fb4, `code` through fb6 — no fb1, `review` through fb6 — no fb1, `fast` through fb6,
`reasoning` through fb6, `plan-paid` through fb5 — no fb1). The other 38 are standalone lanes outside the
auto-written fbN chains (`cheap`, `gemma26`, `minimax`, `mistral-large`, `reasoning-paid*`, `code-was`,
`review-was`, `smart-reserve`, `flash-25`, `flash-3`, `flash-lite`, `critic`, `vision`, `transcribe`, …) —
confirmed against `model-plan`'s own comments (`prune_chain_links`, `router_settings.fallbacks`) that only the
`-fbN` names are the chain LiteLLM cascades through on failure; the standalone names are separate reserve/paid
pools model-plan manages on its own terms, not fallback positions a dead primary promotes into.

### 1. What widening actually costs, in probe calls and wall-clock

`measure_tools()` (`model-context-bench:284-342`) calls `tool_probe.verdict()` twice per route — once
`through_the_gateway`, once `direct_attempt` — and `verdict()` (`tool_probe.py:463-499`) makes up to 3
unprompted attempts plus one forced attempt if all three miss, stopping early only on an unrouted/"could not
ask" result. So **each route costs 2–8 small requests, typically ~6** (3 unprompted × 2 paths, no forcing
needed). This is not an estimate from reading the code alone: `rig-model-06`'s own execution log recorded
"about 90 small requests" for a 12-route both-paths run (7.5/route) and "about 60 small requests" for a
smaller batch — both consistent with the ~6/route figure read out of `verdict()` just now.

Two widening options, measured against the mirrored files:

| scope | routes tonight | new vs today | extra requests (typical, ~6/route) |
|---|---|---|---|
| today (tier primaries + fb1/fb2) | 7 | — | — |
| **widen fb cap to "no cap", same 7 tiers only** | 16 | **+9** | **~+54** worst case (first night); see below for steady state |
| widen to every deployment in `config.yaml` | 40 | +33 | ~+198 |

`--stale 14` and `--limit 12` are untouched by either option and keep gating what actually runs on any given
night — the table above is the ceiling if every route were stale at once, not the nightly reality. In
steady state (each route touched roughly once per its own 14-day staleness window), the tier-only widening
raises the nightly average from the observed 2/1/2 drain (out of 7 reachable) to roughly proportional —
around 4–5 routes/night once the backlog clears — i.e. **on the order of +15 to +30 extra small requests a
night**, each a few seconds long against a 90 s per-attempt timeout and a 30-minute unit timeout that today's
run finishes nowhere near. The "every deployment" option would instead run into `--limit 12` most nights and
sit at that ceiling rather than settling low, which is the mechanical reason it costs roughly 4x the
tier-only option rather than scaling with the same staleness gate.

**Against `rig-model-12`'s finding, by the numbers, not by category:** that finding was 2630–3298 rows/day
(56–61% of the fleet's traffic) from LiteLLM's own `background_health_checks` — a content-free one-token ping
against all 68 deployments four times an hour, read by nothing, and it was switched off entirely. The
tier-only widening discussed here is a different shape at a different scale: ~15–30 *extra* requests/night
(not/day-times-four), gated by the same 14-day staleness and 12-route cap the mechanism already has, hitting
only the 7 recognised tiers' own fallback chains (16 routes, not 68 deployments), once a night (not every 15
minutes), and producing a verdict `model-plan --check` actually prints and the planner actually reads
(`tools_ok`/`tools_ok_direct`/`tools_ok_guard`). It is roughly three orders of magnitude smaller than what
`rig-model-12` measured and killed, and it has a real consumer where that one had none. The "every
deployment" option is not recommended for exactly the reason `rig-model-06`'s closing note already gave for
item 3: it reaches lanes and reserve pools nobody asked this timer to watch, at 4x the cost, for no added
lane-head protection (see below).

### 2. What is actually lost by not widening

Of the 188 records, 111 are still on a legacy (pre-2026-09-09, non-gateway) measurement path. 91 of those
have no deployment anywhere in `config.yaml` — `unrouted` is correct for them, nothing to fix. 20 have a live
deployment somewhere in the config; 4 are already inside today's 7-route reach (`mistral:codestral-2508`,
`opencode-go:glm-5.3-flash`, `opencode-go:minimax-m3`, `openrouter:inclusionai/ling-3.0-flash-sante:free` —
reachable, just not yet re-picked because they aren't 14 days stale by the (buggy) clock, or in one case
voided). **That leaves 16 legacy records that are deployed but that today's timer will never reach.**

Splitting those 16 by whether they can actually become a lane head: 6 sit in the auto-written `-fbN` chains
of the 7 recognised tiers — the exact positions the "widen the fb cap" option above reaches — and are
therefore the ones that matter for `model-plan`'s lane-head selection. The other 10 sit behind standalone
names (`cheap`, `gemma26`, `minimax`, `mistral-large`, `reasoning-paid`, `code-was`/`review-was`,
`smart-reserve`/`nemotron-ultra-nim`, `flash-25`/`flash-3`/`flash-lite`/`critic`) that are not part of the
`-fbN` cascade and would need the "every deployment" option to reach — which is the option not recommended.

The 6 at-risk fallback-chain records, concretely:

| route | chain position | age of last check | tools_ok | tools_ok_direct | risk |
|---|---|---|---|---|---|
| `nim:deepseek-ai/deepseek-v4-pro-0813` | `code-fb6` | 7 days | **None** | **None** | zero verdict of any kind, despite a clock that thinks it was "checked" 7 days ago |
| `opencode-go:gpt-5.6-luna` | `plan-paid-fb5` | 6 days | **None** | **None** | same — no evidence it can call a tool at all |
| `opencode-go:glm-5.3` | `reasoning-fb3` | 25 days | None | **False** (voided) | explicitly no positive evidence |
| `opencode-go:glm-5.2` | `reasoning-fb5` | 9 days | None | **False** (voided) | explicitly no positive evidence |
| `opencode-go:kimi-k2.7-code` | `review-fb4` | 31 days | True | True | positive, but 31 days stale and via the pre-fix direct path `rig-model-06` found untrustworthy vs. the gateway |
| `groq:qwen/qwen3.8-27b` | `bulk-fb5`, `fast-fb5` | 16 days | True | True | positive, 16 days stale, same direct-path caveat |

If `code`'s primary and fb2 both went dark tonight, `code-fb6` could become the effective head of the `code`
lane with **no measurement of any kind** behind its ability to call a tool — not stale evidence, no evidence.
The same is true of `plan-paid-fb5`. That is the concrete version of "could mislead `model-plan`'s lane-head
selection" the task asked for: not a hypothetical, a specific pair of fallback positions carrying nothing.

### 3. Recommendation, with the number attached

**Widen `routes_from_config()`'s fallback cap for the 7 recognised tiers only — do not widen to every
deployment in `config.yaml`.** Concretely, in `model-context-bench` (`routes_from_config()`, around line 195):

    alias = name if (base in TIER_NAMES and (not step or int(step.group(1)) <= 2)) else None

drop the `int(step.group(1)) <= 2` clause (or raise it past the deepest chain observed, fb6) so every
position in a recognised tier's own chain is eligible, the way the unit's comment already claims. This is a
small, mechanical change confined to a `<=` bound already sitting behind a `base in TIER_NAMES` guard, but it
is the exact lever the "cost decision" in this file's closing note refers to — so, per this task's own
instructions, it is being **recommended with numbers, not applied**.

What it buys, measured: reach goes from 7 to 16 routes tonight (task's own evidence, a few hours earlier,
had it at 11 → ~20 by the same ratio — the absolute numbers move with every replan, the ~2.3x shape does
not). Cost is roughly +15 to +30 small probe requests a night in steady state, already gated by the existing
`--stale 14`/`--limit 12`, three orders of magnitude below the traffic `rig-model-12` measured and removed,
against a mechanism that (unlike that one) has a real reader. It closes the gap for all 6 of the fallback-chain
records identified above — 2 of which (`code-fb6`, `plan-paid-fb5`) currently have no tool-call evidence at
all. It does not reach the other 10 (standalone/paid/reserve lanes), and does not touch the 91 genuinely
unrouted legacy records, which stay `unrouted` correctly.

**A second, separate bug still needs its own fix and is not covered by widening reach at all:** the staleness
clock. `age_of()` (`model-context-bench:382-392`) reads `last_checked`/`when` — the size-benchmark stamp —
which any run resets, `--tools-only` included. `mistral:codestral-2508` is proof this survives widening: it
is already inside today's 7-route reach and still carries `tools_path: direct (legacy, pre-2026-09-09)` at
age 7 days, because something else touched `last_checked` without ever getting a gateway verdict. Widening
the fb cap does not fix this — a wider net still measures the clock wrong. This needs its own read of
`tools_when` (or a per-verdict-type age) rather than the shared `last_checked`, and is left unimplemented
here for the same reason: it lives inside `model-context-bench`, which this task was told not to change
except for a fix that is trivially safe *and* confident — and this one interacts with the shared
`last_checked` semantics `merge_record` also relies on for the size benchmark, so it is not obviously
isolated enough to call trivial.

### Connection to `rig-overseer-29` (added 2026-09-13, after the gateway came back)

`rig-overseer` filed two drafts, on 2026-09-11 and -12, reporting `0 measured today` across the full fleet
and escalating to `major` on the repetition. Those were investigated live once 104 answered again and are
closed as `rig-overseer-29-the-nightly-bench-is-counted-by-the-wrong-stamp`: the bench **ran** both nights
and wrote the store (`185 records, 1 measured this run` / `186 records, 2 measured this run`); the digest
was scoring the day off `when`, the size-benchmark stamp, which a `--tools-only` run structurally never
writes. The zero was a reader bug, now fixed and proved (`1 measured today` → `8 measured today (5
tool-call, 1 big-context)` against the real store).

**What that does and does not mean for this file.** It is not an upstream cause of the drain rate measured
here, and fixing it does not raise that rate: `1` and `2` routes a night *are* the true numbers, and they
are the numbers this task already measured from the consumer side (2, 1, 2 on the 10th, 11th and 12th).
The corrected digest line simply stops hiding a small number behind a zero. Two things follow:

* the `age_of()` clock bug in item 3 above is a **different** bug from `rig-overseer-29`'s, though they are
  cousins - both come from `bench-big.json` carrying three stamps (`when`, `tools_when`, `last_checked`)
  that mean different things, and from a reader picking the wrong one. `rig-overseer-29` fixed the digest's
  reader; `age_of()`'s reader is still inside `model-context-bench` and still unfixed, for the reason this
  file already gives;
* once the corrected line is in the nightly digest, the *reach* problem becomes visible in it for the first
  time - an owner reading `8 measured today` out of 188 deployments is reading this task's finding directly.
  Expect single-digit tool-call counts on any unattended night; that is not a regression, it is item 1.

## Where the investigate-and-recommend pass left the task

Both halves of the acceptance line were, at that point, still real options, now with numbers attached
instead of "a scope and cost decision" left unquantified: widen the fb cap (not the whole config) for
~+15-30 requests/night and close 6 identified fallback positions, 2 of them completely blind today — or
correct the unit's comment to state the ~7-16-route reach it actually has and accept that 6 fallback-chain
positions stay unmeasured until promoted. That pass changed no file outside `.scratch/`.

## Owner's decision and implementation, 2026-09-13

**Decision: widen.** Take the first option above — relax `routes_from_config()`'s `fb<=2` cap for the 7
recognised tiers only, leave every standalone/reserve lane out of reach on purpose. Do **not** widen to
every deployment in `config.yaml` (measured at ~4x the cost for lanes that never get promoted into a tier).
Also fold in the `age_of()` staleness-clock fix flagged by the earlier pass: it turned out to be cheap and
isolated (a local closure, gated by the already-parsed `args.tools_only`, touching nothing `merge_record`
relies on), so it was fixed alongside rather than left for a second task.

### The change

`rig/.the-refresh-timer-reaches-ten-of-188-records.py` — idempotent, `ast.parse`-validated before install,
`.bak-<slug>` kept beside each file it touches (on the host that was patched, per this repo's own backup
convention — not in git), refuses to guess if the code it expects is not there. Two independent fixes:

1. **`routes_from_config()`** (`model-context-bench` around line 195): dropped the `int(step.group(1)) <= 2`
   clause, so `alias = name if base in TIER_NAMES else None` — every position in a recognised tier's own
   fallback chain is now eligible, not only fb1/fb2.
2. **`age_of()`** (`model-context-bench` around line 385): in `--tools-only` mode (the only mode this timer
   ever runs in), the staleness clock now reads `tools_when` instead of `last_checked`/`when`. A record
   whose `tools_path` is still a legacy direct one and has no `tools_when` at all now scores as never
   measured (the oldest thing there is), instead of reading "fresh" off a `last_checked` stamp that a
   `--tools-only` run touches regardless of whether it got a gateway verdict. A full (non-tools-only) run's
   clock is unchanged.

The same patch also corrects `model-bench-refresh.service`'s own comment, which promised "every deployment
in the config is re-measured inside a week" — untrue even before this widening. `rig/.refresh-the-oldest-
measurements.py` (the original installer, still tracked, still re-runnable) had its embedded copy of that
comment corrected too, so a future from-scratch reinstall doesn't regress it. `rig-model-06`'s closing note
made the same "whole config inside a week" claim; corrected there as well, in place, with a dated note
rather than a silent rewrite.

### Live verification, 2026-09-13, LXC 104 (`pct exec 104`, gateway reachable throughout)

Deployed the standard way: `scp` to the hypervisor (192.168.1.152), `pct push` into 104, proved on a copy of
each live file first (`ast.parse` passes, a second run reports "already ..." for every fix), then run for
real against the installed `/usr/local/bin/model-context-bench` and `/etc/systemd/system/model-bench-
refresh.service`. Backups: `model-context-bench.bak-the-refresh-timer-reaches-ten-of-188-records` and
`model-bench-refresh.service.bak-the-refresh-timer-reaches-ten-of-188-records`, both on 104.

**Reach, before and after, same live `config.yaml`:**

    BEFORE (installed tool, unpatched):  routes_from_config() -> 10 routes
    AFTER  (installed tool, patched):    routes_from_config() -> 15 routes

(The task's earlier investigation read 7 and then 11 a few hours apart off a MEGA mirror while the gateway
was unreachable; `model-plan` had replanned the tier chains again by the time this pass could reach 104
live, hence 10, not 7 — the absolute count moves with every replan, same as the investigation log already
noted. The +5 routes gained include both previously-completely-blind fallback positions the investigation
named: `nim:deepseek-ai/deepseek-v4-pro-0813` (`code-fb6`) and `opencode-go:gpt-5.6-luna`
(`plan-paid-fb4/fb5`, chain position also drifted a slot since the write-up).)

**A real run at the new cap**, triggered manually (`systemctl start model-bench-refresh.service` — the
timer's own next scheduled run was ~20h out): `wrote: /etc/litellm/bench-big.json (188 records, 7 measured
this run)`, all 7 flagged `never measured` by the corrected `age_of()` — up from the historical 1-2/night
this same unit drained on the three unattended nights the original evidence recorded. Full selection line:

    7 route(s) whose measurement is 14 days old or more, at most 12 this run
       mistral:codestral-2508                   never measured
       groq:qwen/qwen3.8-27b                    never measured
       opencode-go:minimax-m3                   never measured
       openrouter:inclusionai/ling-3.0-flash-fi never measured
       nim:deepseek-ai/deepseek-v4-pro-0813     never measured
       opencode-go:gpt-5.6-luna                 never measured
       opencode-go:glm-5.2                      never measured

`nim:deepseek-ai/deepseek-v4-pro-0813` (`code-fb6`) got a real verdict this run: `tool call: True 3/3 via
proxy:byname`, `tools_when` now set — one of the two positions the investigation flagged as carrying zero
evidence of any kind now carries a positive one. `opencode-go:gpt-5.6-luna` hit `HTTP 500` both ways (a
transient provider error, `tools_ok` still `None`) — no verdict yet, but it is now actually being asked, and
the corrected clock will keep it in the "never measured" set until it lands one, instead of letting a stray
`last_checked` touch hide it again.

**The `age_of()` fix, confirmed against the real record it was written for:** `mistral:codestral-2508` still
has `tools_path: direct (legacy, pre-2026-09-09)` and `tools_when: None` after this run (its gateway attempt
hit a 429, so `merge_record` correctly left the verdict alone) — under the old clock this would read as
"0 days old" (`last_checked` was touched today) and vanish from the stale list for another fortnight; under
the fixed clock it still reads as never-measured and stays eligible for the very next run. Checked directly
against the live store, both ways, before concluding this: old clock said age 0, new clock said age
1,000,000 (never measured), for the same record, same moment.

**`llm-verify`, before deciding this was clean:** immediately after the manual run it reported several
lanes `FAIL … Connection refused`. Traced to `litellm.service` itself restarting at that exact moment
(`journalctl -u litellm`: a Prisma query-engine death mid-request, `Stopping litellm.service`, a `stop-
sigterm` timeout, `SIGKILL`, restart, `OnFailure=` triggered) — unrelated to this change, which never
touches `litellm.service`, `config.yaml`, or any live gateway state. Re-ran `llm-verify` once the proxy had
been stable for a few seconds: all 13 lanes (`plan`, `plan-paid`, `reasoning`, `review`, `bulk`, `mistral`,
`devstral`, `agent`, `fast`, `code`, `gemini`, `vision`, `smart-reserve`) resolved cleanly, no failure class
new relative to what this repo's own `rig-model-06`/`rig-model-21` work already documents as the platform's
normal instability. `model-plan --check` was also read after the run and shows the tools-evidence line with
its path annotation unchanged in shape (e.g. `fast mistral codestral-2508 tools yes 33% via direct (legacy,
pre-2026-09-09)`), confirming the widened reach and the corrected clock did not disturb how the planner
reads that evidence.

Repo mirror kept in step: `devtools-stacks/litellm/model-context-bench` patched identically and confirmed
byte-identical to the installed file (`md5sum` `f1137a4652b27a044f589c56232c3d84` both sides).

No file this task was asked to leave alone beyond the two touched above (`bench-big.json`, `model-guard`,
`config.yaml`, any other live gateway state) was changed. `.scratch/` test copies used to prove the patch
before installing it were removed; only files this task itself created were deleted from `.scratch/` (other
agents' unrelated work there was left alone). No key value was printed at any point.

**Acceptance met:** the timer's reach and the unit's own comment are now consistent (16-ish routes across
the 7 recognised tiers' fallback chains, not "every deployment"), proved by a live before/after route count
and a real run at the new cap; a record whose `tools_path` is still a legacy direct one is no longer counted
as fresh by `age_of()` merely because a `--tools-only` run touched `last_checked` — proved against the exact
record (`mistral:codestral-2508`) the investigation named.
