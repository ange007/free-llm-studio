---
id: rig-2026-10-11-a-php-library-room-cannot-run-its-tests-in-its-own-tree
project: "free-llm"
source: measurement
severity: important
depends_on: []
evidence:
  - "Room f87a8e05 (pf-03, libs/php-foundation), conversation f87a8e05..., events of 2026-10-05: `run_tests app=php-foundation worktree=f87a8e05` returned `DENIED: 'php-foundation' is a component: it has no compose stack, so there is nothing for 'tests' to run against` on every call (events 50, 174, 320, 426, 483, 988, 1196: 14 calls in all). sk-run (devtools-stacks/app-host-scripts/sk-run, the `is_component` case near line 995) lets a component take only npm, install, unit (vitest), init-demo, validate, lint, fix: no phpunit verb exists for a PHP library."
  - "The tree the room was given had no vendor/ (`ls .../php-foundation/vendor/bin/phpunit` -> not found, event 827). Its brief says vendor is mounted read-only and shared, but for this library it was not in the room's tree. The room then ran `docker run --rm -v /workspace/libs/php-foundation:/app -w /app php:8.3-cli ./vendor/bin/phpunit` (event 830: a read-write mount of the MAIN tree), downloaded a static php to /tmp, ran phpunit from the main tree's vendor, `ln -s /workspace/libs/php-foundation/vendor vendor`, and tried `cd /workspace/libs/php-foundation` twice (refused). A previous conversation of the same room left 22 files staged in the main tree for six days (owner's measurement 2026-10-11)."
  - "The room's whole effort went to inventing a way to run tests: 1777 events for a task whose acceptance is 'at least one Feature or Unit test per area'."
acceptance: "A room working a PHP library under libs/ or components/ can run that library's phpunit suite against ITS OWN tree through the usual run_tests tool (a verb for components such as `phpunit [filter]` that runs in the library's declared toolchain container with the room's tree mounted and vendor available read-only), without mounting or entering the main tree. Measured: dispatch a room on a task in libs/php-foundation with `worktree` set; `run_tests app=php-foundation worktree=<key>` returns a phpunit summary; `git status` in the main tree stays clean afterwards. The guard deny-main-tree-writes.py (shipped 2026-10-11) keeps the main tree closed in the meantime, which makes this verb the only way such a room can prove its tests."
generated_by: measurement
proposed_on: 2026-10-11
---

# A PHP library room cannot run its tests in its own tree

`sk-run` treats a library under `libs/` or `components/` as a "component" and gives it no test verb except vitest's
`unit`. For `libs/php-foundation` (PHP) that leaves no way to run phpunit where the room is allowed to work; the room
reached for the main tree's `vendor/` and phpunit and left its files there. The new guard refuses the write routes;
this task gives the room a legitimate route so it does not spend its steps looking for one.

## Done 2026-10-11

sk-run `phpunit <component> [filter]` runs `vendor/bin/phpunit` for a PHP package (composer.json + phpunit.xml + vendor/bin/phpunit) in the php83 tool container; a room tree gets the canonical `vendor/` mounted read-only, so its own src and tests run (commit 0e271966 (archive: «fix: a PHP package's phpunit check is runnable through sk-run, not…»), installed on VM 105 and 109). Proven live: php-foundation PaymentGatewayContractTest, 12 tests OK.
