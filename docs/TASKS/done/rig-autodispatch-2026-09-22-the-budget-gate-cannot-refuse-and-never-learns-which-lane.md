---
id: rig-autodispatch-2026-09-22-the-budget-gate-cannot-refuse-and-never-learns-which-lane
project: free-llm
source: measurement
severity: critical
depends_on: []
evidence:
  - "`budget_ok()` (`/usr/local/bin/rig-autodispatch` on 192.168.1.232, lines 432-488) picks the single
    **best** free provider by headroom across all allowance rows and compares that one number to
    `MIN_HEADROOM = 0.2`:
    `for row in (data.get(\"allowances\") or []): if not row.get(\"free\") or not row.get(\"day_capacity\"):
    continue; headroom = 1.0 - (float(row.get(\"percent\") or 0) / 100.0); if headroom > best: best = ...`"
  - "The `ollama` row is `{\"day_capacity\": 1000000, \"percent\": 0.0, \"free\": true}` - a local endpoint
    with an arbitrarily large declared capacity that never spends any of it. Measured in
    `/etc/litellm/usage.json` 2026-09-22 09:02: `ollama 14 calls of 1000000 = 0.0%`. Its headroom is a
    constant **1.0**, so it is always `best`, so the branch `if best < MIN_HEADROOM` at line 478 is
    **unreachable**. `budget_ok()` cannot currently return False for want of capacity at all - only for an
    unreadable file, a wrong `version`, or a snapshot older than 60 minutes."
  - "It never sees a lane. `budget_ok()` reads exactly five paths - `version`, `written`,
    `allowances[].{free,day_capacity,percent,provider}`, and `limits.purse.*.percent`. It does not read
    `allowances[].served_as`, does not read `limits.rows` (which carries `lane_on` per lane), and does not
    read `limits.caps.volume_reserve.tiers` - which literally names `[\"code\", \"review\", \"reasoning\"]`.
    A `review` dispatch is therefore authorised by `ollama`'s headroom. Grep confirms the only `limits`
    access in the whole script is `limits.purse` at line 469."
  - "Two unknowns are handled in opposite directions inside one function whose own docstring says *\"Every
    unknown is a refusal\"*. `day_capacity: null` skips the row entirely (line 457) - which silently drops
    `cohere`, a provider the policy has `enabled`, `free`, `provider_request_cap: 100` and
    `provider_rpm: 20` for. `percent: null` is coerced to `0` (line 460), i.e. **full headroom** - a
    provider whose usage is unknown reads as completely unused."
  - "`lane_paused()` (lines 416-427), the only lane-shaped gate in the file, fails **open**: an unreadable
    or missing `/var/lib/review-server/lane-pause.json` returns `(False, \"\")`. The opposite convention to
    `budget_ok()` in the same script."
  - "The snapshot can arrive stale and be reported as fresh. `litellm-usage-push` (serv1, 192.168.1.152)
    line 28 regenerates the snapshot inside the gateway with `>/dev/null 2>&1` and **never tests the exit
    status**; it then pulls and pushes whatever is on disk and prints
    `usage snapshot copied: N bytes, version 2`. The only backstop is `budget_ok()`'s 60-minute `written`
    check - against a push interval of 15 minutes, so three missed pushes pass unremarked."
  - "Measured today the gate is not even reached: every tick since 04:50 UTC ends at the first gate -
    `refusing: already opened 4 room(s) today (cap 4)` at 04:50:01, 05:10:01, 05:30:23, 05:50:23. So the
    snapshot is currently influencing nothing, and the defects above are latent rather than firing."
acceptance: "with a free provider deliberately over its day capacity in the snapshot and `ollama` present,
  `rig-autodispatch` refuses to open a room for a lane that provider serves, and names the lane and the
  provider in the refusal - proven by a live dispatch attempt against a doctored snapshot, not by reading
  the code. And with `percent: null` on that same row, it refuses rather than treating it as 0."
