# Why lane members keep leaving and coming back (gateway, measured 2026-10-13)

Read-only measurement on LXC 104. Method: every `config.yaml` snapshot of the last ~5 days (288 snapshots that touch the file, 10-min grid) was parsed to `(lane, litellm model)` sets; each removal was joined to the writer that wrote in that interval (`quota-replan`, `model-daily-cap`, `model-repair`, ...) and to that run's own journal lines (`leaves -`, `is replaced by`, `leads - replaces`, `was parked`, ...). Provider quota windows were read from `quota-state.json` as committed in the same snapshot. Restarts come from the `litellm-reload-why` journal ("restarted and ready").

Journal retention starts 2026-10-08 22:00 +03; all numbers below are from then on. Times are gateway local (EEST, UTC+3).

## 0. Two facts that frame everything

1. **The stability gate (dwell + margin) only exists since 2026-10-11 05:21 +03.** First `stays in place of` / `leaves -` lines are at 10-11 05:21 (`plan_gate.py` S2). Before that the planner had no hold at all. Of the 354 removals in the window, 107 are before it (64 of them carry no reason line because nothing was logged: no hold existed) and 247 after. The rest of this report is about the 247.
2. **Membership changes cause most restarts.** Since S2: 73 restarts in 3.7 days (1.27/h); 63 snapshot intervals changed membership and carry 58 of the 73 restarts (the other 15 came from intervals with no lane change). Only ~5 changes were pure additions.

## 1. Cause table (post-S2: 10-11 05:22 to 10-13 22:00, 247 removals, 123 re-added within 24 h)

"Snapshots touched" = snapshot intervals (about one restart each) that contain at least one removal of this cause; "exclusive" = intervals where this is the only cause, i.e. the minimum a fix would remove.

| # | Cause | Removals | Re-added <=24 h | Snapshots touched / exclusive | Decided at | After today's ~12:00 UTC install |
|---|---|---|---|---|---|---|
| 1 | Provider quota window used up (free band 100%, monthly hold) | 62 (50 openrouter-free, 12 opencode-go) | 24 | 10 / 3 | `stability.py:324-338` via `plan_gate.py:108` ("in no candidate list") | 0 since install (fix works; no new spent window has occurred yet to prove it) |
| 2 | `lead` / `last-chance` lanes rebuilt from scratch every run, no hold, no dwell | 34 | 22 | 22 / 8 | `marked.py:209-286`, `lead_lane.py:96-125`, `preview.py:478-515`; never passes `chain.py:672-681` (`_hold`) | 6 removals after install, unchanged |
| 3 | `model-daily-cap` parks a primary on one 429 for the whole day, restores at 03:14 | 40 (28 "parked head" + 12 daily-cap writes without a reason line) | 18 | 16 / 9 | `model-daily-cap:854-899` (`probe_primaries`), `add_block` | 0 since install (no park has happened since either) |
| 4 | `model-health` rest treated as "dead" at once | 26 | 19 | 8 / 2 | `stability.py:309-310`, `evidence.py:386-398`, `model-health:96-99,603-617` | 2 removals after install, unchanged |
| 5 | `midchain_unsafe` provider not in last position | 19 | 10 | 11 / 1 | `stability.py:319-320` | 4 removals after install |
| 6 | Newcomer replaces a member after dwell (`is replaced by`) | 17 | 11 | 11 / 2 | `plan_gate.py:118-121` | 1 after install |
| 7 | Probe failed / no tool call | 10 | 3 | in "other" | `stability.py:314-318` | 3 after install |
| 8 | `model-repair` urgent re-plan (no hold by design) | 10 | 3 | in "other" | `chain.py:674`, `model-repair:457-500` | 7 after install |
| 9 | Head swap (`leads - replaces`) | 7 | 2 | 2 / 0 | `stability.py:258-294` | 0 |
| 10 | Chain shorter / lane conditions / daily-limit deny / refusals / unknown | 22 | 11 | rest | | |

Pre-S2 for reference (10-08 22:10 to 10-11 05:22): 107 removals, 64 re-added. 64 had no reason line at all (a lane member left because the chain was simply recomputed); only 1 such removal exists after S2. The "157 unclassified" in the earlier replay is mostly these, plus the quota-window removals (which show up as "in no candidate list" with no deny entry, rows 1) and the lead lane (row 2).

### How row 1 and 3 relate to today's fix
Rows 1 and 3 were about 40% of post-S2 removals; the 12:00 UTC fix (members of a spent window or a "daily limit" deny stay listed, `stability.py:297-321`, `plan_gate.py:112-113`) targets exactly them. Evidence it works: zero removals of these kinds since 14:58 +03. Evidence it is unproven: there was no new window exhaustion or park since, and members that left before the install are not put back until the reset (the line `stays - its allowance is used up` has never been printed yet: 0 occurrences in the journal).

