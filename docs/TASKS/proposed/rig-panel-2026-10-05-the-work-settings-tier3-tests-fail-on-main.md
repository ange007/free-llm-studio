---
id: rig-panel-2026-10-05-the-work-settings-tier3-tests-fail-on-main
project: free-llm-studio
source: measurement
severity: minor
depends_on: []
evidence:
  - "tests/tier3/test_settings_work_page.py: 8 of 16 fail at origin/main 4437c17 (archive: «feat: bash_events are pruned daily by rig-worktree-gc; clean-up…») in a 109 slot (rig-test-env, slot `provbase`): the work group lists
    'Підтверджувати самому до ризику' (the auto-confirm knob) that the test's expected list of knobs does not have, and the autostart mode list has
    'never' and two more entries the test expects as ['off', 'dry run', 'on']."
acceptance: "tests/tier3/test_settings_work_page.py passes in a 109 slot at the commit that fixes it."
generated_by: provider-quota branch (found while proving a panel change)
proposed_on: 2026-10-05
priority: P2
estimate_h: 0.5
triage: "tests/tier3/test_settings_work_page.py vs registry; not run (no local test runs). Unverified (2026-10-13)"
---

# The work-settings tier 3 tests were not updated when the auto-confirm knob and the autostart modes landed

## Why
The branch that adds the truthful /providers card touches no settings file, yet tier 3 shows 8 failures in this file; the same 8 fail on a clean
origin/main. The expected lists in the test are older than the settings registry.

## What changes
Update the expected knob list and the autostart mode list to what `rigcore/panel/settings.py` and the registry give now, or derive them from the registry.

## Out of scope
The settings themselves.