generated_by: measurement
proposed_on: 2026-09-22
status: done
outcome: "fixed and proven live 2026-09-22 (commit e6bbcdd (archive: «fix: the budget gate refuses per lane, and can refuse at all») 'fix: the budget gate refuses per lane, and
  can refuse at all', plus follow-up a936bb0 (archive: «fix: two small, safe pieces of the budget-gate finding»)); this file's own 'Fixed, 2026-09-22' section records
  the installed rig/.the-budget-gate-refuses-per-lane.py (live md5 f81e6e0b842d1ed7791316bda84c9d40)
  and dry-run proofs against doctored snapshots showing per-lane refusal naming the provider and lane,
  and an unreadable percent read as a refusal rather than 0. Re-read 2026-09-27: the file was left in
  proposed/ past its own documented closure; moving to done/."
---

# The budget gate cannot refuse, and it never learns which lane it is refusing for

Two separate faults that happen to cancel each other out today, which is why neither has been noticed.

## It cannot refuse

`budget_ok()` takes the **maximum** headroom across free providers. `ollama` is a free provider with a
declared day capacity of 1,000,000 and essentially no spend, so its headroom is pinned at 1.0 and it wins
that maximum every time. The comparison the whole function exists to make -

    if best < MIN_HEADROOM:

- can never be true while that row is present. Everything after it is dead code. The gate that is meant to
stop the rig dispatching onto exhausted providers is, as configured, a constant `True`.

This is not an argument for removing `ollama` from the snapshot. It is an argument that "the best of all
providers" is the wrong reduction: a local model with unlimited capacity does not make a Gemini quota less
spent. The reduction has to be *per lane*, over the providers that lane can actually reach.

## It never learns which lane

That is the second half, and it is the one that turns a quota into dead rooms. The dispatcher decides
"may a room open" from eight aggregate provider rows and nothing else. It does not know that the room it is
about to open will run on `review`, that `review` is served by `nvidia_nim` and `opencode.ai`, and that
neither of those is `ollama`.

**The snapshot already carries the missing link and the dispatcher does not read it.** Three fields:

* `allowances[].served_as` - the SDK names that fed this basket;
* `limits.caps.volume_reserve.tiers` - `["code", "review", "reasoning"]`, the lanes the policy reserves
  capacity for, by name;
* `limits.rows[].lane_on` - the policy's `paid:` switch, per lane.

All three are rendered by the panel and read by nobody who decides anything. The one part of the snapshot
that knows about lanes is the part the dispatcher ignores.

## The two unknowns pointing opposite ways

The docstring promises *"Every unknown is a refusal."* The code does not keep that promise consistently:

| unknown | line | what happens | is that a refusal? |
|---|---|---|---|
| file unreadable | 440 | refuse | yes |
| `version != 2` | 443 | refuse | yes |
| `written` older than 60 min | 447 | refuse | yes |
| no free row with a capacity | 463 | refuse | yes |
| `day_capacity: null` on one row | 457 | **row skipped** | no - it vanishes |
| `percent: null` on one row | 460 | **treated as 0% used** | no - it passes |

`cohere` is live proof of the fifth line: the policy enables it, marks it free, and gives it a request cap
and an rpm, and `budget_ok()` cannot see it because its `capacity:` entry was never written.

## And the transport can hand it a stale file with a success message

`litellm-usage-push:28` runs `model-usage-json` inside the gateway with all output and all exit status
discarded, then copies whatever `/etc/litellm/usage.json` happens to contain. If the generator dies -
a missing `.env`, Postgres down, a decrypt failure - the transport prints `usage snapshot copied` and the
dispatcher reads yesterday's numbers until the 60-minute `written` check catches up. Testing that one exit
status is the cheapest part of this whole task file.

## What is genuinely correct here, and should not be changed

* the `version` check. `budget_ok()` refusing a snapshot whose contract it does not know is why the
  per-model capacity fix cannot simply change the row shape, and that is the check working as designed.
* the `written`-based age check rather than file mtime - it survives a stale push, which mtime does not.
  (`review-server:2679` uses `getmtime` for the same file; that one *can* be fooled.)
* the mirror path itself. Measured 2026-09-22 05:54 UTC: gateway and mirror byte-identical,
  md5 `b5cc9d1c99918331869435054078ca2f` both sides, 9.7 minutes of lag against a 60-minute tolerance.

