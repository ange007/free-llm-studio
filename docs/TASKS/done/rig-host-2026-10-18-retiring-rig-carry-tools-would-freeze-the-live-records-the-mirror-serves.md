---
id: rig-host-2026-10-18-retiring-rig-carry-tools-would-freeze-the-live-records-the-mirror-serves
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "docs/research/2026-10-18-core-as-a-dependency-design.md step 1c says to retire `rig-carry-tools` and its timer on serv1 when `core/`
    is pinned. The unit is `rig-carry-tools.timer` (enabled, active, hourly; last run 2026-10-18 18:16) with `rig-carry-tools.service`
    (oneshot, /usr/local/bin/rig-carry-tools, 1 min 17 s CPU per run)."
  - "The script carries two lists. TOOLS: live 104 tools copied into the mirror's devtools-stacks/litellm/<tool> (what core/ replaces).
    FILES: config.yaml providers.yaml providers-registry.json health.json usage.json guard.json bench.json bench-big.json
    quality-index.json reliability.json model-catalog.json - the gateway's live-state records, not core files."
  - "Readers of those records through the mirror path /mnt/mega/free-llm/devtools-stacks/litellm/: guard.json by
    devtools-stacks/host-scripts/room-outcome-audit:74 and canvas-lane-follow:79; config.yaml by rig-autodispatch:211; usage.json by
    rig-autodispatch:190 and the oh-telegram compose mount (compose.yaml:95); quality-index.json by compose.yaml:98 and
    rigcore/review/independence.py:40."
  - "Other carriers exist only for some: provider-request-carry (serv1) writes providers-state.json and health.json,
    litellm-usage-push writes usage.json. config.yaml, providers.yaml, guard.json, bench.json, bench-big.json, quality-index.json,
    reliability.json and model-catalog.json have no carrier but rig-carry-tools."
acceptance: "When the old devtools-stacks/litellm tool copies are deleted (design step 2), rig-carry-tools no longer carries tools
  (TOOLS is empty; providers-registry.json leaves FILES, its source being core/litellm) and still carries the records: proven by
  `systemctl start rig-carry-tools.service` on serv1 with a clean journal, the mirror's guard.json, config.yaml and quality-index.json
  newer than the run, and no `devtools-stacks/litellm/<tool>` file recreated in the mirror's git status. The timer is disabled only
  in a later change that first gives each remaining record its own carrier (or moves the readers off the mirror), and
  docs/OPERATOR.md's 'Switching the gateway to the pinned core' names that order."
generated_by: measurement
proposed_on: 2026-10-18
priority: P2
estimate_h: 2
---

The switch procedure in docs/OPERATOR.md (step 1c) records the plan: shrink the carrier at step 2, do not disable it. This file holds
the evidence so the step-2 change does not read the design's "retire" as "disable the timer".

## Closed 2026-10-19

Done by core step 2 (merges d74bb95b (archive: «Merge installed into feat/core-step2»), 06:08, and the pins 54eea541 (archive: «core: pin 8b9f4734») and bd1299c1 (archive: «core: pin 4b205774»), 2026-10-19): `devtools-stacks/host-scripts/rig-carry-tools` has `TOOLS="${RIG_CARRY_TOOLS-}"` (empty) and `providers-registry.json` is out of `FILES` (10 records left);
devtools-stacks/litellm holds no tool copies; docs/OPERATOR.md (lines ~473-488) states the order (shrink at step 2, disable the timer only after each record has its own carrier). Live on serv1, read-only 2026-10-19: `/usr/local/bin/rig-carry-tools`
has the repo md5 (7e20fb99), the unit ran at 15:18 EEST with exit 0 and "carried 10 file(s) from 104 ... (0 skipped as stubs)", the mirror's config.yaml, guard.json and quality-index.json were rewritten at 12:33 UTC, and the mirror checkout's status of
devtools-stacks/litellm shows only record files (bench*, config.yaml, guard.json, health.json, model-catalog.json, providers*, quality-index.json, reliability.json, usage.json, measured-rating.json), no tool file.
The timer is intentionally left enabled.
