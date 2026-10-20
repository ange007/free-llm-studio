---
id: rig-model-2026-09-22-the-allowance-counter-cannot-see-a-real-quota-refusal
project: free-llm
source: measurement
severity: critical
depends_on: []
evidence:
  - "Three rooms died within 20 minutes on 2026-09-22, all dispatched from the panel, all on lane
    `review`: `964ba9db` (jqfsm-01-crlf-drift), `decbf9ea` (vicus-prod-47-no-checkout), `1e162f29`
    (foundation-test-11-inverted-coverage). Their last events are
    `LLMRateLimitError: No deployments available for selected model, Try again in 1710806 seconds.
    Passed model=review` followed by
    `LLMBadRequestError: Invalid model name passed in model=review`."
  - "1,710,806 seconds is **19.8 days** - LiteLLM's cooldown derived from the provider's own
    retry-after, i.e. a quota window rather than a transient limit."
  - "Probed live, one minimal call per lane through the bridge's own working key:
    `review` -> **HTTP 429** `geminiException - You exceeded your current quota`;
    `code` -> **timed out**; `reasoning` -> **HTTP 429**, same Gemini quota message;
    `plan` -> OK; `bulk` -> OK. So `code`, `review` and `reasoning` genuinely have nothing left."
  - "**And the allowance snapshot the scheduler reads disagrees.** Taken 11 minutes old at the same
    moment: `google 3.7% of 14400`, `nim 0.2%`, `openrouter-free 3.6%`, `mistral 0.7%`, `groq 1.2%` -
    every free provider reported as almost entirely unused. `budget_ok()` therefore passes, and
    `rig-autodispatch` keeps opening rooms onto lanes that answer 429."
  - "The counter is not wrong about its own number - it counts requests against a declared day
    capacity. It is measuring the wrong thing: Google's refusal is a different quota (per-model or
    per-project free-tier) that this counter does not model at all. 3.7% used and 429 refused are both
    true at the same time."
acceptance: "with a lane returning 429 for quota, `rig-autodispatch` refuses to dispatch onto it and
  says so by name - proven by a live dispatch attempt while the lane is actually exhausted, not by
  reading the snapshot."
generated_by: measurement
proposed_on: 2026-09-22
---

## Correction, 2026-09-22, later the same session

