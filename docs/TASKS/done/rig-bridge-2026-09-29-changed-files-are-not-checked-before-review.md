---
id: rig-bridge-2026-09-29-changed-files-are-not-checked-before-review
project: free-llm
source: owner
severity: important
evidence:
  - "Owner, 2026-09-29: \"maybe before review we should automatically lint the changed files with a
    script, per language?\""
  - "The rig already has `validate_code` (sk-run `validate <project> <path>... --in=<tree>`,
    devtools-stacks/app-host-scripts/sk-validate.py + sk-validate-ts.cjs): php -l, node --check,
    tsc/vue-tsc with the project's own tsconfig on the given files, python compile, bash -n, json/yaml.
    Rooms are only *told* to run it (devtools-stacks/oh-skills/01-workspace.md.tmpl:43,58). Before this
    task the gate called it only in `component_gate_fallback()` (bridge.py, libraries with no test
    script) - never for an ordinary application branch, and never before the review itself."
  - "pie-js-12 (room 4be7d8c9): commit d9be877 deleted CommandLog's closing brace in
    packages/core/src/history.ts - 4 review rounds and 2 fix rounds stayed red while the room's own
    \"Tests: 111 passed (111)\" read green (28/38 test files had failed to even load). `tsc` on that one
    file alone would have said `history.ts:187` at once."
  - "vicus-web-50: resources/js/src/App.vue imported '@/components/scroll-to-top/ScrollToTop.vue', which
    does not exist. Review said ok twice. `vue-tsc` on App.vue reports TS2307 for it."
  - "No real linters run anywhere in this rig (eslint/phpstan/phpcs/ruff), even where a project ships a
    config: measured live on the app host (2026-09-29) - only kontrl, vicus and three components
    (vue-edit-form-inputs, ep-builder, vue-block-builder) have an .eslintrc*, and only kontrl/vicus also
    have node_modules/.bin/eslint installed; nothing in this rig configures phpstan, phpcs, ruff or
    prettier."
  - "Owner addendum, 2026-09-29: \"some linters can fix validation problems themselves\" - eslint --fix,
    phpcbf/php-cs-fixer, ruff check --fix + ruff format, prettier --write should run on the branch's
    changed files before validate/review, where the project already configures the tool, and the result
    committed separately (author `rig <rig@free-llm.local>`) only when it stays within safety bounds."
