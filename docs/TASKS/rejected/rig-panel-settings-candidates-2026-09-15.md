---
id: rig-panel-settings-candidates-2026-09-15
project: free-llm
source: owner-request
severity: info
depends_on: []
evidence:
  - "Survey only - no code, config, or live state was changed. Read `devtools-stacks/host-scripts/review-server`
    (SETTINGS_SCHEMA, settings_read/settings_write/settings_answer, rig_conf_get/rig_conf_write,
    messenger_apply), `devtools-stacks/litellm/config.yaml`, `devtools-stacks/litellm/providers.yaml`,
    `/etc/rig.conf`'s schema in `bootstrap.sh`'s `rig_conf_stanza()`, and `devtools-stacks/oh-telegram/bridge.py`'s
    module-level `os.environ.get(...)` constants."
  - "The panel's settings mechanism (established by rig-panel-07/rig-panel-35) already has four `where`
    destinations: `browser` (localStorage, per-browser, no server round trip), `host` (this panel's own
    settings.json), `bridge` (the messenger's own state - either its `.env`, requiring the container to be
    recreated, or a data-volume file the bridge mtime-caches and re-reads with nothing restarted, the
    pattern rig-panel-35 built for `allowed_users`), and `gateway` (an encrypted relay, provider keys only)."
  - "rig-panel-35 already closed the two examples the task brief named as illustrative
    (`DEFAULT_LANG` -> rig.conf `where: rig`, and who-may-act -> bridge `where: bridge` with a
    mtime-cached file) - both live in main today, so they are precedent, not open candidates."
  - "A `feature/starting-instruction-setting` branch exists (no commits yet vs. main as of this survey) -
    another agent's parallel work on a free-text room-dispatch instruction. Not duplicated here; noted as
    the precedent to match: a `where: host` or `where: rig` free-text field read by `dispatch_task()`,
    the same shape `default_lang` already uses."
  - "providers.yaml carries repeated `# Pin written by model-repair on 2026-09-1x` comments and is the
    direct output of `model-plan`/`model-repair`/`model-guard`'s own scheduled passes - confirming a panel
    edit to most of this file would be silently overwritten by the next re-plan."
  - "config.yaml's `router_settings` (`cooldown_time: 60`, `allowed_fails_policy`, `retry_policy`) is not
    just structural but load-bearing against other code's own arithmetic: `rpm_gate.py`'s
    `RPM_WAIT_MAX = 30s` comment derives from `cooldown_time: 60` by name, so the two drift apart the
    moment one changes without the other."
acceptance: "the owner has read this list and picked which candidates (if any) become their own
  rig-panel-* build tasks; this document itself adds no code and needs none merged to be useful."
generated_by: research-audit
proposed_on: 2026-09-15
---

# Panel-settings candidates: what still needs a file edit and an SSH session

A survey of this rig's settings, sorted into what is a plausible panel setting and what should stay a
file. Nothing here was changed - config, code and live services are all untouched.

## How the panel already does this (the pattern to match)

`devtools-stacks/host-scripts/review-server`'s `SETTINGS_SCHEMA` is one list; the settings page has no
knowledge of any particular field and renders every entry the same way. Each entry has a `kind`
(`text | secret | number | choice | switch`) and a `where`:

- **`browser`** - localStorage only, per-browser, no server round trip (`theme`, `density`, `refresh`).
- **`host`** - this panel's own `state/settings.json`, read by whatever on this host reads it
  (`filter`, the three `notify_*` switches).
- **`rig`** - `/etc/rig.conf`, through `rig_conf_get`/`rig_conf_write` (currently only `default_lang` ->
  `DEFAULT_LANG`). Byte-exact rewrite, refuses if any existing key would be dropped, keeps a `.bak-panel`.