The evidence above conflates two separate incidents on the same alias and states them as one causal
chain. Re-checked directly against the gateway log rather than the spend table (the log carries the
provider's own exception text, the table does not always):

    RateLimitError: OpenAIException - **Go usage limit exceeded**. Received Model Group=review
    cooldown_time: 1714456   (the same ~19.8-day figure)

**The three dead rooms were cooled down by opencode.ai's own monthly limit, not Google's.** "Go usage
limit exceeded" is opencode.ai's phrase; it reaches this rig disguised as `custom_llm_provider: openai`,
which is the same protocol-vs-service conflation fixed in `7de74d8` (archive: «fix: a service is named by its endpoint, not its protocol») and the sibling audit task. The
separate live probe quoted above (`review -> 429 geminiException`) is real and reproducible, but it hit
a *different* deployment behind the same `review` alias during a later, separate call - `review`'s
chain has more than one deployment, and a cooldown is per-deployment, not per-alias.

Both underlying facts stand on their own and neither depends on the other:

  * the `model_capacity` vs `capacity` mismatch for Gemini flash models (20/day vs the 14400 the
    counter used) is real and independently verified against the day's call counts;
  * opencode.ai's monthly window is what actually cooled `review` down for 19.8 days that night, and
    that is the same window already covered by the purse guard fixed in `7fc99d3` (archive: «fix: the purse only blocks when free capacity is gone too») and the daily-cap
    finding in `rig-model-2026-09-22-a-half-hour-cap-cannot-guard-a-twenty-a-day-quota.md`.

What was wrong was presenting them as the same event. They are two separate reasons `review` had no
capacity that night, discovered in the same investigation and written up as if they were one.

# The allowance counter cannot see a real quota refusal

The rig believes it has 96% of its day left and is being told 429 by the provider. Everything
downstream inherits that belief: the scheduler dispatches, the room starts, the first model call is
refused, and the room dies.

## Why the lane-wait did not save them, and why that is correct

`wait_for_lane` exists for exactly this shape of outage and it **worked** the same night - the log
shows `902c23b8` waiting out `code` for 70 minutes and `56a1145e` waiting out `reasoning` for 26,
both resuming when the alias came back:

    04:30:49 lane wait: 902c23b8: code знову в роутері (підтверджено) - продовжую, спроба 1
    04:33:51 lane wait: 56a1145e: reasoning знову в роутері (підтверджено) - продовжую, спроба 1

But `lane_missing()` matches only `proxymodelnotfounderror` and `invalid model name passed in model`.
A rate-limit is neither: the lane **is** in the router, it simply has no healthy deployment. Waiting
would also be wrong - waiting out a 19.8-day cooldown is not a recovery.

So this is not a bug in the lane-wait. It is a case nothing covers.

## The exact cause, found in the policy file

**The right numbers are already written down, and the counter reads the wrong table.**
`/etc/litellm/providers.yaml` carries two:

```yaml
capacity:                      # per PROVIDER
  google: 14400
  ...
model_capacity:                # per MODEL
  gemma: 14400
  gemini-3.5-flash: 20
  gemini-3.6-flash: 20
  gemini: 20
  gemini-3.5-flash-lite: 1000
  gemini-3.1-flash-lite: 1000
```

`model-usage-json` builds the allowance rows from `rules.get("capacity")` only
(`cap = per_day.get(key)`, `percent = 100.0 * entry["calls"] / cap`), and never consults
`model_capacity`. So every Google model is measured against **14400, which is Gemma's number**, while
the flash models it actually spends on are capped at **20 calls a day**.

That is the whole discrepancy. ~530 Google calls read as `3.7% of 14400` and are simultaneously far
past a sub-quota of 20. The day table bears it out: `gemini-3.6-flash` 19 calls, `gemini-3.1-flash-lite`
16, `gemini-3-flash-preview` 11 - all sitting exactly at their ceilings while the provider row says the
day is untouched.

The script is honest about its own limits - it stamps every row
`"source": "counted by us (no quota endpoint)"` - but the fix needs no quota endpoint at all. The
per-model ceilings are already in the file next to the ones being used.

## Why the fallback chains did not save it either

They ran, and they are not thin. Measured from `router_settings.fallbacks` (48 rows):

    review     -> review-fb1..fb5    6 links, providers: nvidia_nim, openai, openrouter
    code       -> code-fb1..fb5      6 links, same three
    reasoning  -> reasoning-fb1..fb6 7 links, same three

So provider diversity exists and "pick something else" did fire - the gateway log shows every link
tried in turn (`Error doing the fallback: ... reasoning-fb2 ... fb3 ... fb4 ... fb6`). Two things
defeated it:

1. **The tail of every chain loops back to its own head.** `model_group_alias` maps
   `review-fb6/fb7/fb8 -> review`, `code-fb6/fb7/fb8 -> code`, `plan-fb6..fb8 -> plan`,
   `reasoning-fb7/fb8 -> reasoning`. Once fb1..fb5 are spent the chain returns to the lane that
   started the failure, so the last three links are worth nothing.
2. **The cooldown was set by the provider, not by us.** `router_settings.cooldown_time` is **60**, and
   the room was told **1,710,806 seconds**. LiteLLM honours the provider's `retry-after` over the
   configured value, so a single refusal retired that deployment for 19.8 days - far longer than any
   fallback chain is designed to bridge.

## What is actually missing

Three separate things, and they should not be confused with each other:

1. **The scheduler cannot tell an exhausted lane from a fresh one.** This is the critical one: it is
   what turns one provider's quota into a stream of dead rooms. The gateway already knows - it
   returned the 429 and set a cooldown. Nothing carries that back into the allowance snapshot.
2. **Nothing prices a cooldown.** A deployment cooled down for 19.8 days is functionally retired, and
   `model-watch`/the ladder should treat it as such rather than leaving the alias advertised.
3. **The three rooms were never offered recovery at all.** Measured: over six hours the bridge logged
   only overseer observations for them (`наглядач: прохід за подією (decbf9ea error)`), and not one
   `recovery:` line - while `56a1145e` got a `recovery:` attempt every three minutes. Whatever gates
   `recover_conversation`'s caller, these three were outside it. That is worth establishing separately;
   even a correct recovery could not have saved them here, but it should have been *tried* and said so.

## The immediate consequence, for whoever reads this next

Resuming those rooms right now achieves nothing - `review` still answers 429. The lane has to come
back, or the rooms have to be moved to `plan`/`bulk`, which are the two lanes still answering.

## Progress, 2026-09-22 (late) - the cooldown half is closed, the counter half is not

Done alongside `rig-model-2026-09-22-a-nineteen-day-cooldown-is-not-ours-and-nothing-can-see-it` (now in
`done/`, which carries the numbers):

* `usage.json` carries `cooldowns` - the router's own cooldown list, `lanes_out` and `chains_out` - and
  `rig-autodispatch`'s `budget_ok()` now refuses a lane every alias of whose chain is cooled, by name
  (`rig/a-cooled-out-lane-is-not-dispatched-onto.py`, devtools host). Fed the live `usage.json` while
  `reasoning-paid-cheap` was genuinely cooled by a real `Go usage limit exceeded`, the installed gate
  answered `(False, 'lane reasoning-paid-cheap is cooled out: ... back in 12 min')`; `review` still
  passed.
* The opencode.ai purse - the actual cause of the three dead rooms, per the correction above - is now
  withdrawn by its owner: `opencode-usage`'s paid switch had been jammed since 09-12 and stepped off at
  23:27:58.

Outstanding, and why this stays in `proposed/`:

* **The acceptance asks for a live dispatch attempt** onto an exhausted lane. The proof above called the
  installed gate function against live data, not a `rig-autodispatch` timer run, because the canvas's
  active profile lane (`review`) was not exhausted at the time.
* **The counter still reads the wrong table.** `model-usage-json` builds `allowances` from `capacity`
  only (`google: 14400`, Gemma's number) and never `model_capacity` (`gemini-3.6-flash: 20`). That is
  untouched here, and it is the part a Gemini-style refusal needs: Google's `retryDelay` never exceeded
  59 s in seven days, so a Gemini quota is cooled for under a minute at a time and will rarely be in
  `lanes_out` when a dispatcher looks.

## Progress, 2026-09-27 - the counter half is fixed and proven by fixture and replay, not yet live

This session had no channel to the gateway (LXC 104, 192.168.1.162): direct ssh refused publickey
(`SHA256:ZqzhNikZF7c6wYG6/drJsjcNVfpp1KqoV8TT3IKciJI` not authorized there, checked with `ssh -v`), and
the Proxmox MCP answered `401 unauthorized` on `get_containers`. So, per this task's own instructions,
built and tested against fixtures shaped like the real numbers rather than the real gateway - the pattern
`b529159` (archive: «patch: three gateway fixes, proven against real litellm, not yet…») used for the same reason two nights earlier.

* **The fix**: `devtools-stacks/litellm/model-usage-json`'s `allowances(rules)` now groups the spend log
  by `model` as well as by provider (already how `model-daily-cap` queries the same table), and a new
  `model_cap_for()` applies the exact substring rule `model-daily-cap`'s own `allowance()` already uses
  live against `providers.yaml`'s `model_capacity` table - first pattern that is a substring of the served
  model name wins, in the file's own key order (why the generic `gemini` entry sits last, under every
  dotted-version flash model it would otherwise shadow). A provider row's `day_capacity`/`percent` is now
  the worst (tightest) figure among its own served models, not calls-over-blended-capacity, with a new
  `capacity_source` field saying which table produced it and a new `models[]` breakdown carrying the same
  figures per model. Both fields are additive, no version bump (`docs/contract.md` §2, same reasoning as
  `cooldowns`). Patch script: `rig/.per-model-capacity-beats-a-blended-provider-figure.py` (idempotent,
  `ast.parse`-checked, `.bak-per-model-capacity`, asserts the change is live and non-trivial after
  writing); applied here to the repo's own copy so the diff is exactly what should reach the host.
* **Proof, the real Gemini figures**: `providers.yaml`'s live-shaped `capacity.google = 14400` and
  `model_capacity["gemini-3.6-flash"] = 20` fed straight to the patched `allowances()` (extracted and
  executed verbatim, `rows_of` stubbed with fixture spend rows: one model at exactly its 20-call ceiling,
  another - Gemma - at 178 calls against 14400). Before the fix: `google` reads `day_capacity 14400,
  percent 1.4`. After: `day_capacity 20, percent 100.0, capacity_source "model_capacity:
  gemini-3.6-flash"`, with `models[]` showing both the exhausted flash model (100%) and the untouched
  Gemma call count (1.2% of its own 14400) side by side. A second, unrelated provider (`mistral`) in the
  same fixture reads identically before and after, so the fix does not disturb a provider it has no
  model-level number for.
* **Proof, the replay**: the real `rig-autodispatch.budget_ok("review", [("review", "google")])` - the
  actual consumer, imported and run unmodified, not reimplemented - against a snapshot built the old way
  and the new way from that same fixture. Old snapshot: `(True, "... google has 98.6% of its day left
  ...")` - reproduces the 2026-09-22 incident, the scheduler would dispatch. New snapshot: `(False, "no
  provider behind lane review has 20% of its day left - google has 0.0% of its day left ...")` - refuses,
  by name, exactly what this task's acceptance asks for.
* **Still outstanding**: the acceptance's own wording - "proven by a live dispatch attempt while the lane
  is actually exhausted, not by reading the snapshot" - needs the fix installed on 104 and a real quota
  exhaustion (or a forced one) to dispatch against; neither is possible without a channel to the gateway.
  This stays in `proposed/` until that live proof exists. Parity is unchecked for the same reason: the
  live md5 of `/etc/litellm/model-usage-json` was not read this session, so a person must confirm parity
  (`git show origin/main:devtools-stacks/litellm/model-usage-json | md5sum` against the host copy) before
  installing.

### The 2026-09-26 refusal breakdown (1697 of 2128 calls) - not measured, no channel this session

Asked to break down why 1697 of 2128 gateway calls on 2026-09-26 ended in a refusal, by provider/model x
error_class x caller (room vs bridge vs background tool). Not done: this session has no read access to
`LiteLLM_SpendLogs`, `usage.json`'s live successor, `reliability.json`'s live successor or the litellm
journal - ssh to 192.168.1.162 refused publickey, the Proxmox MCP answered 401. The repo's own copies of
`usage.json`/`reliability.json`/`guard.json` are a stale snapshot from 2026-09-15 (`written` epoch converts
to `2026-09-15 17:59:04`), eleven days before the incident this asks about, so they cannot answer it
either - reading them here would be exactly the "reading the snapshot" this task's own acceptance already
warns against doing instead of a live measurement.

What answers it, in one query, is already this rig's own established shape - `FAILURES_SQL` in
`model-usage-json` (alias, error_class, redacted error_message) joined with `ROOM_SHARE_SQL`'s caller
split (`user_api_key_alias LIKE 'room-%'` / `'oh-telegram-%'` / `'litellm-internal-health-check'` / other),
narrowed to the model column instead of just the alias and to the one calendar day instead of a rolling
window:

```sql
-- provider/model x error_class x caller, 2026-09-26 UTC only
SELECT coalesce(nullif(custom_llm_provider,''), 'unknown') AS provider,
       coalesce(nullif(model,''), 'unknown') AS model,
       coalesce(metadata->'error_information'->>'error_class', 'unknown') AS error_class,
       CASE
         WHEN metadata->>'user_api_key_alias' LIKE 'room-%' THEN 'room'
         WHEN metadata->>'user_api_key_alias' LIKE 'oh-telegram-%' THEN 'bridge'
         WHEN coalesce(metadata->>'user_api_key_alias','') = 'litellm-internal-health-check' THEN 'healthcheck'
         ELSE 'other (name it below)'
       END AS caller,
       count(*) AS calls
FROM "LiteLLM_SpendLogs"
WHERE status <> 'success'
  AND "startTime" >= '2026-09-26 00:00:00' AND "startTime" < '2026-09-27 00:00:00'
GROUP BY 1, 2, 3, 4
ORDER BY calls DESC
LIMIT 200;

-- the denominator, to confirm 1697/2128
SELECT count(*) AS total, count(*) FILTER (WHERE status <> 'success') AS failed
FROM "LiteLLM_SpendLogs"
WHERE "startTime" >= '2026-09-26 00:00:00' AND "startTime" < '2026-09-27 00:00:00';

-- names every caller inside "other" by its own key alias - this is where a background tool
-- (bench, a watchdog, model-plan --verify) shows up if one of them owns a large share
SELECT coalesce(nullif(metadata->>'user_api_key_alias',''), '(no key alias)') AS caller_alias,
       count(*) AS calls, count(*) FILTER (WHERE status <> 'success') AS failed
FROM "LiteLLM_SpendLogs"
WHERE "startTime" >= '2026-09-26 00:00:00' AND "startTime" < '2026-09-27 00:00:00'
  AND coalesce(metadata->>'user_api_key_alias','') NOT LIKE 'room-%'
  AND coalesce(metadata->>'user_api_key_alias','') NOT LIKE 'oh-telegram-%'
GROUP BY 1
ORDER BY calls DESC;
```

Run as `su - postgres -c "psql -d litellm -P pager=off -A -F'|' -t -c \"<query>\""` on the gateway, the
same way `model-usage-json` runs its own queries. `journalctl -u litellm --since 2026-09-26 --until
2026-09-27` alongside it will carry the provider's own exception text (rate limit body, cooldown seconds)
for whichever `error_class`/`model` rows turn out to dominate - the correction earlier in this same file is
the reason to read the log text and not stop at the class name (opencode.ai's monthly window and Google's
per-request-per-model quota both show up as generic classes otherwise).

### To install (operator, on or via the gateway 192.168.1.162)

```
# 1. parity check - stop if these differ
git show origin/main:devtools-stacks/litellm/model-usage-json | md5sum
ssh root@192.168.1.162 md5sum /etc/litellm/model-usage-json

# 2. copy the patch script over and run it (writes /etc/litellm/model-usage-json in place,
#    keeps a .bak-per-model-capacity, asserts the change before exiting)
scp rig/.per-model-capacity-beats-a-blended-provider-figure.py root@192.168.1.162:/root/
ssh root@192.168.1.162 python3 /root/.per-model-capacity-beats-a-blended-provider-figure.py

# 3. force a fresh snapshot and eyeball a provider that actually has a model_capacity entry
ssh root@192.168.1.162 'set -a; . /etc/litellm/.env; set +a; /usr/local/bin/model-usage-json'
ssh root@192.168.1.162 "python3 -c \"import json; d=json.load(open('/etc/litellm/usage.json')); \
  print([r for r in d['allowances'] if r['provider']=='google'])\""

# 4. copy the live file back and confirm parity again
ssh root@192.168.1.162 md5sum /etc/litellm/model-usage-json
git show origin/main:devtools-stacks/litellm/model-usage-json | md5sum   # after pushing this fix

# 5. re-measure: watch usage.json / the panel across a real Gemini flash exhaustion (or model-daily-cap's
#    own log for one) and confirm `rig-autodispatch`'s budget_ok() now refuses the affected lane by name -
#    the live dispatch attempt this task's acceptance still asks for
```

## Installed and measured by the operator, 2026-09-27
- **Installed on 104.** The live file is `/usr/local/bin/model-usage-json`, not `/etc/litellm/...`, so the
  script ran with `MODEL_USAGE_JSON_PATH`. Pre-patch md5 36ae0463 matched a4dd8e5 (archive: «fix: the allowance counter read Gemma's 14400/day where Gemini flash…»)^; post-patch md5 4376d874
  matches origin/main, and a re-run printed "ok". A fresh snapshot's google row reads
  `day_capacity 1000, capacity_source "model_capacity: gemini-3.5-flash-lite"`, with models
  `gemini-3.5-flash-lite 1000` and `gemini-3.6-flash 20`, where before it read the blended 14400.
- **The 2026-09-26 refusal figure is explained, and it is not a provider problem.** 2093 calls, 1564
  failed. Of those failures, **1410 came from one key, `room-daeb0119-pilot-supervise-chain`**: the runaway
  pilot room, 73-74 calls an hour from 192.168.1.232, all `ProxyRateLimitError` on lane `reasoning`, until
  it was deleted about 19:xx UTC. Its key no longer exists. Of the rest, 142 were 'No api key passed in'
  from 192.168.1.232 (filed separately); the remaining handful were openrouter 429s, nim timeouts and 2
  lane-scope 400s.
- Today (the last 12 h, as of 2026-09-27 ~04:30 UTC): 1656 calls, 56 failed (3.4%).

## Closed 2026-10-13 (triage): done

Evidence: rig-autodispatch:38-40 refuses on `cooldowns.holds`; quota_gate.py holds pool after any 429 (ee022b60 (archive: «wip: room lanes widen + quota gate»))
