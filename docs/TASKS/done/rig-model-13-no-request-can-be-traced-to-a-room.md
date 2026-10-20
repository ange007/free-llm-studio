---
id: rig-model-13-no-request-can-be-traced-to-a-room
project: free-llm
source: measurement
severity: major
evidence:
  - "2026-09-10, `LiteLLM_SpendLogs`: `0 of 64808` rows carry a non-empty `spend_logs_metadata` - nothing in the log says which room, task or project a request belonged to"
  - "24 h grouped by key alias: all of the fleet's real traffic - the bridge, the panel, the conversation MCP and every room - lands under one alias, `oh-telegram-…` (1286 rows, $0.259086); eight virtual keys exist, and the rooms share the one"
  - "the same value is read in four places: `bridge.py:5430` (`LITELLM_KEY`, used at 3076 for the rooms' own agent config and at 5509/6025/6083), `conversation-mcp/server.py:104`, `review-server:1175-1182` (reads it out of the bridge's `.env`), and the rooms' sandboxes get it as an environment variable"
  - "no `/key/generate` call exists anywhere in `devtools-stacks` - grep over the whole tree returns nothing, so no per-room key has ever been minted"
  - "the master key is **not** the shared one: on the gateway `LITELLM_MASTER_KEY` and `LITELLM_KEY` are the same 51-character value (sha256 `0880d2cd…`), while the devtools host holds a different 25-character key (sha256 `dfffe4ec…`) - the rule that the master stays on the gateway holds"
  - "`keys.md` records that a rotation is owed because the old copies are in the MEGA account's version history; with one shared key a rotation stops every room, the panel and the bridge at the same moment"
acceptance: "a request in the spend log can be traced to the room that made it: each dispatched room routes under its own key or carries `spend_logs_metadata` naming the task, the panel can show spend and refusals per room, and a single room's key can be revoked without touching the others"
generated_by: measurement
---

# Every room speaks with the same voice, so the log cannot tell them apart

Eight virtual keys exist on the gateway, and the interesting one is the key the rig actually uses: a single
value shared by the bridge, the panel, the conversation MCP and every dispatched room. Sixty-four thousand
spend rows carry no room, no task and no project - **not one**.

Three things follow, and each is a thing we already wanted:

* **Per-room cost is unknowable.** The panel can say what the fleet spent, never what a task cost. Every
  question of the form "was this room worth its tokens" is unanswerable today.
* **A refusal cannot be attributed.** When `code` answers 429 while a room runs, the log cannot say whether
  the requests came from that room, from another room, or from the health check
  (`rig-model-12-health-checks-outnumber-the-work` measured the last one at 2630 rows a day).
* **Rotation is all-or-nothing.** `keys.md` says a rotation is owed because the keys sat in a synced tree
  until 2026-09-09. With one key, rotating means stopping everything at once; with a key per room, a
  compromised key costs one room.

## What is already right

The master key stays where the rule says: the gateway's `LITELLM_MASTER_KEY` and its local `LITELLM_KEY`
are the same value, and the devtools host holds a *different*, shorter key. So this is not a leak to fix -
it is an accounting boundary that was never drawn.

## What to do

1. Mint a key per room at dispatch (`POST /key/generate` with `key_alias` = the task id and the room's
   uuid in metadata), hand it to the sandbox as its `LITELLM_API_KEY`, and revoke it when the room is
   removed. The canvas takes `secrets` per conversation, so this needs no new mechanism on that side.
2. Where a per-room key does not fit - the bridge's own calls, the panel's - pass
   `spend_logs_metadata` with the caller's name, so the three of them stop sharing one row shape.
3. Give the room keys a budget and an rpm that reflect a single room, so a runaway loop is capped by the
   gateway rather than by somebody noticing.
4. Then the panel can print cost and refusals per room, and the rotation `keys.md` owes becomes a
   sequence of small, safe steps instead of one interruption of everything.

---

## Execution log, first pass, 2026-09-10 — built, and left open on three named clauses

*(Two of those three were closed the same day; the second pass is logged at the end of this file. The
one that remains is `max_budget`, and it is a decision rather than a defect. Read this section first
— everything below it stands on the mechanism described here.)*

Every number below I measured on the live systems after the change. Patch scripts:
`rig/.a-room-speaks-with-its-own-voice-{lib,mgmt,dispatch,audit,callers,panel}.py`; a
`.bak-a-room-speaks-with-its-own-voice` sits beside every file changed.

### What the log said before, and says now

```
before   LiteLLM_SpendLogs   65293 rows,  0 carrying spend_logs_metadata
         24 h by alias       litellm-internal-health-check 889 | (none) 453 | oh-telegram-… 258
                             (the last one = the bridge + the panel + the MCP + all seven rooms)

after    one real dispatch — room dc2a6d74, task rig13-key-probe:
  alias                          room                                  task             status   rows  spend
  room-dc2a6d74-rig13-key-probe  dc2a6d74-b903-4376-90e0-74167989be17  rig13-key-probe  success    21  $0.01180573
  room-dc2a6d74-rig13-key-probe  dc2a6d74-b903-4376-90e0-74167989be17  rig13-key-probe  failure     7  $0.00000000
```

