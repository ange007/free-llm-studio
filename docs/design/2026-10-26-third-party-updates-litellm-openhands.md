# Third-party updates: LiteLLM and OpenHands (agent-canvas) in the rig's one update flow (design, rev. 1, 2026-10-26)

Status: DESIGN ONLY. No code changed, nothing changed on a host.

**Extends.** `docs/design/2026-10-25-self-update-from-release-tags.md` (rev. 2 + the owner's answers in its section 13), called
"SU" below. This design reuses SU's updater, lock, record, card, quiesce, backup, verify, soak and rollback. It adds two
component steps and their checks.

**Related task.** `docs/TASKS/proposed/rig-host-2026-09-24-a-rollback-from-pypi-drops-the-local-litellm-fixes.md`. Section 6
makes it moot: once no local fix is left, a rollback has nothing to put back.

*Measured* means read on the hosts or in the code on 2026-10-26, read-only. That covers `rig-update status --json --no-refresh`,
`rig-update litellm --dry-run --post-install …`, `rig-update canvas --dry-run`, `pct exec 104|109` reads, the registry and the
upstream sources fetched from serv1. *Estimate* means the step that names it measures it.

## 0. What exists (measured)

### 0.1 LiteLLM (LXC 104)

| fact | value |
|---|---|
| installed | **1.99.0** (released 2026-09-01), a uv tool env at `/root/.local/share/uv/tools/litellm`, python 3.12 |
| uv receipt | `litellm[proxy]==1.99.0`, `prisma` (**unpinned**, resolves to 0.15.0), `google-cloud-aiplatform` |
| latest | **1.106.4** (2026-10-25); 50 final releases behind |
| upstream cadence | 38 final releases in 30 days, 52 in 60, 69 in 90. **Several minor lines are released in parallel**: on 2026-10-25 alone, 1.103.9, 1.104.7, 1.105.5 and 1.106.4 |
| extras | `litellm_proxy_extras` 0.4.89, 157 migrations |
| database | Postgres on 104, 946 MB, 80 tables, **no `_prisma_migrations` ledger** |
| drift | Live schema vs 1.99.0's `schema.prisma`: missing `LiteLLM_ProxyWorkerHeartbeat` and `LiteLLM_DailyGuardrailUsageUnits`; missing ShadowEval columns `shadow_cost`, `group_id`, `max_budget`, `stopped_by` and two indexes. The journal of the last 24 h names none of them: the features are unused |
| local patches | 2 files differ from their wheel's RECORD: `litellm/proxy/db/prisma_client.py` and `litellm/types/router.py` |
| upstream state of both bugs | **Both still in 1.106.4 and on main.** `prisma_client._Prisma__engine = engine`: 1.106.4:259, main:336. `RouterRateLimitError(Basic)` still set no `.message`. #39114 (issue) and #39117 (the one-line fix) are open, not merged. LiteLLM's `pyproject.toml` allows `prisma>=0.11.0,<1.0` and pins `prisma==0.11.0` in its own group (line 252) |
| the prisma fix at work | 0 `_Prisma__engine` lines in the last 7 days of the journal |
| unit | `litellm --config /etc/litellm/config.running.yaml`. The unit's PATH has no `prisma`, so the proxy never migrates on boot |

**What the core puts on top** (`core/litellm`, pinned at core `5f9363c9`):
- **12 callbacks** in `litellm_settings.callbacks`: room_gate, lead_gate, last_chance_gate, strip_thinking, lane_wait,
  cooldown_bound, local_window, stream_deadline, chain_deadline, quota_gate, room_sticky, session_header. All are `CustomLogger`
  subclasses (17 files use the hook API).
- **Monkey patches of LiteLLM internals.** These are local patches in another form: nothing re-applies them, and nothing says
  when they stop matching.
  - `Router.acompletion` (lane_wait, room_sticky);
  - `Router.make_call`, `_get_timeout`, `_time_to_sleep_before_retry` and `async_function_with_fallbacks_common_utils` (chain_deadline);
  - `OpenAIChatCompletion._get_openai_client` (chain_deadline);
  - `CustomStreamWrapper.__anext__` (stream_deadline);
  - `router_utils.cooldown_cache` (cooldown_bound);
  - `live_timeout.keep_ids_stable(Router)`.

  Several of them fail open, logging "could not …" and continuing. Only five modules log a "loaded" line.
- **Config keys we use:**
  - `litellm_settings`: `callbacks`, `drop_params`, `modify_params`;
  - `general_settings`: `background_health_checks`, `health_check_interval`, `master_key`, `maximum_spend_logs_retention_period`,
    `scheduled_job_stagger`;
  - `router_settings`, 13 keys: `allowed_fails`, `allowed_fails_policy`, `content_policy_fallbacks`, `context_window_fallbacks`,
    `cooldown_time`, `enable_health_check_routing`, `enable_pre_call_checks`, `fallbacks`, `health_check_staleness_threshold`,
    `model_group_alias`, `num_retries`, `retry_policy`, `routing_strategy`;
  - `litellm_params`, 15 keys, including `think`, `num_ctx`, `extra_headers`, `weight`, `rpm`, `tpm`, `timeout`;
  - `model_info`: our own fields (`adapt`, `chain_budget`, `hand_lane`, `price_class`, …) beside `id`, `mode` and
    `max_input_tokens`;
  - 127 deployments.
- **A fresh core install reproduces today's problems.** `core/install.sh:160` runs `uv tool install "litellm[proxy]" --with prisma`
  **unpinned**, and `:207` runs `prisma db push --accept-data-loss`. So every new core user gets three things:
  - whatever LiteLLM is newest that day, never run with the core's hooks;
  - prisma 0.15, so the `_Prisma__engine` crash returns;
  - a database with no ledger.

### 0.2 OpenHands (CT 109)

| fact | value |
|---|---|
| running | `ghcr.io/openhands/agent-canvas@sha256:37575e4e…` = **1.21.0**, revision `fc6d890`, built 2026-09-22 (agent-server/sdk/tools 1.49.3). Started 2026-10-25 22:57 |
| latest | **1.33.0** = `sha256:49e2517e…`, revision `b968abe`, 2026-10-23 |
| upstream cadence | 14 GitHub releases of OpenHands/OpenHands from 2026-09-23 to 2026-10-23 (about 3 a week), with no prereleases among them |
| registry tags | `1.33.0` (no `v`) **and** `sha-b968abe` both resolve to `sha256:49e2517e…`. That is also `:latest`, and the commit of release `v1.33.0` is `b968abe…`. `sha-fc6d890` resolves to the running digest. **The compose comment "the registry publishes no semver tags" is out of date** |
| state | `/root/.openhands-canvas` is 4.1 GB: `bash_events` 3.5 GB; `conversations` 602 MB (174 conversations); config under 1 MB (`settings.json` 152 KB, `profiles` 204 KB, `agent-profiles` 104 KB, `agents` 180 KB, `secrets.json`, `workspaces.json`) |
| shims | `canvas-workspace/rig-tools/canvas_ui_tool.py` patches **10 SDK internals**. All 10 `[rig] … patched` lines are in the running container's log. Every one fails open ("continuing unpatched") |
| client tools | `ask_user_v2`, `submit_task_outcome_v2`, the review tool and `NEED_TOOLS_SPEC` (`rigcore/dispatch.py:752-762`), registered globally by name (OPERATOR "Client tools are versioned by name") |
| hooks | `canvas-workspace/hooks.json` (`pre_tool_use` hooks-dispatch, `post_tool_use` record-dirt). `oh-hooks-apply` writes it into every project's `.openhands/hooks.json` and into every sub-agent definition |
| API the rig calls | About 30 files: `/api/conversations` (create, `search`, `count`, `{id}`, `/run`, `/interrupt`, `/events`, `/events/search`, `/events/count`, `/condense`, `/agent_final_response`), `/api/profiles` (`/validate`, `/activate`), `/api/agent-profiles`, `/api/settings`, `/api/settings/mcp/{name}`, `/api/skills`, `/api/bash/execute_bash_command` and `/api/git/{changes,commits}`, plus the `OH_WEBHOOKS` push to the bridge and the env `OH_CONVERSATION_WORKTREE_ROOT`, `OH_MAX_CONCURRENT_RUNS` and `OH_EXTRA_PYTHON_PATH` |
| disk | 24 GB free on `/`. Leftover images: `agent-canvas:main` 5.31 GB, the previous pin `64d73ec6` 5.43 GB, `agent-server:1.36.0-python` 5.69 GB |
| the pin's writers | Live compose and repo compose name the same digest; the files differ in 2 comment lines (rename leftovers). rig-ship refuses the compose file. `rig-update canvas` edits the live one and says "copy the new line into devtools-stacks/…": **two copies of the pin, with no single writer** |

**The legacy OpenHands server is retired, not merely legacy.**
- On 109, `openhands-serve.service` is `disabled` and `inactive`. No container runs it, `/root/.openhands` is gone, and nothing
  listens on :3000.
- Leftovers:
  - the unit file on 109 (2026-08-22);
  - `devtools-stacks/systemd/openhands-serve.service`;
  - `LEGACY_OH_PORT` in `rig-stack-env`;
  - the legacy half of `canvas-verify`, which compares against `:3000`;
  - `devtools-stacks/openhands/skills`, which `oh-provision` step 4 still copies and then overwrites.

### 0.3 rig-update (serv1)

- Installed md5 == repo md5 (`f69b8c16`).
- `/usr/local/lib/rig-update/litellm-local-fixes` differs from `core/litellm/litellm-local-fixes` in the docstring only (2 hunks,
  the core publication scrub).
- `history.tsv` has **no live LiteLLM or canvas run, ever**: the only litellm row is throwaway CT 190. `/var/backups/rig-update`
  exists on neither 104 nor 109.
- The litellm and canvas paths gate on `wait_idle` (wait up to 30 min for zero running rooms, else refuse). SU section 13
  replaced that rule for the rig's own updates.
- **`status` never reports LiteLLM or the canvas as behind.** Its finding needs the *latest* release to be at least
  `STALE_DAYS` (14) old. With daily releases the latest one never is: today's `findings` list only playwright-mcp and 104's
  security updates.
- At the time of measuring, 2 rooms were running and 2 gateway requests were in flight.

## 1. What changes upstream, and how often

| component | unit of change | cadence (measured) | what a change can touch |
|---|---|---|---|
| LiteLLM | a PyPI final release; several minor lines get patch releases the same day | ~1.3 a day | proxy code under our 12 callbacks and the monkey patches; the router semantics chain_deadline relies on; config parsing; **Prisma migrations** in `litellm_proxy_extras`; the `prisma` dependency range |
| prisma-client-py | a PyPI release, pulled in unpinned | rare | the generated client's internals: the cause of local fix 1 |
| agent-canvas image | a GitHub release `vX.Y.Z` of OpenHands/OpenHands -> image tag `X.Y.Z` = `sha-<rev7>` | ~3 a week, MINOR almost every time | agent-server API routes and payloads; the SDK internals our 10 shims patch; built-in tool names; the formats of persisted settings, profiles and conversations; hook loading; env names; the UI |

What follows from the numbers:
- **Nobody can track every release.** The design must pick a few settled ones (section 2) and make each pick cheap to prove
  (section 3).
- A canvas MINOR is not a contract promise. Every pick is checked as if it were MAJOR.

## 2. Detecting updates

**One watcher, on serv1.**
- `rig-update status` grows a `third-party` block and writes it into SU's channel: `updates.json` -> the panel, SU section 7.
- It runs on the existing `rig-update-status.timer`. Following SU finding 10, the timer gets `OnActiveSec=` and
  `OnUnitActiveSec=`.

**Sources, cross-checked. A disagreement refuses the candidate**, like a moved tag in SU section 1.

| component | candidate list | identity check |
|---|---|---|
| LiteLLM | `https://pypi.org/pypi/litellm/json`, final and not yanked (exists: `pypi()`) | the release's wheel hashes from PyPI are recorded. `uv` installs with them, and `patched()` re-checks every file against the wheel RECORD after the install |
| canvas | GitHub releases of OpenHands/OpenHands, not draft or prerelease (exists: `github_releases()`) | three must agree: release tag `vX.Y.Z` -> its commit `C`; ghcr `sha-<C[:7]>` -> digest `D1`; ghcr `X.Y.Z` -> digest `D2`; the `org.opencontainers.image.revision` label of `D1` == `C`; `D1 == D2`. **Never `:latest`**: that is how the image replaced itself three times (rig-canvas-27) |

**Which release becomes a candidate (the settle rule).**
- A release is **settled** once it has been out for `updates.third_party.settle_days`, default 7.
- For LiteLLM the candidate is the **newest patch of the newest minor line that has a settled release**. Patch releases on older
  lines are hotfixes, and they arrive inside that window.
- For the canvas it is the newest settled release.

**Security.** `https://pypi.org/pypi/litellm/<installed>/json` carries a `vulnerabilities` list. An advisory against the
*installed* version:
- skips the settle rule for the newest patch that fixes it;
- marks the card line "security", which rings once.

The canvas has no equivalent feed. Its GitHub release notes are linked, never parsed.

**The status bug (section 0.3) is fixed here.** A finding is "the installed version is more than `stale_days` older than a settled
candidate", not "the latest is 14 days old".

**What the watcher does not do.**
- It never installs.
- On the operator's rig it offers the candidate as a **pin bump** (section 4) and can start the staging run (section 3).
- On a user's rig it shows nothing beyond the releases the user gets (Q8).

**Offline.**
- Detection needs the network.
- An install never fetches inside the window:
  - LiteLLM: `c_stage` warms uv's cache on 104 with the exact pinned set;
  - canvas: `docker pull <repo>@<digest>` happens in preflight.

  Both are verified by hash or digest before quiesce, so an outage after preflight cannot half-install.
- A wheelhouse and registry mirror on VM 105 is deferred (section 10).

## 3. Compatibility checks before install

**Rule.** The owner is **never** asked to judge compatibility. Every check below is automatic and gives a verdict:
- **green**: may ship;
- **refused**: the operator adapts our code, or skips the release;
- **needs-ack**: a fact with a data cost the owner should see on the card, such as a destructive migration.

**Two layers.** The static layer runs on every candidate. The staging layer runs once per pin bump, on the operator's rig. User
rigs never stage: they get pins that already passed here and were installed here first. That is SU's dogfood path, SU section 1.

### 3.1 LiteLLM

| # | check | how | layer | verdict |
|---|---|---|---|---|
| L1 | Resolves | `c_stage` (exists): `uv tool install` of the full pinned set (`litellm[proxy]==V`, `prisma==P`, `google-cloud-aiplatform==G`, python) into a scratch dir | static, on 104, no downtime | refused if it does not resolve |
| L2 | Migrations | `c_stage` lists `will_apply` (exists). **New:** each `migration.sql` is classified with the existing `_objects()` parser. **Additive** = CREATE TABLE / ADD COLUMN that is nullable or has a default / CREATE INDEX. **Destructive** = DROP, SET NOT NULL, ALTER TYPE, RENAME | static | destructive -> needs-ack; it decides the rollback mode (section 5.3) |
| L3 | Local fixes | `litellm-local-fixes --check --tool-dir <stage>`: rc 0 nothing to do or upstream fixed; 1 applies cleanly; 2 refuses | static | rc 2 -> refused until the fix is updated. After section 6 lands, L3 is the RECORD-hash guard only: no file may differ |
| L4 | Config keys | Generated inventory `core/litellm/litellm-surface.json`. It lists the key names in section 0.1 and, for every LiteLLM symbol the core imports or patches (found by grepping `from litellm` and `<Class>.<attr> =` in `core/litellm`), its `inspect.signature`, recorded at the current pin. The check reruns the generator in the staged env (`<stage>/bin/python`) and diffs. Router keys are checked against `Router.__init__`'s parameters; `general_settings` and `litellm_settings` names against the staged proxy's source | static | a removed or renamed key, or a changed signature of a **patched** symbol -> refused; a changed signature of an imported-only symbol -> a staging item |
| L5 | Callbacks really load | Every core hook module prints one uniform line at import, `[rig-hook] <module> loaded; patches: a=applied b=inert`, and a fail-open becomes `b=FAILED <why>` instead of a free-form "could not". This is new code in the core, step t5 | staging + live verify | any `FAILED`, or a configured callback with no line -> refused (staging) or a verify failure (live) |
| L6 | Behaviour | Staging run (section 3.3): the core's own tests that were measured on 1.99.0 (`core/tests/session-header.py`, `flight-key.py`, `caller-from-proxy.py`, `strip-thinking-*`, `interactive-lane.py`, `fail-open.py`) against the staged LiteLLM; a fallback chain with mocked 429s (the chain names its hops: router_message); an engine `kill -9` with reconnect (prisma_write_engine); `rig-update`'s own verify (readiness, a key through Prisma, a completion) | staging | any failure -> refused |

### 3.2 OpenHands (canvas)

| # | check | how | layer | verdict |
|---|---|---|---|---|
| C1 | Identity | the digest triple (section 2) | static, serv1 | refused on disagreement |
| C2 | Shim targets | Start the candidate as a **second container on 109**: `agent-canvas-stage` on `127.0.0.1:8010`, with the rig-tools mount and a **copy** of the config set (section 7.3), no `/workspace`, no webhooks to the live bridge, `mem_limit 2g`. Then read its log: all 10 `[rig] … patched`, or a shim's explicit "upstream fixed, inert" line | staging | any "left unpatched" or "patch failed" -> refused. This is the check the 2026-09-22 ROLLBACK note did by hand |
| C3 | API contract | A new suite, `canvas-contract`, in rigcore's tests, runnable against any canvas URL. It exercises each route in section 0.2 with the payloads our code sends: create a conversation with **every client tool spec the rig sends** (`ASK_TOOL_SPEC`, `OUTCOME_TOOL_SPEC`, the review spec, `NEED_TOOLS_SPEC`, `extra_tools`) and a `hook_config`; read it back; events search and count; one short `run` on the gateway's cheapest lane; interrupt; condense; delete; profiles validate and activate (on the copy); agent-profiles; settings and mcp read; bash execute; git changes; a webhook batch to a stub receiver | staging | any non-2xx or shape change -> refused |
| C4 | Built-in tool names | The candidate's tool registry, from an "Available: [...]" error or its listing, vs every tool name our files reference: `etc-openhands/worker-tool-profiles.json`, `oh-subagents/*.md` `tools:`, the agent profiles | staging | a name we use that is gone -> refused |
| C5 | Format migration | Start the candidate on the copied config set and **diff the copy** before and after a start with no API writes. Also open 3 copied finished conversations (the smallest) | staging | a changed file -> needs-ack: rollback restores the config set (section 7.3); a conversation that will not open -> refused |
| C6 | Env names | `OH_*` names in our compose are present in the candidate's entrypoint and binary (`docker run --entrypoint` + `strings`) | static | missing -> refused |
| C7 | Re-assert our config | After start, `oh-apply-config` against the stage, run twice: the second run changes nothing | staging | not idempotent -> refused |

### 3.3 Where staging runs

- **LiteLLM: a throwaway CT built by the core's own installer.** This is the path proven on CT 190/191 (2026-09-23) and the one
  a fresh core user takes:
  - `core/install.sh --unattended --with-db` at the candidate pin;
  - a **schema-only** `pg_dump --no-owner` of 104;
  - mock deployments, no provider key;
  - 2 cores, 2 GB, onboot 0;
  - `rig-update --gateway-ct <throwaway>` runs the real upgrade and rollback paths;
  - destroyed afterwards.

  Why not a clone of 104: the clone would carry real provider keys, timers and rig-notify, and a staging proxy on 104 itself
  would write the live JSON stores through the core's hooks. serv1 had 9 GB available (measured), so one 2 GB throwaway at a time
  fits. Never run two (memory: serv1 overcommit).
- **Canvas: a second container on 109.** It is cheaper than a CT clone, and 109 cannot be snapshotted or cloned cleanly because
  of its bind mount `mp0`. It runs with no workspace and no webhooks, on a copy of the config set. The pull is ~5.3 GB against
  24 GB free, after the image gc in section 7.4.
- **The entry point:** `rig-update stage litellm|canvas <ref>`. It writes `/var/lib/rig-update/staged/<component>-<ref>.json`
  (checks, verdicts, the time spent) and removes the throwaway or container. `cut` reads that file (section 4.3).

## 4. One flow with the rig's own updater

### 4.1 Decision: the pins become entries in the release manifests

**Recommended.** The LiteLLM pin goes in the **core's** `release.toml`; the canvas pin goes in the **studio's**. The watcher only
*proposes* bumps. Owner question Q1.

```toml
# core release.toml (SU section 1 schema, new table)
[third_party.litellm]
version    = "1.106.4"
with       = ["prisma==0.11.0", "google-cloud-aiplatform==1.x.y"]   # every --with pinned (section 6, fix 1)
python     = "3.12"
migrations = { head = "<last migration name>", destructive = [] }   # from L2; non-empty needs `ack` at cut
staged     = "sha256 of /var/lib/rig-update/staged/litellm-1.106.4.json"

# studio release.toml
[third_party.agent_canvas]
image    = "ghcr.io/openhands/agent-canvas"
digest   = "sha256:49e2517eb14a133cb952e0575c24ec59db963ac096b404932f7a1bc9a12e666c"
version  = "1.33.0"
revision = "b968abef4779eb47f5843c975a60c7b4ccf49886"
staged   = "sha256 of /var/lib/rig-update/staged/canvas-1.33.0.json"
```

**Why the manifest, and not independent cards:**
1. **Compatibility belongs to our code, not to the upstream version.** The core runs 12 callbacks and 8 monkey patches on
   LiteLLM's internals, and the studio runs 10 SDK shims, 4 client tools and about 30 API call sites on the canvas. Only a pin
   proven *with the code it ships beside* can be verified. Independent cards would let the owner install a combination nobody
   ran: the new canvas under the old bridge, or the new LiteLLM under the old hooks.
2. **Fresh installs.** `core/install.sh` installs whatever LiteLLM is latest (section 0.1). A pin in the core release is the
   only way a new user gets the version the core was proven on. "Core is the product."
3. **One record, one parity, one rollback target.** serv1's `installed.json` (SU section 2) gains `components`. Parity and the
   card read one place.
4. **SU's dogfood rule carries over unchanged.** A pin bump is a candidate release, installed here through the updater first,
   then published.
5. **Studio pins the core (SU Q1), so the core's LiteLLM pin reaches a studio rig through the studio release.** That is one
   path, with no second channel.

**The cost, and how it is contained.**
- Upstream moves at ~1.3 releases a day, and a release per bump would be noise. The settle rule (section 2) gives a few
  candidates a month. The operator bumps when there is a reason: a security advisory, a fix we need, or a monthly refresh. A bump
  is a PATCH or MINOR studio/core release with its own CHANGELOG lines.
- **Emergency path (operator, console only):** `rig-update litellm <v>` / `rig-update canvas <ref>`, as they exist, behind the
  same hold and pause.
  - It records `components.<name>.drift = {from_pin, to, why}` in serv1's record.
  - The next release must carry a pin `>=` the drifted version, or its preflight refuses: "the release would downgrade LiteLLM
    1.106.4 -> 1.99.0". This is the third-party analogue of SU's operator commit, `describe` with `+N`.
- **Other digest-pinned stacks stay independent in v1:** playwright-mcp, traefik, searxng, and ollama on 110. None of them runs
  our code inside it (Q9).

### 4.2 The flow: SU section 5.2 with two component steps

```
check -> preflight -> quiesce -> backup -> install files -> COMPONENT STEPS -> post list -> verify + soak -> record
                                                              │                                 │
                     rollback order (any failure after the first write): undo post list -> COMPONENTS BACK (reverse) -> ship old tree -> verify -> record old
```

- **check** (SU step 1): the tag's `[third_party]` pins are read. For each pin that moves:
  - its staged record exists, is green, and its sha256 matches `staged`;
  - a canvas pin's digest triple is re-verified;
  - a pin below the record's version needs the release's explicit `downgrade = true`. LiteLLM refuses that outright, because
    migrations do not run backwards.
- **preflight** (SU step 2):
  - LiteLLM: `c_stage` with the pinned set warms uv's cache on 104, with no downtime;
  - canvas: `docker pull repo@digest` on 109;
  - free disk: 104 needs the stage plus 2x the dump (946 MB today); 109 needs the image plus 1 GB;
  - no failed migrations in the ledger;
  - the ledger exists (section 5.1). Until it does, a release that moves the LiteLLM pin refuses.
- **quiesce** (SU section 13 rule): the rig-wide hold is set first, through `rigcore.common.quiescehold` as `rig-layout quiesce`
  sets it. Live rooms are then paused at their next step boundary (`rig-layout pause_steps`: the panel's `stop`, journaled with
  `continue` as its undo) when the release:
  - moves the canvas pin, or writes anything that recreates or restarts agent-canvas (the section 7.1 table);
  - restarts CT 109;
  - **moves the LiteLLM pin, or restarts the proxy** (Q2, section 7.1).

  The gateway's in-flight requests get one drain, the existing `--drain`, after the pause. `wait_idle` stops being a gate in
  these paths.
- **backup:**
  - SU's `pre-update` restic snapshot;
  - the component backups that exist today: on 104, `pg_dump -Fc`, config, `.env`, `providers.yaml` and `cp -al` of the tool
    env; on 109, the compose file and the canvas state, narrowed in section 7.3.

  Their paths go into the record's `pre_update_snapshots`.
- **install files:** the release's rig-ship, unchanged.
- **component steps, after the files.** A release that bumps a pin and adapts our code to it must keep that code working on
  **both** pins: expand/contract, as SU's engine rule does. The new hooks are already live when the old LiteLLM is still running,
  and they stay live if LiteLLM rolls back. `cut` proves this (section 4.3). Then:
  - **litellm:** `c_install` -> `c_migrate` -> `c_restart` -> `c_verify`, with the L5 lines required (rig-update's existing
    agent commands, called by the updater, not by a person). `c_hold` / `c_release` keep litellm-reload out.
  - **canvas:** write the pin (section 7.4), `up -d`, verify (rig-update's existing `c_verify` + C2's shim lines + C7's
    `oh-apply-config` twice), then `canvas-lane-follow` once.
- **post list** (SU step 6), unchanged.
- **verify + soak** (SU steps 7-8). The soak's unit list gains:
  - `litellm.service`;
  - the engine watch (`litellm-engine-watch`: no `engine_process_death`);
  - the chain error rate from the spend log (no rise over the hour before);
  - the 10 canvas shim lines still present;
  - one room continued and taking a step.
- **record** (SU section 2): `components = {litellm: {version, with, ledger_head}, agent_canvas: {digest, version}}`. The guests'
  version files carry the same block. Then **unquiesce**: the hold is lifted, and exactly the paused rooms get `continue`.

**Rollback** (SU section 5.3), with one insertion: after "undo the post list", **put each moved component back, in reverse
order**:
- canvas: `c_restore` (compose back; the old image is still local, the section 7.4 gc keeps it) plus the config set restore
  (section 7.3);
- LiteLLM: `c_rollback` with the mode section 5.3 chooses.

Then the old tree is shipped, as SU describes. An `update_stuck` card names the component backups beside the restic ids.

### 4.3 Cut checks (extends SU section 1)

`cut --candidate` refuses when any of these holds:
- a moved `[third_party]` pin has no green staged record, or its `staged` hash does not match;
- the LiteLLM migrations are destructive and the release lacks `ack = "…"`;
- the two-version test (SU s4) lacks the **hooks leg**: the candidate core's hooks must load green (L5) on the throwaway at
  **both** the previous and the new LiteLLM pin, and the candidate studio's `canvas-contract` must pass against **both** canvas
  digests.
- **a client tool spec changed under the same name** (section 7.2).

### 4.4 The Updates card and the status block (SU section 7)

The status block shows `studio v0.4.0 · core v0.3.2 · LiteLLM 1.106.4 · canvas 1.33.0 (49e2517e)`, from the record, with
per-host agreement:
- LiteLLM: the RECORD check is clean and `ledger_head` matches;
- canvas: the running digest == the pin.

On the operator's rig a second line shows "upstream: LiteLLM 1.107.2 settled 2026-11-03 [security]; canvas 1.35.0 settled …".
That line is for the operator: it leads to a pin bump, never to an install button (Q8).

The `update_ready` card lists what the release moves:
- "LiteLLM 1.99.0 -> 1.106.4: 24 migrations, all additive; the proxy restarts";
- "canvas 1.21.0 -> 1.33.0: settings format changes; rollback restores settings";
- "live rooms pause for about N min".

N comes from the staged run's timings. The owner presses install, or the window takes it (SU section 7). There is nothing else
to decide.

## 5. The LiteLLM database

### 5.1 The ledger, established once (a one-time baseline)

**The code exists**: `c_baseline`.
1. Deploy all migrations into a shadow database.
2. `prisma migrate diff` that against the live schema.
3. Leave pending the migrations that build what live lacks.
4. Prove the rest rebuild live exactly.
5. `migrate resolve --applied` exactly that set.

It refuses on anything else. On a schema copy of 104 (2026-09-23) it resolved 152 of 157 and left 5 pending (the heartbeat,
guardrail-units and three shadow-eval migrations) in **1143 s**.

**Make it a step of its own, `rig-update litellm --baseline-only`.** A new flag over the same agent command. Today the baseline
runs only inside an upgrade.
- It needs **no restart and no room pause**. It writes only `_prisma_migrations`, plus a shadow database that is created and
  dropped.
- `pg_dump` first, into the same backup directory the upgrade uses.
- The live proxy never migrates (no `prisma` on its PATH), so it cannot race the baseline.
- **Undo:** `DROP TABLE _prisma_migrations`. The dump has no ledger either.
- **When:** a quiet hour. The shadow build is ~19 min of CPU and IO on 104 (*estimate* from the throwaway). The core's `model-*`
  timers should not be mid-probe; the step takes `litellm-reload`'s lock through `c_hold`, which stops reloads but not timers.
- **Proof first:** on a throwaway with a **fresh** schema-only dump of today's 104. It should again give 152 of 157 and the 5
  named pending. Only then on 104.

### 5.2 Schema drift

**One-time repair, at the installed version.**
- `rig-update litellm 1.99.0 --reinstall --post-install …` (exists). With the ledger in place it `migrate deploy`s exactly the 5
  pending migrations, restarts, and verifies.
- That gives live == 1.99.0's `schema.prisma` before any version moves. So the first real upgrade starts from a clean ledger and
  changes only one thing.
- It is the **first live exercise** of `rig-update litellm`, at the lowest stake: the same code, additive DDL.

**Standing rule.**
- After every component step and in every `status` run: `prisma migrate status` (no pending, no failed) and
  `migrate diff --from-schema-datasource … --to-schema-datamodel … --exit-code` == 0.
- `c_migrate` already computes `same_as_schema`. **Make a false value a verify failure**, not a log line.
- Drift found outside an update is a card (`update_drift`, silent), never auto-repaired.

**At the source.** `core/install.sh` switches from `prisma db push --accept-data-loss` to `prisma migrate deploy` with
`litellm_proxy_extras/migrations`, at the pinned version (step t4). A new rig then has a ledger from its first boot, and the
data-loss flag disappears from a path that can run on an existing database.

### 5.3 Rolling back a migrated database

**Today** `c_rollback` restores the whole dump (`dropdb` + `createdb` + `pg_restore`) whenever any migration was applied. That
loses every spend-log row written between the dump and the rollback, and the core's ratings, usage and budgets read those rows.
The window is install + verify + soak: about 15-25 min (*estimate*, measured in t2).

**Proposed, by the L2 classification (Q7):**

| migrations applied | rollback |
|---|---|
| none | code only (exists: `db_changed = bool(applied)`) |
| additive only | **code only; keep the new schema.** The old version's generated client names its own columns and tables; an extra table, or a nullable or defaulted column, is invisible to it. The ledger keeps the rows of the newer migrations; the record notes `ledger_ahead = [...]`, and the next upgrade finds them applied. **To prove in staging (t3)**: the old proxy boots and verifies on the newer schema, and `migrate status` on the old version does not fail on the unknown ledger rows. Until proven, additive is treated as destructive |
| destructive | dump restore, **plus carry the spend rows**: before the drop, `COPY` the `LiteLLM_SpendLogs` rows (and the daily-spend rows) with `startTime` after the dump stamp into the backup dir, restricted to the columns the old schema has; restore; `INSERT` them back. Count before and after goes into the rollback steps. The card says how many rows were carried |

`update_stuck` still names the dump and `rig-backup restore` as the last resort (SU section 5.3 step 8).

**SU's "cannot be rolled back" table changes one row.** "LiteLLM's Postgres schema — not in studio or core tags" becomes "a
core pin; its component step owns the dump, the classification and the carry". SU's "no migrations in v1" still holds for **our**
`migrations/`. LiteLLM's are the component's, made visible by L2 and acknowledged at cut when destructive.

## 6. Local patches: stop carrying them

| # | patch | still needed? (1.106.4 and main, read 2026-10-26) | fate | proof |
|---|---|---|---|---|
| 1 | `prisma_write_engine`: `PrismaWrapper._write_engine` writes `_Prisma__engine`, a slot prisma-client-py removed in 0.13; the gateway runs 0.15.0 because `--with prisma` is unpinned | yes; #39114 and #39117 open, not merged | **Becomes config. Pin `prisma==0.11.0`**, the version LiteLLM pins for itself (`pyproject.toml:252`) and tests. LiteLLM's own line is then correct, unpatched. The pin sits in the core release's `with` (section 4.1) and in `core/install.sh`. When #39117 merges and a pin carries it, the prisma pin may move | throwaway at the candidate LiteLLM with `prisma==0.11.0` and **no** local fix: the script's probe says `prisma_write_engine: True`; no `_Prisma__engine` line at boot; `kill -9` of the query engine -> reconnect with the same PID (the 2026-09-24 test); `prisma generate` and `migrate deploy` work with 0.11's CLI and engines on Debian 13 |
| 2 | `router_message`: `RouterRateLimitError(Basic)` have no `.message`, so `async_function_with_fallbacks_common_utils` cannot append "Received Model Group=… / Fallbacks=…" and the hop vanishes from the chain error | yes | **Moves into the core.** `chain_deadline._common_utils(self, e, …)` already wraps exactly that function (`chain_deadline.py:335`). Before calling the original: `if not hasattr(e, "message") and type(e).__name__ in ("RouterRateLimitErrorBasic", "RouterRateLimitError"): e.message = str(e)`. That is the same effect on the one reader, with no site-packages edit, declared as a patch in its L5 line. **Also file the upstream issue**: its text is ready in `docs/TASKS/done/rig-model-2026-09-23-two-local-litellm-fixes-block-the-next-upgrade.md` and was never filed (Q6) | a core test with a mocked Router: rpm 1 on two deployments, the third call's error names `ra` and its fallback `rb` (the 2026-09-23 reproduction), on the pinned LiteLLM, on the unpatched wheel |

**When both are proven:**
- `litellm-local-fixes` and its `--post-install` use are retired, and the 104 files return to their wheel hashes at the next
  install.
- `patched()` stays as a permanent guard: any file differing from its RECORD refuses an install.
- The rollback task loses its subject, because a PyPI reinstall then *is* the right state. It closes with a pointer here.
- Until the retirement ships, `--post-install` stays mandatory and the PyPI-rollback path keeps running it (done 2026-10-25).

**The monkey patches (section 0.1) are not "local patches" to retire.** They are the core's features. They stay governed by
L4/L5: a recorded signature per patched symbol, and a loud `FAILED` instead of a silent fail-open.

**Canvas shims**, for completeness (section 7):
- the two **cipher** shims (sub-agent profile cipher, model-info cipher) are upstream bugs -> upstream issues, and an
  "inert when fixed" self-test (already their design);
- the other eight are rig features (condenser lane, follow and fallback, condenser digest, goal judge bound, on-demand sections,
  room prompt, task_tracker status) -> they stay, and C2 checks them.

## 7. Canvas updates

### 7.1 What needs the room pause

| change | effect on the canvas | pause live rooms? |
|---|---|---|
| canvas pin (image) | the container is recreated; every connection drops; OpenHands settles running rooms as `paused` | **yes** |
| compose / stack `.env` (`OH_*`, mounts) | recreate | **yes** |
| `rig-tools/*.py` (shims) | `docker restart` (imported once at start) | **yes** |
| sub-agent definitions (`oh-subagents`, `agents/*.md`) | read at start: restart | **yes** (or deferred to the next pause) |
| `hooks.json`, skills, LLM and agent profiles via the API | read per conversation or applied live | no |
| LiteLLM pin, or a proxy restart | rooms see `Connection error` until readiness. Their SDK retries 5 times with waits of 8-64 s, about 3 min in all. The throwaway was ready in 18 s with mock rows; the live boot with 127 deployments and 12 callbacks is unmeasured. Incidents: 2026-09-05 (a 12-min outage killed two rooms) and 2026-09-28 (`LLMServiceUnavailableError` ended two rooms in `error`) | **yes, recommended (Q2)**. SU section 13 names only "the canvas or CT 109", which would leave rooms exposed to a slow boot |

`cut` derives the pause from the plan:
- a moved pin;
- a `[[post]]` recreate or restart of agent-canvas or litellm;
- a written file in a "restart" row of this table.

The derived value is recorded as the release's `pauses_rooms`, shown on the card.

### 7.2 Tool schemas

- **Ours (client tools).** A canvas update does not change them, but a new canvas may validate them differently. C3 registers
  every spec on the candidate.
  - The standing rule stays: a changed schema is a new name (OPERATOR, "Client tools are versioned by name").
  - **New cut check:** a hash of each `*_TOOL_SPEC` keyed by its name, against the previous tag. The same name with another hash
    -> refused. This catches the 422-on-every-new-conversation failure before a ship, not after.
- **Upstream built-in tools** (terminal, file_editor, task_tracker, …). A rename or removal breaks our profiles (C4 refuses
  that). It also breaks **paused rooms**: a room paused for the update and continued on the new version replays its tool list.
  If a tool it used is gone, it ends with "Tool 'X' not found" (OPERATOR, "Room-state checks include the rooms' own errors"). So
  when C4 finds a removed built-in tool, the release's card says so, and the update installs only once no live room uses that
  tool. Read each room's events for the tool name; the hold stops new rooms, and the owner chooses.

### 7.3 The canvas's settings, profiles and their migrations

**Backup.** Narrowed and made complete:
- the compose file;
- the stack `.env`;
- the **config set**: `settings.json`, `secrets.json`, `workspaces.json`, `profiles/`, `agent-profiles/`, `agents/`, `skills/`,
  `hooks/`, `automation/`. Under 2 MB in all;
- separately, `agent-canvas/conversations` (602 MB).

`bash_events` (3.5 GB) and `cache` stay excluded, as today.

**Rollback** restores the compose file, the `.env` and **the config set, always**: an old canvas may not read a newer format
(C5). Config edits made during the soak are lost, and the soak is short.

**Conversations are not restored**, because rooms ran in the meantime. The rollback's verify opens every conversation touched
since the install (GET `/api/conversations/{id}`). Any the old version cannot load goes on the card. Compare the open task
`rig-canvas-2026-10-06-a-conversation-the-canvas-cannot-load-cannot-be-deleted`.

**Our own settings after any canvas start.**
- `oh-apply-config`, which runs canvas-llm-profiles, canvas-agent-profiles, canvas-mcp-servers, canvas-worker-profiles and
  oh-hooks-apply, re-asserts what a new version may have reset.
- A second run must change nothing (C7, and again in the live verify).
- This is the "settings migration" the rig owns. The canvas's own format migrations happen on its own start, and C5 makes them
  visible beforehand.

### 7.4 The pin's one writer, and disk

- **The compose file stops naming the digest.** It becomes `image: ${AGENT_CANVAS_IMAGE}`.
  - The component step writes `AGENT_CANVAS_IMAGE=<repo>@<digest>` into the stack `.env` from the release's
    `[third_party.agent_canvas]`, through `rig-stack-env`'s declared keys.
  - The compose file is then static: rig-ship's refusal of it stays true, and no hand copy back into the repo is needed.
  - `rig-update canvas`'s "copy the new line into devtools-stacks/…" goes away. The emergency path writes the same `.env` key and
    records drift (section 4.1).
  - The compose comment about "no semver tags" is corrected.
- **Image gc after a successful soak:** keep the current and the previous pin (the rollback needs the old image locally) and
  remove other `agent-canvas`/`agent-server` images. Today that frees ~16 GB. Done by the component step, never `docker image prune`
  on a timer (the ROLLBACK note: a prune once left no old image to roll back to).

### 7.5 The legacy server

- It is retired (section 0.2). Its leftovers become one `rig-retired.conf` row plus a repo cleanup (t11):
  - the unit file on 109, and in `devtools-stacks/systemd/`;
  - `LEGACY_OH_PORT`;
  - `canvas-verify`'s legacy half;
  - `devtools-stacks/openhands/skills` and `oh-subagents`, and `oh-provision` step 4's legacy copy.
- No update path considers it.

## 8. Implementation steps

Proof budget (OPERATOR, "Proof budget per step"): a cheap proof per step; heavy live proofs only in t2, t8 and t10. Each step
can ship on its own.

| step | what | files | cheapest convincing proof | needs |
|---|---|---|---|---|
| t0 | Detection: the settle rule, the canvas digest triple, PyPI `vulnerabilities`, the corrected status finding, a `third_party` block in `updates.json` | `host-scripts/rig-update` (status), tests | fixtures: PyPI JSON with four parallel minor lines picks the right patch; a ghcr triple that disagrees is refused; the 1.99.0/1.106.4 case now yields a finding. Then one read-only `rig-update status --json` on serv1 | — |
| t1 | `--baseline-only` + the ledger established on 104 | `rig-update` (flag), no new agent code | **throwaway** with a fresh schema-only dump of 104: 152/157, the 5 named pending, diff empty. Then 104 in a quiet hour: `migrate status` shows exactly 5 pending; no restart; `rig-update status` note changes | Q4 |
| t2 | Drift repair at 1.99.0 (`--reinstall`), with hold + pause instead of `wait_idle` for litellm | `rig-update` (litellm: quiesce through quiescehold + rig-layout's pause steps; `same_as_schema` as a verify failure) | **live, once, quiet hour**: 5 migrations applied, `migrate diff` exit 0, verify green, paused rooms continued; first `history.tsv` live row. On the same throwaway beforehand: the PyPI-rollback acceptance of the 2026-09-24 task (`--force-fail verify` with the hard-linked backup made unusable) | t1, Q2 |
| t3 | Patch retirement: `prisma==0.11.0` pin; router `.message` in `chain_deadline`; the additive-rollback proof (old proxy on a newer schema) | core `litellm/chain_deadline.py`, core test, `rig-update` (`with` from the pin) | throwaway at 1.106.4 without `litellm-local-fixes`: probe True for both, engine `kill -9` reconnect, the chain names its hops; then roll the throwaway back to 1.99.0 code-only on the migrated schema: boots, verifies | Q5 |
| t4 | `core/install.sh`: LiteLLM, prisma and every `--with` from the core's pin; `migrate deploy` instead of `db push --accept-data-loss` | core `install.sh`, `release.toml` (SU s2 schema) | a fresh core install on a throwaway: the pinned versions, the ledger with all migrations applied, `migrate diff` exit 0 | SU s2 |
| t5 | L4 surface file + L5 uniform hook lines (every core hook module; fail-open -> `FAILED`) | core `litellm/*.py`, `litellm-surface` generator, `rig-update` (verify reads the lines) | generator on 1.99.0 == the recorded file; on staged 1.106.4 it prints the diff; a planted signature change on a patched symbol refuses; a planted import failure shows `FAILED` and fails verify on a throwaway | — |
| t6 | `rig-update stage litellm <v>`: throwaway lifecycle + L1-L6 + the staged record | `rig-update`, core tests | one run for the settled 1.106.x: a staged record with every check and its time; the throwaway is gone afterwards | t3, t4, t5 |
| t7 | `canvas-contract` + `rig-update stage canvas <ref>` (second container, C1-C7) | `rig-core/tests/canvas_contract.py`, `rig-update` (devtools agent) | **green against the running 1.21.0 first** (a suite that fails on the live version proves nothing), then on 1.33.0: a staged record; the stage container is gone | — |
| t8 | The canvas component under hold + pause: the `.env` pin (`${AGENT_CANVAS_IMAGE}`), config-set backup and restore, `oh-apply-config` twice, `canvas-lane-follow`, image gc | `agent-canvas/compose.yaml`, `rig-stack-env`, `rig-update` | **live, once, quiet hour**: `rig-update canvas 1.33.0 --force-fail verify` -> rooms paused, rollback to 1.21.0 with the config set restored, rooms continued. Then the real move to the settled 1.33.x if t7 was green | t7, Q2 |
| t9 | Manifest integration: `[third_party]` tables, cut checks (staged hash, destructive ack, hooks leg of s4, the client-tool-spec hash), updater component steps and their rollback order, `components` in the record, card lines | `core/lib/release.py`, `rig/rig-release`, `rig-update` (studio), `rigcore/panel/updates.py` | SU s8's proof release gains a canvas pin move: force-fail at verify -> canvas back, files back, the record names the old commit and the old digest. A planted same-name spec change fails cut | SU s2, s3, s4, s8, s9 |
| t10 | The first LiteLLM version move, through the flow (or the console path if t9 is not ready): 1.99.0 -> the settled 1.106.x | — | **live, once**: verify + a 10 min soak (engine deaths 0, chain errors no worse than the hour before), then a 24 h watch | t2, t3, t6 |
| t11 | Legacy cleanup and OPERATOR rules: third-party pins live in the release manifests; the emergency path records drift; no `:latest`; the settle rule | `rig-retired.conf`, the files in section 7.5, `docs/OPERATOR.md` | `--parity` clean; no `openhands-serve` unit on 109; `canvas-verify` runs without `:3000` | — |

t0, t1, t3, t5 and t7 do not touch the update engine and can go first. t2 and t8 are the first live component runs under the
new pause. t9 waits for SU's s8 and s9.

## 9. Risks and open questions

### 9.1 Risks

| # | risk | likelihood / impact | mitigation |
|---|---|---|---|
| R1 | **A database rollback loses data, or the live baseline differs from the copy.** A full dump restore drops 15-25 min of spend rows that ratings and budgets read. The live schema may have moved since 2026-09-23 | medium / high | baseline proven on a fresh copy first (t1); classification-driven rollback; spend-row carry for destructive rollbacks (section 5.3); drift repair at the same version before any upgrade (t2) |
| R2 | **Silent fail-open after an upgrade.** 8 core monkey patches and 10 canvas shims "continue unpatched" by design, so an upgrade can verify green while a chain deadline, a cooldown bound or a cipher fix has quietly stopped | high / high | L5 and C2 lines are *required* in staging and in live verify; L4 records the patched signatures (t5, t7) |
| R3 | **Pins go stale.** 1.3 LiteLLM releases a day plus manual bumps means the rig lags upstream, including on security fixes | high / medium | the settle rule plus the PyPI `vulnerabilities` line that rings; the emergency console path with recorded drift; a monthly refresh as the default habit |
| R4 | `prisma==0.11.0` does not work with a newer LiteLLM's schema features or with Debian 13's engines | low / medium | t3 proves it on a throwaway; until then `litellm-local-fixes` stays in place, and its rollback path is done |
| R5 | A canvas format migration makes rollback lossy, or a continued room hits a removed built-in tool | medium / medium | C4 and C5 in staging; config-set restore; the "touched conversations" check after rollback; install waits for rooms using a removed tool |
| R6 | Resources: serv1 has 9 GB available (overcommitted); 109's `/` has 24 GB free with 16 GB of stale images; the 104 dump plus stage | medium / medium | one throwaway at a time, 2 GB; image gc after a soak; preflight disk checks |
| R7 | A slow live LiteLLM boot (127 deployments, 12 callbacks) outlasts the rooms' retry budget | medium / medium | the pause (Q2); the boot time is measured in t2 and shown as N on the card |

### 9.2 Open questions for the owner

| # | question | options | recommendation |
|---|---|---|---|
| Q1 | Where do the LiteLLM and canvas versions live? | **pins in the release manifests (LiteLLM in the core release, canvas in the studio release); the watcher proposes bumps; an operator-only emergency path records drift** / independent components with their own card next to studio and core | **manifest**: our hooks, patches and client tools are proven only together with a pin; fresh core installs get a proven version; one record, one rollback |
| Q2 | Does a LiteLLM restart pause live rooms like a canvas restart does? | **yes: hold + pause at a step boundary + continue** / hold only, rooms ride on their retries | **yes**: the retry budget is about 3 min and the live boot is unmeasured; two incidents ended rooms in `error` |
| Q3 | Settle age before a release becomes a candidate | **7 days, newest patch of the newest settled minor; a security advisory skips it** / 3 days / 14 days | **7 days**: LiteLLM ships hotfix patches to several lines within days |
| Q4 | Establish the ledger now (t1, no restart), then repair the drift at 1.99.0 (t2, with a pause), each in a quiet hour, before any version move? | **yes, both, in that order** / only with the first upgrade | **yes**: it splits one risky run into three small ones, and the first live `rig-update litellm` changes only additive DDL |
| Q5 | Fix 1 by pinning `prisma==0.11.0` (LiteLLM's own tested version) instead of patching site-packages | **pin, after the t3 proof** / keep patching until #39117 merges | **pin**: it is configuration, it travels with the core's install, and LiteLLM itself tests that version |
| Q6 | File the router `.message` issue upstream (text ready) and comment on #39117 from your GitHub account? | **yes** / no | **yes**: it costs minutes; if upstream fixes it, the core's wrapper turns into a no-op |
| Q7 | Rollback after additive-only migrations: keep the newer schema (code-only rollback) instead of restoring the dump? | **code-only for additive (after the t3 proof), dump + spend-row carry for destructive** / always restore the dump | **code-only for additive**: no lost spend rows; old clients ignore extra tables and nullable columns |
| Q8 | Show "upstream has a newer version" on users' rigs? | **operator rig only** / every rig | **operator rig only**: a user can act only on releases; the line would ask for an action they cannot take |
| Q9 | Other digest-pinned stacks (playwright-mcp, traefik, searxng) and Ollama: into the manifest too? | **stay independent `rig-update image` / `ollama` in v1** / manifest now | **independent in v1**: none runs our code inside it, so a pin-with-code proof buys little |

## 10. Deferred

- A wheelhouse and registry mirror on VM 105, for offline third-party installs.
- Staging on a user's rig. Users get pins this rig staged and installed.
- The other pinned images in the manifest (Q9).
- Automatic pin bumps, where the watcher cuts a candidate itself.

## Appendix: sources

- `devtools-stacks/host-scripts/rig-update`:
  - `Registry` 303; `GATEWAY` agent 412-1024: `ledger` 479, `patched` 530, `c_ledger_check` 587, `c_baseline` 674, `c_stage`
    753, `c_backup` 802, `c_migrate` 856, `c_verify` 910, `c_rollback` 958;
  - `DEVTOOLS` agent 1027-1276: `c_backup` 1174, `c_apply` 1199, `c_restore` 1214, `c_verify` 1224;
  - `idle_now` / `wait_idle` 1549-1606, `cmd_status` 1749 (finding rule 1768-1775), `cmd_litellm` 1820, `cmd_image` 1986.
- `core/litellm/litellm-local-fixes`; `core/litellm/chain_deadline.py` 280-391; `lane_wait.py:347`; `room_sticky.py:280`;
  `stream_deadline.py:142`; `cooldown_bound.py:48`; `core/install.sh` 149-227.
- `devtools-stacks/agent-canvas/compose.yaml`, `ROLLBACK-20260922-1500.md`; `canvas-workspace/rig-tools/canvas_ui_tool.py`
  (patch functions 131-916); `canvas-workspace/hooks.json`; `host-scripts/oh-provision` (steps 4, 6, 7a), `oh-apply-config`,
  `canvas-llm-profiles`, `canvas-agent-profiles`, `canvas-lane-follow`, `canvas-verify`, `oh-hooks-apply`.
- `rig-core/rigcore/dispatch.py` 752-762, 1531-1535; `rigcore/outcome.py:63-65`; `rigcore/review/verdict.py:30`;
  `rigcore/common/quiescehold.py`; `rig/rig-layout` `pause_steps` 500.
- `docs/OPERATOR.md`: "Everything installs through the repo's scripts", the rig-layout quiesce rules, "Client tools are
  versioned by name".
- Tasks: `rig-host-2026-09-24-a-rollback-from-pypi-drops-the-local-litellm-fixes` (proposed);
  `rig-model-2026-09-23-two-local-litellm-fixes-block-the-next-upgrade` (done);
  `rig-host-2026-09-28-a-gateway-restart-kills-the-rooms-it-was-serving` (done).
- Hosts, read-only, 2026-10-26:
  - serv1: `rig-update status --json --no-refresh`, `rig-update litellm --dry-run --post-install …`, `rig-update canvas
    --dry-run`, `history.tsv`, md5 of `rig-update` and `litellm-local-fixes`, `pct config 104/109`, `pvesm status`, `free`;
  - 104: uv receipt, dist versions, the unit's ExecStart, key **names** of `config.running.yaml`, journal greps, DB size;
  - 109: compose md5 and diff, container image, labels and start time, the `openhands-serve` state, images, ports, state sizes,
    `[rig]` log lines;
  - upstream, from serv1: `prisma_client.py` / `types/router.py` / `pyproject.toml` at `v1.106.4` and `main`, issues
    #39114/#39117, PyPI release dates, OpenHands releases, the ghcr `1.33.0` / `sha-b968abe` / `sha-fc6d890` digests.
