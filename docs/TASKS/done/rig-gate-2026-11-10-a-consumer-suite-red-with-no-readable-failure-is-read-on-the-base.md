---
id: rig-gate-2026-11-10-a-consumer-suite-red-with-no-readable-failure-is-read-on-the-base
project: free-llm-studio
status: done
priority: P2
evidence:
  - "journalctl on CT 109, goal-watch-run lines `consumers:` 2026-11-04..2026-11-10: 675 evaluations, no red since the fix e3035b91, but 63 unverified lines are one cause: components/vue-edit-form-inputs, consumer kontrl, suite unit, `kontrl unit: exit 1 but the report names no failing test` (a crash before the tests, or a stopped script)"
  - "devtools-stacks/rig-core/rigcore/gate/consumers.py judge_suite: a red run whose failing ids are unreadable returns unverified at once and never runs the same suite on the canonical library; an ids-less red on the base too would be red on the base already"
  - "goal records 2026-11-10: 28 of 50 consumer_checks records are unverified, none is green for vue-edit-form-inputs; consumer_hold holds every unverified when the setting is on, so consumer_checks cannot leave shadow (register, docs/OPERATOR.md section 8)"
acceptance: "tests/test_consumer_unreadable_red_is_read_on_base.py shows judge_suite running the suite on the canonical library when the candidate run is red with no readable failing ids, returning green (red on the base) when the base is the same unreadable red and unverified when the base is green or unreachable; it fails before the change and the other consumers tests stay green."
check: "python -m pytest tests/test_consumer_unreadable_red_is_read_on_base.py"
files: devtools-stacks/rig-core/rigcore/gate/consumers.py
new_files: tests/test_consumer_unreadable_red_is_read_on_base.py
severity: moderate
estimate_h: 2
source: measurement
generated_by: agent
proposed_on: 2026-11-10
---

# A consumer suite that is red with no readable failure is read against the base too

Why: with `consumer_checks` on, an `unverified` consumer holds the merge. One suite (kontrl unit, run for vue-edit-form-inputs) exits 1 without naming a test, and the check calls that unverified without asking whether the base does the same. Every vue-edit-form-inputs library merge would be held for a reason the change did not cause.

What changes: in `judge_suite`, when the candidate run is red and `failing_ids` is None, run the suite on the canonical library like the readable-red branch does. Same unreadable red on the base: green with the "red on the base" line. A green base: unverified (the candidate broke it). A base that cannot be read: unverified. Add the test named in `new_files`.

Out of scope: why kontrl unit exits 1 on the base (a separate project fix); switching the setting (the register decides a week after this ships).

## Outcome (2026-11-10)

Shipped in installed 98b1b847 (2026-11-10 19:21 UTC).

Cause, two halves:
- The rule: `judge_suite` called a red run with no readable failing ids unverified at once and never ran the suite on the canonical library.
- The suite: kontrl's `npm test` runs `test:page-builder` (vue-block-builder's suites) and then vue-edit-form-inputs' own suites through
  `npm test --prefix ../components/<lib>`, inside the kontrl stack, where /components is the canonical checkouts. vue-block-builder's
  canonical node_modules dated from 2026-09-02 and had no `@vitejs/plugin-vue`, which its lock names since bb13310 (2026-10-22, an owner
  commit, so no merge notice). Its vue3 config did not load: 1341 tests passed, then exit 1 with no failing test, on the base too.
  Behind it, vue-edit-form-inputs' canonical node_modules is an empty directory (its install lives in `nodedeps_vue-edit-form-inputs`,
  which only the tool containers mount), so its config did not load either. A rig root: the app stack saw other dependencies than the
  library's own runs.

Fix:
- `rigcore.gate.consumers.judge_suite` runs the suite on the canonical library for an unreadable red too. `same_unreadable_red`: the base is
  red, also unreadable, with the same exit code, and the candidate passed no fewer and failed no more tests. That is green with the line
  "the same on the canonical library". A green, earlier-stopping, other-exit or readable base, or an unreachable one, stays unverified.
  `RULES` 3, so every kept verdict is measured again.
- sk-run `app_lib_deps_setup`: an application's node test run (`npm` other than build, `unit`, a built-in suite) mounts the `nodedeps_<name>`
  volume, read-only with a tmpfs over `.vite`, of every library whose canonical checkout keeps no install (none, or an empty directory).
  The library under a consumer check is skipped (lib_overlay_setup owns it). `lib_overlay_setup` treats an empty canonical node_modules
  as none, so the tree gets the volume.
- Operator, by the rig's own verb: `sk-run install vue-block-builder tree` (46 added, 29 changed; npm wanted to rewrite the lock, which the
  verb put back: exit 3, filed as rig-apphost-2026-11-10-a-librarys-canonical-node-modules-that-drifted-from-its-lock-is-told).

Tests: tests/test_consumer_unreadable_red_is_read_on_base.py (9: the unreadable red read on the base, green only on the same red, the
sk-run mounts, no mounts for php or build), tests/test_consumer_gate.py updated; slot b1110b `--affected` 10682 passed, 15 failed
(13 new). The 13 were fixed (registry docs copy, a name defined twice, the waits allow-list, a refused call that ran docker first, a
fixture) and re-run: 257 passed in the 14 files.

Live:
- `sk-run suite kontrl unit` on the base, before the repair: exit 1 (vue3 config).
- After `install vue-block-builder tree`: vbb 1342 passed; then exit 1 at efi's vue3 config.
- With the new sk-run (trial copy): exit 0 (vbb 1341 + 1342, efi vue3 2010 + vue2 799 + 799).
- After the ship: 96eab1dc (head 34182d93, 19:46 UTC) and 9a9e9e2a (head 5a4e28e0, 19:54 UTC), both vue-edit-form-inputs and measured under
  rules 3, are GREEN: kontrl unit and typecheck green, vicus green. These are the first green kontrl verdicts for that library; the 28
  records of 2026-11-10 before the ship were unverified.