The rows also carry `project: libs/@foundation` and `via: header`. That pair matters: `project` can
only have come from the **key's** `metadata.spend_logs_metadata`, and `via` only from the request
**header** — so both attribution paths were proven to work, independently, on the same rows.

### 1. A key per room, at dispatch

`review-server.dispatch_task` now creates the room **idle** → `POST /key/generate` → `switch_llm` onto
the room's own key → `POST …/secrets` with `LITELLM_API_KEY` → `POST …/events` with `run: true`.

The reordering is not tidiness, and it is the finding that decided the design.
`conversation_service.start_conversation` ends with `send_message(message, True)` **unconditionally**,
whatever `initial_message.run` says, so a room created with its brief has begun its first model call
before the create returns. And `switch_llm` is first-write-wins per `usage_id` —
`local_conversation.py`: *"If an entry with that key already exists, the cached LLM is reused and the
passed `llm` is dropped"*. Proven on a throwaway room: a second `switch_llm` under the same `usage_id`
answered **200** and left the LLM untouched. A key installed after the first call would therefore not
have raced — it would have **silently done nothing**, while the panel called the room keyed.

`usage_id` stays `"default"` for a measured reason too: `dash_rooms` reads
`stats.usage_to_metrics["default"]`, so a fresh `usage_id` would have zeroed every token column.

Shape, read off this proxy's own OpenAPI (LiteLLM 1.99.0) and then proven against it:

```
alias      room-<cid8>-<task>    a duplicate alias is refused — 400 "Key with alias '…' already
                                 exists. Unique key aliases across all keys are required." — and
                                 dispatch_task really does re-dispatch the same task in the same
                                 second after deleting a dead room, so the uuid has to be in there
metadata   {spend_logs_metadata: {room, task, project, caller}, room, task, project, minted_at}
                                 merged onto every request by litellm_pre_call_utils.py:1411-1421,
                                 so the room cooperates in nothing
models     []                    every group: a room runs on an alias with a fallback chain behind it
tags       NOT sent              403 "This feature is only available for LiteLLM Enterprise users:
                                 tags." Found by the first real dispatch, which fell back to the
                                 shared key and recorded why — exactly as designed.
```

**The privilege question, and it is the one worth arguing about.** `/key/generate` is a management
route, the dispatcher runs on LXC 109, and the master key stays on the gateway — a rule the panel
states in its own docstring (*"`/spend/logs` needs the gateway's master key, and that key stays on the
gateway"*). Rather than carry the master to 109, the gateway now holds one extra virtual key,
`rig-room-keys`, whose `user_id` is a `proxy_admin` user and whose `allowed_routes` is exactly seven
routes. Proven on the live gateway:

```
mints / lists / updates / revokes room keys  -> 200
/chat/completions                            -> 403 Virtual key is not allowed to call this route.
                                                    Only allowed to call routes: [...]
/model/new                                   -> 403 (same shape)
```

`allowed_routes` is checked for every role, admin included
(`route_checks.is_virtual_key_allowed_to_call_route`, documented *"Applies to all Roles"*), so it is a
boundary and not a label. It is revocable on its own, it has never been in the mirror, and
`LITELLM_MASTER_KEY` / `LITELLM_KEY` were not touched. **It is still a management-capable credential on
a second host, which is an owner-level decision and is flagged as one below.**

Revoke is hooked at all four places a room is deleted today (`review-server` twice,
`room-outcome-audit` twice) **and** swept: `room-outcome-audit` ends each run with
`room_keys.reap(live_rooms)`, revoking every `room-*` alias whose room the canvas no longer lists.
Hooking alone is necessary and not sufficient — a fifth delete site will not remember this file.

```
planted room-0rphan00-rig13-orphan-probe for a room that does not exist
room-outcome-audit  ->  swept 1 key(s) whose room is gone: room-0rphan00-rig13-orphan-probe
                        and left room-dc2a6d74-rig13-key-probe alone
reap([])            ->  refused: "it cannot tell 'no rooms' from 'the canvas did not answer'"
panel delete room   ->  {"ok": true, "revoked": ["room-dc2a6d74-rig13-key-probe"]}
                        room keys on the gateway after: []      the room itself: gone
```

The attribution outlives the key: with the key revoked and the room deleted, the spend rows still read
`room dc2a6d74-…, task rig13-key-probe, project libs/@foundation`.

### 2. The callers that cannot have a key each

`x-litellm-spend-logs-metadata` (read into `spend_logs_metadata` at
`litellm_pre_call_utils.py:998`) now names: the panel on every gateway call it makes; the bridge's
transcription (`caller: bridge` — its **only** direct call that writes a spend row, since
`/spend/logs` and `/model/info` are management reads and write none); the bridge's tier switch
(`bridge-tier` plus the room); a bridge-created room (`bridge-room`); and the conversation MCP's tier
switch (`mcp-tier` plus the room).

The panel's header is installed and **not yet visible in the log**, because the panel makes no
spend-producing gateway call at all (`/model_group/info`, `/health/readiness`). That is a guard for the
day one is added, not a proof.

### 3. Caps: the rpm binds, the dollar budget does not, and the reason is not our bug

Numbers from measurement, not taste. Fleet's worst day in seven: **$0.265875** (2026-09-09). Most
expensive single request ever: **$0.005183**. Busiest single minute the whole fleet has ever had:
**89 rows** (2026-09-07 11:45, health check and up to seven rooms in it). A room is capped at
`max_iterations: 300`. Hence `max_budget 2.00 / 24h` — 300 × the worst-ever price is $1.55, and the two
keys that already carry a budget here (`workstation`, `pc`) both use 2 — and `rpm_limit 60`, about
fifteen times a sequential agent's real rate (`num_retries: 5` with `retry_min_wait: 8` makes a
legitimate burst ~6/min). No `tpm_limit`: the largest request measured was 128 723 tokens and the p99
is 78 840, so any tpm small enough to catch a loop would refuse a legitimate long-context step.