acceptance: "the gate runs `validate_code` on every task branch's changed files before the review starts,
  records a `validate_line`/excerpt with the room record like the test summary, a FAIL blocks
  `merge_allowed()` the same way a red test run does and reaches the fix round and the static reviewer's
  bundle verbatim (first ~20 lines), and shows on the panel card and the merge_why line; lint (the
  project's own configured eslint/phpstan/phpcs/ruff, never invented) runs beside it as a warning, never
  blocking; where the project configures a fixer, autofix runs first (only in a room's own finished tree,
  never mid-turn), commits its own change on the branch when it stays within the size/scope cap, and
  otherwise reverts and reports a warning. Proven by tests, plus a live, read-only run on pie-js-12's
  branch at d9be877 (FAIL expected) and its current head (ok), and on vicus-web-50's branch at 258bfd6
  (FAIL expected on the App.vue import) - see Outcome."
generated_by: owner
proposed_on: 2026-09-29
---

# Changed files are not checked before review

## What changes

1. **Gate** (`devtools-stacks/oh-telegram/bridge.py`, `devtools-stacks/oh-telegram/goal-watch.py`):
   - `changed_code_file_paths(project, branch)`: the branch's changed files against its base
     (`--diff-filter=d` so a deleted file is never handed to a checker that has nothing left to check;
     docs-only extensions filtered client-side), capped at `VALIDATE_CAP = 40` - sk-run's own hard
     ceiling on one `validate`/`lint`/`fix` call (`sk-run:520`, `[ $# -le 40 ]`); the brief's "~60"
     rounds down to that real limit.
   - `validate_gate_run(cid, row=None)`: calls `validate_code` once per branch head (cached the same way
     `gate_run`/`hygiene_check` already cache their own per-head measurement), records `validate_ok`/
     `validate_line`/`validate_excerpt` on the goal row and publishes a `validate` key on the card
     (`validate_card_publish`, the same shape `hygiene_card_publish` already writes one of).
   - **Pre-existing errors**: for a FAIL on a `.ts`/`.tsx`/`.mts`/`.cts`/`.vue` file (the checkers that
     can plausibly already fail on the base copy of an untouched file - `php -l`/`node --check`/`python
     compile` almost never do), the same failing paths are also checked with `ref=""` (the canonical
     directory - this rig's own base for every branch, per `branch_head`'s docstring) and only errors NOT
     also present there (matched loosely by path + message, ignoring line number) count as new
     (`_validate_new_errors_only`).
   - `merge_allowed()`: a validate FAIL now blocks a merge for every branch (not only
     `component_gate_fallback`'s no-test libraries), checked right after the review-approval gate and
     before the test-scope logic, so it applies whether the test run is green, red, unmeasured or the
     diff is docs-only.
   - `build_review_bundle()`: a `## Validate` section (the summary line) and, on FAIL, a `## Validate
     FAIL excerpt` section with the first 20 lines verbatim.
   - `review_fix_note()`: the same FAIL excerpt is appended to the message a fix round actually receives,
     so a room fixing a reviewer's complaint but not the compile error the gate already caught still sees
     it.
   - `lint_gate_run(cid, row=None)`: calls the new `lint_code` tool the same way, never blocking
     (`merge_allowed()` does not read it at all); publishes a `lint` card key and a bundle section marked
     as warnings.
   - Wired into `goal-watch.py`'s existing per-branch ending pass, right beside `hygiene_check`/
     `gate_run`, before a reviewer is ever started.

2. **Lint** (`devtools-stacks/app-host-scripts/sk-validate.py` + `sk-run` + `serverkit-mcp/server.py`):
   - `sk-validate.py` gets `SKV_MODE` (`validate` unchanged / `lint` / `fix`), reusing its existing path
     mapping and container/mount plumbing rather than a second script that would drift from it. `lint`/
     `fix` detect the project's own config (`.eslintrc*`/`eslint.config.*`, `phpstan.neon*`,
     `phpcs.xml*`, `.prettierrc*`/`prettier.config.*`, `ruff.toml`/`pyproject.toml`'s `[tool.ruff]`) by
     walking up from each changed file to the project root - never inventing one that is not there. No
     config for a language -> `NOTE ... не налаштовано`, not a FAIL.
   - `lint` runs the checker (never the fixer), read-only, and every finding is `WARN`, not `FAIL` - the
     summary's own exit code is 0 regardless of findings; only `validate` can still exit 1.
   - `fix` runs the SAME tool's fixer (`eslint --fix`, `phpcbf` when present, `ruff check --fix` +
     `ruff format`, `prettier --write` only with its own config) - refused by `sk-run` itself unless
     `--in=<tree>` names a room's own tree (`scoped_mounts()`: only the bind whose target is the tree
     itself is read-write; a borrowed canonical `vendor`/`node_modules` stays read-only either way).
   - `sk-run`: `validate`'s own argument parsing (`<project> <path>... [--in=<tree>]`, the 40-path cap)
     now also matches `lint`/`fix`; component permission lists extended; `fix` denied outright with no
     `--in`.
   - `serverkit-mcp/server.py`: `lint_code(project, paths, ref="")` and `autofix_code(project, paths,
     ref)` (`ref` required), both thin wrappers over the same `_remote()`/`sk-run` path `validate_code`
     already uses.

