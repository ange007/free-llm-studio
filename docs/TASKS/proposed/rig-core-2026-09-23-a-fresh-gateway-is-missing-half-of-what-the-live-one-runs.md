---
id: rig-core-2026-09-23-a-fresh-gateway-is-missing-half-of-what-the-live-one-runs
project: free-llm-studio
source: measurement
severity: moderate
evidence:
  - "Measured 2026-09-23 by a read-only diff of the live gateway (LXC 104) against LXC 111, which was
    built from nothing by install.sh after commit f6a5421 (archive: «fix: install.sh builds a working gateway from nothing again, and…»). /etc/litellm has 145 files on 104 and 15 on
    111. Only providers-registry.json, rpm_gate.py and strip_thinking.py are identical."
  - "install.sh:150 copies every file in devtools-stacks/litellm/* into /usr/local/bin, including the
    .py, .json, .yaml and .conf files. /usr/local/lib/free-llm does not exist on a fresh host, so
    these tools fail there: model-guard, model-prune, model-refusals, model-watch, model-widen,
    model-context-bench and openrouter-tools-declared."
  - "These units run on 104, and install.sh does not install them:
    - rig-api, rig-health, rig-notify@;
    - litellm-engine-watch, litellm-snapshot, model-bench-refresh;
    - the notify-on-failure drop-ins;
    - litellm's MemoryMax / MemorySwapMax / TimeoutStopSec drop-ins (92-memory-max.conf and
      90-timeout-stop.conf).
    Several of these are not in the repository at all. `cooldown_bound.py` is a callback the live
    config loads, but install.sh neither installs nor wires it."
  - "Fresh-host defaults that differ silently:
    - the container timezone is UTC, while 104 runs Europe/Kyiv, so every calendar timer runs 3 h off;
    - git is not installed, although litellm-snapshot commits /etc/litellm;
    - node is not installed either.
    install.sh also enables `model-watch-notify.timer`, which already runs on the devtools host, so a
    second gateway would send duplicate notices."
  - "104 has no `_prisma_migrations` ledger. Its schema was pushed directly through the 1.98 and 1.99
    upgrades. A fresh install has 171 finished migrations. So moving 104's data onto a fresh install
    of a newer LiteLLM means running migrations against a full database with no ledger, and that has
    never been tried."
acceptance: "a gateway built by install.sh from nothing runs every model-* tool without an import
  error, has the same set of enabled units and drop-ins as the live gateway (less the ones marked
  rig-specific, listed by name), wires all three callbacks, and runs its timers in a stated timezone -
  proven by building one on a throwaway container and diffing enabled units, drop-ins and
  `model-* --help` exit codes against 104; plus a written decision on 104's missing migration ledger
  (baseline it with `prisma migrate resolve`, or document why not) before the next LiteLLM upgrade."
generated_by: measurement
proposed_on: 2026-09-23
priority: P2
estimate_h: 1
triage: "narrowed: install.sh sets no timezone, git not in PKGS (litellm-snapshot needs it), no fresh-build diff of units vs 104 (2026-10-13)"
---

# A fresh gateway is missing half of what the live one runs

The owner decided on 2026-09-23 to keep the gateway in LXC 104, cleaned in place, rather than migrate
it to a fresh container. The inventory taken for that migration is still the best map of the distance
between "what install.sh builds" and "what the rig actually runs". That distance is what a new user of
free-llm-core pays on day one.

The ledger item matters even with no migration planned. The next LiteLLM upgrade on 104 runs its
migrations against that same database with no ledger.

## The ledger decision (2026-09-23, rig-update)

**Baseline it, and only with proof.** `rig-update litellm` does this as its first step, before it waits
for idle and before any downtime. It was measured on a throwaway (CT 190) holding a `pg_dump
--schema-only` of 104 and litellm 1.99.0, as on 104:

* the live schema is **not** a prefix of the 157 migrations of litellm_proxy_extras 0.4.89. It is 152
  of them. The five missing ones are from 14-19 August (`add_proxy_worker_heartbeat`,
  `shadow_eval_multi_key`, `add_daily_guardrail_usage_units`, `add_shadow_eval_stopped_by`,
  `shadow_eval_max_budget`), while `20260818000000_add_spend_log_timestamps` is present. So 104 runs 1.99.0
  on a schema that lacks two tables and four columns of its own `schema.prisma`;
* those 152, deployed into an empty shadow database, give a `prisma migrate diff` against the live
  schema that is empty. Only they are `migrate resolve --applied`. The five stay pending and the upgrade's
  own `migrate deploy` applies them together with the new version's migrations;
* the unit's PATH has no `prisma` CLI, so LiteLLM never migrates on boot on 104 ("DATABASE_URL found in
  environment, but prisma package not found", 61 times in two days). The upgrade has to migrate by
  itself, and now does.

The rest of this task (units, drop-ins, callbacks, timezone) is untouched.

## Triage note (2026-10-13)

Scope narrowed by the verifier (2026-10-13): callbacks, drop-ins, units and ledger decision are done (f6a54213 (archive: «fix: install.sh builds a working gateway from nothing again, and…»), 6ec00362 (archive: «drill: the gateway rebuilds from zero plus state; fix install.sh and…»), install.sh:198-249). Still unmet: (a) 'runs its timers in a stated timezone' - install.sh sets none and the model-* timers use OnCalendar; (b) git is not in PKGS (install.sh:71) though litellm-snapshot commits /etc/litellm; (c) the diff of enabled units and `model-* --help` against 104 on a fresh build. The 10-05 drill was a rebuild from saved state, not a fresh build.