- **`bridge`** - the messenger's own state: either its `.env` via `env_set` (requires the container to be
  recreated to take effect - true today of `token`/`chat`), or a data-volume file the bridge itself
  mtime-caches and re-reads with nothing restarted (`allowed_users`, rig-panel-35's own addition).
- **`gateway`** - the encrypted provider-key relay. Not a plain write path and out of scope for anything
  below.

The two examples the task brief itself named as the shape of a good candidate - `DEFAULT_LANG` and
who-may-act - are **already built** (`rig-panel-35`, merged). They are cited below only as precedent.

A `feature/starting-instruction-setting` branch exists for a free-text room-dispatch instruction
(no commits yet as of this survey). Do not duplicate that; it is the same `where: host`/`where: rig`
shape as `default_lang`, read once at `dispatch_task()` time.

## Ranked candidates

### 1. `MAX_ACTIVE_TASKS` (bridge.py:1393) - strongest candidate

- **Today:** `int(os.environ.get("MAX_ACTIVE_TASKS", "2"))`, set on the `oh-telegram` container's compose
  environment. Changing it means editing the compose file's environment and recreating the container
  (an ordinary `restart` keeps the same env).
- **Kind of value:** a real operational knob - how many rooms may be active at once - not an
  infrastructure fact. Already named this session (`rig-model-63`) as exactly this: "set on the bridge
  container's env, not reachable from the panel."
- **Live-effect mechanism needed:** module-level constant read once at process start. To be
  panel-editable with no restart, it needs the same treatment `allowed_users` got in rig-panel-35: move
  the read into a small file (`data/*.json`) the panel writes and the bridge mtime-caches, replacing the
  `os.environ.get` read at the one call site that checks it before accepting a new room.
- **Caution carried over from rig-model-63:** that task is explicit that raising this cap should wait
  until the rpm pre-call gate is proven under real concurrent load - the gate exists and is "inert"
  (not yet measured at N > 2). Exposing the *setting* does not mean defaulting it higher; ship it at the
  same default (2) and let the owner raise it once rig-model-63's acceptance line is met.
- **Priority:** high. Named twice this session already, mechanism is a near copy of existing precedent.

### 2. Bridge switches that already match the `switch`/`choice` kinds verbatim

Three bridge.py constants that are simple booleans or small enums, each already exactly the shape
`notify_models`/`notify_holds`/`notify_rooms` use today:

- **`AUTO_CLOSE_TOPIC`** (bridge.py:3597, default `off`) - whether a finished conversation's Telegram
  topic auto-closes. Pure behavior preference, zero risk of breaking anything load-bearing.
- **`RICH_TABLES`** (bridge.py:582, default `on`) - whether the bridge renders rich tables in messages
  vs. plain text. Display preference.
- **`TOOL_EVENTS` / `TOOL_MODE`** (bridge.py:2258, `summary | all | off`) - how verbose tool-call chatter
  is in a room. Maps onto `kind: choice` directly.

All three are module-level constants (read once at process start), same live-effect gap as #1 but lower
stakes each - a wrong value just makes messages louder or quieter, nothing structural. **Priority:
medium-high** - cheap to build once the `bridge` mtime-cache-file pattern exists for one of them (share
the mechanism, don't build it three times).

### 3. Nudge/patience tuning: `STUCK_QUIET`, `STUCK_WINDOW`, `NUDGE_LIMIT`, `ASK_DEFAULT_WAIT`

- **Today:** four separate `os.environ.get` constants (bridge.py:4143, 4163, 4335, 6201) governing how
  long the bridge waits on a quiet/stuck room before nudging it, how many nudges it sends, and how many
  minutes an unanswered "ask" waits before taking the default branch.
- **Kind of value:** genuine behavior preference - "how patient is this bridge with a stalled
  conversation" - not a fact about the machine.
- **Mechanism:** same as #1/#2 (module constants, needs a file + mtime cache, or accept "changes take
  effect on next container start" as an honest, documented limitation rather than building the cache).
- **Priority:** medium. Four related knobs, best bundled into one panel section ("how long to wait")
  rather than four independent fields; changed rarely, but currently only changeable by editing the
  compose file for a container most operators don't otherwise touch.

### 4. `BUDGET_WARN_AT` (bridge.py:6381, default `0.8`)

- **Today:** the fraction of a budget cap at which the bridge starts warning. Env-only.
- **Kind of value:** preference (how early to be warned), matches `kind: number` with `min`/`max`
  0.0-1.0 (or 0-100 if rendered as a percent).
- **Priority:** medium - plausible to want louder/quieter warnings, low risk if misconfigured (worst case
  is a warning that fires too early or too late, not a crash).

### 5. `HISTORY_MESSAGES` / `SYNC_HISTORY_MESSAGES` (bridge.py:111, 113)

- **Today:** env-only, default 12. How much chat history a room loads/syncs.
- **Kind of value:** preference with a real cost/context tradeoff (more history = more tokens per turn).
- **Priority:** medium-low - useful but more likely to be set once at install time than tweaked
  routinely, and getting it wrong has a cost consequence a person should understand first (a plain hint
  string next to the field, same as `refresh`'s "0 = do not refresh," would cover this).

### 6. `SHOTS_PER_TASK` (bridge.py:3708, default 20)

- **Today:** env-only cap on Playwright screenshots per task.
- **Kind of value:** an operational/cost knob (screenshot storage and time), not an infra fact.
- **Priority:** low-medium - real but narrow (only matters for tasks that drive the browser), unlikely to
  be a frequent edit.

### 7. `DISPLAY_TZ` / `DISPLAY_OFFSET_HOURS` (bridge.py:2417-2418, default `Europe/Kyiv` / `3`)

- **Today:** env-only, timestamp display in bridge messages.
- **Kind of value:** genuinely a per-operator preference, same shape as `default_lang` (not a machine
  fact - it's whichever timezone the person reading the chat is in).
- **Priority:** low - almost certainly set once at install and never touched again; still, cheap to add
  alongside `default_lang` if that section is being extended anyway (same `where: rig` or `where: host`
  section, "Appearance"-adjacent).

## Ruled out, and why

- **`providers.yaml` almost entirely** - `enabled`, `paid_tiers`, `tiers`, `deny` blocks, `model_tpm` /
  `provider_tpm` / `model_rpm` / `provider_rpm` caps, `opencode_purse`, `pin_head`. Confirmed by the
  file's own comments (`# Pin written by model-repair on 2026-09-14: the tier answered neither before nor
  after a re-plan`) that this is the direct, scheduled output of `model-plan` / `model-repair` /
  `model-guard`. A panel edit here is strictly worse than the current file edit: the next scheduled pass
  overwrites it silently, so the operator would believe a setting is in effect when it has already been
  reverted. This is exactly the trap the task brief warned against.
- **`config.yaml`'s `model_list`** (every deployment's `timeout`, `rpm`, `tpm`, `num_retries`,
  `api_key`) - same reasoning: machine-generated per-deployment routing data, one entry per model, not a
  small set of named preferences.
- **`config.yaml`'s `router_settings`** (`fallbacks`, `cooldown_time`, `allowed_fails_policy`,
  `retry_policy`, `context_window_fallbacks`) - structural and load-bearing against other code's own
  constants: `rpm_gate.py` derives its own wait ceiling from `cooldown_time: 60` by name in a comment.
  Changing one without the other silently desynchronizes the rpm gate rig-model-91 just finished closing
  a race in. Not a panel setting; a routing-engine parameter that needs the same care a code change would
  get.
- **`config.yaml`'s `general_settings`** (`maximum_spend_logs_retention_period`,
  `health_check_interval`, `background_health_checks`) - marginal candidates in principle (retention
  days, health-check cadence are arguably preferences) but litellm only reads `config.yaml` at startup,
  so a panel edit here would need a full gateway restart regardless of mechanism, and in practice these
  are set once and never revisited. Not worth the plumbing.
- **`/etc/rig.conf` keys other than `default_lang`** (`PROJECTS_ROOT`, `KIT_DIR`, `LITELLM_URL`,
  `WORKSPACE_ROOT`, `APP_HOST_PROJECTS_ROOT`, `SK_MCP_URL`, `WEBSEARCH_MCP_URL`, `APPHOST`,
  `DEV_DOMAIN`, `DEMO_DOMAIN`) - every one of these is a fact about this specific machine or network (an
  address, a mount path, a domain suffix), not a behavior choice. `bootstrap.sh`'s own comments make this
  explicit for each ("there is nothing on this host to compute it from," "the only address here that
  names a machine other than this one"). `CANVAS_LANES` is borderline (it looks like a policy list) but
  its own comment says it is deliberately the core's *published* list so both halves of the split repo
  agree by construction - editing it from one side without the other is exactly what it exists to
  prevent.
- **Secrets and credentials** (`TG_BOT_TOKEN`, provider API keys, `LITELLM_MASTER_KEY`) - these already
  have a dedicated, more careful path: the encrypted provider-key relay (`gateway` where) for provider
  keys, and the existing `secret`-kind field (never echoed back, served as `present` + length) for the
  bot token. Nothing here proposes loosening either.
- **Internal timing/rendering tuning in bridge.py** (`STREAM_EDIT_SECONDS`, `STREAM_STALE_SECONDS`,
  `THINK_EDIT_SECONDS`, `TOOL_EDIT_SECONDS`, `BATCH_WINDOW`, `BATCH_HINT_AT`, `INJECT_COOLDOWN`,
  `ECHO_WINDOW`, `EVENT_WINDOW`, `EVENT_PAGES`, `TOMBSTONE_TTL`, the `POLL_*` family) - these calibrate
  how the live-editing/streaming UI behaves against Telegram's own edit-rate limits and the bridge's
  internal polling loop. They read as developer tuning knobs rather than operator preferences: a value
  chosen without understanding the render loop risks visibly breaking message streaming, which is a
  worse failure mode than "had to edit a file."
- **`TG_PER_MIN`** (bridge.py:472, default 18) - a safety cap tied to Telegram's own API rate limit.
  Exposing it invites the operator to raise it past what Telegram tolerates and get the bot temporarily
  rate-limited or flagged; better left as a file-level safety constant.
- **`NATIVE_WORKTREE`** (bridge.py:1552) - an internal feature flag for how the bridge manages git
  worktrees, not a behavior preference a person reasons about from the panel; flipping it changes
  mechanics the panel's own audience isn't expected to understand.
- **`HEAVY_STEP_TOKENS`** (bridge.py:4565) and **`TRANSCRIBE_MODEL`** (bridge.py:5796) - the former is a
  cost-shaping threshold in the same family as `router_settings` (coupled to other calibrated math
  elsewhere), the latter is a model routing choice that belongs with the gateway's own model config, not
  the bridge's settings tab, if it becomes a setting at all.

## Summary for the owner

12 candidates surveyed and ranked; the strongest three are **`MAX_ACTIVE_TASKS`** (already named twice
this session, direct precedent in rig-panel-63/35's own mechanism), the **three switch/choice bridge
toggles** (`AUTO_CLOSE_TOPIC`, `RICH_TABLES`, `TOOL_EVENTS` - trivial to add once one `bridge`
mtime-cache file exists, since they can share it), and the **nudge/patience bundle**
(`STUCK_QUIET`/`STUCK_WINDOW`/`NUDGE_LIMIT`/`ASK_DEFAULT_WAIT`) as one panel section.

Ruled out in bulk: essentially all of `providers.yaml` and `config.yaml`'s `model_list`/`router_settings`
(machine-managed or load-bearing against other code's own constants - a panel edit here is worse than a
file edit, not better), every `/etc/rig.conf` key except the already-shipped `default_lang` (facts about
the machine, not behavior choices), all secrets (already have their own dedicated path), and bridge.py's
internal timing/streaming-render constants (developer tuning, not operator preference).

## Closed 2026-10-13 (triage): obsolete

Reason: survey; registry built (common/settings.py, 22 keys). Open knobs live in s04-s09
