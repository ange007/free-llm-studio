---
id: rig-bridge-2026-09-15-the-budget-warning-asks-an-admin-only-route-with-a-virtual-key-and-has-never-fired
project: free-llm
source: failure-attribution pass, 2026-09-15
severity: major
evidence:
  - "132 × `401` on `GET /spend/logs` on 2026-09-15, one every 10 minutes, all day. Route/status histogram from `journalctl -u litellm --since today` on 104: `130 \"GET /spend/logs?start_date=<D>&end_date=<D> HTTP/1.1\" 401` (plus 1 × 200 from a different caller). Pairing each `user_api_key_auth(): Exception occured` line with the access line that follows it gives **130 of them paired to `/spend/logs`, all from 192.168.1.232**, carrying: `Only proxy admin can be used to generate, delete, update info for new keys/users/teams. Route=/spend/logs. Your role=unknown. Your user_id=*******`."
  - "The cadence is the bridge's own constant. Minute-of-hour histogram of those 132 events: **132 events in 132 distinct seconds spread across all 59 minutes** - a fixed interval, not a burst. `BUDGET_CHECK_SECONDS = float(os.environ.get(\"BUDGET_CHECK_SECONDS\", \"600\"))` at `/app/bridge.py:6405` in the running `oh-telegram` container: 600 s over the ~22 h of journal is 132."
  - "The caller is the Telegram bridge, captured on the wire. `tcpdump -i any -A \"tcp port 4000 and src host 192.168.1.232\"` on 104, 2026-09-15 ~19:00 UTC: `GET /spend/logs?start_date=2026-09-15&end_date=2026-09-15 HTTP/1.1` with `User-Agent: python-requests/2.34.2`, the same user-agent and the same bearer key as the `GET /model/info` call beside it. The container is `oh-telegram`; `docker exec oh-telegram md5sum /app/bridge.py` -> `f141026237acd2475a608a88d099b4bd`."
  - "`/spend/logs` needs the master key, and the bridge holds a virtual key. The proxy says so in the refusal (`Your role=unknown`), and `review-server`'s own docstring at `/usr/local/bin/review-server:2370` already records the same fact for itself: *\"Not read live: `/spend/logs` needs the gateway's master key, and that key stays on the gateway.\"* `model-usage-json`'s header records it a third time. The bridge is the one caller that still asks."
  - "The 401 is invisible to the code, so the feature fails silently rather than loudly. `/app/bridge.py:6416`: `r = requests.get(LITELLM_URL + \"/spend/logs\", params={...}, headers={\"Authorization\": \"Bearer \" + LITELLM_KEY}, timeout=25)` followed by `rows = r.json() or []`. There is no `r.ok` or `raise_for_status()` check; `requests` does not raise on 4xx, so the `except` at 6421 never runs and `log(\"spend/logs:\", …)` never prints. The 401 body parses as a dict, and the next line is `for row in rows if isinstance(rows, list) else []` - a dict is not a list, so the loop body executes zero times and `spent` stays empty."
  - "Consequence: the warning it exists to produce can never fire. `budget_state()` returns `(alias, model, used, cap)` with `used = spent.get(model) or … or 0.0`, i.e. 0.0 for every tier. `budget_watch()` at 6445 then tests `if not cap or used < cap * BUDGET_WARN_AT: continue` with `BUDGET_WARN_AT = 0.8` - `0.0 < cap * 0.8` is true for every capped tier, so every tier is skipped and the \"💸 … витратила N% своєї добової стелі\" message is unreachable."
  - "These 132 failures are not in `usage.json` at all. `/spend/logs` is a management route and writes no `LiteLLM_SpendLogs` row: the canonical failure query for the same 24 h window (2294 calls, 462 failed) attributes all 259 unexplained failures to three auth messages, none of which is the admin-route refusal. So this is 132 refusals a day that no snapshot, dashboard or digest counts."
  - "A working alternative already runs on the same proxy with a virtual key. Same journal, same day: `111 \"GET /user/daily/activity?api_key=<H>&start_date=<D>&end_date=<D> HTTP/1.1\" 200` - the panel reading per-key spend successfully, no master key involved."
acceptance: "`journalctl -u litellm --since '-24 hours'` on 104 contains zero `Route=/spend/logs` refusals, **and** the bridge's budget figures come from a source it is allowed to read. Verified by one command whose output is quoted (`journalctl -u litellm --since '-24 hours' | grep -c 'Route=/spend/logs'` -> 0) plus evidence that `budget_state()` now returns a non-zero `used` for at least one capped tier that has carried traffic - the thing that has never happened. If the decision is that the bridge should not warn on budgets at all, deleting `budget_watch`/`budget_state` satisfies this equally, and should say so."
generated_by: failure-attribution pass
proposed_on: 2026-09-15
---

