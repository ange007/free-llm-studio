---
id: rig-gate-2026-10-12-a-broken-base-burns-rooms-forever
project: free-llm
source: measurement
severity: major
status: done
resolved_on: 2026-10-12
outcome: "a base that does not load its suite is measured, announced once, held by the dispatcher, told to running rooms, and no round is charged to a room for it"
evidence:
  - "kontrl master had a PHP parse error from 2026-09-29 (a049dad, room kontrl-tariff-34) to 2026-10-12 (b8900ff): tests/Unit/Tariff/BenefitsFieldTest.php:96, PHPUnit exit 255 before any test. Four rooms of kontrl-e2e-61-s0 (3f81a39d, 66c898ba, 00a2b3d1, e580220f) looped: forbidden to edit out of scope, the reviewer demanded that edit."
---

# Change

- `result.load_failure(said)` names a run that died while loading (`file:line message`, project-relative so a room's tree and
  the canonical checkout read the same); `result.crashed` is a non-zero exit with no test reported.
- `onbase.failures_on_base` marks such a base run `broken`; `onbase.base_broken` / `recheck_broken` ask it (`runner` php
  measures a library by its phpunit).
- `rigcore.basebroken`: a room run that crashed with the very same load failure is the base's. The gate records
  `test_base_broken` (not green, not red: not measured, with the base named), `check_gate_run` records `check_base_broken`
  and does not call the check red. `announce` raises ONE rig notice per (project, base head, failure) and tells the project's
  running rooms it is not theirs to fix (no out-of-scope edits).
- rig-autodispatch holds the project (code `base_broken`, panel line and unblock text in `rigcore.panel.holds`) until a
  re-measure of the base loads again (every 10 minutes, within the tick's one base-suite budget); the note then clears.
- A fix round charged while the room's gate says base-broken is given back (`fixbudget.refund(counted=False)`, not counted
  against the refund cap) and the review round is flagged `base_broken`, which the ladder does not count as a rejection.
