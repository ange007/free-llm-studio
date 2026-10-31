---
id: rig-gate-2026-10-31-changed-files-get-no-security-pattern-check
project: free-llm-studio
source: review
severity: moderate
evidence:
  - "devtools-stacks/app-host-scripts/sk-validate.py:62-69 and 756-955: the `lint` mode runs only a linter the project itself configures (eslint, phpstan/phpcs, ruff); a project with no such config (most of the PHP sites, e.g. piaro, koopa, ohorona, which ship composer.json but no PHPStan or PHP_CodeSniffer config) gets no static check beyond syntax"
  - "none of eslint/phpstan/phpcs/ruff as configured in these projects looks for injection patterns (eval of input, unserialize of request data, raw SQL built by concatenation, shell calls with variables, v-html of a variable); grep over devtools-stacks/ (2026-10-31) finds no SAST tool (semgrep, opengrep, bandit, psalm taint) anywhere in the gate"
  - "devtools-stacks/rig-core/rigcore/gate/validate.py:296-345 lint_gate_run already turns every `WARN <path>:<line>:<col>: <text>` line of sk-run `lint` into a finding on the card and in the review packet, never blocking; a new checker inside sk-validate's lint mode reaches the review with no change in the gate"
  - "sk-validate.py:907-955 runs ruff directly on the app host, not in a container, because it only reads files; semgrep only parses files and never runs them, so it can run the same way, with --metrics=off and a local rules file so it needs no network"
acceptance: "tests/test_sk_validate_semgrep_2026_10_31.py::test_semgrep_json_becomes_warn_lines (a fixed semgrep --json result with two results on two files is turned into exactly two `WARN <path>:<line>:<col>: <check_id>: <message>  [semgrep]` lines in the input order, and an `errors` entry becomes a NOTE, not a WARN) and ::test_semgrep_missing_is_a_note_not_a_failure fail before the change and pass after it; and on the app host `semgrep --test --metrics=off` over the new rules directory reports every rule's test file as passing."
generated_by: agent
proposed_on: 2026-10-31
check: python3 tests/test_sk_validate_semgrep_2026_10_31.py
estimate_h: 5
files: devtools-stacks/app-host-scripts/rig-semgrep-install, devtools-stacks/app-host-scripts/semgrep-rules/rig-security.yaml, devtools-stacks/app-host-scripts/semgrep-rules/tests/, devtools-stacks/app-host-scripts/sk-validate.py, rig/rig-ship, tests/test_sk_validate_semgrep_2026_10_31.py
---

# A branch's changed files are checked against a small rig-owned set of security patterns

## Why

Rooms write PHP, Vue/TS and Python with free models, and nothing in the gate looks for the injection patterns such models write (evidence 2); projects without their own linter config get no static check at all (evidence 1). The lint path already carries warnings to the review (evidence 3), so one more checker there is enough. This is a warning, never a merge block: pattern rules have false positives.

## What changes

1. `devtools-stacks/app-host-scripts/rig-semgrep-install` (new, executable): idempotent sh script for the app host (VM 105). Creates `/opt/rig-semgrep` as a python venv and installs ONE pinned `semgrep==<version>` (Semgrep Community Edition from PyPI; write the version in the script). Copies `semgrep-rules/*.yaml` to `/usr/local/lib/rig-semgrep-rules/`. Ends by asserting `/opt/rig-semgrep/bin/semgrep --version` prints the pinned version.
2. `devtools-stacks/app-host-scripts/semgrep-rules/rig-security.yaml` (new): the rig's own rules, about 12, each with `id`, `languages`, `severity: WARNING`, `message` saying what to do instead, and NO `fix:` key. Cover: PHP `eval(`, `unserialize(` of `$_GET/$_POST/$_REQUEST/$request->...`, `exec/shell_exec/system/passthru` with a variable, `DB::raw`/`->whereRaw`/`DB::select` with a string built by `.` or interpolation; JS/TS `eval(`, `new Function(`, `child_process` exec with a template string, `.innerHTML =` of a variable, Vue `v-html` of anything but a literal (generic/regex rule over .vue); Python `eval`/`exec`, `pickle.loads`, `yaml.load` without a SafeLoader, `subprocess` with `shell=True`. For each rule a test file in `semgrep-rules/tests/` with `# ruleid:` / `// ruleid:` and `# ok:` lines, as `semgrep --test` expects.
3. `devtools-stacks/app-host-scripts/sk-validate.py`, lint/fix modes: a new section after ruff, `# ---- semgrep (rig-owned security rules, every language it parses)`. Runs only in `lint` mode (never in `fix`, never in `validate`). If `/opt/rig-semgrep/bin/semgrep` is missing, one NOTE line `semgrep: не встановлено` and nothing else. Otherwise one call on the changed files it supports (.php .js .mjs .cjs .ts .tsx .vue .py): `semgrep scan --config /usr/local/lib/rig-semgrep-rules --json --metrics=off --disable-version-check --timeout 20 <files>`, with the project tree as cwd. Put the JSON-to-lines step in a small function so the test can call it: each result becomes `record(f, "warn", [...], checker="semgrep")` with `<line>:<col>: <check_id>: <message>`; each entry of `errors` becomes a NOTE. Add a `TIMING semgrep:` line like the other checkers.
4. `rig/rig-ship`: map `rig-semgrep-install` and `semgrep-rules/` to the app host next to `sk-validate.py` (rig-ship's app-host list near line 306).
5. `tests/test_sk_validate_semgrep_2026_10_31.py` (new): import the function from step 3 and feed it fixed JSON; the two tests named in the acceptance.

## How to verify

`python3 tests/test_sk_validate_semgrep_2026_10_31.py` on CT 109 (never on the owner's machine). After shipping, the operator runs `rig-semgrep-install` once on VM 105, then `semgrep --test` as in the acceptance, then `sk-run lint kontrl <one changed .php file>` and reads the WARN/TIMING lines.

## Out of scope

Auto-fix of any finding; making semgrep block a merge; the Semgrep registry or any rule fetched over the network; MegaLinter, Biome or any style linter the project did not choose; changes to rigcore/gate/validate.py (lint_gate_run already reads WARN lines).

## Outcome (2026-10-31)

Done, installed 4d8b94ed (eaeccb4d) and 238ce3d2 (rig-semgrep-install built its venv elsewhere and moved it, which a venv does not
survive; now built in place). Semgrep CE 1.183.0 in /opt/rig-semgrep, 12 rules in rig-semgrep-rules.yaml; the JSON-to-lines step is
sk_semgrep.py (sk-validate runs at import, so the test cannot load it). `semgrep --test` with the fixtures of tests/semgrep/ copied
beside the rules: 12/12 (semgrep 1.183 trips over rules kept in another directory than their targets). Live `sk-run lint kontrl`:
Detail.vue's project eslint warnings kept and `rig-vue-v-html` added after them, 2-3 s per call.
