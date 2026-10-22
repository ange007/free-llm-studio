# Client access belongs to the core (design v2, 2026-10-22)

Owner, 2026-10-22: «сама суть free-llm це безпосередньо правильна робота з безкоштовними моделями, їх обробка і т.д. а функціонал
агента на сервері і рішення задач там-же це додаток».

Status: design v2, revised after the owner's decisions D1-D5 and an independent review ("build after changes"). Not built.
A person's IDE or tool calling the gateway's lanes is the core's product, not a rig feature. Paths are core `litellm/` unless
marked "rig". `site-packages` means `site-packages/litellm` on LXC 104 (litellm 1.99.0).

## Changes since review

1. **The owner's dollar figure moves out of LiteLLM's `max_budget`** (C-1).
   - Why: LiteLLM blocks a key when `spend >= max_budget` (`proxy/auth/auth_checks.py:4255,4303`). A $0 key would be refused everything, and a $2 key at its limit would lose its free calls too.
   - The figure is now key metadata `paid_budget`, written by `gateway_keys`.
   - LiteLLM's own `max_budget` is `paid_budget + BACKSTOP` ($0.05) and never 0. It is only a guard against a filter bug.
   - `allow_paid` / `--allow-paid` are gone.
2. **The client price rule** (C-2, D1):
   - free rows always;
   - priced rows only while the key's spend is under `paid_budget`;
   - included (subscription) rows and unknown rows never. They are written at cost 0 (`modelplan/writer.py:443`), so no dollar figure could bound them.
   - The writer stamps `model_info.price_class` from `identity.price_class`.
3. **A security fix comes first, as step C0** (C-3).
   - `callers.request_meta` reads the request's `metadata` before `litellm_metadata` (`callers.py:54-57`). On `/v1/messages`, `metadata` is the client's own body field (`site-packages/proxy/litellm_pre_call_utils.py:186-189, 552`).
   - So today a client can choose its alias, and with it the lead and last-chance gates. It could also choose its class.
   - The alias and class are now read only from what the proxy sets.
   - Side effect: Claude Code traffic, which today reads as alias `''` (`other`, with session_header silently off), gets its real alias.
4. **The legacy per-behaviour settings become the classes' match patterns, inside C2** (C-4).
   - `ROOM_STICKY_CALLERS` and `LANE_WAIT_CALLERS` are deleted as behaviour switches.
   - The rig's hooks.env is translated in the same step. Two systems never overlap.
5. **No access groups** (C-5).
   - A client key's `models` are the client lane names from role data.
   - Aliases and router fallbacks pass a restricted key (`auth_checks.py:3680-3690`). Only *body* fallbacks are checked (`user_api_key_auth.py:3107-3121`).
   - `client-key adopt --all` runs when the set changes. V2 proves a fallback hop live.
6. **`/v1/messages` (Claude Code) passes the deployment filter but never `Router.acompletion`** (V4). The price rule applies to it. Sticky, wait and stream pinning do not.
7. **The filter never raises.** For a client with nothing allowed left it returns `[]`; the "no free model on lane X" text belongs to lane_wait's give-up path (`quota_gate.py:1155`; a raise is re-raised per link, `router.py:7580-7595`).
8. **Key metadata may name only `client`, `agent` and `service`.**
   - These are classes with no gate.
   - `rung` and `lead` stay host patterns (`LAST_CHANCE_CALLERS`, `LEAD_CALLERS`), outside the class table.
   - `gateway_keys` refuses any other class, and `class_of` ignores one.
9. **The yield (D2) is its own later section (Y), after measuring.** Three reasons:
   - no in-process reader of "the share of an account's day left" exists;
   - a yielded row is neither cooling nor spent, so lane_wait would poll with no return time;
   - yielding a room's free row sends the room to priced tails.
10. **Migration fixes.**
    - `adopt` normalises `budget_duration` from 30d to 24h.
    - R1 no longer claims rig-ide loses priced rows (D1).
    - "The CLI and panel cannot race" is dropped: they run on different hosts.
    - The rig loads a second copy of `filestore` through the shared file.
11. **Lighter.**
    - model-guard changes only `best_lane` and probes every `client: agent` lane (`strong` is not probed today). `LANES` stays.
    - The session_header rename is dropped.
    - A shared key shares one pin and one session.
    - The callers of model `lane` are measured before it is re-pointed.
    - C6 helps only chat/completions streamers (Roo, Cline), so it is measured first.
