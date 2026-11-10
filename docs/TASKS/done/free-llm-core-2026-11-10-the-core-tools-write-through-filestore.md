---
id: free-llm-core-2026-11-10-the-core-tools-write-through-filestore
status: done
resolved_on: 2026-11-10
project: free-llm-core
source: operator
severity: moderate
priority: P2
estimate_h: 3
depends_on: []
evidence:
  - "Studio `tests/persisted-writes-ratchet.json` after the 2026-11-10 batch: 177 direct write sites left, 57 of them in the pinned core (core 5593a65b). Each core file has a `why` entry naming the change below."
  - "The core already has `lib/filestore.py` (byte-equal to the studio's `rigcore/common/filestore.py`, `try_lock`, `atomic_write`, `write_json`, `move`), and `litellm/gateway_store.py` and `litellm/modelplan-install` import it; the tools below carry their own copy of the same write."
  - "Whole-run locks written out by hand (`io.open(LOCK, 'w')` + `fcntl.flock(LOCK_EX | LOCK_NB)`): `litellm/litellm-reload:325`, `litellm/model-guard:1109`, `litellm/model-refusals:459`, `litellm/model-repair:470`, `litellm/quota-replan:338`, two in `litellm/copilot-signin:157,238`."
  - "Private tmp + replace: `litellm/caller_classes.py:158-167`, `litellm/litellm-engine-watch:229-233` (mode 0640), `litellm/copilot-signin:106-108` (state), `litellm/model-catalog:342` (cache, written in place), `litellm/modelplan/write.py:629` (config.yaml.proposed, in place), `litellm/provider-apply:1369-1381` (relay result files and the rename into the corner)."
  - "provider-map s08 rest: `litellm/provider-discover:528` reads the keyword `discover: copilot`, a provider name as a code path; the registry's `adapter.signin` already says which accounts list through a sign-in."
acceptance: "In the core, `grep -nE \"fcntl.flock|os.replace|tempfile.mkstemp\" litellm/litellm-reload litellm/model-guard litellm/model-refusals litellm/model-repair litellm/quota-replan litellm/caller_classes.py litellm/litellm-engine-watch litellm/model-catalog litellm/modelplan/write.py` prints nothing (each uses `filestore.try_lock` / `atomic_write` / `write_json`), provider-apply's relay results go through `write_json` and `move`, and `provider-discover` lists a provider through its signed-in account when its registry entry has `adapter.signin` (no `discover: copilot` keyword; the registry entry loses it). Core tests cover a held lock answering `another pass is running` and a torn write leaving the old file. After `rig/core-pin`, the studio's `tests/persisted-writes-ratchet.json` falls by the sites removed and their `why` entries go."
generated_by: operator
proposed_on: 2026-11-10
---

# The core's tools write through filestore, and discovery reads the sign-in from the adapter

The studio routed its own write sites through `filestore` on 2026-11-10 (rig-core-2026-10-07-every-store-gets-one-entry-and-exit-point, steps
6-11). The core's are listed in the studio's ratchet with a reason that points here: the pinned copy is read-only in the studio, and the batch had
one test run, which does not run the core's own suite.

## What changes
- The five whole-run locks and the two in `copilot-signin` become `filestore.try_lock(LOCK)` (None: "another pass is running").
- The private tmp + replace writes become `filestore.atomic_write` / `write_json` (litellm-engine-watch keeps mode 0640, the proposed config
  keeps the live file's mode), provider-apply's relay result and corner rename become `write_json` and `filestore.move`.
- `provider-discover` decides "lists through the signed-in account" from `provider_map.signin(entry)`, and the `discover: copilot` line leaves
  the registry entry.

## Out of scope
- `model-plan-replay` (a scratch replay tree), `model-score`'s `/tmp` case file, `identity-shadow --json` (an output file the operator names),
  `litellm-local-fixes` (it patches the installed LiteLLM package) and `pkginstall.py` (the installer's release swap): they are no stores and
  keep their writes, with their reason in the studio's ratchet.

## Outcome (2026-11-10)

Done in the core (branch `feat/core-filestore`, three commits): the five whole-run locks and the two in `copilot-signin` are `filestore.try_lock`; `caller_classes`,
`litellm-engine-watch` (mode 0640), `copilot-signin`'s state file, `model-catalog`'s cache and the planner's `config.yaml.proposed` (the live file's mode) are
`atomic_write` / `write_json`; provider-apply's relay results are `write_json` and the poison corner `filestore.move`. `copilot-signin` keeps three direct
writes (LiteLLM's two token files and its append-only poll.log). The grep of the acceptance prints nothing. `provider-discover` lists through the account when the
registry's `adapter.signin` names a `listing` module (github_copilot: `copilot_quota`; openai_codex has a sign-in and no listing, so it is listed as its class says);
the `discover: copilot` keyword is gone from the registry. Core test: `tests/core-writes-through-filestore.py`. Ratchet: core 57 -> 33, total 177 -> 153.