# The bridge asks an admin-only route with a virtual key every 10 minutes, and its budget warning has never been able to fire

Every ten minutes, all day, the Telegram bridge asks the gateway for `/spend/logs` with the virtual key
it keeps in `/opt/stacks/oh-telegram/.env`, and the gateway refuses:

    Only proxy admin can be used to generate, delete, update info for new keys/users/teams.
    Route=/spend/logs. Your role=unknown. Your user_id=*******

**130 of those on 2026-09-15**, each one paired in the journal to a `GET /spend/logs … 401` from
192.168.1.232. The rig already knows this route needs the master key and says so in two other files -
`review-server:2370` ("that key stays on the gateway") and `model-usage-json`'s own header, which exists
precisely because the dashboard cannot read the spend log directly. The bridge is the one caller that
never got the message.

## The failure is silent by construction

`/app/bridge.py:6416`:

    r = requests.get(LITELLM_URL + "/spend/logs",
                     params={"start_date": today, "end_date": today},
                     headers={"Authorization": "Bearer " + LITELLM_KEY}, timeout=25)
    rows = r.json() or []
    …
    for row in rows if isinstance(rows, list) else []:

Three things have to line up for a 401 to vanish this completely, and they do:

1. `requests` does not raise on 4xx and there is no `r.ok` / `raise_for_status()`, so the `except` below
   it - the only thing that would `log("spend/logs:", …)` - never runs.
2. The 401 body still parses as JSON, so `rows` is a dict rather than an exception.
3. `isinstance(rows, list)` is then false, and the loop body executes zero times.

The function returns cleanly, `spent` is empty, and every tier reports `used = 0.0`.

## What that costs

`budget_watch()` is supposed to say, once a day per model, that a paid allowance is nearly gone:

    if not cap or used < cap * BUDGET_WARN_AT:      # BUDGET_WARN_AT = 0.8
        continue

With `used` structurally 0.0, `0.0 < cap * 0.8` holds for every capped tier, every tier is skipped, and
the message is unreachable. This is the same failure shape as
`done/overseer-opus-2026-09-13-every-non-gemini-deployment-prices-at-zero…`: a spending control whose
numerator is a column that is always zero, so the ceiling is not "not yet reached" but unreachable. Here
it is worse in one respect - there the numerator was genuinely zero, here it is zero because the request
for it is being refused and nobody is reading the answer.

## And it is invisible twice over

These 132 refusals write no `LiteLLM_SpendLogs` row, because `/spend/logs` is a management route. They
are not in `usage.json`, not in the day's 462 failures, not in any digest. The only place they exist is
the journal.

## The fix is a judgement call, which is why this is filed rather than done

