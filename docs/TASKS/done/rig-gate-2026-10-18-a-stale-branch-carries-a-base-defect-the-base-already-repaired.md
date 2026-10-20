---
id: rig-gate-2026-10-18-a-stale-branch-carries-a-base-defect-the-base-already-repaired
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "Room 3f81a39d (kontrl-e2e-61 s0), measured 2026-10-18 on CT 109: its branch (merge-base 0e503d00) still holds `tests/Unit/Tariff/BenefitsFieldTest.php` with the unescaped quote on line 96, so PHPUnit dies while loading the suite (exit 255, no test reported) and the check has been red since 2026-10-12."
  - "The canonical base head is now 86b6c64 (2026-10-17) and holds a DIFFERENT blob of that file (HEAD:...BenefitsFieldTest.php is 8ffa9284, the branch's is 79429083): the base was repaired after the room branched. This is not a red base; `gate.basered.same_on_base` says False, so the gate does not park the task for the owner (nothing for the owner to fix)."
  - "What nobody does: refresh the room's branch from the base. The room may not edit the file (outside its FILES), so the check stays red and the audits keep saying NOT complete."
acceptance: "a red check whose failure is a file that is OUTSIDE the task's FILES and DIFFERS on the base head from the room's branch (`basered.same_on_base` False) gets the branch refreshed from the base (merge or rebase through the rig's own conflict path, no model call), the check is measured again on the new head, and the record says why; shown on a fixture where the base repaired the file after the room branched: the check turns green without any edit by the room."
generated_by: measurement
proposed_on: 2026-10-18
priority: P1
estimate_h: 3
status: done
---

# A stale branch carries a base defect the base already repaired

`gate.basered` (fix/gate-base-red) parks a task whose check is red because of a base defect the base STILL has. When the base has
repaired it since the room branched, the branch is stale: the rig should bring the base's repair into the branch itself.

## Triage close (2026-10-18)

Closed against the installed line on 2026-10-18 after checking every acceptance item against the code and its test.

## Extension: the full suite run (2026-10-18, branch fix/stale-branch-base-defect)

The close above covered a task CHECK that dies loading a file. The full suite run had no such path. Measured on room a1fa90f1 (kontrl-api-41, CT 109,
`run-snapshots/a1fa90f1-...goal.json` and `/var/lib/rig/sk-raw/1381.txt`): the branch (merge-base 8f08c57, 5 commits behind master) changed 3 files; its
run was `Tests: 27 failed` - `MassAssignmentException` (`company_id`) in 8 tariff test files (TariffOrdersTest, BillingWebhookTest, EnforceTariffExpiryTest,
TariffOrdersDataTest, Panel TariffOrdersTest, TariffExpiryNotificationsTest, TariffExpiryTest, TariffOrderObserverTest), none in the room's diff. Base commit 4372920
declares the tariff owner column and its message says "27 feature tests fail on MassAssignmentException (tariff orders admin, billing webhook, expiry,
observer, panel orders)... on the previous HEAD the same suite had 27 failures; 443 passed with this change". The same 27, by file set, exception and
count. The room's `done` was refused, a fix round about files it may not edit was sent, and a "more red tests: 28 against 27" reset threw a round away.

Delivered: `refresh.stale_run` / `gone_from_base`, `gate.tests._stale_run_verdict` / `_park_stale_run` (merge, measure again once; until the merge lands the run is
unmeasured, not red, not counted), `result.all_failing_ids` / `failing_files` (the capped reader gave up on exactly this run: 62 failing lines), the `base` item
for a conflict in `cause.red_gate_reason`, i18n en+uk. Test: tests/test_gate_stale_run_refresh.py (the kontrl-api-41 shape). Rule: docs/OPERATOR.md.

Delivered by afb3b5c8 (archive: «gate: a stale branch gets the base merged in (clean merge only, never…»), 458629ac (archive: «gate: the refresh asked before a resume goes through a hook…») (2026-10-18), docs 5df75ba7 (archive: «docs: OPERATOR note on the stale-branch refresh»).

rigcore/gate/refresh.py: stale_site (a red check in a file outside the task's FILES that differs on the base head) triggers refresh_branch, which merges the base head into the branch with git merge-tree first and aborts on conflict, no model call, never into a working room; gate/check.py:393 measures once more on the new head; the record keeps base_refresh and a conflict is named in the next fix round. Test: tests/test_gate_stale_branch_refresh.py (real git repositories, the stale red check turns green with no edit by the room).