## 2. Top causes that remain, with examples

### A. `lead` and `last-chance` bypass the stability gate (largest remaining single driver)

`_hold` (`chain.py:672-681`) is the only place `hold_members` / `hold_head` run, and it is one of `PASSES` (`chain.py:691`) used by `plan_lane` for the ordinary lanes. The `lead` lane and the `last-chance` queue are built in `preview.py:478-515` through `marked.plan_lead` / `marked.plan_last_chance`, which sort by rating, apply `lead_free_per_provider=2` and `lead_chain_max=8` (`settings.py:173-174`) and return. There is no live-member hold and no dwell, so whoever is 8th (or the 3rd of a provider) in a rating order that moves a little, or by a `slow_tail` bucket, changes places every run.

Numbers: 34 removals, 22 re-added <=24 h, 22 of the 63 membership snapshots touch it, 8 of those are lead-only.

Example 1 (12 Oct, `lead`, one slot flapping between two models, 12 changes in 36 h). Snapshot timeline for `lead|gemini-3.7-flash`: OUT 10-12 10:43, IN 13:27, OUT 15:32, IN 18:17, OUT 22:15, IN 10-13 00:59, OUT 03:14, IN 07:01, OUT 09:06, IN 13:54, OUT 18:42, IN 21:49. The mirror member `nvidia/nemotron-3-super-120b-a12b` is IN exactly when the other is OUT. The planner printed, for the 10:38 run, `then 3 nvidia/nemotron-3-super-120b-a12b rating 54.2` with no `gemini-3.7-flash`, and for the 13:22 run `gemini-3.7-flash(74.0)` with no `nemotron-3-super`. The latency record that feeds the sort key is unchanged in all of them (`p50 16.6 p95 176.8 s (32)`, shown by `arbiter: ... gemini-3.7-flash answers slower than the 60 s head bound (p50 16.6 p95 176.8 s (32))` at 10:08, 10:38, 13:22, 15:26, 18:16, 22:08). So the swap is not rating or latency movement; it is an unheld edge of the cap. Each swap is one restart: `litellm-reload-why` 2026-10-13 15:48:26 `restarting for 1 row(s) the proxy does not hold: lead-fb4 new` (and the same at 17:48:47, 20:11, 20:43).

Example 2 (11 Oct 05:20-05:25, 4 members of `lead` replaced in one write; the whole marked group `modelscope` dropped out when its window closed, and the unheld lane re-sorted around it). Journal 05:21:01: `lead: github_copilot is marked lead but has no usable model`, `lead: modelscope is marked lead but has no usable model`, snapshot 05:25 removes `Qwen/Qwen3.8-27B`, two `DeepSeek-V4-*`, and `gemini-3.8-flash`.

Example 3 (post-install, 13 Oct): of the 13 restarts after 14:58, four (15:48, 17:48, 20:11, 20:43) are a single `lead-fbN new` row.

**Smallest universal fix:** run the lead and last-chance lists through the same `plan_gate.hold_members` (live member stays unless dead or a challenger beats it by the margin after the dwell), using `lead_eligible` as the `dead_why` instead of the room-lane eligibility. About 15 lines in `marked.plan_lead` / `plan_last_chance`: pass `live=_ordering.live_members(name)`, the same `rules=plan_gate.policy(pol)`, `beats=clearly_better(..)` on `_lead_rating`. No names involved.
**Estimated effect:** 6 to 8 restarts of 63 membership intervals removed outright (the lead-only intervals; simulation of dropping lead removals together with their re-adds and same-lane replacement adds gives 6), up to 22 if the other causes in the shared intervals are also removed. About 8-11% of all restarts.

### B. `model-repair` reads a restart as a dead tier, then re-plans with no hold (cause of cascades, not counted as "removals" at all)

`model-repair` probes each tier, and a probe failure goes straight to `broken` (`model-repair:457-471`). `proxy_fault()` (`model-repair:160-174`, which already lists "connection refused", "remote end closed", ...) is used only on the post-repair verification (line 526), not on the first pass. A repair then re-plans the broken lanes with `--urgent`, and `_hold` skips the hold for an urgent lane (`chain.py:674`). Of the 8 repair episodes in the journal, 7 were mostly "Connection refused" or "Remote end closed" (the proxy was down).