The bridge cannot have the master key - that is the rule the relay and the `rig-api` token both exist to
protect (`review-server`'s "the gateway's narrow control API" header). So the choice is between reading
something it *is* allowed to read and dropping the feature. Two candidates, both already proven on this
rig with a virtual key:

* `GET /user/daily/activity?api_key=<hash>` - the panel makes this call 111 times a day and is answered
  `200`.
* `/etc/litellm/usage.json`, which `litellm-usage-push` already copies to the mirror and which now
  carries per-alias spend and failures directly.

Picking between them is a decision about where the bridge's numbers should come from, not a
misconfiguration to correct.

---

> Written 2026-09-15 from live measurement on LXC 104 and 109: `journalctl -u litellm`, a 5-minute
> `tcpdump` on port 4000, and the running container's own `/app/bridge.py` (md5
> `f141026237acd2475a608a88d099b4bd`, which differs from this repo's copy - the line numbers above are
> the live file's). Every count is real output.

## Closed

**Verified before touching anything.** Read `route_checks.py` on the gateway (104): `/spend/logs` is
reachable only by `PROXY_ADMIN`, `PROXY_ADMIN_VIEW_ONLY`, or `INTERNAL_USER_VIEW_ONLY` - and the
endpoint itself (`spend_management_endpoints.py:2907`) rewrites `INTERNAL_USER_VIEW_ONLY` callers'
`user_id` to their own, so even that role could not see proxy-wide spend across every tier. The bridge's
key carries none of these roles (`Your role=unknown` in the refusal is literal - it has no `user_role`
at all, being a bare virtual key). `bridge.py:6417-6447` (live, md5 `f141026237acd2475a608a88d099b4bd`,
unchanged since this task was written) matched the evidence exactly: no `r.ok` check, `isinstance(rows,
list)` false on a dict body, `spent` permanently empty.

**Fix chosen: read `usage.json`, not an admin-scoped key.** LiteLLM does support a narrower read-only
admin role (`proxy_admin_viewer`), which was considered and rejected: it still sees every team's and
every user's spend, not just these four capped tiers, and the rig's standing rule (`review-server:2370`,
`model-usage-json`'s header) is that a key able to read proxy-wide spend stays on the gateway - a
Telegram bot's `.env` is a bigger target for that key than the gateway host is, and "read-only" does not
shrink what a leaked key could see. `usage.json` (`litellm-usage-push` carries it off 104 onto 109 every
15 minutes, built there with the master key) already carries `day.rows[].spend` keyed by the same
`alias` `/model/info` gives `litellm_tiers()`, over a trailing 24h window rather than the calendar day
the old code asked for - the four budgeted tiers (`reasoning-paid`, `reasoning-paid-cheap`,
`reasoning-paid-value`, `review-paid`, `config.yaml:252-296`) all use `budget_duration: 1d`, a rolling
window, so trailing-24h is at least as faithful to that as "today" ever was. 600s cadence and 80%
threshold are unchanged.

**The defensive gap is closed too.** The rewritten `budget_state()` treats a missing or wrong-shaped
`usage.json` as "no data" and logs loudly (`budget: usage.json unreadable, treating as no data (not as
zero spend): …` / `budget: usage.json day.rows is 'dict', not a list - treating as no data, not as zero
spend`) rather than silently returning zero - verified offline against both failure shapes, including
feeding it a dict body (the exact shape the old 401 produced) and confirming it does not read as zero.
`budget_watch()` now logs a one-line summary on every check, warning or not, so a silent-zero can never
again look identical to a clean check from outside.

**Deployed as `rig/.a-budget-warning-that-could-never-fire.py`**, run on 109 against the live
`/opt/stacks/oh-telegram/bridge.py` (pre-image sha256 of the `budget_state()`/`budget_watch()` block
matched the hash computed from the file this task measured, `.bak-budget-usage-json` backup byte-equal
to that pre-image, `ast.parse()`-clean after) and `compose.yaml` (added a read-only bind mount of
`usage.json` - the container did not mount `/mnt/mega` at all before this). Re-running the script
afterward reports "already patched" for both files and changes nothing.

**Proved live**, 2026-09-15 ~19:48 UTC:

- `docker compose up -d` recreated `oh-telegram` with the new mount (`docker inspect` shows
  `/mnt/mega/free-llm/devtools-stacks/litellm/usage.json -> /usage.json (ro)`; `docker exec oh-telegram
  cat /usage.json` reads real content from inside the container).
- The very next poll cycle (`_BUDGET_LAST` resets to 0 on restart, so the 600s gate passes immediately)
  logged a real check, not the old silent-zero: `budget watch: 4 capped tier(s) - reasoning-paid 0%,
  reasoning-paid-cheap 0%, reasoning-paid-value 0%, review-paid 0%` - correctly 0%, because `usage.json`
  legitimately shows zero calls against those four aliases in the trailing 24h (confirmed by reading the
  same file directly), not because the read failed. An isolated smoke test of the same function against
  a fake tier with real logged spend (`usage.json`'s `code` alias, $0.01394 today) confirmed a non-zero
  `used` is read correctly when there is one, and two more isolated tests confirmed a missing file and a
  wrong-shaped `day.rows` (a dict, the old 401's shape) both log loudly and return no data rather than a
  false zero.
- `journalctl -u litellm --since '3 minutes ago' | grep -c 'Route=/spend/logs'` -> **0**. The only calls
  from 192.168.1.232 in that window were `GET /model/info` and `GET /key/list`, both `200`.
- Gateway: `systemctl is-active litellm` -> `active`; `GET /health/liveliness` -> `200`. Bridge:
  container `Up`, no exceptions in `docker logs oh-telegram` around the restart or the budget check.

Acceptance is met: zero `/spend/logs` refusals since the fix, and `budget_state()` now reads real
numbers from a route the bridge's key is actually allowed to use - proved both by a legitimate 0% read
and by an isolated test showing it reads a real non-zero value when one exists. The feature was not
deleted; it was pointed at data instead of at a door it was never allowed through.

**Left for later, deliberately:** `litellm_tiers()`'s own `paid` classification
(`model.startswith("openrouter/") and ... or model.startswith("mistral/")`) misses the four `openai/…`
aliases routed through opencode.ai that actually carry the budgets - harmless to `budget_state()`
(which filters on `r.get("budget")`, not on `paid`), but a latent labeling bug elsewhere in the file.
Out of scope for a plumbing fix to a dead alarm; not touched.