12. **Four classes, not three** (`client`, `agent`, `service`, `other`).
    - The review proposed three. On this rig the bridge must wait and must not be pinned, while `other` (master key, rig-lead, rung, tools) does not wait today.
    - Without `service`, one of those two behaviours would change.

## Why: what the code says today

1. **Two client-key mechanisms that disagree.**
   - Core `workstation-key`: a stale hand-written model list, rpm 60, a $2/**30d** tripwire, the key printed once and nothing stored.
   - Rig `idekey.py`: `models: []` (every model, including `plan-paid`, the judges and the priced tails), rpm 30, $2/24h, the value kept for a reveal.
   - Live client keys: `workstation` and `pc` (from the first), `rig-ide` (from the second).
2. **There is no client class.**
   - There are four per-behaviour pattern settings.
   - The rig lists `rig-ide` in `ROOM_STICKY_CALLERS` only. `workstation` and `pc` are in no list.
3. **Sticky and wait skip streams** (`room_sticky.decide` :242, `lane_wait` :32), and never see `/v1/messages`. So `rig-ide` in `ROOM_STICKY_CALLERS` acts at most on non-streaming chat/completions calls.
4. **The gates can be spoofed today on `/v1/messages`** (change 3).
5. **The `lane` alias, which contract §1 tells clients to use, points at `plan` live** (config.yaml `model_group_alias`).
   - `plan` is a few-calls lane with a demand-sized head allowance (`_THINKS`, `short_quota: head`).
   - `model-guard.best_lane` picks among `LANES = ("code","review","reasoning","plan")` (:100, :859-901), and never probes `strong`.
6. **Lane advice for an IDE lives in the rig panel** (`allmodels.ide_lanes`, `take_now`), not in core data.
7. **No caller priority exists.**
8. Aside: core `litellm/llm-agent` is a 0-byte file (committed empty in b4a3329, installed by manifest.tsv:95).

## Decisions at a glance

| Question | Answer |
|---|---|
| How a client is recognised | key metadata `free_llm_class: client` (only a management route writes it; only gate-less classes are honoured), else the host pattern `CLIENT_CALLERS`. Both are read from what the proxy sets, never from the request body |
| Per-class policy | `caller_classes.py`: a shipped table of four classes, overridden by the policy's `callers:` block. The legacy `ROOM_STICKY_CALLERS` / `LANE_WAIT_CALLERS` become match patterns and are deleted as switches. `LEAD_CALLERS` / `LAST_CHANCE_CALLERS` stay as they are |
| Lanes a client may call | role field `client` in `lane_roles`. The key's `models` are those lane names (`code`, `strong`, `reasoning`, `fast`), and aliases and router fallbacks pass |
| Money | key metadata `paid_budget` (owner's figure; default $0) gates priced rows in `quota_gate`'s filter. LiteLLM `max_budget = paid_budget + $0.05` is the backstop. Included and unknown rows are never served to a client |
| Key lifecycle | `lib/gateway_keys.py` + CLI `client-key`. It replaces `workstation-key` and rig `idekey.py` (both deleted) |
| Where the value lives | the host that made the key: `/var/lib/free-llm/client-keys/<alias>` on the gateway, `/var/lib/review-server/client-keys/<alias>` on 109. Directory 0700, file 0600, not in `/etc/litellm` (git-snapshotted), not on MEGA |
| Panel | a byte-equal copy of `gateway_keys.py` driven by the restricted management key `room_keys` holds. No new endpoint on 104 |

## 1. Caller classes in the core

### 1.1 Reading the caller: proxy-set fields only (C0)

`callers.request_meta(kwargs)` reads, in this order:

1. `litellm_metadata`;
2. the proxy's `user_api_key_auth` object (`litellm_pre_call_utils.py:1353`);
3. `metadata` only when the route put the key fields there itself: `user_api_key_alias`, `user_api_key_hash`, `user_api_key_spend`, `user_api_key_max_budget`, `user_api_key_metadata` (:2006-2007, :2020). V1 proves which, per route.

A field that the body's `metadata` also carries is never trusted from the body. `alias_of`, `key_of`, the gates and `class_of` all go through this one reader.

### 1.2 Which class a request belongs to

`callers.class_of(kwargs)` decides it; the first match wins:

1. `user_api_key_metadata.free_llm_class`, when it is `client`, `agent` or `service`;
2. the patterns `AGENT_CALLERS`, `SERVICE_CALLERS`, `CLIENT_CALLERS`, in that order;
3. `other`.

`rung` and `lead` are not classes. They are admission gates on the priced and strong purses, decided by `LAST_CHANCE_CALLERS` and `LEAD_CALLERS` (host patterns) exactly as today, and a key's metadata cannot reach them.

The management key on 109 can write any metadata. That is why metadata is limited to classes with no gate. `paid_budget` adds no new power, because that key can already set `max_budget`.

### 1.3 The shipped table

| Class | Match (default) | `sticky` | `wait` | `price` | Key defaults |
|---|---|---|---|---|---|
| `agent` | `AGENT_CALLERS` (`room-*`) | yes (non-stream) | `chain` | `lane` | rig-minted (rpm 120, $2/24h) |
| `service` | `SERVICE_CALLERS` (empty) | no | `chain` | `lane` | n/a |
| `client` | metadata, `CLIENT_CALLERS` (`client-*`) | yes | 20 s | `client` | rpm 30, `paid_budget` $0/24h, `models` = client lanes |
| `other` | everything else, the master key included | no | `chain` | `lane` | n/a |

What the fields mean:

- **`chain`** is lane_wait's present bound, `min(deadline, start+CHAIN) - MIN_LINK`. A number is seconds under that bound, and 0 is never.
- **`price: lane`** means the role's own `paid` rule decides, as today.
- **`price: client`** is the rule in §1.5.

On this rig the policy adds `callers: {other: {wait: 0}}`. That reproduces today's narrowed `LANE_WAIT_CALLERS`, under which the master key, rig-lead and the rung do not wait.

Why `client` gets these values:

- **Sticky:** an IDE session is one long tool-using conversation, the reason rooms are pinned (18% model switches, a cache read 8 to 34 points lower after a switch).
- **Wait 20 s:** a person is waiting. A short wait for a known return beats an error, while 200 s does not, because the IDE retries on its own.
- **Rpm 30 and $0:** the owner's defaults (D5). The free allowances are shared with the rooms, and the rate is what bounds a loop on free rows.

**A shared key is one caller.** Two IDE windows or tools on one key share one pin per lane and one provider session id (`session_header` derives it from the key). One key per machine or tool keeps them apart.

### 1.4 Precedence and the legacy settings (C2)

The precedence is policy `callers:` over the shipped table. In C2:

- `ROOM_STICKY_CALLERS` and `LANE_WAIT_CALLERS` stop being read as behaviour switches; their readers in `room_sticky` and `lane_wait` are deleted.
- `install.sh` translates a hooks.env that still sets them, once:
  - the patterns in both become `AGENT_CALLERS`;
  - the rest of `LANE_WAIT_CALLERS` becomes `SERVICE_CALLERS`;
  - the rest of `ROOM_STICKY_CALLERS` becomes `CLIENT_CALLERS`;
  - a narrowed `LANE_WAIT_CALLERS` (not `*`) also writes `callers: {other: {wait: 0}}` into the policy.

On this rig that gives:

```
AGENT_CALLERS=room-[0-9a-f]…-*
SERVICE_CALLERS=oh-telegram-*
CLIENT_CALLERS=client-*,rig-ide,workstation,pc
```

### 1.5 Where each behaviour is enforced

Each behaviour goes into an existing seam, and each row says which routes it reaches.

| Behaviour | Seam | chat/completions | `/v1/messages` (Claude Code) |
|---|---|---|---|
| sticky | `room_sticky.decide` asks the class | non-stream; streams after C6 | no (never reaches `Router.acompletion`) |
| wait | `lane_wait` bound `min(class wait, chain)` | non-stream | no |
| price | `quota_gate.async_filter_deployments` | yes | yes |
| lanes | LiteLLM's key `models` check | yes | yes |
| lead / last-chance | gates, host patterns (unchanged) | yes | yes (once C0 lands they cannot be spoofed) |

**The price rule for `client`**, in the filter, per deployment, from `model_info.price_class`:

- `free`: kept;
- `priced`: kept while `user_api_key_spend < paid_budget`;
- `included` and `unknown`: dropped.

The filter never raises. Any error keeps every row, and when nothing is left it returns `[]`. The router then fails the walk, and lane_wait's give-up answer for a client says "no free model on lane X now for this key (paid budget $Y spent or not set)". On `/v1/messages` the client gets LiteLLM's own "no deployments" error.

The key's spend in the metadata is as of auth, and LiteLLM writes spend in batches. A priced call may therefore overshoot `paid_budget` by the calls already in flight. The $0.05 backstop bounds that, about ten of the dearest call ever measured ($0.005183).

## 2. The client-key lifecycle in the core

### 2.1 The library: `lib/gateway_keys.py`

- **Dependencies:** stdlib + `filestore`, imported by bare name with `sys.path.append` of its own directory, as `lib/envfile.py:26` does.
- **Transport:** injected, `call(path, body=None, attempts=None)`. The CLI passes a local caller holding the master key; the panel passes `room_keys.call`; a test passes an in-memory gateway.
- **Moved from idekey:**
  - no blind second mint (the alias is looked up before a retry);
  - verify by SHA-256 through `/key/info`;
  - reissue is delete then generate, limits carried, no half-state;
  - writers are serialised by `filestore.path_lock` on the store. That holds within one host. The gateway host and 109 each write only the keys whose value they hold (`held_here`), and a reissue from the other host is refused with "reissue it where it was made".
- **Functions:**
  - `create(gw, store, alias, cls="client", rpm=30, paid_budget=0.0)` writes:
    - metadata `{"free_llm_class": cls, "paid_budget": X, "v": 1}`;
    - `models` = `client_lanes()` (the lanes of `lane_roles.client_view` whose value is not `no`);
    - `max_budget` = X + `BACKSTOP`, `budget_duration` 24h, `rpm_limit`.
    It refuses a class other than `client`, `agent` or `service`.
  - `adopt(gw, alias, paid_budget=None)` updates an existing key without changing its secret:
    - metadata and class;
    - `models`;
    - `budget_duration` normalised to 24h;
    - `max_budget` = paid_budget + backstop.
    The default `paid_budget` is the key's present `max_budget` when its window is already 24h (the owner's figure on the panel), else 0 (a 30d tripwire key was meant to be free-only).
  - `adopt --all` re-applies `models` to every client key, run when the client lane set changes.
  - `listing` returns alias, rpm, paid_budget, spend, reset, blocked, `held_here` and the mask, never a value.
  - `set_limits(rpm, paid_budget)`, `reissue`, `revoke`.
  - `reveal` is the only function that returns a value.
- **The store:** one file per alias, 0600, `keep=False`.

### 2.2 The value

LiteLLM keeps only a hash, and `/key/regenerate` is Enterprise-only on this licence. Without a stored copy, "show my key again" would mean a reissue, which breaks every IDE holding the key, so the value is kept (D4). `create --no-keep --print` is for a host that refuses to store keys.

### 2.3 The CLI: `client-key`

`client-key` replaces `workstation-key`. It runs on the gateway host with the master key from `/etc/litellm/.env`, or with a restricted management key named by `FREE_LLM_ADMIN_KEY_FILE`.

```
client-key list                           aliases, rpm, paid budget, spend, reset; masks only
client-key create NAME [--rpm N] [--paid-budget USD] [--no-keep --print]
client-key limits NAME [--rpm N] [--paid-budget USD]
client-key reissue NAME                   asks first; the old key stops at once
client-key revoke NAME
client-key reveal NAME                    the only command that prints a key
client-key adopt NAME|--all [--paid-budget USD]
client-key lanes                          client lanes and their use, from guard.json `lane_roles`
```

No value ever goes into a log, a notice, `list` or an error text.

## 3. Which lanes suit a client: role data

### 3.1 The new field

`lane_roles` gets a field `client`. `BASE` is `no`, and the policy's `roles:` block can override it (D3).

| Value | Meaning | Shipped roles | Why, from the role's own data |
|---|---|---|---|
| `agent` | IDE agent loops with tool calls; a person waits on every step | `code`, `strong` | loop, tools, head bound 60 s or `HALF_CHAIN`, room-sized daily need |
| `think` | a hard question, a few calls, may take a minute | `reasoning` | loop, tools, `HALF_CHAIN`, `floor_q` 0.5 |
| `quick` | short chat, no tools needed | `fast` | single_shot, ranked for speed |
| `no` | closed to clients | `plan`, `review` | head sized to the rig's measured demand (`demand`, `short_quota: head`) |
| `no` | closed to clients | `review-static`, `arbiter` | one-call judges |
| `no` | closed to clients | `bulk`, `condense` | internal short-prompt work |
| `no` | closed to clients | `lead`, `last-chance`, `plan-paid` | gated or paid by design |

### 3.2 How it is published

All of these come from one function, `lane_roles.client_view(pol)`:

1. **guard.json `lane_roles{}`**, written by the planner beside `lane_floors`. It adds a contract §3 entry: `version 1; lanes{}: client, shape, tools, category, why`.
2. **The writer stamps** `model_info.client` and `model_info.price_class` on every row.
3. **Under a client key**, `/v1/models` lists exactly the client lanes (the key's `models`), which is the recommendation.
4. **`model-guard`:**
   - `best_lane` (:859-901) picks the `lane` alias target only among `client: agent` lanes;
   - every such lane is probed (`strong` is added to what it probes; `LANES` otherwise stays).
   - The re-point waits for the measurement in step M1, which says who calls model `lane` today.
   - The writer flags a `model_group_alias` whose target is a `no` lane.

## 4. The rig panel as a thin UI

### 4.1 Shared copy, not a core endpoint

- `shared-copies.json` gains `gateway_keys.py`, with source `core/lib/gateway_keys.py` and imports `filestore.py`.
- The rig keeps one checked copy at `rigcore/common/gateway_keys.py`, with parity held by `tests/test_core_copy_parity.py`.
- Its bare `import filestore` loads a **second** copy of filestore in the panel process, beside `rigcore.common.filestore`. The bytes are equal and the functions stateless, but `path_lock`'s per-thread re-entrance table is per copy. Rule: the store's lock is taken only inside `gateway_keys`; the panel never holds `rigcore.common.filestore.path_lock` on that path around a call into it.
- A core endpoint would be new inbound surface on 104, against the 2026-09-14 rule.

### 4.2 What changes in the rig

| Rig piece | Change |
|---|---|
| `rigcore/panel/idekey.py` (236) | **deleted** |
| review-server `/api/dash/ide-key` | becomes `/api/dash/client-keys` (about 30 lines):<br>• `GET` returns `listing`;<br>• `POST {action, alias, …}` maps to the library over `room_keys.call`;<br>• `reveal` keeps today's guards (port 8100, uncached, password) |
| `providers.html` IDE block | lists every client key, with the dollar field now "paid budget" (0 = free models only). It offers lane names only, never `-fbN` links: a client key cannot name a link |
| `allmodels.ide_lanes` | **deleted**. The connect block reads guard.json `lane_roles`. `take_now` stays for now (§6) |
| `/var/lib/review-server/ide-key` | moved once to `client-keys/rig-ide`; `rig-backup.d/panel.toml` follows |
| hooks.env | translated in C2 (§1.4) |
| tests | the idekey unit tests move to core `tests/gateway-keys.py`; the tier2 and tier3 page tests are renamed |
| OPERATOR.md | the "IDE key" section becomes "client keys (core `gateway_keys`)" |

## 5. Migration: one commit each, in this order

Tests run only in the 109 slots (`--affected` per step, the full suite once per batch).

### Live proofs and measurements first

**Step 0 (live proofs, with a throwaway key on 104).** No commit.
- **V1.** Which proxy-set fields hold alias, spend, max_budget and key metadata in the filter's `request_kwargs` and in `Router.acompletion` kwargs, on both routes.
- **V2.** A key restricted to `code, strong, reasoning, fast` can:
  - call `code`, `claude-sonnet-5` and `lane` (when its target is allowed);
  - complete a request whose head fails and a `code-fbN` link answers (force it with a head held by `model-cooldowns`).
- **V3.** `max_budget` reached means every call is refused (confirms C-1).
- **V4.** On `/v1/messages`:
  - the filter is called and `Router.acompletion` is not;
  - a body `metadata: {user_api_key_alias: "rung-last-chance", free_llm_class: "agent"}` changes today's alias. This is the C0 regression test, kept.

**M1 (measure).** No commit.
- Over one day of the proxy log: the stream share and route of `rig-ide`, `workstation` and `pc`.
- Over 7 days of the spend log: callers of model `lane`, and each free account's daily use by class.

**M1 result (2026-10-22, read-only SELECTs on `LiteLLM_SpendLogs` on LXC 104; startTime is naive UTC; 7 days = 2026-10-15..21, the log holds 218,010 rows since 2026-08-03).**
Route = `call_type` (`acompletion` is chat/completions, `anthropic_messages` is /v1/messages). The log keeps no `stream` flag (`proxy_server_request` is empty), so streaming is
read from the timestamps: a row whose `endTime - completionStartTime` is over 0.1 s was streamed. It is an estimate: for rooms 33% of successes have a gap under 10 ms (not streamed),
3% sit between 10 and 100 ms, 64% over 0.1 s. No proxy-log read was possible: the proxy journal holds access lines without a stream flag.

| Caller (alias) | 7 days | per day | chat/completions | /v1/messages | streamed (est.) | failures |
|---|---|---|---|---|---|---|
| `room-*` (186 distinct keys) | 18,456 | 2,637 | 18,067 | 0 | 11,504 of 18,067 successes (64%) | 389 |
| `oh-telegram-*` (the bridge) | 4,407 | 630 | 4,302 | 0 | 0 | 105 |
| no alias (master key: bridge/bench/liveness) | 1,613 | 230 | 1,332 | 0 | 0 | 281 |
| `rung-last-chance` | 728 | 104 | 717 | 0 | 0 | 11 |
| `rig-overseer` | 6 | 1 | 5 | 0 | 0 | 1 |
| **`rig-ide`** | **0** | 0 | 0 | 0 | - | - |
| **`workstation`, `pc`** | **0** | 0 | 0 | 0 | - | - |

- **Client keys carry no traffic.** `workstation` (7 rows, 2026-09-07, 6 `/v1/messages`) and `pc` (12 rows, 2026-09-08, 9 `/v1/messages`, 1 chat) were used for minutes, 6 weeks ago; both have spend 0. `rig-ide`
  was created 2026-10-21 23:15 (rpm 30, max_budget 2, 24h) and has no row yet. In 30 days: 0 client calls. So C2's change to these keys (pinned, 20 s wait) has no live traffic to move, and C6 (pinning chat/completions
  streams) cannot be justified by a client: the only chat/completions streamers are the rooms, 64% of whose calls (est.) are streamed and so are not pinned today (`room_sticky.decide` skips streams). That is a
  finding about rooms, not clients: it is the same stream gap C6 would close, and it is worth its own measurement (the 18% model-switch figure in `room_sticky` covers only the non-stream 36%).
- **Who calls model `lane`:** 26 rows in the whole log, 7 of them in the last 30 days (2026-09-24 .. 10-18, one every ~4 days), all from the master key (no alias): a periodic probe, no person, no room. Older rows: `pc`
  (about ten rows on 2026-09-08, most of them `/v1/messages`) and the bridge (2). One row in the 7 days (10-18). Re-pointing `lane` off `plan` (C3) moves nobody's work.
- **Rows with no alias in the log are all master-key or failures:** 7 days: 1,332 successes (chat) and 281 failures with no call type. No `/v1/messages` row has an empty alias in 30 days, so the C0 effect "Claude Code
  traffic reads as alias ''" is not visible in the log (the log's alias is the proxy's own field; it is the hooks that read `metadata`).
- **Rooms whose alias has no task slug** (`room-<8 hex>`, 6 of 186 keys, 1,758 calls in 7 days: the largest has 814) do not fit the rig's `room-<8 hex>-*` pattern, so they were never pinned or allowed to wait, and
  still are not after C2 (the golden test keeps that). If they are real rooms this is an existing gap in the rig's pattern, not part of this design.

Free accounts, daily calls by caller class (successful calls, 6 full UTC days 2026-10-16..21; account = `custom_llm_provider` + api_base host; "other" = rung, overseer, and any key outside the three above):

| account | rooms | bridge | master | other | client | all/day | busiest day | calls with spend > 0 |
|---|---|---|---|---|---|---|---|---|
| nvidia_nim@integrate.api.nvidia.com | 2,040 | 462 | 121 | 1 | 0 | 2,623 | 3,920 | 0 |
| openrouter@openrouter.ai | 763 | 207 | 28 | 0 | 0 | 998 | 1,253 | 0 |
| openai@inference.hetzner.com | 138 | 8 | 8 | 0 | 0 | 153 | 671 | 0 |
| gemini@generativelanguage.googleapis.com | 67 | 29 | 44 | 0 | 0 | 140 | 342 | 462 (priced, 6 days) |
| openai@opencode.ai | 0 | 6 | 0 | 51 | 0 | 57 | 274 | 0 |
| github_copilot@api.individual.githubcopilot.com | 0 | 0 | 0 | 53 | 0 | 53 | 291 | 0 |
| openai@api-inference.modelscope.ai | 0 | 1 | 0 | 16 | 0 | 17 | 57 | 0 |
| openai@api.llm7.io | 2 | 4 | 5 | 0 | 0 | 11 | 22 | 0 |
| groq / cohere / vercel gateway / cloudflare / local ollama | under 8 a day each | | | | 0 | | 15 | 0 |

Rooms take 78% of the nvidia_nim account's calls and 76% of openrouter's; clients take none. The yield (section Y) has no conflict to resolve today: with zero client calls, nothing is competing with the rooms.

### Steps

| # | Repo | Commit | Test | Live effect |
|---|---|---|---|---|
| C0 | core | `request_meta` reads proxy-set fields only (§1.1) | V4 spoof case + `session-header.py` | `/v1/messages` callers get their real alias: session_header turns on for Claude Code and the gates can no longer be spoofed. Rooms unchanged |
| C1 | core | `lane_roles.client` + `client_view`; guard.json `lane_roles`; the writer stamps `price_class` and `client` | extend `lane-floors-published.py`; writer goldens | new keys in guard.json and model_info only |
| C2 | core | `caller_classes.py` + `class_of`; delete the `ROOM_STICKY_CALLERS` / `LANE_WAIT_CALLERS` switches; the install translation; the rig's hooks.env + policy `callers: {other: {wait: 0}}` in the same step | **golden**: every alias of 7 days of the spend log gets the same sticky and wait answer before and after, except the three client keys | `rig-ide`, `workstation`, `pc` become `client`: sticky on non-stream chat (new for workstation and pc), wait ≤ 20 s (new). Everything else unchanged |
| C3 | core | `model-guard.best_lane` among `client: agent` lanes; `strong` probed | guard fixture | `lane` moves off `plan` (only after M1 shows who calls it) |
| C4 | core | `lib/gateway_keys.py` + `client-key`; **delete `workstation-key`**; manifest, README, SETUP-PC.md, contract §1 | `tests/gateway-keys.py` (in-memory gateway: no double mint, verify by hash, reissue with no half-state, no value outside `reveal`, class refusal, adopt defaults) | none until used |
| R1 | rig + 104 | pin core; shared copy + parity; `client-key adopt rig-ide` (paid budget = its present $2), `adopt workstation`, `adopt pc` (paid budget 0, 30d to 24h) | parity test | secrets unchanged.<br>`models` becomes `code, strong, reasoning, fast`: the three keys lose `plan`, `review`, `plan-paid`, the judges, `bulk`, `condense`.<br>`max_budget`: rig-ide $2.05, workstation and pc $0.05 per 24h.<br>No price filter yet |
| C5 | core | the price rule in `quota_gate`'s filter (returns `[]`, never raises); lane_wait's client give-up text | `fail-open.py`, new `client-price.py` (free kept; priced kept under budget, dropped at it; included and unknown dropped; error keeps all) | rig-ide: priced rows only under its $2, included rows never. workstation and pc: free only. A key with no `paid_budget` reads as $0 |
| R2 | rig | `/api/dash/client-keys`; delete `idekey.py` and `ide_lanes`; page, file move, backup path, OPERATOR.md | tier2 + tier3 renamed | the panel shows all three keys; reveal works as before |
| C6 | core | only if M1 shows chat/completions streamers: `room_sticky` pins the streams of sticky classes (start at the pin, learn from the wrapper's `_hidden_params["model_id"]`, a failure mid-stream is no fall) | `room-sticky.py` stream cases | client streams on chat/completions are pinned; Claude Code is not affected |
| Y1 | core | §Y, after M1 | | |

R1 runs before C5 so that rig-ide has its `paid_budget` before the rule reads it.

Rollback for any step: the earlier commit. Adopted keys keep their secrets, so no IDE is re-pasted.

## Y. Rooms yield to a person (D2), built after M1

Decided; built only after M1 shows a conflict. The rule as it must be shaped:

- **Who yields.** An `agent`-class request is filtered off a free row only while:
  - a `client` call was served on that lane in the last N minutes (an in-process mark, like `call_meter`);
  - and the row's account is short. That needs a new reader, "share of the account's day left", built from `quota_state` windows and `usage.json`. None exists in process today.
- **Never a room's last free row.** If yielding would leave the room only priced or included rows, it does not yield: a yield must not cost money.
- **A published hold.** The yield is a hold that ends at the account's day reset, so lane_wait sees a return time instead of polling blind, and the panel shows it.

## 6. Other rig pieces that are core by the owner's principle

This is a list, not a design. Each line says what moves and what stays.

- **`rigcore/panel/allmodels.take_now`**: "which model to take now". Move it into core published data next to `model-advise`; the panel only draws it.
- **`rigcore/panel/modelident.py`**: becomes `lib/identity.py` (identity design, #4).
- **`rigcore/panel/allowance.py`, `provider_state.py`**: whether an account is spent or held, and a provider's state and next step. Core should publish these judgements; the panel draws them.
- **`rigcore/panel/lane_setting.py` and the paid switch**: where priced and free models may serve is policy `paid:`. Its writer belongs in a core CLI.
- **`rigcore/panel/providers.py` key box, `provider-request-carry`, `provider-request.pub`**: adding a provider key is core onboarding. Only the 109→104 carry is rig.
- **`litellm/rig-api` sign-in actions**: provider sign-in is core (core has `copilot-signin`). Only the HTTP door is rig.
- **`litellm/oh-model-audit`**: the provider-catalogue diff overlaps core `model-audit` / `provider-discover`. Merge them.
- **`litellm/rig-health`**: its gateway half (duplicate route blocks, links to missing models) is core `llm-verify`.
- **`host-scripts/room_keys.py`**: the mint, verify and revoke primitives become `gateway_keys` with class `agent`. When to mint stays rig.
- **`host-scripts/last-chance-key`**: the same primitives. The rung stays a host pattern, not metadata.
- **`model-outcomes`, `route-verdicts`, `oh-model-bench`**: rig producers of evidence. The file format the planner reads from them should be a core contract entry.

## Owner decisions

**Decided by the owner, 2026-10-22** (these override the recommendations below where they differ):
- **D1:** paid models are allowed for a client key within its dollar limit (no separate `--allow-paid` switch; the dollar limit is the switch).
- **D2:** rooms yield to a person when free quota is scarce (measure the client share first; the yield turns on when quota is actually short).
- **D3:** as recommended - `plan` and `review` (and the judges, `bulk`, `condense`, gated and paid lanes) closed to clients; `lane` re-pointed to an agent lane.
- **D4:** keep the key value for a reveal (0600, outside MEGA).
- **D5:** limits are configurable per key; defaults for a new client key are rpm 30 and **$0** per 24h - so a new key is free-only until the owner raises its dollar limit (D1 + D5 together).

How v2 carries them out:
- D1 and D5 are `paid_budget` (§1.5, §2.1). The owner's "dollar limit" is `paid_budget`, never LiteLLM's `max_budget` (change 1). Included rows stay out at any budget (change 2).
- D2 is §Y.
- D3 is §3, with step C3 gated on M1.
- D4 is §2.2.

v1 recommended free-only with an `--allow-paid` switch, no yield in v1, and $2 per 24h. All three were superseded by D1, D2 and D5.

## Open points

- **`paid_budget` on included rows.** Included (subscription) rows never serve a client at any budget, under D1 as worded. If the owner wants a client to use a subscription purse, that is a separate per-key purse switch, because no dollar figure bounds an included row.
- **`workstation` and `pc` after R1.** They become free-only (paid budget 0). That keeps their tripwire intent, but they lose what the old list reached (`plan`, `review`, `lane`→`plan`). Raising their budget is one `client-key limits`.