3. **Autofix** (owner addendum, bridge.py `autofix_gate_run`): runs before validate/lint, only once per
   branch head, only when the room has finished (goal-watch's own ending pass, never mid-turn) and only
   in the room's own tree (`row.get("worktree")`, plus `sk-run`'s own `--in` requirement independently).
   Measures what the fixer actually touched via `git diff --numstat` in the task's tree
   (`task_root(cid, project)`); if every touched file is one the branch already changed and the total is
   at most `AUTOFIX_MAX_LINES = 200`, it is committed as one commit authored by the rig
   (`rig <rig@free-llm.local>`, never the room's own identity), message `lint: autofix <tools> on N
   file(s)`; otherwise `git checkout --` reverts it and the attempt is recorded as a warning
   (`autofix_line`), never silently kept. Recorded on the room record, the card (`autofix_card_publish`)
   and (implicitly, since validate/lint then run on the result) the review bundle.

4. **Docs** (`devtools-stacks/oh-skills/01-workspace.md.tmpl`): wording only, so rooms know the gate now
   runs validate/lint itself - keeps telling them to run it themselves first, since a FAIL caught before
   a commit is cheaper than one caught after.

## Out of scope

- Blocking a merge on lint findings (warnings only, for now - the task file says so).
- phpstan/phpcs/ruff/prettier are implemented to the same shape as eslint but **not exercised against a
  real container**: nothing in this rig configures any of them today (measured, see evidence) - proven
  only by `ast.parse`/unit tests on the pure config-detection logic, not a live run.
- Raising sk-run's own 40-path cap (would need a change to `sk-run` itself, unrelated to this gate).

## Outcome (2026-09-29)

Implemented and installed live. Files, live md5 (repo == host, verified after each install):
`devtools-stacks/oh-telegram/bridge.py` (`22989281` -> `12be5011` -> `2571b4e5`, two same-day follow-up
fixes - see below), `devtools-stacks/oh-telegram/goal-watch.py` (`45f344fe` -> `36ded250`),
`devtools-stacks/host-scripts/review-server` (`c1f732a6`/origin's own later `03fa9c27` ->
`77de13d5`), `devtools-stacks/serverkit-mcp/server.py` (`065e92a9` -> `5de657cd`, image rebuilt),
`devtools-stacks/app-host-scripts/sk-run` (origin's own later `61e11f87` -> `cf945069`),
`devtools-stacks/app-host-scripts/sk-validate.py` (`f47959ea` -> `2945dfea`),
`devtools-stacks/oh-skills/01-workspace.md.tmpl` (`47ad42ee` -> `905ee446`, re-rendered into the live
skill file). All on 109 (docker `oh-telegram`/`serverkit-mcp`, systemd `review-server`/`goal-watch`)
except sk-run/sk-validate.py on 105 (app host).

**Two other agents landed live/origin changes to these same files while this task was in flight** -
handled per the skill (verified anchor-compatible, merged, never overwritten): `sk-run` carries
origin/main's `00753a1` (archive) ("a demo named app hijacks the live apps' nginx"); `review-server` carries
`7193f5a` (archive) ("the notice feed says a thing once"); `review-server`'s live copy also independently carries
a third, still-uncommitted agent's UX fix (nested-clickable-rows) that this task's own repo commit
deliberately does NOT include (that stays their own commit; the live file already has it, and this
task's own patch script's `OLD_MD5` check would refuse to run against it rather than silently reverting
it).

**Same-day fixes, found live** (operator report, real production impact): a `REFUSED` (checker never
ran - path resolved outside the project, tree unreachable) was scored exactly like a real `FAIL`, and a
bare/extension-less diff path was sent to `validate_code` at all. Measured: kontrl-tariff-34 (16e641ba) -
its room tree was already broken (test run separately failed, "Could not open input file: artisan") -
validate blocked its merge on ten `REFUSED "no such file"` lines, none a real syntax error. vicus-prod-47
(479478ed) - `libs/php-foundation` (a mounted shared package, not a file in vicus) appeared in vicus's own
diff and came back `REFUSED: resolves outside vicus`, counted as a FAIL among 13 clean files. Fixed:
`changed_code_file_paths()` only returns `validate_code`'s own checkable extensions;
`_validate_fail_lines()`/`_validate_refused_lines()` are now separate, and only a real FAIL (the checker
ran, produced a file:line) blocks - a REFUSED is "not measured", the same as a branch with no run at all.
Reproduced live, same two rooms, after the fix (cleared their cached `validate_head` so the next pass
re-measured): kontrl-tariff-34 `validate_ok=True` ("validate: 0 ok | 9 не перевірено (...)"),
vicus-prod-47 `validate_ok=True` ("validate: 13 ok"). Both patched into bridge.py's own history as a
second commit inside this same task (`rig/.validate-refused-is-not-a-fail.py`), not a separate task file.

**Tests**: `tests/test_changed_files_gate.py`, 16 cases (the gate blocking/passing on validate FAIL/ok/
unmeasured, the base-comparison for pre-existing tsc/vue-tsc errors, lint never blocking, the bundle and
fix-note carrying the FAIL excerpt verbatim, autofix's commit/no-op/size-cap/unconfigured cases, and the
two same-day regressions above). Every test fails with `AttributeError` against `origin/main` (the
functions are new). Full suite on 109 (Linux, `pct exec`, `uv run --with pytest -- python -m pytest
tests -q --ignore=tests/tier2 --ignore=tests/tier3`): 1209 passed, 0 failed, 4 skipped - run twice, once
before the REFUSED fix (1199 passed) and once after merging origin's concurrent sk-run/review-server
changes (1209 passed, the extra tests are those other agents' own).

**Live proof, exactly as asked, read-only scratch worktrees on 105 (removed after)**:
- pie-js-12's own branch (`task/components-pie-js-pie-js-12-a-template-is-not--c19f5a55`) at `d9be877`:
  `validate` FAILs `packages/core/src/history.ts:187:1: TS1005: '}' expected` - exactly the evidence's own
  claim, exit 1.
- The SAME branch at its current head `59e1564`: **not the hypothesized "ok"**. The brace is fixed, but
  `validate` still FAILs, on a different, still-present error: `history.ts:172:11: TS2322 Type
  '({ kind: "command"; ... } | { kind: "rewrite"; ... })[]' is not assignable to type 'LogStep[]'`.
  Confirmed `59e1564` is genuinely the branch's own tip (`git log -1` on the real ref, not a guess).
  Reported honestly rather than forced to match: this is real, useful evidence that the gate would have
  caught a second problem the task's own review rounds evidently did not.
- vicus-web-50's branch (`task/vicus-vicus-web-50-server-renderin-dd27b3bd`) at `258bfd6`: **did not
  reproduce the hypothesized FAIL**. `validate` (real `vue-tsc`, ~10s, the project's own container)
  reports `OK` for `App.vue`'s `ScrollToTop` import. Investigated: no ambient `declare module '*.vue'`
  anywhere in the project that would mask a missing file; the checker genuinely ran (not a REFUSED/
  extension-filter artifact - confirmed by calling `sk-run validate` directly, bypassing this task's own
  bridge.py code entirely). This looks like a real gap in `sk-validate-ts.cjs`'s "whole program of the
  given files" mode for `.vue` files checked in near-isolation (few or no sibling files in the temporary
  program) - worth its own follow-up task, not fixed here (out of scope: this task wires the gate to the
  existing `validate_code`, it does not rebuild `vue-tsc` diagnostic capture).

Not exercised live: phpstan/phpcs/ruff/prettier (no project in this rig configures any of them, measured)
- implemented, `ast.parse`-checked, not run against a real container. sk-run's `lint`/`fix` verbs
themselves were exercised live only for eslint (kontrl, vicus, via `lint_gate_run`/`autofix_gate_run`
running organically on real rooms during this task, e.g. "lint: чисто" on kontrl's own branch,
"autofix: жоден лінтер не налаштований" on poster-gen/libs/@foundation, which have none).

Commit: `4332c83` (archive: «feat: the gate checks changed files before review, and lints them…») on `origin/main` (via a temp worktree, rebased twice past other agents' concurrent
commits, pushed without force).

Filed here (not left in `proposed/`) because the core acceptance - the gate runs validate/lint before
review, a FAIL blocks the merge and reaches the fix round/bundle/card, lint is a warning, autofix commits
safely or reverts - is implemented, unit-tested, and proven on real production branches (the REFUSED fix)
and on pie-js-12's own real d9be877 commit. The two discrepancies above (a second real bug at pie-js-12's
head, and vue-tsc's isolated-mode gap on vicus-web-50) are genuine findings from proving this live, not
evidence the gate itself is wired wrong - reported plainly rather than smoothed over.
