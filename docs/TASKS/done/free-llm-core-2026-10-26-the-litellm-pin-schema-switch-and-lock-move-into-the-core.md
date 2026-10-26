---
id: free-llm-core-2026-10-26-the-litellm-pin-schema-switch-and-lock-move-into-the-core
project: free-llm-core
source: operator
severity: major
priority: P2
estimate_h: 3
depends_on: [free-llm-core-2026-10-26-release-lib-and-tools-release]
evidence:
  - "Design docs/design/2026-10-26-third-party-updates-litellm-openhands.md (studio), section 5.0 and step t1: LiteLLM 1.106.4 runs `PrismaManager.setup_database(use_migrate=True)` at every boot (`proxy_cli.py:1440`) unless `DISABLE_SCHEMA_UPDATE` / `disable_prisma_schema_update` is set, and exits 1 when prisma is not importable. 1.99.0 (`proxy_cli.py:1296`) only probes `subprocess.run([\"prisma\"])` and never migrates on the unit's PATH."
  - "`grep -c DISABLE_SCHEMA_UPDATE` = 0 in core/install.sh (core 5f9363c9) and 0 in 104's /etc/litellm/.env (2026-10-26). install.sh writes .env by `printf ... >> \"$ETC/.env\"` (install.sh:180, :262, :310, :347): no step sets a non-secret proxy switch, and nothing merges a new key into an existing rig's .env."
  - "The studio carries the LiteLLM pin as an INTERIM table: studio release.toml `[third_party.litellm]` (spec `litellm[proxy]==1.99.0`, with prisma + google-cloud-aiplatform, python 3.12, migrations.head 20260819000000_shadow_eval_max_budget, drift_allow []) and the lock `devtools-stacks/rig-update/pins/litellm.lock` (131 packages, `rig-update litellm --freeze-lock` of 104's live env on 2026-10-26; rebuilt into a scratch venv on CT 109 with `uv pip install --require-hashes --no-deps`, `uv pip freeze` equal to 104's, 10 s)."
  - "rig-update on serv1 refuses a component pinned in BOTH manifests (`load_pins`: one writer), and rig-ship already maps core/release.toml -> serv1 /usr/local/lib/rig-update/pins/core.toml and core/litellm/litellm.lock -> the same pins/litellm.lock the studio's copy installs (CORE_TO_OLD row)."
acceptance: "(1) `install.sh` writes `DISABLE_SCHEMA_UPDATE=true` into $ETC/.env through lib/envfile.py's `set_values` (never printf >>), on a fresh install AND on a re-run over an existing .env, idempotent (a second run changes no byte; `grep -c '^DISABLE_SCHEMA_UPDATE=' /etc/litellm/.env` == 1), keeping every other line and the 0600 mode, printing no value. (2) The core's `release.toml` carries `[third_party.litellm]` with the studio's interim keys (spec, with, python, lock = \"litellm/litellm.lock\", staged, migrations, drift_allow) and `litellm/litellm.lock` byte-equal to the studio's devtools-stacks/rig-update/pins/litellm.lock at the commit that pins this core. (3) The studio commit that pins that core (rig/core-pin) deletes `[third_party.litellm]` from the studio's release.toml and devtools-stacks/rig-update/pins/litellm.lock in the same commit; `rig/rig-ship --plan-only` of it shows serv1 pins/core.toml written and pins/litellm.lock unchanged (byte-equal), and `rig-update litellm --dry-run` on serv1 names `pin: litellm[proxy]==1.99.0 ... from /usr/local/lib/rig-update/pins/core.toml` and `the live environment agrees with it`. (4) A core test runs install.sh's env step twice on a temp ETC holding a .env with two secret keys: one assignment, the secrets byte-equal, mode 0600, and no secret on stdout."
status: done
resolved_on: 2026-10-26
generated_by: the agent that built the t1-t3 tooling of the third-party updates design
proposed_on: 2026-10-26
---

# The LiteLLM pin, the schema switch and the lock move into the core

**Why.** LiteLLM from some release after 1.99.0 migrates its own database at every boot. The design makes the updater the one
migrator, and the switch that turns the proxy's own migration off has to be on every gateway before any version moves: on 104 now
(the studio's `rig-update litellm --schema-switch`, interim) and on every new rig (this task). The pin that says which LiteLLM a
gateway runs belongs to the core (design 4.1, Q1 answered: the core's manifest); the studio carries it only until the core can.

**What changes in the core.**
- `install.sh`, the env step (after the database step, before the units): `DISABLE_SCHEMA_UPDATE=true` through `lib/envfile.py`
  (`set_values`, backup suffix of your choice), on fresh installs and re-runs alike. The same step is where later non-secret proxy
  switches go; it never prints a value.
- `release.toml` gets `[third_party.litellm]` (the keys above; the lock path is relative to the core root), and `litellm/litellm.lock`
  is the studio's file as committed. Regenerate it with `rig-update litellm --freeze-lock FILE` on serv1 when the pin moves; never by hand.
- Out of scope here: installing FROM the lock and the migration job instead of `db push` (`free-llm-core-2026-10-26-install-pins-litellm-and-prisma-and-never-db-pushes`,
  design t7), and the guarded prisma override (t6).

**The studio side, same pin commit.** Delete the interim table and the lock (a pin has one writer; rig-update refuses both), and
nothing else: rig-ship's rows already route the core's two files.

## Done note (2026-10-26)

Core side pushed as caf8781, pinned by the studio as 40c29b31 (rig/core-pin). The studio commit on branch t7-studio deletes the interim
table and the lock; rig-update reads the pin from the installed core.toml and the lock from the pins dir (one rule for both manifests).
Live dry run (temp copy, read-only): `pin: litellm[proxy]==1.99.0 ... from .../pins/core.toml`, `the live environment agrees with it`.