**The rpm is enforced.** Forced on a key minted by the dispatch code itself:

```
rpm_limit lowered to 1;  4 of 4 calls refused 429
{"error":{"message":"Rate limit exceeded for api_key: cfe3931114…. Limit type: requests.
 Current limit: 1, Remaining: 0. Limit resets at: 2026-09-10 13:22:05 UTC", …,"code":"429"}}
```

**`max_budget` is not enforced on this gateway, for any key, in any configuration.** Five tried —
spend above budget set at mint and by `/key/update`, with and without `budget_duration`, with
`soft_budget`, and `max_budget: 0.0` — every one **200 SERVED**. The cause is deliberate upstream
behaviour meeting a gap in our own config:

```
litellm/proxy/auth/user_api_key_auth.py:1963-1969
    skip_budget_checks = _is_model_cost_zero(model=model, llm_router=llm_router)
    if skip_budget_checks:
        verbose_proxy_logger.info("Skipping all budget checks for zero-cost model: %s", model)
```

`_is_model_cost_zero` asks `llm_router.get_model_group_info`, i.e. exactly what `/model_group/info`
reports — and **every** group on this gateway reports zero, `plan-paid` included:

```
plan       input_cost_per_token=0.0  output=0.0
code       input_cost_per_token=0.0  output=0.0
reasoning  input_cost_per_token=0.0  output=0.0
plan-paid  input_cost_per_token=0.0  output=0.0     <- a paid lane declaring no price
```

The budget is set on room keys anyway: it costs nothing and becomes live the moment a lane carries a
real price. But it **must not be relied on today** — the cap that binds a runaway loop is the rpm, and
it does. Two things fall out of this and want tasks of their own: `plan-paid` declaring no price is
wrong on its face, and spend *is* nevertheless computed per request at logging time out of the model
catalogue, so the two disagree with each other.

### 4. The panel

`dash_rooms` gains `key_alias`, `spend`, `budget`, `rpm`, `calls`, `refusals`, `keyed` and
`tokens_from`; the rooms table gains calls / spend / refusals columns and a **"no key"** pill; the
"Cost per task" table — which was called cost while summing only tokens — gains spend and refusals. A
room with no key shows `—`, never `0`: "cost nothing" and "cost unknown" are different facts, and
every room on this rig was the second one until today.

One request per room to `/user/daily/activity?api_key=<the key's hash>` answers all of it. The two
routes that look made for the job are Enterprise-gated here — `/key/spend/report` **403**,
`/global/spend/report` **400**, both *"You must be a LiteLLM Enterprise user"*. The hash grants
nothing; the key's value went to the room and is kept nowhere.

**A regression this change caused and then repaired**, recorded because reading the code would not
have found it: installing a room's key means calling `switch_llm`, and a switched conversation loses
its canvas-side token counters. Measured on the first keyed room — `usage_to_metrics` held `condenser`
and no `default` at all, where an unswitched room of the same age held
`default prompt=5487387 completion=34109 cache_read=4615611`. The panel now reads a keyed room's
tokens from the gateway instead, which is the better source in any case: what was billed rather than
what the agent server believes it asked for. Rendered on the real room, not a mock:

```
dc2a6d74  finished  rig13-key-probe  libs/@foundation  plan  48 steps  1.3M  28 calls
                                                       $0.0118 / $2.00      7 refusals
every other room                                       "без ключа"   —   —   —
/api/dash/rooms cold: 200 in 0.045595s;  /api/tasks, dash/usage, dash/queues, panel.js, /dash all 200
```

### What remained after the first pass — and what became of it

Three clauses were left open. **Two are now closed** (second pass, same day; see the section below
for the measurements). The third is not an engineering question and is named for what it is.

1. ~~**The bridge's own `start_conversation` path names its caller, not its key and not its task.**~~
   **Closed.** The premise was wrong: the room uuid *is* knowable before the first call, because the
   bridge does not have to accept the server's id. A Telegram room's very first spend row now reads
   `room`, `task` and `caller: bridge-room`.