Example (13 Oct): a one-row lead swap triggered the restart at 15:48:26 (`lead-fb4 new`); the restart was applied at 15:50:56 (`the restart has waited 150s ... Applying it`) and the proxy came ready at 15:51:29. `model-repair.service` started at 15:50:43 and printed `plan BAD ... Remote end closed connection without response`, `code BAD <urlopen error [Errno 111] Connection refused>`, `reasoning BAD ...`, `fast BAD ...`, `broken: plan, code, reasoning, fast`, `re-planning with live verification`. Result: `15:56 restarting for 12 row(s) ...` then a second re-plan at 16:00 (`not answering /health/readiness 180 s after the reload`) and another restart at 16:03, plus a verify restart: 3 extra restarts and 4 lanes rewritten without hold, all caused by the first restart. Same pattern at 17:48 (lead swap) -> 17:51 repair `broken: review, reasoning` -> restarts at 17:54, 17:59, 18:02. Earlier: 10-10 01:32, 09:36, 11:33, 23:38 and 10-12 09:48.

Numbers: 18 of 112 restarts in the whole window carry a `model-repair` reason; post-S2 7 of 73 (10%). Removals from these writes are 10 (3 re-added), but each episode rewrites 2-4 lanes without the dwell.

**Smallest universal fix:** in `model-repair` first pass, if `not calls and proxy_fault(detail)`, do not add the tier to `broken`; wait for `proxy_ready()` (up to `SETTLE_WAIT`) and probe once more. Also skip the pass when `gateway-restarts.json` shows a restart in the last few minutes. 5 lines, no model names.
**Estimated effect:** 7 of 73 restarts (about 10%) and the unheld lane rewrites that came with them. This is the only fix that also removes restarts that are not membership changes.

### C. A `model-health` rest removes the member at once, however short the rest

`member_dead` returns "resting" for any live rest (`stability.py:309-310`); `evidence.resting` is true while `rest_until` is in the future (`evidence.py:386-398`); `model-health` sets a rest when the Wilson lower bound of the broken share reaches 0.35 over a window of at least 12 attempts (`model-health:96-99`, `603-617`; windows widen 30 -> 120 -> 360 min). The rest is 30 min doubling to a 4 h cap. A removal costs two restarts (out and back).

Numbers: 26 removals, 19 re-added <=24 h, 8 snapshots touched (2 exclusive). Many lanes at once: one model rests in 4 to 10 lanes in a single write.

Example 1 (12 Oct, borderline): `13:22:39 strong: nvidia_nim/moonshotai/kimi-k3 leaves - ... (resting: 20 of 40 attempts broke in 120 minutes (lower bound 0.35 >= 0.35) (resting 5 more minute(s)))`. Snapshot: OUT 13:27, IN 14:18. A member leaves for a rest that has 5 minutes left; the lower bound equals the threshold.
Example 2 (11 Oct): `20:38:50 ... z-ai/glm-5.3 leaves - ... (resting: 10 of 16 attempts broke in 30 minutes (lower bound 0.39 >= 0.35) (resting 19 more minute(s)))` printed in 10 lanes at once (plan, reasoning, code, condense, strong, bulk, review, review-static, plan-paid, arbiter); snapshot 20:47 removes 10 rows, most re-added within a day.
Example 3 (13 Oct): reasoning/review `deepseek-v4.1-flash`: `06:57:56 ... (resting: 231 of 231 attempts broke in 1440 minutes ... (resting 94 more minute(s)))`; OUT 07:01, IN 13:23 (6.4 h). Here the removal is justified; the problem is only that the same code path treats a 5-minute rest the same.