## Fixed, 2026-09-22

Installed by `rig/.the-budget-gate-refuses-per-lane.py`; live md5 `f81e6e0b842d1ed7791316bda84c9d40`,
repo copy identical, backup `/usr/local/bin/rig-autodispatch.bak-the-budget-gate-refuses-per-lane`.

**Lanes are not chosen per task on this rig**, which the finding above assumed without saying. The
dispatch endpoint sends the canvas's *currently active agent profile*; each agent profile carries one
`llm_profile_ref`; `canvas-llm-profiles` writes one llm profile per lane whose model is
`litellm_proxy/<lane>`. So the lane of the next room is a property of the host at that moment - the same
for whichever task is picked - and it is readable before the pool is even built. Measured: active
profile `default`, `llm_profile_ref: review`, the lane the three rooms died on.

Three new pieces in `rig-autodispatch`: `dispatch_lane()` (asks the canvas), `lane_chain()` (walks
`model_list` and `router_settings.fallbacks` in the mirrored router config and resolves every deployment
to a policy service with the same endpoint-to-service tables `model-usage-json` uses, commit `7de74d8` (archive: «fix: a service is named by its endpoint, not its protocol»)),
and `budget_ok(lane, links)` - the same snapshot checks as before, with the headroom maximum taken over
*this lane's own chain* instead of over every free provider on the rig. Still a maximum, deliberately:
one live link is enough, because requiring all six links of a fallback chain to have headroom is the
milder shape of the outage `7fc99d3` (archive: «fix: the purse only blocks when free capacity is gone too») fixed. A spent purse still cannot block a lane whose free links
have room; it only decides the case where a paid link is the last one left.

Measured, `review`'s chain: 7 deployments over 6 aliases, services `opencode-go`, `nim` and
`openrouter-free`. `ollama` is not among them and never was.

Acceptance, proven by disposable `--dry-run` invocations against doctored snapshots pointed at with
`LITELLM_USAGE_MIRROR` (the live mirror was never written), the first three on one snapshot where `nim`
and `openrouter-free` are at 100% of their day capacity and `ollama` is untouched at 0.0%:

    old code, review   budget: ollama has 100% of its day left ... -> DRY RUN: would dispatch   (the bug)

    new code, review   refusing: no provider behind lane review has 20% of its day left - nim has
                       0.0% of its day left; openrouter-free has 0.0% of its day left - its paid link
                       opencode-go: the paid purse is 100% through its monthly window (limit 95%) -
                       headroom at a provider this lane cannot reach is not headroom for this room

    new code, bulk     budget: lane bulk reaches nim, openrouter-free, mistral, llm7, ollama; ollama
                       has 100.0% of its day left ... -> DRY RUN: would dispatch          (the negative)

    new code, review, with `nim` at `percent: null` instead of 100: refuses, and says "nim has an
                       unreadable share of its day left" - an unreadable percentage is not headroom.

Against the real, undoctored snapshot it passes and names `nim` at 99.6% - today's rig is unaffected.

`rig-autodispatch.timer` was stopped at 11:28:12 UTC and started again at 11:28:32 UTC, twenty seconds,
with no tick due inside that window (last 10:57:53, next 11:35:58).

### Left alone, on purpose

* `day_capacity: null` still drops a row from the global "is there any free capacity at all" check. It
  no longer vanishes where it matters, though: a link of the *checked lane* with no declared capacity is
  now reported as unreadable and cannot authorise a dispatch. Writing `cohere`'s capacity into the
  policy is the real fix and belongs in the policy, not here.
* `lane_paused()` still fails open. It answers a different question - has the gateway given up on every
  lane - and its file is written by another service; reversing its direction without measuring what
  writes it is how the morning's outage happened.
* The `version` check, the `written`-based age check and the mirror path, all named above as correct.
* `rig-health` and `chain-audit`'s own host-to-service confusion: that is the sibling task file
  `rig-model-2026-09-22-paid-fallback-only-is-not-enforced-and-a-spent-purse-is-the-head-of-two-lanes.md`,
  separate work.