2. ~~**A tier switch takes a room's key away.**~~ **Closed**, though not by the repair proposed here:
   `POST /key/{key}/regenerate` is Enterprise-gated on this licence and refused even to the master
   key. The key is *kept* rather than re-issued, in the one store on this rig that already holds LLM
   secrets encrypted and hands them back encrypted, so the two callers that must not hold a
   management credential can put a room's own key back without seeing it. No agent-facing contract
   changed.
   (The side-notes stand and still want a task of their own: both functions drop `num_retries`,
   `timeout`, `max_message_chars`, `reasoning_effort` and `prompt_cache_retention` on every switch,
   and `usage_id: "agent"` being first-write-wins means the **second** tier switch in one
   conversation is silently ignored. Pre-existing, untouched, and now measured twice more — the
   second point is why the MCP's half of clause 2 had to be proven on its own room.)
3. **`max_budget` does not bind — still open, and it is the owner's decision, not a defect to fix.**
   Section 3 above has the measurement. `user_api_key_auth.py:1963-1969` skips budget checks
   entirely when a model's cost is `0.0`, and every group on this gateway reports zero cost,
   `plan-paid` included. The only lever that would defeat the skip is giving deployments a
   **fictitious nonzero price**, and `usd` is read as a real number in at least three other places
   (the panel's spend columns, the daily-cap watchdog, `dash_rooms`), so buying a working budget cap
   costs the truth of every cost figure on the rig. That trade is the owner's to make. What is not
   in doubt: the cap that actually stops a runaway loop today is the **rpm**, it is enforced, and it
   is now proven to be enforced *on the room's own key even after a tier switch* — which is what
   step 3 of this task wanted ("a runaway loop is capped by the gateway rather than by somebody
   noticing").

Owed and deliberately not decided: `rig-room-keys` is a management-capable key on LXC 109. It is
narrowed to seven routes and proven to be refused everything else, but placing it there should be
confirmed or reversed by the owner — `rig/.a-room-speaks-with-its-own-voice-mgmt.py --check` reports
it and `--rotate` replaces it. The second pass did **not** widen it: nothing added below calls a
route it did not already hold.

Cleaned up after the first pass: the throwaway task file, both probe rooms, both worktrees and both
`openhands/*` branches (each at `b12be4b`, no commits), and every probe key. The gateway holds the
eight keys it held this morning plus `rig-room-keys`.

---

## Execution log, second pass, 2026-09-10 — clauses 1 and 2 closed

Patch scripts: `rig/.a-room-speaks-with-its-own-voice-{keep,tier,bridgeroom,mcptier}.py`, each
idempotent (`--` re-run answers `already installed`), each `ast.parse`-checked before `os.replace`,
each leaving a `.bak-a-room-speaks-with-its-own-voice-<slug>` beside the file it changed. Files
touched: `/usr/local/lib/free-llm/room_keys.py`, `/usr/local/bin/review-server`,
`/opt/stacks/oh-telegram/bridge.py`, `/opt/stacks/conversation-mcp/server.py`. The MCP is a baked
image and needed `docker compose up -d --build`; the bridge is a `:ro` bind mount and `os.replace`
breaks a file mount, so it needed a restart — checked by comparing md5 inside and outside the
container rather than assumed.

### The repair the first pass proposed does not exist on this licence

Asked on the gateway itself, with the **master key**, so it is the licence refusing and not our own
`allowed_routes`:

```
POST /key/<value>/regenerate      -> 500
POST /key/regenerate {key: hash}  -> 500
{"error":{"message":"Regenerating Virtual Keys is an Enterprise feature, You must be a LiteLLM
 Enterprise user to use this feature. If you have a license please set `LITELLM_LICENSE` in your
 env. Get a 7 day trial key here: https://www.litellm.ai/enterprise#trial.
 Pricing: https://www.litellm.ai/#pricing","type":"internal_server_error","code":"500"}}
```

and the source says the same — `key_management_endpoints.py`, `regenerate_key_fn`:

```python
if (premium_user is not True and not is_master_key_regeneration):
    raise ValueError(f"Regenerating Virtual Keys is an Enterprise feature, ...")
```

`is_master_key_regeneration` is only true when the key being regenerated *is* the master key, so no
virtual key can be re-issued here at all. (Our own restriction refuses it first, with a different
sentence — `403 Virtual key is not allowed to call this route. Only allowed to call routes: [...]` —
which is why it had to be asked twice, once from each side, to know which wall we were at.)

### Clause 2: the key is kept, not re-issued — and no plaintext moves to keep it

The canvas already encrypts LLM secrets at rest and will hand one back as a Fernet token
(`GET /api/profiles/<name>` with `X-Expose-Secrets: encrypted`), and its `switch_llm` route decrypts
whatever it is given (`_secrets_exposure.decrypt_incoming_llm_secrets`, called at
`conversation_router.py:512`). That is the same door the bridge has always used for the shared key
(`canvas_agent_settings`: *"the plaintext never passes through this process"*). So:

* `dispatch_task` — the only process that ever holds a room's key — now also calls
  `room_keys.remember(cid, value, …)`, storing it as the LLM profile `roomkey-<cid8>`.
* `bridge.switch_profile` and the MCP's `switch_model` read it back **encrypted** and post that
  straight into `switch_llm`. Neither sees the value; neither gained a credential of any kind.
* `room_keys.revoke` and `room_keys.reap` call `forget(cid)`, so the stored copy dies with the key at
  all six teardown sites without any of them knowing about it. A profile that outlived its key would
  be worse than none: the next tier switch would install a revoked secret and the room would answer
  401 instead of falling back to the shared key.

This adds no new *kind* of secret to the host — the same store already holds the shared `LITELLM_KEY`
for all eight tier profiles (`api_key_set: true` on every one) under `OH_SECRET_KEY`.

Proven first on a throwaway room and a throwaway key, before a line of it was installed:

```
save profile                            -> 201
read it, no X-Expose-Secrets             -> api_key null, api_key_set true
read it, X-Expose-Secrets: encrypted     -> 120-char Fernet token, != the plaintext
switch_llm with the ENCRYPTED value      -> 200 {"success":true}
one step, then the gateway's own log     -> 1 row under the throwaway key's alias
```

The last line is the proof: a row can only appear under that alias if the canvas decrypted the token
and authenticated with the real key.

**Then on a real dispatch.** `libs/@foundation`, throwaway task `rig13-tier-probe`, room `fad2e2cf`,
keyed at dispatch (`"keyed": "room-fad2e2cf-rig13-tier-probe"`, `room key kept fad2e2cf ->
roomkey-fad2e2cf` in the panel's action log). The room was stopped so the switch happened at a chosen
moment, then `bridge.switch_profile(cid, "fast")` was called **inside the oh-telegram container**, so
it is the bridge's own function and not a copy of it:

```
room_key_for(cid)                    -> a 120-char Fernet token starting gAAAAA
switch_profile(cid, 'fast')          -> {"success": true}
llm before: model=litellm_proxy/review  usage_id=default  api_key=null
llm after:  model=litellm_proxy/fast    usage_id=agent    api_key=null
```

and the gateway's own rows across that moment (`before`/`AFTER` split at the switch):

```
 t        status   model_group  alias                           caller       task              room      vs_switch
 12:51:10 failure  review       room-fad2e2cf-rig13-tier-probe  room         rig13-tier-probe  fad2e2cf  before
 12:51:11 failure  review       room-fad2e2cf-rig13-tier-probe  room         rig13-tier-probe  fad2e2cf  before
 12:51:24 failure  review       room-fad2e2cf-rig13-tier-probe  room         rig13-tier-probe  fad2e2cf  AFTER
 12:51:48 success  fast         room-fad2e2cf-rig13-tier-probe  bridge-tier  rig13-tier-probe  fad2e2cf  AFTER
 12:51:59 success  review-fb1   room-fad2e2cf-rig13-tier-probe  room         rig13-tier-probe  fad2e2cf  AFTER
```

The 12:51:48 row is the whole clause: traffic on the **new** tier, under the **room's own** alias, and
`task` on that row can only have come from the key's own `metadata.spend_logs_metadata` (the bridge's
tier header sends `caller`, `room` and `via` and no task) — so both attribution paths are alive on the
same post-switch row. Before this change that row would have read `oh-telegram-1785886085`.

**And the room's own limits still bind afterwards**, which is the other thing a fallback to the shared
key would have lost silently. Read back after the switch: `max_budget 2.0`, `budget_duration 24h`,
`rpm_limit 60`, on the same key hash `96dc4638…`. Squeezed to 0 and the room told to take one more
step:

```
12:54:45 failure  room-fad2e2cf-rig13-tier-probe  429
litellm.RateLimitError: Rate limit exceeded for api_key: 96dc463875cf1da50150d75b3e7a68ba5e9c5c5e
d1e6527ec5727878f95cfa4b. Limit type: requests. Current limit: 0, Remaining: 0. Limit resets at:
2026-09-10 15:55:45 UTC
```

The refusal names the *room's* key hash, and it is filed under the *room's* alias. Restored to 60
afterwards.

**The conversation MCP, proven separately and for a measured reason.** It could not be shown on
`fad2e2cf`: `switch_llm` is first-write-wins per `usage_id`, the bridge's switch had already claimed
`"agent"` on that room, and a second switch under the same `usage_id` is silently dropped — the
pre-existing bug noted above, now confirmed a third time. So a throwaway room was built with exactly
the calls `dispatch_task` makes, kept running, and the MCP container's own `switch_model` called on
it:

```
switch_model('code') -> {"ok": true, "tier": "code", "status": 200,
                         "note": "Switched from the next step. ..."}
 t        status   model_group  alias                            caller    task              room
 12:59:29 success  review-fb1   room-58427ee5-rig13-mcp-probe2   room      rig13-mcp-probe2  58427ee5   before
 13:00:11 success  code         room-58427ee5-rig13-mcp-probe2   mcp-tier  rig13-mcp-probe2  58427ee5   AFTER
 13:00:18 success  code         room-58427ee5-rig13-mcp-probe2   mcp-tier  rig13-mcp-probe2  58427ee5   AFTER
```

Its own container reads the key and refuses nonsense:

```
_room_key_for(the keyed room)  -> a 120-char Fernet token starting gAAAAA
_room_key_for(a room with no key) -> ''
_room_key_for('')                 -> ''
asks: http://agent-canvas:8000/api/profiles/roomkey-fad2e2cf
```

`switch_model(tier, reason, allow_paid)` takes the same arguments and answers the same shape as
before, so the first pass's worry — that the repair "changes an agent-facing tool's contract" — did
not have to be paid. Routing the switch through the panel would have; reading an encrypted secret out
of the canvas does not.

### Clause 1: the premise was wrong, and that is the finding

The first pass recorded "the room uuid is not known until the conversation exists". The sequence is
worse than that and better than that at the same time:

```
canvas_agent_settings()   builds body["agent_settings"]["llm"]["extra_headers"]
body["initial_message"]   = {..., "run": True}
oh_post("/conversations", body)      <- the room's FIRST model call happens inside this
created["id"]                        <- the uuid, first available here
```

so a post-create `switch_llm` — the first pass's own suggestion — would have missed the first call,
not merely been untidy. But the uuid does not have to come from the server. `POST /api/conversations`
takes `conversation_id`; the bridge *already* supplied one on the path where it makes the worktree
itself; and the agent server is plain about it —
`conversation_service._start_conversation`:

```python
conversation_id = request.conversation_id or uuid4()
```

with the worktree it builds simply named after whatever id it ends up with
(`conversation_worktree_root / str(conversation_id)`). So `start_conversation` now chooses the uuid
for **every** path and hands it over, and `canvas_agent_settings` writes `room`, `task` and `project`
into the header before the create request that makes the first call. **No call of a bridge room's
life is unattributable.**

The one untested combination — a caller-chosen id together with `worktree: true`, which is the
default path for a bridge room with a project (`NATIVE_WORKTREE` is on) — was exercised on a
throwaway room before anything real depended on it:

```
chosen id: 86e652d8-6854-4e2c-b159-609e3c5060e1
create with conversation_id + worktree:true -> 201
   id it answered with: 86e652d8-…    is it the one we chose: True
   working_dir: /workspace/.worktrees/86e652d8-…/vue-image-crop
```

Then the real thing, run through the bridge's own `start_conversation` inside the container, with no
project so that `initial_message.run` stays in the create body — i.e. the exact case where the first
call precedes `created["id"]`:

```
started_at_epoch 1789044404          (12:46:44)
created: e4a106b8-0735-4357-bd3d-7c84b8962490
llm extra_headers on the room:
  {"caller": "bridge-room", "room": "e4a106b8-…", "task": "rig13 bridge probe", "via": "header"}
```

and the gateway's log, five seconds after the create:

```
 t        status   model_group  alias                   said
 12:46:49 success  code         oh-telegram-1785886085  {"via":"header","room":"e4a106b8-…",
                                                         "task":"rig13 bridge probe",
                                                         "caller":"bridge-room"}
 12:46:52 success  code         oh-telegram-1785886085  (the same)
```

The alias is still the shared one, and that is correct and sufficient: the acceptance line asks that
a dispatched room "routes under its own key **or** carries `spend_logs_metadata` naming the task".
A bridge room carries the metadata; a panel-dispatched room does both. Minting for the bridge's path
would need a management credential inside that container, which is the thing the whole design refuses.

`task` for a bridge room is the name a person gave the work (or the first line of what they asked
for), flattened and cut to 60 characters — a Telegram room has no task file, and that is the honest
analogue. `project` is the first bound project, empty when there is none, as in this probe.

### What still cannot be attributed, exactly

One class of row, and it is not a model call. `GET /v1/model/info` **401**, with a Fernet token where
a key should be:

```
401: LiteLLM Virtual Key expected. Received=gAAA****pyY=, expected to start with 'sk-'.
```

Somewhere in the canvas an LLM secret is used before the route's cipher pass, so the encrypted form
goes to the gateway once and is immediately retried decrypted (`401` then `200`, 40 ms apart, in the
gateway's own access log). It spends nothing, it is not a completion, and it authenticates with
nothing — which is exactly why it carries no alias and no metadata and therefore cannot be
attributed to anyone.

It is **pre-existing**: 744 such rows since **2026-08-03**, in bursts of eight, from the create path
(`canvas_agent_settings` puts the shared key in the body encrypted). This change adds **one more per
tier switch on a keyed room**, because the switch now posts an encrypted key too. Named rather than
hidden: it is a small, honest cost of the mechanism, it is a canvas bug that wants its own task, and
it does not touch a room's spend, its refusal count (no alias — the panel's `counted()` cannot see
it) or the switch itself, which lands.

### Cleaned up

Both probe rooms deleted through the panel, which is also the teardown proof:

```
panel delete room -> {"ok": true, "revoked": ["room-fad2e2cf-rig13-tier-probe"], "revoke_error": ""}
room keys on the gateway after: {}          kept key profiles after: []
LiteLLM_VerificationToken: 9 rows — the eight from this morning plus rig-room-keys, no room-* left
canvas profile store on disk: the eight tier profiles, no roomkey-* left
```

and: the throwaway task file removed, the `fad2e2cf` worktree and its `openhands/fad2e2cf-…` branch
(at `b12be4b`, no commits) removed, the `86e652d8` probe worktree and branch removed, the MCP probe
rooms' keys and profiles revoked and forgotten by `room_keys.revoke` itself. The 77 modified files
standing in `libs/@foundation` are from 2026-09-05/06 and are not this work's.

Afterwards: `review-server` restarted and answering — `/api/dash/rooms`, `/api/tasks`,
`/api/dash/usage`, `/api/dash/queues` all 200; `room-outcome-audit` runs to completion; the bridge
and the MCP restarted clean. `stacks-backup.timer` (04:10 daily) carries `review-server`,
`room_keys.py`, `room-outcome-audit` and `/opt/stacks` into the mirror, so nothing was pushed by
hand and nothing is stale for more than a day. Nothing was committed to git.

### The reading call on the acceptance line

The acceptance line has three parts and all three are now met and measured:

* *each dispatched room routes under its own key or carries `spend_logs_metadata` naming the task* —
  the panel's dispatches route under their own key **and keep it through a tier switch**; the
  bridge's carry the metadata from their first request.
* *the panel can show spend and refusals per room* — first pass, rendered on a real room.
* *a single room's key can be revoked without touching the others* — `"revoked": [one alias]`, the
  gateway's other nine keys untouched, twice today.

`max_budget` is **not** a clause of that line — the first pass said so and it is right. So by the
letter this file is done.

**It is still left open, deliberately.** It is the only written record of two things nobody has
decided: that a budget cap cannot bind on this gateway without putting fictitious prices on
deployments and corrupting every cost figure that reads `usd`, and that `rig-room-keys` is a
management-capable credential sitting on LXC 109. Filing it under `done/` would file those two away
as finished, and neither has a home elsewhere yet. The owner can move it the moment the pricing
question has a decision or a task file of its own — that is one action, and it is theirs, not a
second engineering pass.

---

## Execution log, third pass, 2026-09-12 — re-verified on today's code, and committed

The first two passes installed the mechanism on the live hosts and **committed nothing**. Two days
later two other tasks rewrote the same two files on top of it — `rig-canvas-25` rewrote
`review-server` (882 lines) and `bridge.py` (446 lines) in `4056acc` (archive: «Native worktree branch rename + tags, and an independent review…»), and `rig-canvas-24` is still
editing `bridge.py` — so "it worked on 09-10" was no longer a statement about the running rig. This
pass re-proved it end to end on the code that is running now, and then put it in git.

### It had kept working on its own, unattended

Read off the live gateway before touching anything. Three rooms dispatched since the change, each on
its own key, each with its own caps, each traceable:

```
alias                                              rows  refusals  spend      requests
room-767b2f21-pie-js-04-pie-path-event               23        12  $0.005598        23
room-3931ac24-pie-js-16-one-class-with-270-members  226       136  $0.010282       226
room-c55b54bc-pie-js-02-refactor-to-modern-library   66         7  $0.001628        64
                                        every one:  max_budget 2.0   rpm_limit 60
```

`room_keys.kept()` lists exactly those three rooms and no others, so no kept key outlived its room.
A 200-row sample of the last two days carries `spend_logs_metadata` on 61 rows, naming
`caller=room` with the task, `caller=bridge-tier`, `caller=bridge-room` and `caller=rig-overseer` —
against `0 of 64808` in the evidence block at the top of this file.

The sweep is doing real work unasked. From the audit's own journal, 45 minutes before this pass began
and with nobody watching:

```
Sep 12 20:24:39 room-outcome-audit[521266]: swept 2 key(s) whose room is gone:
    room-5204819d-foundation-dx-12-new-project-start, room-4e00249a-foundation-dx-12-new-project-start
```

The three rooms that show **no** key — `fcca452d`, `a4f69e5c`, `906b2a3f` — were created 09-07,
09-08 and 09-09, i.e. before the mechanism existed. They are not a regression; they are the "cost
unknown" state the panel prints as `—`, and they are the last of it.

### The one thing the standing state could not prove

The newest key had been minted **2026-09-11 18:43**, and `review-server` was rewritten
**2026-09-12 20:20**. So no room had been dispatched through today's dispatch path. That gap is the
reason this pass dispatched for real rather than reading the code and calling it fine.

Throwaway task `rig13-verify-probe` in `libs/@foundation`, dispatched through the panel's own
`POST /api/dash/task` with the panel token — not a copy of the function:

```
{"ok": true, "cid": "9fce2009-06d4-4dcb-9e7d-b140338983b7",
 "keyed": "room-9fce2009-rig13-verify-probe", "keyed_why_not": "",
 "branch": "task/libs-foundation-rig13-verify-probe-9fce2009", "worktree": true}
```

Its own alias, not the shared `oh-telegram-1785886085`. Ninety seconds later, the gateway's log:

```
spend rows under this alias: 10
 2026-09-12T21:05:38 success review {"via":"header","room":"9fce2009-…","task":"rig13-verify-probe",
                                     "caller":"room","project":"libs/@foundation"}
 …
activity: requests 10, ok 10, refusals 0, prompt_tokens 342573
```

`project` can only have come from the key's own `metadata.spend_logs_metadata` and `via` only from
the request header, so both attribution paths were alive on the same rows again, on today's code.

The panel, on that room, through `/api/dash/rooms`:

```
key_alias room-9fce2009-rig13-verify-probe   spend 0.0   budget 2.0   rpm 60
calls 10   refusals 0   keyed …   tokens_from gateway   prompt_tokens 342573
```

and every unkeyed room in the same answer reads `spend: null`, not `0` — the distinction the first
pass insisted on is still intact.

### Revocation, proven twice and on different evidence

A revoked key is refused. Minted, used, revoked and used again, on a key belonging to no room so
that no real work was touched (the value is never printed — length and status only):

```
minted alias=room-0abadbad-rig13-revoke-probe  value length=25
before revoke: /chat/completions -> 200
revoked: ['room-0abadbad-rig13-revoke-probe']
after  revoke: /chat/completions -> 401 Authentication Error, Invalid proxy server token passed
still on gateway: the four other room keys, untouched
```

And teardown really does take the key with it. The probe room, stopped and deleted through the
panel:

```
POST /api/dash/room {"action":"delete"} -> {"ok": true, "status": 200,
                                            "revoked": ["room-9fce2009-rig13-verify-probe"],
                                            "revoke_error": ""}
room keys on the gateway after: the three real ones
kept profiles after:            the same three
its spend rows after:           13, still reading room / task / project
```

The last line is the property that makes this worth having: the key is gone and the history it
produced is not.

Gateway health across all of it: `llm-verify` before and after — every lane answers
(`plan`, `plan-paid`, `reasoning`, `review`, `bulk`, `fast`, `code`, `agent`, `vision`, and the rest).

### What was committed, and what was deliberately left alone

The mechanism was already in git without anybody meaning it to be: `4056acc` (archive: «Native worktree branch rename + tags, and an independent review…») swept
`review-server` and `bridge.py` up whole while committing `rig-canvas-25`, so items 1, 2 and 4 were
half-committed under another task's message. This pass committed the remainder as its own diff:

| file | why |
| --- | --- |
| `devtools-stacks/host-scripts/room_keys.py` | new, untracked until now — the whole mechanism |
| `devtools-stacks/host-scripts/room-outcome-audit` | revoke at its two delete sites, and the sweep |
| `devtools-stacks/conversation-mcp/server.py` | `_room_key_for` and the `mcp-tier` metadata |

All three are byte-identical to what is running (`md5sum` on 109 against the repo, and for the MCP
also **inside** the container, since it is a baked image: `016143f5…` in all three places).

`devtools-stacks/review-panel/panel.js` is also modified in the tree and was **not** committed here:
its diff is the settings-defaults work of `rig-panel-07`, not this task. `bridge.py` was not touched
either — it is being edited concurrently by `rig-canvas-24`, and the live file already differs from
the committed one for that reason.

### Item 3 is not implemented, and that is the intended outcome

Giving room keys a `max_budget` that binds was not attempted. The measurement in section 3 above
stands: `user_api_key_auth.py:1963-1969` skips budget checks for any model whose cost is `0.0`, and
every group on this gateway reports `0.0`. The only lever is a fictitious nonzero price on
deployments, which would corrupt every figure on the rig that reads `usd` — the panel's spend
columns, the daily-cap watchdog and `dash_rooms`, all three of which were re-read today and all
three of which take it as a real number. That trade is the owner's call, and it has not been made,
so nothing here works around it. The budget field is still set on every room key (2.0 / 24h) and
still does not bind; the cap that binds is the **rpm**, and it does.

So the file stays **open**, updated in place rather than split. Splitting would have put items 1/2/4
in a new file that was closed the moment it was written and left this one holding two loose ends with
none of the evidence that explains them; the acceptance line, the measurements and the open decision
belong to one story. What remains under this id is exactly two owner decisions and no engineering:
the pricing trade above, and whether `rig-room-keys` — a management-capable virtual key, narrowed to
seven routes and proven refused everything else — may keep sitting on LXC 109.

Cleaned up: the probe task file, the `9fce2009` worktree and its branch (at `b12be4b`, no commits),
the throwaway revoke-probe key, and the scratch scripts on 109. The gateway holds the keys it held
this morning.

## Both owner decisions, made 2026-09-13

* **The budget field stays inert on purpose.** No fictitious deployment price will be introduced to make
  `max_budget` bind - the rpm cap is the real limiter and it works. The `2.0/24h` figure already set on every
  room key is left as a non-binding label, not removed, since a future price model may make it real without
  another migration.
* **`rig-room-keys` stays on LXC 109 as it is** - a management-capable virtual key, narrowed to seven routes,
  proven to refuse everything else it was tried against.

Both decisions close the two loose ends this file was holding open for. Nothing further is owed under this id.
