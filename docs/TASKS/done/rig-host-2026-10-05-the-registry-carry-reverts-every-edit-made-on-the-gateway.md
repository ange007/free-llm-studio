---
id: rig-host-2026-10-05-the-registry-carry-reverts-every-edit-made-on-the-gateway
project: free-llm
source: measurement
severity: important
depends_on: []
evidence:
  - "Live `/etc/litellm/providers-registry.json` on 104 has md5 1b879a02..., mtime 2026-10-05 14:29:32, and is byte-identical to the four
    `.bak-*` copies made by earlier installs (`.bak-github-copilot-last-hope`, `.bak-provider-map`, `.bak-modelscope-ai`). Every install
    that edited the file was undone, so the content the live file holds is the one from 2026-10-03 22:33 UTC."
  - "`provider-request-carry` (hypervisor, `provider-request-carry.timer`, `OnUnitActiveSec=2min`) does `pct pull 109
    $MIRROR/docs/providers-registry.json` and `pct push 104 ... /etc/litellm/providers-registry.json` on every run (step 1, lines 32-34
    of devtools-stacks/host-scripts/provider-request-carry). The source is the MEGA mirror's `docs/` copy, which in 109 is the file of
    2026-10-03 22:33 (md5 1b879a02...); the same mirror's devtools-stacks/litellm copy is the same stale file."
  - "The live file therefore lacks what `provider_map` reads since b525c8b (archive: «provider_map: one reader of the registry for the gates, the planner…»): `route_prefix` (ollama, the generic `openai/` entry),
    `owns_bare_prefix`, `hosts`, `store_basket` and the `adapter` blocks (google `day_zone`, ollama `num_ctx`, `reset: calendar_month`),
    plus `discover: copilot`, and carries ModelScope's `api_base` `.cn` with `access: account_blocked` (repo: `.ai`, `free_with_account`,
    commit 9ca8057 (archive: «fix: ModelScope points at the international API; the account is no…»)). Neither `provider-discover --write` nor any other gateway tool writes this file; they only read it."
  - "The repo has two copies of the registry (docs/ and devtools-stacks/litellm/); commit 9ca8057 (archive: «fix: ModelScope points at the international API; the account is no…») changed only the second, so
    tests/test_provider_fields.py::test_the_two_registry_copies_are_identical failed at origin/main 856ced3 (archive: «chore: delete 290 spent one-off scripts in rig/; a one-off install…»)."
acceptance: "After one carry cycle (2 minutes) `md5sum /etc/litellm/providers-registry.json` on 104 equals the repo's
  devtools-stacks/litellm/providers-registry.json, a manual edit made there is not undone, and there is ONE registry file in the repo."
generated_by: tools-inherited investigation
proposed_on: 2026-10-05
---

# The registry carry reverts every edit made on the gateway

## Why
The panel host owns the registry (it validates requests against it) and the carry copies it to the gateway every two minutes. The copy
it reads is a MEGA-synced file that has not moved since 2026-10-03, so the gateway runs on a registry two days older than the repo, and
any edit made there (the ModelScope `.ai` endpoint included) disappears within two minutes. This commit syncs docs/providers-registry.json
to the devtools-stacks copy in the repo, which fixes the repo side only; the mirror in 109 has to receive it.

## What changes
1. Find why the mirror's two copies stopped updating on 2026-10-03 (MEGA sync, or the hypervisor reading a path that is not the live tree).
2. Keep ONE registry file in the repo and make the carry read that one, so a test cannot be the only thing that notices two copies.
3. Make the carry refuse to push a file that is older than the live one (compare a `version`/mtime), and say so in its output.

## Out of scope
The registry's content (ModelScope's access flag is the owner's decision).

## Status 2026-10-05
Done on the branch, not installed: `provider-request-carry` no longer moves the registry; `litellm-usage-push` carries the gateway's installed
`/etc/litellm/providers-registry.json` to the panel's mirror and `review-server` reads that copy (the checkout's docs/ copy is the fallback).
The repo keeps two registry copies, identical (tests/test_registry_has_one_installed_copy.py); merging them into one file is still open.
Install order: `rig/quota-one-state-hypervisor.py` FIRST (or the old carry reverts the new registry within 2 minutes), then the gateway.

## Closed 2026-10-11

Fixed by 6640a5f3 (archive: «feat: one quota state, one lane-membership setting, a /providers card…») (the registry-carry fix) and the quota/lane-membership work: there is ONE registry file in the repo (devtools-stacks/litellm/providers-registry.json) and its md5 equals /etc/litellm/providers-registry.json on 104 (4e2ab2b892b77475379a82295ff4e98d, checked 2026-10-11).
