# Third-party updates: LiteLLM and OpenHands (agent-canvas) in the rig's one update flow (design, rev. 2, 2026-10-26)

Status: t1, t2 and t3 have their tooling built and proven off-live (2026-10-26, section 8); t4 is built and proven off-live, not installed. Nothing else has been run live yet. The rest is
design only.

- **Rev. 2** answers the independent review's verdict, "revise; the structure stands" (pins in the manifests, the ledger first,
  staging, retiring the patches). Every finding is answered in the last section, "Review 1 (2026-10-26) and answers". Each
  factual claim in the review was re-measured before it was accepted.
- **The main changes:**
  - LiteLLM 1.106.4 migrates its own database on every boot unless told not to, so a new first step turns that off.
  - The pin becomes a full dependency lock.
  - Rollback is classified by the net schema diff, deny by default, and the spend carry is cut.
  - The drift repair becomes migrate-only.
  - Shim and hook health come from state files written at each start.
  - Fix 1 moves into the core instead of pinning an old prisma.

**Extends.** `docs/design/2026-10-25-self-update-from-release-tags.md` (rev. 2 + the owner's answers in its section 13), called
"SU" below. This design reuses SU's updater, lock, record, card, quiesce, backup, verify, soak and rollback. It adds two
component steps and their checks.

**Related task.** `docs/TASKS/proposed/rig-host-2026-09-24-a-rollback-from-pypi-drops-the-local-litellm-fixes.md`. Section 6
makes it moot.

*Measured* means read on the hosts or in the code on 2026-10-26, read-only. That covers `rig-update status --json --no-refresh`,
`rig-update litellm --dry-run --post-install …`, `rig-update canvas --dry-run`, `pct exec 104|109` reads, and the registry and
upstream sources fetched from serv1. *Estimate* means the step that names it measures it.

## 0. What exists (measured)

### 0.1 LiteLLM (LXC 104)

| fact | value |
|---|---|
| installed | **1.99.0** (released 2026-09-01), a uv tool env at `/root/.local/share/uv/tools/litellm`, python 3.12 |
| uv receipt | `litellm[proxy]==1.99.0`, `prisma` (**unpinned**, resolves to 0.15.0, whose CLI is **5.17.0**), `google-cloud-aiplatform` (**unpinned**, resolves to **2.1.0**) |
| transitive deps | ~200, **re-resolved by every `uv tool install --force`**. Example: 1.106.4's `google` extra wants `google-cloud-aiplatform>=1.133.0,<2.0`, and 104 has 2.1.0. `openai` 2.54.0 can move too, and chain_deadline patches LiteLLM's openai client factory by position |
| latest | **1.106.4** (2026-10-25); 50 final releases behind; extras 0.4.108 with **213** migrations (installed: 0.4.89, 157) |
| the 56 new migrations | Not additive: two **renames** (`20260831000000_shadow_eval_typed_targets`, `20261001100000_rename_lens`), **FK changes** (`20260717…_cascade_delete_jwt_key_mapping…`, `20260829…_model_access_group_budget`, `20260921190000_agent_identity`, `20261007…_lens_review_fk_on_update_cascade`), and **4 unique indexes** |
| upstream cadence | 38 final releases in 30 days, 52 in 60, 69 in 90; several minor lines in parallel (2026-10-25: 1.103.9, 1.104.7, 1.105.5, 1.106.4) |
| **boot-time migration** | **1.99.0** (`proxy_cli.py:1296` on 104) probes `subprocess.run(["prisma"])`. With no `prisma` on the unit's PATH that fails, so it never migrates. **1.106.4** (`proxy_cli.py:1440`) asks `prisma_cli_available()`, which is true when the package is **importable**, as in our tool env. Unless `DISABLE_SCHEMA_UPDATE` / `disable_prisma_schema_update` is set, it then runs `PrismaManager.setup_database(use_migrate=True)` on **every boot**, followed by a background `CREATE INDEX CONCURRENTLY` request-log index build (`prisma_client.py:1012`; it needs `psycopg` from the `extra_proxy` extra). With no runnable prisma it **exits 1**. `DISABLE_SCHEMA_UPDATE` appears nowhere: 0 in 104's `/etc/litellm/.env`, 0 in the repo |
| database | Postgres on 104, 946 MB, of which `LiteLLM_SpendLogs` is **860 MB / 242,415 rows**; 80 tables; **no `_prisma_migrations` ledger** |
| drift | Live vs 1.99.0's `schema.prisma`: missing `LiteLLM_ProxyWorkerHeartbeat` and `LiteLLM_DailyGuardrailUsageUnits`, the ShadowEval columns `shadow_cost`, `group_id`, `max_budget` and `stopped_by`, and two indexes. The last 24 h of the journal name none of them |
| local patches | 2 files differ from their wheel's RECORD: `litellm/proxy/db/prisma_client.py`, `litellm/types/router.py` |
| upstream state of both bugs | **Both are still in 1.106.4 and on main** (`_Prisma__engine` at 1.106.4:259 and main:336; `RouterRateLimitError(Basic)` set no `.message`). #39114 and #39117 are open, not merged. LiteLLM pins `prisma==0.11.0` only in its `proxy-dev` group. 0.11.0's CLI is 5.4.2, and its classifiers stop at Python 3.11 |
| the prisma fix at work | 0 `_Prisma__engine` lines in the last 7 days |
| boot time | **11-12 s** from `Started` to `Application startup complete` (journal, restarts on 2026-10-25 and 2026-10-26, 1.99.0) |

**What the core puts on top** (`core/litellm`, pinned at core `5f9363c9`):
- **12 callbacks** in `litellm_settings.callbacks` (room_gate, lead_gate, last_chance_gate, strip_thinking, lane_wait,
  cooldown_bound, local_window, stream_deadline, chain_deadline, quota_gate, room_sticky, session_header).
- **Monkey patches of LiteLLM internals:**
  - `Router.acompletion` (lane_wait, room_sticky);
  - `Router.make_call`, `_get_timeout`, `_time_to_sleep_before_retry` and `async_function_with_fallbacks_common_utils`
    (chain_deadline);
  - `OpenAIChatCompletion._get_openai_client` (chain_deadline);
  - `CustomStreamWrapper.__anext__` (stream_deadline);
  - `router_utils.cooldown_cache` (cooldown_bound);
  - `live_timeout.keep_ids_stable(Router)`.

  Several fail open with a free-form "could not …". Only five modules log a "loaded" line.
- **Config keys we use:**
  - `litellm_settings` {`callbacks`, `drop_params`, `modify_params`};
  - `general_settings` {`background_health_checks`, `health_check_interval`, `master_key`,
    `maximum_spend_logs_retention_period`, `scheduled_job_stagger`};
  - 13 `router_settings` keys;
  - 15 `litellm_params` keys (including `think`, `num_ctx`, `extra_headers`, `weight`);
  - our own `model_info` fields;
  - 127 deployments.
- **A fresh core install reproduces all of this.** `core/install.sh:160` installs `litellm[proxy]` and `prisma` unpinned, and
  `:207` runs `prisma db push --accept-data-loss`. The result is no ledger, an untested version, and the `_Prisma__engine` crash.
  At 1.106.4 there is one more effect: the first boot migrates by itself.

### 0.2 OpenHands (CT 109)

| fact | value |
|---|---|
| running | `ghcr.io/openhands/agent-canvas@sha256:37575e4e…` = **1.21.0**, revision `fc6d890` (agent-server/sdk/tools 1.49.3); uses **3.65 GiB** of its 8 GiB limit |
| latest | **1.33.0** = `sha256:49e2517e…`, revision `b968abe`, 2026-10-23 |
| upstream cadence | 14 GitHub releases from 2026-09-23 to 2026-10-23 |
| registry tags | `1.33.0` (no `v`) and `sha-b968abe` both resolve to `sha256:49e2517e…` = `:latest`, and release `v1.33.0`'s commit is `b968abe…`. The compose comment "the registry publishes no semver tags" is out of date |
| state | `/root/.openhands-canvas` 4.1 GB = `agent-canvas/bash_events` 3.5 GB + `agent-canvas/conversations` 602 MB (174) + `cache` 38 MB + **everything else 24 MB**: settings, secrets, profiles, agent-profiles, agents, skills, hooks, hooks-state, automation, outbox, memory, … |
| shims | `rig-tools/canvas_ui_tool.py` patches **10 SDK internals**, each failing open. **Their health is not durable.** The container logs with `json-file`, `max-size 10m`, `max-file 3`. At 09:xx on 2026-10-26, all 10 `[rig] … patched` lines were present; later the same day the log held 198 `[rig]` lines and **0** `patched` lines: rotated away |
| client tools | `rigcore` defines five specs: `ASK_TOOL_SPEC` (dispatch), `OUTCOME_TOOL_SPEC`, `REVIEW_TOOL_SPEC`, **`CONFLICT_TOOL_SPEC`** (merge/conflicts) and `NEED_TOOLS_SPEC` (needtools), registered globally by name |
| hooks | `canvas-workspace/hooks.json` (`pre_tool_use` hooks-dispatch, `post_tool_use` record-dirt), laid by `oh-hooks-apply` into every project and every sub-agent definition |
| API the rig calls | about 30 files: `/api/conversations` (create, `search`, `count`, `{id}`, `/run`, `/interrupt`, `/events`, `/events/search`, `/events/count`, `/condense`, `/agent_final_response`), `/api/profiles` (`/validate`, `/activate`), `/api/agent-profiles`, `/api/settings`, `/api/settings/mcp/{name}`, `/api/skills`, `/api/bash/execute_bash_command`, `/api/git/{changes,commits}`, the `OH_WEBHOOKS` push and the `OH_*` env |
| disk | 24 GB free; stale images `agent-canvas:main` 5.31 GB, previous pin `64d73ec6` 5.43 GB, `agent-server:1.36.0-python` 5.69 GB |
| the pin's writers | Live and repo compose name the same digest and differ in 2 comment lines. rig-ship refuses the compose file, and `rig-update canvas` edits the live one by hand: two copies with no single writer |

**The legacy OpenHands server is retired.**
- On 109, `openhands-serve.service` is disabled and inactive. No container runs it, `/root/.openhands` is gone, and nothing
  listens on :3000.
- Leftovers: the unit file (on 109 and in the repo), `LEGACY_OH_PORT`, `canvas-verify`'s legacy half, and the legacy skills tree
  `oh-provision` still copies. Their cleanup is a separate task (section 10).

### 0.3 rig-update and serv1

- `rig-update`: installed md5 == repo.
- The installed `litellm-local-fixes` differs from `core/litellm/litellm-local-fixes` in the docstring only.
- `history.tsv` has no live LiteLLM or canvas run, ever.
- The litellm and canvas paths gate on `wait_idle`.
- `c_install` runs `uv tool install --force` **in place while the proxy is still running**. It stops nothing first.
- **`status` never reports LiteLLM or the canvas as behind.** Its finding needs the *latest* release to be 14 days old.
- **serv1 memory:** 8-9 GB `MemAvailable` (8 GB per the review, 9.0 GB at this pass), PSI `some avg10` 0.00.

## 1. What changes upstream, and how often

| component | unit of change | cadence | what a change can touch |
|---|---|---|---|
| LiteLLM | a PyPI final release | ~1.3 a day, several lines | code under our callbacks and monkey patches; config parsing; **Prisma migrations, which since some release after 1.99.0 the proxy applies itself at boot**; the request-log index build; extras and their ranges |
| transitive deps | any of ~200 packages, re-resolved at every install | continuous | anything: `openai`, `httpx`, `pydantic`, `google-cloud-aiplatform`, prisma-client-py and its CLI |
| agent-canvas image | GitHub release `vX.Y.Z` -> image tag `X.Y.Z` = `sha-<rev7>` | ~3 a week | agent-server routes and payloads; the SDK internals our 10 shims patch; built-in tool names; persisted formats; hook loading; env names |

What follows:
- A version number does not describe what we run. The unit of a pin is **the full dependency lock**, the version plus every
  transitive package with its hash, and for the canvas the digest.
- Nobody can track every release, so a few settled ones are picked (section 2).
- **Staging, not age, is the safety check** (section 3).

## 2. Detecting updates

**One watcher, on serv1.**
- `rig-update status` grows a `third-party` block and writes it into SU's channel (`updates.json` -> the panel, SU section 7).
- It runs on `rig-update-status.timer`, which gets `OnActiveSec=` and `OnUnitActiveSec=` (SU finding 10).

**Sources, cross-checked. A disagreement refuses the candidate.**

| component | candidate list | identity |
|---|---|---|
| LiteLLM | PyPI JSON, final, not yanked (exists: `pypi()`) | the wheel hashes, recorded into the lock at staging (section 4.1) |
| canvas | GitHub releases of OpenHands/OpenHands, not draft or prerelease (exists: `github_releases()`) | release tag -> commit `C`; ghcr `sha-<C[:7]>` digest == ghcr `X.Y.Z` digest; the image's revision label == `C`. **Never `:latest`** |

**The settle rule is a churn filter, not a safety check.**
- A release becomes a candidate once it has been out for `updates.third_party.settle_days` (default 7).
- LiteLLM: the newest patch of the newest minor line that has a settled release.
- Canvas: the newest settled release.
- It only keeps the operator from staging releases that upstream replaces within days. What makes a pin safe is the staging run
  and the install here (sections 3 and 4).

**Security.** `https://pypi.org/pypi/litellm/<installed>/json` carries `vulnerabilities`. An advisory against the installed
version skips the settle rule for the newest fixing patch, and the card line rings once. The canvas has no feed; its release
notes are linked.

**The status bug is fixed here.** A finding is "the installed version is more than `stale_days` older than a settled candidate".

**The watcher never installs.**
- On the operator's rig it offers a **pin bump** (section 4). On a user's rig it shows only releases (Q8).
- Detection needs the network. An install never fetches inside the window: the stage env is built from the lock, and the image
  is pulled by digest, both in preflight.

## 3. Compatibility checks before install

**Rule.** The owner is never asked to judge compatibility. Each check gives one of three verdicts:
- **green**;
- **refused**: the operator adapts our code, or skips the release;
- **needs-ack**: a data cost shown on the card.

**Two layers.** The static layer runs on every candidate. The staging layer runs once per pin bump, on the operator's rig. User
rigs never stage: they get pins this rig staged and installed (SU's dogfood path).

### 3.1 LiteLLM

| # | check | how | layer | verdict |
|---|---|---|---|---|
| L1 | Resolves, and the lock | Stage env: `uv tool install 'litellm[proxy,extra_proxy,google]==V'` into a scratch dir (the extras from upstream, not our own `--with` list), then `uv pip freeze` of it, compiled to a **full lock with hashes**. This lock *is* the pin (section 4.1) | static, on 104 (`c_stage`), no downtime | refused if it does not resolve |
| L2 | Migrations and rollback class | `prisma migrate diff --from-schema-datamodel <old schema.prisma> --to-schema-datamodel <new schema.prisma> --script`: the **net** change. Restricted to objects the old schema knows, then classified **deny by default**. Code-only rollback is allowed only when every such statement is on the allowlist: ADD COLUMN that is nullable or has a default, on a known table; non-unique CREATE INDEX. Everything else needs a dump restore: renames (including inside `DO $$` blocks, which the net diff shows as their effect), FK changes, unique indexes, enum `ADD VALUE`, drops, type changes. Tables the old schema does not know are ignored | static | dump-restore class -> needs-ack, with the expected lost-row window on the card |
| L3 | No local edits | `patched()` (RECORD hashes) on the stage env: no file may differ. Until section 6 lands: `litellm-local-fixes --check --tool-dir <stage>` | static | refused on rc 2 / any difference |
| L4 | Surface | Generated `core/litellm/litellm-surface.json`: the key names in section 0.1, and `inspect.signature` of every LiteLLM **and `openai`** symbol the core imports or patches (from a grep of `from litellm`, `from openai` and `<Class>.<attr> =` in `core/litellm`), recorded at the current lock. The check reruns the generator in the stage env and diffs | static | a removed key, or a changed signature of a *patched* symbol -> refused |
| L5 | Hooks really load | Each core hook module records itself at import in **`/run/litellm/hooks.json`**, rewritten at every proxy start: `{pid, started_at, lock_sha, hooks: {module: {loaded, patches: {name: applied\|inert\|FAILED, why}}}}`. A fail-open writes `FAILED`. Durable for the process's life and independent of the journal | staging + live verify | any `FAILED`, a configured callback missing, or `pid`/`started_at` not matching the running proxy -> refused / verify failure |
| L6 | Behaviour, and what a boot does to the schema | On the throwaway (section 3.3), with `DISABLE_SCHEMA_UPDATE=true`: `pg_dump --schema-only` **before and after a boot of the new version**, and they must be equal (a boot must not migrate). Then c_migrate (section 5.2), then the full filtered schema diff (section 5.2); the core's own tests measured on 1.99.0 (`session-header`, `flight-key`, `caller-from-proxy`, `strip-thinking-*`, `interactive-lane`, `fail-open`); a fallback chain with mocked 429s names its hops; an engine `kill -9` reconnects; rig-update's verify. **Timings** recorded: install, migrate, boot, index build on a SpendLogs-sized table (Q10) | staging | any failure -> refused; the timings feed the card and the pause rule (section 7.1) |

### 3.2 OpenHands (canvas)

| # | check | how | layer | verdict |
|---|---|---|---|---|
| C1 | Identity | the digest triple (section 2) | static, serv1 | refused on disagreement |
| C2 | Shim targets | The stage container (section 3.3) writes **`/home/openhands/.openhands/rig-shims.json`** at every start (`{started_at, image, shims: {name: applied\|inert\|failed, why}}`, written by `canvas_ui_tool.py`). The check reads that file, not docker logs | staging + live verify | any `failed`, or a `started_at` older than the container -> refused / verify failure |
| C3 | API contract | `canvas-contract` (rigcore tests), runnable against any canvas URL: each route in section 0.2 with the payloads our code sends. The client tool list is **derived by grepping `*_TOOL_SPEC` / `*_TOOLS_SPEC`** in rigcore (five today), never hand-listed. It covers: create with all of them and a `hook_config`; read back; events search and count; one short `run` on the stage key; interrupt; condense; delete; profiles validate and activate on the copy; agent-profiles; settings and mcp read; bash; git changes in the scratch repo; one webhook batch to a stub receiver | staging | non-2xx or a shape change -> refused |
| C4 | Built-in tool names | the stage's tool registry vs every tool name our files reference (`worker-tool-profiles.json`, `oh-subagents/*.md`, the agent profiles) | staging | a name we use that is gone -> **refused** |
| C5 | Format migration | Start the stage on the copied config set and diff the copy afterwards; open 3 copied finished conversations | staging | a changed file -> needs-ack (rollback replaces the config set, section 7.3); a conversation that will not open -> refused |
| C7 | Re-assert our config | `oh-apply-config` against the stage, twice: the second run changes nothing | staging | not idempotent -> refused |

(C6, the env-name strings check, is dropped: the agent-server is a PyInstaller binary, so `strings` cannot find what it reads.)

### 3.3 Where staging runs, and its limits

**Global rule.**
- `rig-update stage litellm|canvas <ref>` takes rig-update's global `Lock` (`/run/rig-update.lock`).
- It refuses unless `MemAvailable >= 4 GB` and `memory_pressure()` (full avg10) <= 5.
- One throwaway or stage container exists at a time, and it is always removed afterwards (`finally`).

**LiteLLM: a throwaway CT built by the core's own installer**, the path proven on CT 190/191:
- `core/install.sh --unattended --with-db` at the candidate lock;
- a schema-only `pg_dump --no-owner` of 104;
- a synthetic `LiteLLM_SpendLogs` of 104's row count (242k) for the index-build timing (Q10);
- mock deployments, no provider key;
- 2 cores, 2 GB, onboot 0;
- `rig-update --gateway-ct <throwaway>` drives the real upgrade and rollback paths.

**Canvas: a stage container on 109**, `agent-canvas-stage` on `127.0.0.1:8010`:
- A **copy** of the config set (section 7.3), with MCP servers stripped from the copied settings.
- A **scratch git repo** mounted as the workspace; no project tree.
- **The same `OH_SECRET_KEY` passed explicitly**, so the copied ciphertext decrypts.
- A **stage gateway key** (`/key/generate`, `max_budget` 0.05 USD, 2 h duration), deleted afterwards.
- No webhooks to the live bridge.
- `mem_limit` from t9's measurement (the live canvas uses 3.65 GiB).
- **The copy is deleted afterwards**: it holds encrypted secrets.

**The result is committed, not hashed.**
- Staging writes a record (checks, verdicts, timings, lock sha): `core/litellm/staged/litellm-<V>.json`, or
  `devtools-stacks/agent-canvas/staged/<version>.json`.
- The operator commits it beside the pin. `cut` reads the committed record (section 4.3).

## 4. One flow with the rig's own updater

### 4.1 Decision: the pins become entries in the release manifests

**Recommended** (Q1): LiteLLM in the **core's** `release.toml`, the canvas in the **studio's**. The watcher only proposes bumps.

```toml
# core release.toml (SU section 1 schema, new table)
[third_party.litellm]
spec       = "litellm[proxy,extra_proxy,google]==1.106.4"
python     = "3.12"
lock       = "litellm/litellm.lock"                         # full lock with hashes, from staging (L1)
staged     = "litellm/staged/litellm-1.106.4.json"          # committed staging record
migrations = { head = "<last migration name>", rollback = "dump" }   # L2 class: "code" | "dump"; "dump" needs `ack`

# studio release.toml
[third_party.agent_canvas]
image    = "ghcr.io/openhands/agent-canvas"
digest   = "sha256:49e2517eb14a133cb952e0575c24ec59db963ac096b404932f7a1bc9a12e666c"
version  = "1.33.0"
revision = "b968abef4779eb47f5843c975a60c7b4ccf49886"
staged   = "devtools-stacks/agent-canvas/staged/1.33.0.json"
```

**Why the manifest, not independent cards:**
1. Compatibility belongs to our code: 12 callbacks + 8 patches on LiteLLM; 10 shims, 5 client tools and ~30 API call sites on
   the canvas. Only a lock proven *with the code it ships beside* can be verified.
2. Fresh installs. `core/install.sh` installs whatever is latest; the core's lock is how a new user gets what the core was proven
   on.
3. One record, one parity, one rollback target.
4. SU's dogfood rule carries over: a bump is a candidate release, installed here first.
5. The studio pins the core (SU Q1), so the LiteLLM lock reaches a studio rig through the studio release.

**Containment.**
- Bumps are deliberate: a security advisory, a needed fix, or a monthly refresh.
- **The pin's one writer is the repo, also before SU exists.**
  - rig-ship installs the manifests' `[third_party]` tables and the lock to serv1 as `/usr/local/lib/rig-update/pins/`, as a
    serv1 table row.
  - `rig-update litellm|canvas` with no version installs **the pin**.
  - A version other than the pin needs `--off-pin --why "…"`. It records `components.<name>.drift` in `history.tsv` and (from
    SU s8 on) in serv1's record.
  - The next release must carry a pin `>=` the drifted version, or its preflight refuses.
  - `rig-update canvas`'s "copy the new line into devtools-stacks/…" goes away.
- Other digest-pinned stacks (playwright-mcp, traefik, searxng) and Ollama stay independent in v1 (Q9).

### 4.2 The flow: SU section 5.2 with two component steps

```
check -> preflight -> quiesce -> backup -> STOP touched services -> install files + COMPONENTS -> ONE start -> verify
      -> continue paused rooms -> soak (rooms live) -> record -> lift hold
rollback (any failure after the first write): hold + re-pause -> stop -> files + components back together -> ONE start -> verify -> continue
```

- **check:** each moved pin has a committed, green staged record naming the same lock or digest. The canvas digest triple is
  re-verified. A LiteLLM pin may never go down: migrations do not run backwards.
- **preflight:**
  - LiteLLM: build the new env from the lock into a side dir on 104 (`UV_TOOL_DIR` stage, no downtime);
  - canvas: `docker pull repo@digest`;
  - disk: 104 needs the stage plus 2x the dump; 109 needs the image plus 1 GB;
  - the ledger exists (section 5.1) and has no failed migrations;
  - `DISABLE_SCHEMA_UPDATE=true` is in 104's `.env` (section 5.0).
- **quiesce** (SU section 13 rule): the hold first, then the pause of live rooms at a step boundary (`rig-layout pause_steps`)
  under the section 7.1 rule.
- **backup:** SU's `pre-update` snapshot plus the component backups: on 104 `pg_dump -Fc`, config, `.env`, `providers.yaml` and
  `cp -al` of the tool env; on 109 compose, `.env`, the config set and the conversations (section 7.3).
- **One start, no mixed state** (review: this replaces rev. 1's expand/contract and its two-version hooks leg). The services the
  release touches are **stopped** first: `litellm` when the LiteLLM pin moves or a core hook file is written; agent-canvas when
  the canvas pin moves or a "restart" row of section 7.1 is written. Then:
  1. rig-ship writes the files. Its own `litellm-reload` / canvas restart are suppressed for the stopped services.
  2. The component steps run:
     - **litellm:** rename the side-dir env into place (`T` -> `T.prev` is the `cp -al` backup; stage -> `T`), then c_migrate
       (section 5.2) with the proxy stopped.
     - **canvas:** write `AGENT_CANVAS_IMAGE` into the stack `.env` (section 7.4).
  3. Each service starts **once**, on new files and the new component together.

  The new hooks never run under the old LiteLLM, and the new shims never run in the old image.
- **verify:**
  - SU's VERIFY;
  - LiteLLM: readiness, a key through Prisma, a completion, `hooks.json` (L5), `migrate status` and the filtered diff (section
    5.2);
  - canvas: c_verify, `rig-shims.json` (C2), `oh-apply-config` twice (C7), then `canvas-lane-follow` once.
- **continue (M1):** after verify, exactly the paused rooms get `continue`. The hold on *new* rooms stays until record.
- **soak with rooms live:**
  - SU's scoped soak, plus the engine watch (no `engine_process_death`);
  - the chain error rate from the spend log, no worse than the hour before;
  - `hooks.json` and `rig-shims.json` unchanged (no restart, no `FAILED`);
  - the request-log index build finished (section 5.2);
  - at least one continued room took a step.
- **record:** `components = {litellm: {spec, lock_sha, ledger_head}, agent_canvas: {digest, version}}` in serv1's record and the
  version files. Then lift the hold.

**Rollback** (SU section 5.3): set the hold again and **re-pause** the live rooms (journaled); undo the post list; stop the
touched services; put the files (`rb`, SU section 5.3) **and** the components back together:
- LiteLLM: the env from `cp -al`, plus the database by the L2 class (section 5.3);
- canvas: compose, `.env` and the config set by replace (section 7.3); the old image is still local.

Then one start, verify, and continue the re-paused rooms.

### 4.3 Cut checks (extends SU section 1)

`cut --candidate` refuses when:
- a moved pin has no committed green staged record for exactly that lock or digest;
- `migrations.rollback = "dump"` lacks `ack`;
- **a client tool spec changed under the same name**: a hash of each `*_TOOL(S)_SPEC` keyed by name, against the previous tag
  (section 7.2).

The two-version hooks leg and `canvas-contract` on both digests are **cut**. With one start (section 4.2) no mixed state ever
runs.

### 4.4 The Updates card and the status block (SU section 7)

- **The status block:** `studio v0.4.0 · core v0.3.2 · LiteLLM 1.106.4 (lock 3f2a…) · canvas 1.33.0 (49e2517e)`, from the
  record, with per-host agreement (the RECORD check clean and the env's freeze == the lock; the running digest == the pin).
- **The operator rig only** gets an "upstream" line (Q8).
- **`update_ready`** lists what moves, for example:
  - "LiteLLM 1.99.0 -> 1.106.4: 56 migrations, rollback restores the database (rows written since the backup are lost; about N
    min)";
  - "canvas 1.21.0 -> 1.33.0: settings format changes; rollback replaces the settings";
  - "live rooms pause for about M min".

  N and M come from the staged timings.
- **Drift found outside an update** is a `status` note, not a card.

## 5. The LiteLLM database

### 5.0 First: the proxy never migrates by itself

LiteLLM 1.106.4 migrates on every boot (section 0.1). Two migrators would each run "the" schema, with different code, at
different times. **One migrator: the updater.**
- `DISABLE_SCHEMA_UPDATE=true` goes into `/etc/litellm/.env`:
  - on 104 through the core's own env step, using the core's `envfile.py` and the core installer's `.env` merge, in a core
    release;
  - and in `core/install.sh` for every new rig.
- **Before any version moves.** On 1.99.0 it is inert, because that version never migrates. It takes effect at the next start.
- With it set, a 1.106.4 boot only runs `check_prisma_schema_diff` (a read) and skips the background index build. So the updater
  builds the indexes itself (section 5.2).
- `prisma` must stay **importable** in the env. 1.106.4 exits 1 at boot otherwise, even with the switch on. The lock guarantees
  it (`extra_proxy`).
- Proof: L6's before/after schema dump of a boot, on the throwaway.

### 5.1 The ledger, established once

**The code exists** (`c_baseline`; on a schema copy of 104 on 2026-09-23: 152 of 157 resolved, 5 pending, **1143 s**). It
becomes its own verb, `rig-update litellm --baseline-only`:
- `pg_dump` first;
- `c_hold`, so litellm-reload cannot restart the proxy mid-way;
- the shadow build and `migrate resolve --applied` of the proven set;
- release.

There is no restart and no room pause. It writes only `_prisma_migrations`, plus a shadow DB created and dropped. **Undo:**
`DROP TABLE _prisma_migrations`.

**Proof first** on a throwaway with a fresh schema-only dump of today's 104. It should give the same 152 and the 5 named pending.
Then 104, in a quiet hour.

### 5.2 Migrating, and schema drift

**c_migrate becomes upstream's own migration job, run by the updater with the proxy stopped.**
- The new env's `litellm --config … --skip_server_startup`, with `DISABLE_SCHEMA_UPDATE=false` **for that one process**. This is
  the path upstream calls "the migration job": `setup_database(use_migrate=True)` with its v2 resolver, then
  `build_request_log_indexes()`, which waits.
- If the index build would hold the stop window too long (L6 timing over 60 s), the step splits:
  1. `setup_database` only, with the proxy stopped;
  2. start;
  3. `build_request_log_indexes()` as a separate job. `CREATE INDEX CONCURRENTLY` does not block writes. It is watched by the
     soak.
- Our `c_baseline` runs only once (section 5.1). From then on, upstream's resolver applies what is pending against a real ledger.

**The drift rule.**
- After every migration, and in every `status` run: `prisma migrate status` (no pending, no failed) and the schema diff.
- The diff is **filtered** with upstream's `ProxyExtrasDBManager._filter_migration_job_owned_drift` (extras `utils.py:532`),
  which drops the indexes the job owns outside the migrations. Or it is filtered by an explicit allowlist recorded with the lock.
  Never a raw `migrate diff --exit-code`, which would flag those indexes as drift forever.
- After a code-only rollback, `migrate status` **exempts the migration names recorded in `ledger_ahead`** (section 5.3).
- A non-empty filtered diff is a verify failure in an update, and a `status` note outside one. It is never auto-repaired.

**One-time repair at the installed version: migrate-only (t3).**
1. Backup (`pg_dump`).
2. `c_hold`.
3. `prisma migrate deploy` of exactly the 5 pending migrations, with 1.99.0's own extras.
4. The filtered diff == empty.
5. Release.

No reinstall, no restart, no room pause. The 5 add two tables and nullable or defaulted columns that 1.99.0's generated client
already knows (they are in its `schema.prisma`), so the running proxy is unaffected. The restart path is rehearsed separately,
after the lock exists (t5).

**At the source.** `core/install.sh` installs from the lock and runs the migration job once (not `prisma db push
--accept-data-loss`). It writes `DISABLE_SCHEMA_UPDATE=true`, so a new rig has a ledger from its first boot and one migrator.

### 5.3 Rolling back a migrated database

The L2 class, deny by default, decides:

| L2 class | rollback |
|---|---|
| no migration applied | code only (exists: `db_changed = bool(applied)`) |
| `code`: every statement on an object the old schema knows is on the allowlist | **code only; keep the new schema.** The record notes `ledger_ahead = [...]` (section 5.2 exempts them); the next upgrade finds them applied. Proven on a throwaway before it is ever used (t6) |
| `dump`: anything else | **dump restore** (exists: `c_rollback`). Rows written between the dump and the rollback are lost. The rollback counts them (`LiteLLM_SpendLogs` rows with `startTime` after the dump stamp) before the drop, and the card and history say how many. **The spend carry is cut from v1**: it missed long requests and the upserted daily counters |

**1.99.0 -> 1.106.4 is in the `dump` class** (renames, FK changes, unique indexes; section 0.1). So the first version move is
acknowledged at cut, and its window is kept short by the one-start flow.

`update_stuck` still names the dump and `rig-backup restore` as the last resort (SU section 5.3 step 8).

**SU's "cannot be rolled back" table changes one row.** "LiteLLM's Postgres schema — not in studio or core tags" becomes "a core
pin; its component step owns the dump and the L2 class". SU's "no migrations in v1" still holds for **our** `migrations/`.

## 6. Local patches: stop carrying them

| # | patch | still needed? (1.106.4 and main) | fate | proof |
|---|---|---|---|---|
| 1 | `prisma_write_engine`: LiteLLM writes the `_Prisma__engine` slot that prisma-client-py removed in 0.13 | yes; #39114 and #39117 open | **Moves into the core as a guarded override**; prisma stays at **0.15.0** (CLI 5.17.0), pinned by the lock. A core module (loaded with the callbacks) replaces `PrismaWrapper._write_engine` with the public `_engine` setter **only if** the installed function's source still contains the mangled write (an exact-form check, the same rule as the script's) and `Prisma` has the `_engine` setter. Otherwise it records `inert` (upstream fixed it) or `FAILED` (unknown form) in `hooks.json` (L5). `PrismaWrapper._write_engine` and `Prisma._engine` go into the L4 surface. **Pinning `prisma==0.11.0` is rejected**: LiteLLM pins it only for `proxy-dev`, its classifiers stop at Python 3.11 while we run 3.12, and it would swap the ledger CLI from 5.17.0 to 5.4.2 under the baseline we just proved | throwaway on the **unpatched** wheel: `hooks.json` says `applied`; no `_Prisma__engine` line **at boot**, which proves the override is in before the first connect; engine `kill -9` -> reconnect with the same PID |
| 2 | `router_message`: `RouterRateLimitError(Basic)` lack `.message`, so the fallback chain drops the hop | yes | **Moves into the core**: `chain_deadline._common_utils(self, e, …)` (`chain_deadline.py:335`) already wraps the one reader. If `e` is one of the two classes and has no `.message`, set `e.message = str(e)` before calling the original; it is declared in `hooks.json`. **File the upstream issue** (text ready in `docs/TASKS/done/rig-model-2026-09-23-two-local-litellm-fixes-block-the-next-upgrade.md`; Q6) | a core test with a mocked Router (rpm 1 on two deployments; the third call's error names `ra` and `rb`) on the unpatched wheel |

**When both are proven:**
- `litellm-local-fixes` and `--post-install` are retired.
- `patched()` stays as a permanent guard (L3).
- The PyPI-rollback task closes with a pointer here, since a reinstall from the lock is then the right state.
- Until then `--post-install` stays mandatory, and the rollback path keeps running it (done 2026-10-25).

**The core's monkey patches are features, not local patches.** They are governed by L4 (signatures, including `openai`'s, now in
the lock) and L5 (`FAILED` instead of a silent fail-open).

**Canvas shims:** the two cipher shims are upstream bugs, so they get upstream issues and "inert when fixed" self-tests. The other
eight are rig features, governed by C2.

## 7. Canvas updates

### 7.1 What needs the room pause

| change | effect | pause live rooms? |
|---|---|---|
| canvas pin (image), compose, stack `.env` | recreate; every connection drops | **yes** |
| `rig-tools/*.py` (shims), sub-agent definitions | `docker restart` (read once at start) | **yes** |
| `hooks.json`, skills, profiles via the API | read per conversation / applied live | no |
| LiteLLM step **with migrations** (the gap is install rename + migration job + boot; the index build may join it, section 5.2) | rooms get `Connection error` for the gap; their SDK retries cover ~3 min (5 tries, 8-64 s) | **yes** |
| LiteLLM restart **without migrations** (a staged gap under 60 s; the live boot is 11-12 s on 1.99.0) | rooms ride on their retries | **no**: hold only (Q2) |

- The rule is data-driven: L6's staged timings give the gap, and `cut` records `pauses_rooms` for the card.
- Incidents behind the threshold: 2026-09-05 (a 12-min outage killed two rooms) and 2026-09-28 (`LLMServiceUnavailableError`).

### 7.2 Tool schemas

- **Ours (client tools).**
  - C3 registers every spec on the candidate, from the grepped list.
  - The standing rule holds: a changed schema is a new name (OPERATOR, "Client tools are versioned by name").
  - `cut` refuses a same-name spec whose hash changed (section 4.3).
- **Upstream built-in tools.** A rename or removal that our files use refuses the candidate (C4). Scanning paused rooms for
  removed tools is cut from v1: C4's refusal already keeps such a release out.

### 7.3 Settings, profiles, and their migrations

**The config set is everything in `/root/.openhands-canvas` except `agent-canvas/conversations`, `agent-canvas/bash_events`
and `cache`**: 24 MB measured. That covers settings, secrets, profiles, agent-profiles, agents, skills, hooks, hooks-state,
automation, outbox, memory, workspaces and whatever a new version adds. It is not a hand list.

**Backup:**
- the config set (tar);
- compose and stack `.env`;
- `agent-canvas/conversations` (602 MB), separately;
- `bash_events` and `cache` stay excluded.

**Rollback restores the config set by replace, with the container stopped**: `rsync -a --delete` from the backup, with the same
three excludes. The old canvas then reads exactly its own files, and nothing a newer version added stays behind. Config edits
made during the soak are lost; the soak is short.

**Conversations are not restored**: rooms ran in the meantime. After rollback, verify opens every conversation touched since the
install. Any the old version cannot load goes on the card (see the open task
`rig-canvas-2026-10-06-a-conversation-the-canvas-cannot-load-cannot-be-deleted`).

**Our own settings after any canvas start:** `oh-apply-config`, run twice, the second run changing nothing (C7). The canvas's own
format changes are made visible beforehand by C5.

### 7.4 The pin's one writer, and disk

- The compose file becomes `image: ${AGENT_CANVAS_IMAGE}`.
  - The component step writes the key into the stack `.env` from the pin (section 4.1), through `rig-stack-env`'s declared keys.
  - The compose file is then static: rig-ship's refusal of it stays true, and the hand copy back into the repo ends.
  - The "no semver tags" comment is corrected.
- **Image gc after a successful soak:** keep the current and the previous pin, and remove other `agent-canvas` / `agent-server`
  images (~16 GB today). Never a timed `docker image prune`.

## 8. Implementation steps

Proof budget (OPERATOR, "Proof budget per step"): a cheap proof per step; heavy live proofs only in t5, t10 and t12.

| step | what | files | cheapest convincing proof | needs |
|---|---|---|---|---|
| t0 | Detection: settle filter, canvas digest triple, PyPI `vulnerabilities`, the corrected status finding, `third_party` in `updates.json` | `host-scripts/rig-update` (status), tests | fixtures: four parallel minor lines pick the right patch; a disagreeing triple is refused; 1.99.0/1.106.4 yields a finding. One read-only `status --json` on serv1 | — |
| **t1** | **The schema switch and the lock, before anything moves.** `DISABLE_SCHEMA_UPDATE=true` into 104's `.env` through a core release (the core env step) and into `core/install.sh`. The current pin as a manifest table + full lock (`uv pip freeze` of 104's live env, hashes from PyPI); `pins/` installed on serv1 by rig-ship; `rig-update litellm|canvas` installs the pin, and anything else needs `--off-pin` | core `release.toml`, `litellm/litellm.lock`, `install.sh`; studio `release.toml`; `rig/rig-ship` (serv1 row); `rig-update` | 104: `grep -c DISABLE_SCHEMA_UPDATE /etc/litellm/.env` == 1, no restart. The lock rebuilds 104's env on a throwaway (`uv pip freeze` equal). `rig-update litellm --dry-run` names the pin, and an off-pin dry run names the drift | Q4 |
| t2 | `--baseline-only` + the ledger on 104 | `rig-update` (flag) | **throwaway** with a fresh schema-only dump: 152/157, the 5 named pending. Then 104, in a quiet hour: `migrate status` shows exactly 5 pending; no restart | t1 |
| t3 | **Migrate-only drift repair**: backup, hold, `migrate deploy` of the 5, filtered diff, release. No reinstall, no restart, no pause | `rig-update` (`--migrate-only`; the filtered drift rule; `migrate status` + filtered diff as verify) | live, quiet hour: 5 applied, filtered diff empty, readiness unchanged throughout, proxy PID unchanged | t2 |
| **t4** | **Durable health state.** Core hooks write `/run/litellm/hooks.json`; `canvas_ui_tool.py` writes `rig-shims.json`; the L4 surface generator; rig-update's verify and status read the files | core `litellm/*.py`, a small core `rig_hookstate.py`; `canvas-workspace/rig-tools/canvas_ui_tool.py`; `rig-update` | throwaway: every configured callback `applied`, a planted import failure shows `FAILED` and fails verify. Canvas: the stage container's file lists all 10 shims (in t9) | — |
| t5 | **Restart rehearsal**, after the lock: a same-version 1.99.0 install **from the lock**, side-dir build + stop + rename + one start (no in-place `--force` under a running proxy), hold, pause per section 7.1, continue after verify | `rig-update` (litellm: side-dir install, the one-start order, quiesce through quiescehold + rig-layout's pause steps, continue after verify, re-pause on rollback) | throwaway first, with `--force-fail verify` and then clean. Then **live, once, quiet hour**: boot time measured, `hooks.json` all `applied`, rooms continued. The PyPI-rollback acceptance of the 2026-09-24 task runs on the same throwaway | t1, t4, Q2 |
| t6 | **Patch retirement**: fix 1 as the core's guarded override (prisma 0.15.0 kept), fix 2 in `chain_deadline`; L2 net-diff classifier; the code-only rollback proof | core `litellm/chain_deadline.py` + a new override module, core tests, `rig-update` | throwaway at 1.106.4 on the **unpatched** wheel: both `applied`, no boot `_Prisma__engine` line, engine `kill -9` reconnect, the chain names its hops. L2 on 1.99.0 -> 1.106.4 says `dump`; on a planted additive-only pair it says `code`, and the old proxy boots and verifies on the newer schema | t4, Q5 |
| t7 | `core/install.sh`: install from the lock, the migration job once, `DISABLE_SCHEMA_UPDATE=true`; no `db push --accept-data-loss` | core `install.sh` | a fresh core install on a throwaway: the lock's freeze, a full ledger, the filtered diff empty, a second boot leaves the schema dump unchanged | t1 |
| t8 | `rig-update stage litellm <v>`: throwaway lifecycle, L1-L6, timings, the committed staged record; the global Lock and the memory gate | `rig-update`, core tests | one run for the settled 1.106.x: the record with every check and its timings; the throwaway is gone afterwards; a second concurrent `stage` is refused | t4, t6, t7 |
| t9 | `canvas-contract` (derived client-tool list) + `rig-update stage canvas <ref>` (stage key, MCP stripped, scratch repo, explicit `OH_SECRET_KEY`, copy deleted, memory measured) | `rig-core/tests/canvas_contract.py`, `rig-update` | **green against the running 1.21.0 first**, then on 1.33.0: a committed record; stage memory recorded; the copy and the stage key are gone | t4 |
| t10 | The canvas component live: `${AGENT_CANVAS_IMAGE}` from the pin, config-set replace restore, the one-start order, continue after verify, image gc | `agent-canvas/compose.yaml`, `rig-stack-env`, `rig-update` | **live, once, quiet hour**: `rig-update canvas --force-fail verify` -> rooms re-paused, the config set replaced, 1.21.0 back, rooms continued; then the real move to the settled 1.33.x if t9 was green | t9, Q2 |
| t11 | Manifest integration with SU: `[third_party]` in `release.toml`, the cut checks (committed staged record, `dump` ack, same-name spec hash), component steps in `rig-update studio`, `components` in the record, card lines | `core/lib/release.py`, `rig/rig-release`, `rig-update` (studio), `rigcore/panel/updates.py` | SU s8's proof release gains a canvas pin move: force-fail at verify -> files and the canvas back in one start; the record names the old commit and digest. A planted same-name spec change fails cut | SU s2, s3, s8, s9 |
| t12 | The first LiteLLM version move, 1.99.0 -> the settled 1.106.x (`dump` class, acknowledged), through the flow or, before t11, through `rig-update litellm` reading the pin | — | **live, once**: verify, the index build finished, a 10-min soak with rooms live (engine deaths 0, chain errors no worse), then a 24 h watch | t3, t5, t6, t8 |

**Status (2026-10-26).**

| step | status | operator command (serv1, a quiet hour, after rig-ship installs the commit) |
|---|---|---|
| t0 | **DONE (2026-10-26).** `rig-update status` picks the newest patch of the newest settled minor line (`settle_days`, default 7), refuses a canvas release whose git tag commit, ghcr `sha-<C7>` and `X.Y.Z` digests and revision label disagree, reads PyPI `vulnerabilities` for the installed version, reports behind by the settled candidate, and carries a `third_party` block in `--json` (the panel's updates.json writer is SU s9). Read-only on serv1: litellm 1.99.0 behind 1.106.0 (newest 1.106.4 unsettled), canvas 1.21.0 behind 1.27.1 | `rig-update status` |
| t1 | **done live 2026-10-26** (DISABLE_SCHEMA_UPDATE=true, .env 25 -> 26 keys, no restart). `rig-update litellm --schema-switch` (the gateway's own `envfile.py`, journaled as `litellm.env`); the pins installed by rig-ship (`release.toml` -> `pins/studio.toml`, `core/release.toml` -> `pins/core.toml`, the lock -> `pins/litellm.lock`); `rig-update litellm|canvas` installs the pin, anything else needs `--off-pin --why` (journaled as `components.<name>.drift`); `--freeze-lock` writes the lock, `parse_lock`/`lock_vs_freeze` read it. The LiteLLM pin and lock are an interim studio table until the core carries them (`docs/TASKS/proposed/free-llm-core-2026-10-26-the-litellm-pin-schema-switch-and-lock-move-into-the-core.md`, which also covers `core/install.sh`). Proven: the lock (131 packages) rebuilt into a scratch venv on CT 109 gives 104's `uv pip freeze` exactly; live dry runs name the pin and the drift | `rig-update litellm --schema-switch --dry-run`, then without `--dry-run`; then `pct exec 104 -- grep -c '^DISABLE_SCHEMA_UPDATE=true' /etc/litellm/.env` == 1 |
| t2 | **done live 2026-10-26** (152 baselined, 5 pending, 1332 s, no restart). `rig-update litellm --baseline-only`: dump (`dump-<db>-baseline-<stamp>`), hold, c_baseline's proof, release; the pending set recorded for t3. Proven on a scratch database in 104's Postgres (`pg_dump --schema-only` of today's live schema, 2,056 synthetic rows, no live row): 152 of 157 baselined, the 5 named pending (`20260814000000_add_proxy_worker_heartbeat`, `20260817000000_shadow_eval_multi_key`, `20260817143646_add_daily_guardrail_usage_units`, `20260818224500_add_shadow_eval_stopped_by`, `20260819000000_shadow_eval_max_budget`); the shadow proof took 37 s, the 152 `migrate resolve` calls about 20 min (1,239 s in all) | `rig-update litellm --baseline-only --dry-run`, then without `--dry-run` (the reload hold lasts the run, about 21 min plus the dump) |
| t3 | **done live 2026-10-26** (dump 78 MB; the 5 applied in 8 s; drift after: none; MainPID 379841 unchanged, readiness 200). `rig-update litellm --migrate-only`: dump, hold, `migrate deploy` of exactly the recorded pending set with the installed extras, `migrate status` + the drift filtered by the pin's `drift_allow`, MainPID and readiness unchanged, release. Proven on the same scratch database: the 5 applied in 8 s, `migrate status` "Database schema is up to date!", the filtered drift empty (6 statements before), the live proxy's MainPID 338590 and readiness 200 unchanged; a second run finds nothing pending. One of the 5 is not purely additive: `shadow_eval_multi_key` fills `group_id` from `id`, then `SET NOT NULL` (0 rows on 104 today) | `rig-update litellm --migrate-only --dry-run`, then without `--dry-run` |
| t7 | **done 2026-10-26 (core caf8781, studio t7-studio).** install.sh installs from the lock (hashed second pass), runs `migrate deploy` once, sets `DISABLE_SCHEMA_UPDATE=true`, no `db push`. The LiteLLM pin and lock moved into the core (`core/release.toml`, `core/litellm/litellm.lock`); the studio table and lock are deleted and rig-update reads them from `pins/core.toml` and `pins/litellm.lock`. Proven: planner goldens, rig-update tests, a read-only dry run on serv1 naming core.toml and the agreeing lock. NOT proven: `migrate deploy` on a fresh database (CT 109 has no Postgres) | `rig-ship` the commit, then `rig-update litellm --dry-run` |
| t4 | **built and proven off-live (2026-10-26); nothing live yet.** Core `aa23414`: `litellm/rig_hookstate.py` (stdlib, never raises, writes through `gateway_store.write_json`) records `{pid, started_at, lock_sha, hooks: {module: {loaded, patches: {name: {state: applied|inert|FAILED, why}}}}}` into `/run/litellm/hooks.json`; the 12 callback modules call `loaded(module)` at import, `chain_deadline`, `cooldown_bound` and `stream_deadline` record each LiteLLM patch; installed as an `{etc}` module row. Studio: `canvas_ui_tool.py` runs its 10 shims through `_run_shim`, which rewrites `rig-shims.json` (`{started_at, shims: {name: {state: applied|inert|failed, why}}}`, atomic, in `~/.openhands`, i.e. `/root/.openhands-canvas` on the host). `rig-update` reads both: LiteLLM verify fails on a configured callback that did not load, a record older than the proxy start, or any FAILED patch; canvas verify fails on any `failed` shim or a file older than the container; `status` adds a `hooks FAILED` / `shims FAILED` note and finding. A side with no recorder yet reports `instrumented: false` and no problem, so nothing is refused before the core is re-pinned and shipped. The L4 surface generator is not part of this step (L4 stays with t6). | the core pinned and installed on 104, then one proxy restart writes `hooks.json` (t5 or the next planned restart); the canvas file appears at the next canvas container start (t9) |

- t0, t1, t4 and t9 can go first.
- t2 and t3 need only t1. They establish the ledger and end the drift with no restart.
- t5 is the first live restart. t10 and t12 are the live moves.
- t11 waits for SU's s8 and s9. Until then the pin is still the one writer, through `pins/` (t1).

## 9. Risks and open questions

### 9.1 Risks

| # | risk | likelihood / impact | mitigation |
|---|---|---|---|
| R1 | **The first version move is in the `dump` class.** 1.99.0 -> 1.106.4 has renames, FK changes and unique indexes, so a rollback restores the dump and loses every row written since the backup | certain class / high | the one-start flow keeps the window short (staged timings on the card); the owner acknowledges at cut; t2/t3 put the ledger and the drift out of the way first, so the move changes one thing |
| R2 | **Two migrators**: a boot of 1.106.4 without the switch migrates by itself, or exits when prisma is not importable | high if missed / high | t1 before anything moves; preflight refuses without the switch; the lock keeps `extra_proxy`; L6 proves a boot leaves the schema alone |
| R3 | **Silent fail-open**: 8 core patches + 10 canvas shims "continue unpatched", and the evidence used to rotate away in 30 MB of logs | high / high | `hooks.json` and `rig-shims.json` per start, required in verify and soak (t4) |
| R4 | **Transitive drift**: an unlocked reinstall moves `openai`, `pydantic` or `google-cloud-aiplatform` under the core's patches | high / medium | the full lock with hashes (t1); L4 includes `openai` |
| R5 | Pins go stale at ~1.3 releases a day | high / medium | the settle filter + the `vulnerabilities` ring; `--off-pin` with recorded drift; a monthly refresh |
| R6 | A canvas format change makes rollback lossy for soak-time edits | medium / low | C5 makes it visible; replace-restore of the whole config set |
| R7 | Resources: serv1 8-9 GB available and overcommitted; 109 `/` 24 GB free with 16 GB stale; the stage canvas memory is unmeasured | medium / medium | the global Lock + the `MemAvailable >= 4 GB` and PSI gate; one stage at a time; t9 measures; image gc |

### 9.2 Open questions for the owner

| # | question | options | recommendation |
|---|---|---|---|
| Q1 | Where do the LiteLLM and canvas versions live? | **pins (full lock / digest) in the release manifests; the repo is the one writer from t1 on; `--off-pin` is the operator's recorded exception** / independent components with their own card | **manifest**: our hooks, patches and client tools are proven only with a pin; fresh installs get a proven lock; one record, one rollback |
| Q2 | When does a LiteLLM step pause live rooms? | **pause when it runs migrations or its staged gap exceeds 60 s; otherwise hold only** / always pause / never | **the data-driven rule**: the live boot is 11-12 s and the rooms' retries cover ~3 min; migrations and the index build are what can outlast them |
| Q3 | Settle age before a release becomes a candidate | **7 days, as a churn filter; staging is the safety check; a security advisory skips it** / 3 / 14 | **7 days** |
| Q4 | Do t1 (the schema switch + lock), t2 (ledger) and t3 (migrate-only drift repair) now, before any version move, each in a quiet hour? | **yes, in that order** / with the first upgrade | **yes**: none restarts the proxy, and each changes one thing |
| Q5 | Fix 1: the core's guarded override on prisma 0.15.0, or pin prisma 0.11.0? | **core override, prisma 0.15.0 kept** / pin 0.11.0 (then t6 must prove baseline, deploy and diff with its 5.4.2 CLI) | **core override**: 0.11.0 is LiteLLM's dev pin, stops at Python 3.11, and would swap the CLI under the ledger |
| Q6 | File the router `.message` issue upstream (text ready) and comment on #39117? | **yes** / no | **yes** |
| Q7 | Rollback policy | **net-diff class, deny by default: code-only only for allowlisted additive changes, otherwise dump restore with the lost-row count on the card; no spend carry in v1** / always restore the dump | **the class rule**. Note: the first move, to 1.106.x, is a dump-restore move |
| Q8 | Show "upstream has a newer version" on users' rigs? | **operator rig only** / every rig | **operator rig only** |
| Q9 | Other digest-pinned stacks (playwright-mcp, traefik, searxng) and Ollama | **independent `rig-update image` / `ollama` in v1** / manifest now | **independent in v1** |
| Q10 | The staging index-build timing needs a SpendLogs of 104's size (860 MB, 242k rows) | **synthetic rows of the same count on the throwaway** / a copy of 104's real rows on the throwaway, destroyed afterwards | **synthetic**: the timing depends on rows and width, not content, and no request data leaves 104 |

## 10. Deferred

- A wheelhouse and registry mirror on VM 105, for offline third-party installs.
- Staging on users' rigs.
- The other pinned images in the manifest (Q9).
- Automatic pin bumps.
- **Cut from v1 by the review:**
  - the spend-row carry;
  - the per-statement migration classifier (replaced by the net diff);
  - the two-version hooks leg and canvas-contract on both digests;
  - C6;
  - scanning paused rooms for removed tools;
  - the staged-file hash (replaced by the committed record);
  - the `update_drift` card (now a status note).
- **The legacy cleanup** (section 0.2) is its own task: a `rig-retired.conf` row; the unit file on 109 and in the repo;
  `LEGACY_OH_PORT`; `canvas-verify`'s legacy half; `oh-provision` step 4's legacy copy; OPERATOR rules. It is not a step of this
  design.

## Owner answers (2026-10-26)

- **Q1 where the versions live:** pins (the full lock, the digest) in the core and studio release manifests, the repo the one writer.
- **Q2 when a LiteLLM step pauses live rooms:** only when it runs migrations or its staged downtime is over 60 s; otherwise the hold alone.
- **Q4 t1, t2, t3 now, before any version move:** yes, in that order, each in a quiet hour (a dump before each).
- **Q3, Q5-Q10:** the recommendations stand: a 7-day churn filter (a security advisory skips it); fix 1 as a guarded core override, prisma
  stays 0.15.0; file the router issue upstream; net-diff rollback class, deny by default, no carry; "upstream has newer" on the operator's
  rig only; other images and Ollama independent in v1; synthetic rows for the staging index-build timing.
- The library consumer gate (a separate design) is set to `shadow` on 2026-10-26, `on` after a clean week.

## Review 1 (2026-10-26) and answers

The verdict was "revise": the structure stands. Every claim below was re-measured, read-only, before it was accepted.

**HIGH**

1. **H1: 1.106.4 migrates its own database at every boot.** Accepted, verified.
   - Re-measured:
     - `proxy_cli.py:1440` at v1.106.4 calls `prisma_cli_available()`, then `setup_database(use_migrate=…)` unless
       `should_update_prisma_schema()` is false; with no runnable prisma it exits 1.
     - 104's 1.99.0 probes `subprocess.run(["prisma"])` (`proxy_cli.py:1296`).
     - `start_request_log_index_build` is at `prisma_client.py:1012`; `_filter_migration_job_owned_drift` at extras
       `utils.py:532`.
     - `DISABLE_SCHEMA_UPDATE` appears 0 times on 104 and in the repo.
     - SpendLogs is 860 MB / 242k rows.
   - Answers:
     - the switch is a new first step (t1), in 104's `.env` and in `core/install.sh` (section 5.0);
     - c_migrate is upstream's migration job with the proxy stopped, or setup plus a separate concurrent index build (section
       5.2);
     - L6 diffs the full schema before and after a boot;
     - the drift rule uses the filtered diff (section 5.2).
2. **H2: the pin covered only the top level.** Accepted, verified: 104 has `google-cloud-aiplatform` 2.1.0, while 1.106.4's
   `google` extra says `>=1.133.0,<2.0`; `openai` 2.54.0 is unpinned. The pin is now the spec
   `litellm[proxy,extra_proxy,google]==V` plus a full lock with hashes from staging, committed in the core and installed from
   (L1, section 4.1, t1). L4 covers `openai`'s symbols.
3. **H3: the rollback classification and the spend carry.** Accepted, verified: 56 new migrations, including renames
   (`shadow_eval_typed_targets`, `rename_lens`), four FK changes and four unique indexes. Classification is now by the net
   `--from-schema-datamodel old --to-schema-datamodel new` diff, restricted to objects the old schema knows, deny by default,
   with unique indexes and enum `ADD VALUE` not additive (L2, section 5.3). The carry is cut; the card shows the lost-row count.
   The first move is in the `dump` class (R1).
4. **H4: t2 had to be migrate-only.** Accepted. The drift repair is t3: backup, hold, `migrate deploy` of the 5, filtered diff,
   release. No reinstall, restart or pause. The restart path is rehearsed separately after the lock exists (t5).

**MEDIUM**

1. **M1:** Accepted. Paused rooms continue after verify, and the soak runs with them live. A rollback sets the hold again and
   re-pauses first (section 4.2).
2. **M2:** Accepted, verified: docker `json-file` 10m x 3; the same day, 0 `patched` lines remained of the 10 seen in the
   morning. Health comes from per-start files: `/run/litellm/hooks.json` and `~/.openhands/rig-shims.json` (L5, C2, a new step
   t4 before the live moves).
3. **M3:** Accepted, verified: prisma 0.15.0 = CLI 5.17.0, 0.11.0 = CLI 5.4.2 with classifiers up to 3.11, and `prisma==0.11.0`
   is in `proxy-dev` only. Fix 1 becomes a guarded core override on 0.15.0 under L4/L5 (section 6, Q5 changed).
4. **M4:** Accepted, measured at 24 MB. The config set is everything except `agent-canvas/{conversations,bash_events}` and
   `cache`, restored by `rsync -a --delete` with the container stopped (section 7.3).
5. **M5:** Accepted. The stage canvas has a stage key with a tiny budget, MCP servers stripped, a scratch git repo, an explicit
   `OH_SECRET_KEY`, and the copy deleted afterwards (section 3.3).
6. **M6:** Accepted. `rig-update stage` takes the global Lock and gates on `MemAvailable >= 4 GB` and `memory_pressure()`; one
   stage at a time; t9 measures the stage canvas (live 3.65 GiB measured).
7. **M7:** Accepted. C6 is dropped.

**LOW**

1. **L1:** Accepted, verified: `CONFLICT_TOOL_SPEC` (merge/conflicts.py) and `NEED_TOOLS_SPEC` (needtools.py) were missing from
   rev. 1's list. The list is derived by grep (C3).
2. **L2:** Accepted, verified: 11-12 s live boots on 1.99.0. Q2 is now based on whether the step migrates (or exceeds a 60 s
   staged gap), not on the boot (section 7.1).
3. **L3:** Accepted. The env is built in a side dir and renamed into place with the proxy stopped; no `--force` under a running
   proxy (sections 4.2, t5).
4. **L4:** Accepted. The staged record is committed beside the pin; no serv1-file hash (section 3.3).
5. **L5:** Accepted. `migrate status` exempts `ledger_ahead` after a code-only rollback (section 5.2).
6. **L6:** Accepted. Staging, not age, is the safety check; the settle rule is a churn filter (sections 1, 2).

**CUT FROM V1:** all accepted (section 10). The two-version hooks leg goes because of the one-start order: files and components
are stopped, written and started together, and rolled back the same way, so no mixed state runs (section 4.2).

**ADD:** all accepted:
- the schema switch + full lock before the drift repair (t1);
- durable shim and hook state before the live moves (t4);
- until SU s8/s9 exist, `rig-update litellm|canvas` installs the pin from `pins/`, installed by rig-ship from the manifests, as
  the one writer, with `--off-pin` recorded as drift (section 4.1, t1).

## Appendix: sources

- `devtools-stacks/host-scripts/rig-update`:
  - `GATEWAY` agent 412-1024 (`ledger` 479, `patched` 530, `c_baseline` 674, `c_stage` 753, `c_backup` 802, `c_install` 839,
    `c_migrate` 856, `c_verify` 910, `c_rollback` 958);
  - `DEVTOOLS` 1027-1276;
  - `Lock` 1522, `memory_pressure` 1538, `wait_idle` 1575, `cmd_status` 1749 (finding rule 1768-1775), `cmd_litellm` 1820,
    `cmd_image` 1986.
- `core/litellm/litellm-local-fixes`; `core/litellm/chain_deadline.py` 280-391 (`_common_utils` 335); `core/install.sh`
  149-227.
- `rigcore`: `dispatch.py:1534`, `outcome.py:66`, `review/verdict.py:31`, `merge/conflicts.py:33`, `needtools.py:28`;
  `common/quiescehold.py`; `rig/rig-layout` `pause_steps` 500.
- `devtools-stacks/agent-canvas/compose.yaml`, `ROLLBACK-20260922-1500.md`; `canvas-workspace/rig-tools/canvas_ui_tool.py`;
  `host-scripts/oh-provision`, `oh-apply-config`, `canvas-*`, `oh-hooks-apply`.
- Upstream at v1.106.4, read from serv1: `litellm/proxy/proxy_cli.py` 1425-1525; `litellm/proxy/db/prisma_client.py` 985-1040;
  `litellm-proxy-extras/litellm_proxy_extras/utils.py` (532, 1387); `pyproject.toml` (extras 105-116, 157; `proxy-dev` 250-252);
  the migrations listing (213); each new `migration.sql`; prisma-client-py 0.11.0 `_config.py` and PyPI metadata; issues
  #39114/#39117; the ghcr tag digests; OpenHands releases.
- Hosts, read-only, 2026-10-26:
  - serv1: `rig-update status`, both dry runs, `history.tsv`, md5s, `pct config 104/109`, `pvesm`, `/proc/meminfo`, PSI;
  - 104: uv receipt, dist versions, the prisma `_config.py`, the 1.99.0 `proxy_cli.py`, key names of `config.running.yaml`,
    `grep -c DISABLE_SCHEMA_UPDATE`, journal start lines, DB and SpendLogs size;
  - 109: compose and its diff, image labels, docker log config, `[rig]` line counts, `docker stats`, state sizes, the
    `openhands-serve` state.
