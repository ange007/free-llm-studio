---
id: free-llm-core-2026-10-26-contract-md-carries-the-level-table
project: free-llm-core
source: operator
severity: minor
priority: P2
estimate_h: 1
depends_on: []
evidence:
  - "core 5f9363c9, `docs/contract.md` line 12: «Current: version 1 for usage.json and guard.json». The producer in the same commit, `litellm/model-usage-json` line 49, says `CONTRACT_VERSION = 2`, and the rig's copy of the document says version 2 (2026-09-15, `failures[].message`, `lane_on`). The rig's consumer `litellm-usage-push` refuses any other number. The core's copy is the stale one: its section 2 also shows `enabled` where the producer writes `lane_on`."
  - "docs/design/2026-10-25-self-update-from-release-tags.md, section 3 and step s1: the contract gets ONE level number, carried by `release.toml` (`contract = N`), and a table that says what level N is; the studio's copy of the document becomes a pointer to the core's."
  - "The rig side is done in studio `docs/contract.md` section 0 and `tests/test_contract_level_2026_10_26.py`, which compares every producer's and consumer's constant with the table."
acceptance: "Core `docs/contract.md` opens with the section `## 0. The contract level`, byte-for-byte the table of the studio's section 0 (columns: file, `version`, written by, read by; rows usage.json 2, guard.json 1, health.json 2, model-watch report 2; the paths name the files of the CORE repo, so `devtools-stacks/...` readers become `a consumer outside the core`), and states `level 1`. Its sections 2 and 3 are brought to what the producers write (usage.json version 2, `lane_on`, `failures[].message`, `lanes`, `cooldowns`, `served`). The core has `release.toml` at its root (`product = \"free-llm\"`, `version = \"0.0.0\"`, `contract = 1`, `engine = { writes = 1, reads = [1] }`, `side_effects = []`). A core test reads the section-0 table and fails when a producer's constant (`model-usage-json CONTRACT_VERSION`, `model-guard`'s `\"version\"`, `model-health VERSION`, `model-watch REPORT_VERSION`) is another number. The studio then pins the core with `rig/core-pin`; its `tests/test_contract_level_2026_10_26.py::test_the_cores_copy_states_the_same_usage_version_once_the_pin_carries_the_table` stops skipping and passes, and the studio's `docs/contract.md` becomes a pointer to `core/docs/contract.md`."
generated_by: operator
proposed_on: 2026-10-26
---

# The core's contract.md carries the level table and says usage.json is version 2

The rig and the core disagree about `usage.json`: the core's document says version 1, its producer writes 2. Self-update from release tags needs one
level number (`release.toml` `contract`) and a table behind it. The studio holds the table now (s1, rig side); the core's copy has to say the same
and gain a `release.toml`, so the core can cut tags (task `free-llm-core-2026-10-26-release-lib-and-tools-release`).