**Smallest universal fix:** hysteresis band on the rest, in `member_dead`: a live member that is resting stays listed (like a spent member, held by `plan_gate.hold_members`'s `spent` branch) unless the rest is long, for example `rest_until - now >= 2 * REST_MINUTES * 60` or `rests_today >= 2` (the record already holds both, `model-health:586-590`). A short rest is already handled at call time by the router's cooldown; the planner does not need to rewrite the file for it. Constants only, no names.
**Estimated effect:** 2 restarts certain (exclusive intervals), up to 8 (3-11%); also takes the dependent re-adds with it.

### Also found, smaller

- **midchain_unsafe (row 5):** 19 removals, 10 re-added, 11 intervals. `stability.py:319-320` removes a member when it ends up behind the head; whether it ends up there flips with ordering. Example: 10-13 `03:09:56 strong: gemini/gemini-3.8-flash leaves - its provider is midchain_unsafe, and a member stands behind the head` (also code, reasoning, plan, review); restart at 03:13:00; snapshot OUT 03:14, IN 06:51 (3 h 37 min). Better fix than leaving: demote to the last position instead of dropping; not sized further here.
- **Quota windows (row 1):** example of the daily loop the fix removes: `openrouter/nvidia/nemotron-3-ultra...:free` in `review-static`: IN 10-13 03:14 (after the 00:00 UTC reset), OUT 06:51 (window at 100% again, `free band window 100% used until 2026-10-14 00:00 UTC`), two restarts a day for one provider; 36 "in no candidate list" lines between 10-12 08:01 and 10-13 06:57.
- **Daily-cap (row 3):** `probe_primaries` parks a model for the whole day after one probe returning "429" (`model-daily-cap:896-899`), including a per-minute 429. 19 parks in 4 days (10-09 x3, 10-11 x6, 10-12 x5 plus one storm park, 10-13 x5), 21 daily-cap config writes, 21 "Proxy restart: ok", restores at 03:14 / 03:17 / 03:33. Example: `2026-10-12T08:14 the primary of tier code (gemini-3.6-flash) was parked: the provider returns 429`, then 08:44 `gemini-3-flash-preview`, 09:15 `gemini-3.5-flash`, 09:45 `gemini-3.1-flash-lite`: four parks in 90 min, each its own write and restart, all restored together at 10-13 03:33. Now covered by the install when the planner reads the deny; the parking itself is not hysteretic.
- **Slow-tail / latency flags:** not a driver by itself in this data. The p95 record behind the lead flip was constant; `_slow_by_p95` (`evidence.py:207-214`, `LATENCY_MIN_CALLS=20`) did not flap. The adapt marks (`quota-replan: adapt:`) wrote 3 times in the earliest days and are quiet since.
- **Probes ("busy now, kept"):** handled correctly: a 429/503/timeout keeps a live member (`stability.py:297-321`, 119 "busy now, kept" lines); not a cause.
- **Not found as causes:** rating changes (member leaves are not rating-driven; the 5.0-point margin and 24 h dwell work: 17 replacements in 3.7 days, 1 pre-dwell), eligibility (key, context floor: 5 removals), pool size (the "left out" counts are steady).

## 3. Before and after today's ~12:00 UTC install (plan_gate.py mtime 14:57:59 +03; modelplan 14:57-14:58)

| | before (10-13 00:00 to 14:58) | after (14:58 to 22:00, 7.2 h) |
|---|---|---|
| removals | 75 (5.0/h) | 23 (3.2/h) |
| of them quota-window or daily-cap | 38 | 0 |
| restarts ("restarted and ready") | 16 (1.07/h) | 13 (1.81/h) |

Restarts did not fall: 4 of the 13 are single `lead-fbN new` swaps (cause A), 4 are the two model-repair cascades (cause B: 16:00, 16:03, 17:57, 18:02), the rest are mixed membership writes (18:38, 19:10, 21:46) and a coalesced one. Without the two repair cascades the rate is 0.97/h. Removals fell as expected (the removed kinds are gone), but the remaining sources are exactly causes A, B, C, 5.

## 4. Combined estimate

Over the post-S2 replay (63 membership intervals, 73 restarts):

| Fix | Restarts avoided (certain / ceiling) |
|---|---|
| A. hold for `lead` / `last-chance` | 6-8 / 22 |
| B. `model-repair` ignores proxy faults | 7 / 7 |
| C. rest hysteresis | 2 / 8 |
| Together | about 15 to 23 of 73 (20-30%) |

The ceiling is limited because most intervals mix causes (a restart goes away only when every change in it does). The lower numbers use exclusive intervals only. The remaining 50-60% are the long tail: midchain placement (11 intervals), daily-cap parks (16), replacement after dwell (11, by design), probe failures and plain reorders (15 restarts came from intervals with no membership change at all).

## 5. Recommended order

1. **B first** (5 lines, removes cascades and the only unheld rewrites that matter; no risk).
2. **A** (about 15 lines, the largest remaining single driver, reuses `plan_gate.hold_members`).
3. **C** (constants in `member_dead`).
4. Midchain demote-instead-of-drop and a one-429 park band in `probe_primaries` (a park only after N consecutive probes or after the 429 persists for X minutes) as follow-ups.

## 6. Caveats

- Snapshots are on a 10-min grid; two writes inside one interval are one event. Restart counts are exact (journal); removals per cause are attributed by writer and journal line, 42 of 247 post-S2 removals stay in "other" (probe failed 10, chain shorter 6, lane conditions 5, daily-limit deny 4, other writers 17).
- The re-add column counts a member back in the same lane within 24 h of its removal; removals in the last 24 h cannot yet show a re-add, so late-window rows (including everything after the install) are understated.
- Before 10-11 05:21 no dwell existed, so the earlier 95 h replay mixes two regimes. The post-S2 table is the one to act on.
- The effect of today's install on rows 1 and 3 is by absence only (no new window exhaustion or daily-cap park since 14:58). The first morning 429 on a primary and the next used-up window will be the proof.
- Gateway scratch (`/tmp/churn`) was deleted. No repo or gateway file was changed.
