# Test audit — free-llm core, 2026-11-29

Repository-wide audit of every test and logical case, requested by the owner before the GitHub release.
Findings are for independent review; nothing here is a verdict on the code's correctness beyond what a
test actually executes.

- **Worktree**: a task worktree from verified `origin/future` (branch `test-audit/2026-11-29`)
- **Base SHA**: `2c93b4a77e87da80a7660a0214d02b9917abd7cd` (= verified `origin/future` after a `git fetch`
  + rebase). The inherited base was `0c3a1737391bc3da786e9cf29923640e097c2665`; the delta `0c3a173..2c93b4a`
  is **one file, docs-only**: `agent-tools/skills/free-llm-lanes/SKILL.md` (+32 lines). No test, tool or
  `package.json` changed, so every count below was re-derived on the new base and matched.
- **Upstream moved during the audit**: after the base was verified, `origin/future` advanced 10 commits to
  `e95a3e369df491a47839b150e8218d1126f9563b` (release/quickstart fixes, the `@spec` feature, and the check-
  discipline docs). The delta adds `tests/quickstart-one-key.py` (+146), rewrites most of `tests/release-cut.py`
  (+375), changes 10 fl-orchestrate test files and adds `test-orchestration-boundaries.js` to the `npm test`
  chain (fixing §5.9 upstream). `package-lock.json` and `.github/` are **untouched** by the delta, so blockers
  §5.1/§5.2 are still open at the new tip. One further docs-only commit (`b1cb24d`, the AGENTS shell rule)
  landed before publication; it changes no test, so the blocker state is unchanged. Every verdict below is against
  `2c93b4a`; the tip's changed tests are outside this audit's runs. See §7.
- **Host**: WSL Ubuntu-24.04, Python 3.10.12 (system), Node v22.23.1 (nvm).
  WSL's default `node` is v12 (broken) and WSL's default `npm` resolves to the Windows npm on the mounted
  Windows drive, which refuses to run — see §5.8.
- **Environment note**: the host Python is 3.10; `release.toml` pins 3.12, so three tests that need `tomllib`
  skip by design on this host (see §4). Node 22 was used for all JS runs.
- **Run discipline**: each test executed individually from the repo root, offline, with its own exit code and
  wall time captured. Scratch scripts and fixtures in a fresh temporary directory (removed at the end;
  see §6). No live gateway touched, no allowance spent, no nested agents, no other worktrees.
- **State I inherited and what I did to the tree** (recorded so a reviewer can trust it):
  - The inherited report's §1/§2.1–2.3 were re-derived, not trusted (§1 counts below).
  - `agent-tools/opencode/fl-orchestrate/package-lock.json` was left modified by the earlier session's `npm
    install` (+97 lines: a `redis@6.4.0` subtree). Restored with `git checkout -- package-lock.json`; the tree
    now shows only the untracked report. The restored lock is *wrong* — `npm ci` fails on it (§5.1).
  - `node_modules` (gitignored, 202 top-level entries; `@opencode/plugin`, `vite`, `solid-js`, `vite-plugin-solid`
    all present) was kept so the JS suite could run complete. It is the install the earlier session left.

## 1. Inventory

| Component | Entrypoint | Files | Logical cases | Reachable from |
|---|---|---:|---:|---|
| Core Python tests `tests/*.py` | `python3 tests/<file>` | 135 | 3241 named `check()` call sites + 236 bare `assert` (123 `def check(`) | CI `checks.yml` ("the core's tests") — the full `tests/*.py` glob |
| Install smoke `tests/smoke-install.sh` | `bash tests/smoke-install.sh` | 1 | ~40 named assertions (manifest/roles) | CI ("a fresh install lays down every file") |
| Retired-files `tests/install-retired.sh` | `bash tests/install-retired.sh` | 1 | 1 sweep (retired.tsv vs install) | CI |
| Private-refs ratchet `tests/private-refs.sh` | `bash tests/private-refs.sh [classes]` | 1 (+`private-refs.baseline`) | 7 pattern classes | CI (4 invocations, by class) |
| Local/live probes `tests/local/*.py` | `python3 tests/local/<file>` | 3 | **0 assertions** (print-only) | **Not in CI, not in the `tests/*.py` glob** — need a live gateway at 127.0.0.1:4000 |
| JS plugin tests `agent-tools/opencode/fl-orchestrate/tests/test-*.js` | `npm test` (41 files) / `node tests/test-*.js` | 43 | 1308 `ok(` + 1078 `assert.` sites | **Not in CI at all**; 2 of 43 are not even in `npm test` |
| CI-only greps/compiles | inline in `.github/workflows/checks.yml` | 1 workflow | key shapes, private addresses, tracked state, `bash -n`, `ast.parse`, YAML/JSON validity, unit→tool names | CI only |

Test files: **185** (135 + 3 + 3 + 43 + 1). Plus 2 shared JS fixtures (`tests/assessment-fixture.js`,
`tests/legacy-policy.js`) and 2 JS fixture packages under `eval/fixtures/*/util.test.js` that `test-eval.js`
exercises but that are themselves `node:test` files not in `npm test`. (The inherited report said 186; the
correct file count is 185 — the earlier pass over-counted by one.)

- `npm test` registers **41 of 43** `test-*.js` files. Not registered: `test-offline-smoke.js` (a manual
  check of an installed configuration, by design) and `test-orchestration-boundaries.js` (a real test that is
  simply missing from the `npm test` chain — §5.9). This is unchanged by the base delta: `package.json` is
  identical at `0c3a173` and `2c93b4a` (both register 41).

### 1.1 Fixtures and helpers

- `tests/fixtures/listings/*.json` (6 files: expected, google, groq, mistral, nim, openrouter) — provider-listing
  fixtures used by `registry-listing.py` and the discover tests.
- `tests/caller-aliases-7d.tsv`, `tests/day-pace-7d.tsv`, `tests/reader-bar-rounds.json` (~670 KB),
  `tests/environ-default.baseline` — data inputs for their tests (measured history, not fixtures).
- `tests/private-refs.baseline` — the ratchet counts (7 pattern classes).
- `agent-tools/opencode/fl-orchestrate/eval/` — `run.js`, `briefs.js`, `lib.js`, `fixtures/` (two tiny JS
  packages), `recorded/*.json` (7 recorded assessments). Executed by `tests/test-eval.js`.
- No test framework: everything is a plain script (Python: local `check()` + `sys.exit`; JS: local
  `ok()`/`assert`). No `pytest`, no `unittest`; two JS files (`test-orchestration-boundaries.js`,
  `test-stage-timeout.js`) use `node:test` directly, which works under plain `node <file>`.

## 2. Execution verdicts (this host, base 2c93b4a)

### 2.1 Core Python (`python3 tests/<file>`, Python 3.10.12)

**135/135 exited 0.** Sum of wall times 40.6 s; slowest: `favour-room-start.py` 3.82 s, `repair-restart-guard.py`
3.09 s, `task-analysis-engine.py` 2.89 s, `day-pace.py` 2.73 s. No test exceeded 5 s, none needed a 300 s
timeout, none hit the network (every `http://` reference is a 127.0.0.1 loopback stub or fixture).
Re-verified on the rebased base; identical to the inherited verdict.

Skips inside a green exit (see §4): `install-pins.py`, `release-lib.py`, `release-cut.py` print a `skip:` line
and exit 0 on Python < 3.11. (Note: `release-cut.py` prints the message "release-lib needs Python 3.11+" — it
inherits the message from the `release-lib.py` it loads.)

### 2.2 Bash tests

| test | command | rc | wall |
|---|---|---|---|
| `tests/smoke-install.sh` | `bash tests/smoke-install.sh` | 0 | 4.28 s |
| `tests/install-retired.sh` | `bash tests/install-retired.sh` | 0 | 0.19 s |
| `tests/private-refs.sh` (all 7 classes) | `bash tests/private-refs.sh` | 0 | 2.21–2.31 s (3 warm runs) |

(Cold-cache first run of `private-refs.sh` this session was 9.2 s; the inherited 0.13 s was a mis-measure of a
subset. Warm, repeated: ~2.2 s.)

### 2.3 JS plugin — without `node_modules` (a fresh clone's situation)

First pass, `node_modules` moved aside (then restored): **38 ok / 5 fail**. The 5 failures are all
`ERR_MODULE_NOT_FOUND` for the declared devDependencies, i.e. environment, not product:

| file | error |
|---|---|
| `test-module-shape.js` | `Cannot find package '@opencode/plugin'` (imports `../index.js`) |
| `test-v2-agents.js` | `Cannot find package '@opencode/plugin'` (imports `../v2.js`) |
| `test-v2-server.js` | `Cannot find package '@opencode/plugin'` (imports `../v2.js`) |
| `test-package.js` | `vite build ... failed: Cannot find ... 'vite'` (runs `node_modules/vite/bin/vite.js`) |
| `test-offline-smoke.js` | (also imports `../index.js`) + needs `~/.config/opencode/opencode.jsonc` — manual by design |

### 2.4 JS plugin, with devDependencies installed

With the earlier session's `node_modules` in place (43 files, `node v22.23.1`, per-file exit codes):
**41 ok / 2 fail**. The 5 files that failed in §2.3 now run.

| file | rc | wall | verdict |
|---|---|---|---|
| `test-package.js` | **1** | 3.67 s | **environment** — `npm pack --dry-run` fails: the test spawns `npm` from `PATH`, and this host's `PATH` resolves `npm` to the Windows build on the mounted drive, which prints `WSL 1 is not supported. Could not determine Node.js install directory`. With a working npm on `PATH` (nvm's `npm 10.9.8`) the same file **passes** (rc=0, 3.67 s). |
| `test-offline-smoke.js` | **1** | 0.04 s | **manual by design** — reads `~/.config/opencode/opencode.jsonc` (absent on this host); a check of an installed configuration, not an automated test. Honors `FL_SMOKE_CONFIG`. Not run as automated. |
| *(all other 41)* | 0 | | green |

`npm test` (the aggregate of the 41 registered files, nvm `npm` on `PATH`): **rc=0, 57.6 s.**
So the complete, automated JS verdict is **42 of 43 files green** (only the manual `test-offline-smoke.js`
fails by design), given a working `npm`/`node` on `PATH`.

Slowest JS files (real-timer tests, per-file run with devDependencies): `test-resume-and-locks.js` 18.2 s,
`test-durable-runner.js` 6.7 s, `test-p6.js` 6.3 s, `test-classification.js` 5.4–5.7 s, `test-p8.js` 5.7–6.1 s
(`test-classification-reask.js` varies 2.3–5.5 s across runs). See §5.8 on the timer risk.

### 2.5 Local probes — not run

- `tests/local/task-analysis-bench.py` (195 L) — benchmark over a live gateway at 127.0.0.1:4000; reads
  `TA_TEST_DIR` (default `/tmp/ta-test`), `os.chdir(TA_DIR)`, spends allowance. **Prints a table, 0 assertions →
  cannot fail.**
- `tests/local/task-analysis-bench-lanes.py` (35 L) — lists gateway lane names; **reads `/etc/litellm/.env` for
  `LITELLM_MASTER_KEY`** and calls the live gateway. 0 assertions → cannot fail.
- `tests/local/local-task-analysis-real.py` (37 L) — **hard-codes** `sys.path.insert(0, "/tmp/ta-test")`,
  `os.chdir("/tmp/ta-test")` and reads `/tmp/ta-test/real-tasks.json`; a live-gateway scratch probe. 0
  assertions → cannot fail, and it is not reproducible (the scratch file is not in the tree). See §5.4.

## 3. CI reachability (`.github/workflows/checks.yml`)

CI runs on `push: main` and `pull_request`. Verified against the file at `2c93b4a`; jobs/steps and coverage:

1. `no-secrets` — key-shape grep, private-address grep, `private-refs.sh` (4 class invocations: task-id and
   private-doc, private-path and project-name, the notifier's name/path/hook, and private imports), the tracked
   `.env`/runtime-state check.
2. `scripts-parse` — `bash -n`/`sh -n` over every `*.sh` (plus `litellm/model-refresh`, `litellm/litellm-snapshot`);
   `compileall` over `lib tests` and every `*.py`; `ast.parse` over every `python3`-shebang file in `litellm/`.
3. "the core's tests" — `for t in tests/*.py; do python3 "$t"; done` (all 135, after `apt-get python3-yaml`).
4. install — `smoke-install.sh`, `install-retired.sh`.
5. validity — YAML (`policy/providers.example.yaml`, `quickstart/litellm.config.yaml`, `quickstart/compose.yaml`)
   and every tracked `*.json`.
6. unit→tool — every `/usr/local/bin/<x>` named by `systemd/*.service`, `litellm/*.service` must exist in `litellm/`.

**Not covered by CI**: JS tests (**none** — no `npm ci`, no `npm test`, no `node` step), `tests/local/*`
(none, and not in the `tests/*.py` glob), `quickstart/` beyond YAML validity, `install.ps1` (Windows install; no
PowerShell check), `tools/release*` beyond what `release-cut.py`/`release-lib.py` exercise,
`agent-tools/skills/free-llm-lanes/build-reference.py` (beyond `free-llm-lanes-skill.py`), `docs/` content, and
the `vite.config.js`/`vite.server.config.js` builds.

## 4. Environment-limited and no-verdict runs

| run | host condition | measured outcome | classification |
|---|---|---|---|
| `install-pins.py` | Python 3.10 < 3.11 (needs `tomllib`) | `skip: install-pins needs Python 3.11+ (release.toml pins 3.12); this is 3.10`, rc=0 | **no verdict on this host**; runs on CI (3.11/3.12) |
| `release-lib.py` | Python 3.10 < 3.11 | `skip: release-lib needs Python 3.11+ (tomllib); this is 3.10`, rc=0 | **no verdict on this host**; runs on CI |
| `release-cut.py` | Python 3.10 < 3.11 (also needs `git`+`ssh-keygen`, present here) | `skip: release-lib needs Python 3.11+ (tomllib)`, rc=0 | **no verdict on this host**; runs on CI |
| `test-module-shape.js`, `test-v2-agents.js`, `test-v2-server.js`, `test-package.js`, `test-offline-smoke.js` | no `node_modules` (fresh clone) | 5× `ERR_MODULE_NOT_FOUND` for `@opencode/plugin`/`vite` | **environment (missing declared devDeps)**; all pass once `node_modules` is present (§2.3–2.4) |
| `test-package.js` | `PATH`'s `npm` is the Windows build | `npm pack` → "WSL 1 is not supported / Could not determine Node.js install directory", rc=1 | **environment (host PATH)**; passes with nvm `npm` on `PATH` (§2.4) |
| `test-offline-smoke.js` | no `~/.config/opencode/opencode.jsonc` | `ENOENT` on the global config, rc=1 | **manual check of an installed config by design** — not an automated test |
| `tests/local/task-analysis-bench.py`, `task-analysis-bench-lanes.py`, `local-task-analysis-real.py` | need a live gateway at 127.0.0.1:4000 + `/tmp/ta-test` scratch | **classified, not run** | live-gateway probes; would spend allowance; 0 assertions (§2.5) |

No test produced a *silent* no-verdict: every non-green run either printed a reason or is a manual probe.

## 5. Findings

Ranked. "Release blocker" = blocks a clean, reproducible, CI-verified GitHub release.

### 5.1 [BLOCKER] The committed `package-lock.json` cannot reproduce the dependency tree — `npm ci` fails

Measured on an isolated copy of the package (committed files only, no `node_modules`):

```
$ npm ci --dry-run
npm error Missing: redis@6.4.0 from lock file
npm error Missing: @redis/bloom@6.4.0 from lock file
npm error Missing: @redis/client@6.4.0 from lock file
npm error Missing: @redis/json@6.4.0 from lock file
npm error Missing: @redis/search@6.4.0 from lock file
npm error Missing: @redis/time-series@6.4.0 from lock file
```

`package.json` declares devDeps `@opencode/plugin@2.3.0`, `solid-js`, `vite@^7.3.7`, `vite-plugin-solid`;
`@opencode/plugin` 2.3.0 transitively needs the `redis`/`@redis/*` packages, which are **absent from the
committed lock** (lockfileVersion 3, 390 packages). Consequence: a stranger cloning the repo cannot
`npm ci`; the JS suite (§2) is only reproducible after a local `npm install` that *re-writes* the lock to add
those 6 entries — exactly the +97-line diff the earlier session left on `package-lock.json` (restored here).
A green checkout + `npm ci` is impossible as committed. **Fix at the source: regenerate `package-lock.json`
with the same `npm`/Node version CI would use and commit it.**

### 5.2 [BLOCKER] CI runs no JS tests at all — the published artifact is unverified on every push

The plugin is published as a prebuilt package (`prepack` → `npm run build`, `files: [dist, README.md]`), so the
runtime behaviour that ships is the JS. Yet `checks.yml` has no `node`/`npm` step: **none of the 42 green JS
files (10,253 test lines; the plugin source is 11,513 lines) is ever run by CI.** A regression in `runner.js`,
the stage-timeout logic, the resume/write-lock logic or the GUI profile reaches `main` green. Combined with
§5.1, the JS suite cannot even be added to CI on a fresh clone (`npm ci` fails). This is the largest coverage
gap in the release and, with §5.1, a release blocker for "the suite can be trusted."

### 5.3 [HIGH] `tests/guard-state-machine.py` hard-codes and permanently leaves `/tmp` scratch

`tests/guard-state-machine.py:69–74` writes `guard.POLICY=/tmp/guard-policy.yaml`, `guard.CONFIG=
/tmp/guard-config.yaml`, `guard.OUT=/tmp/guard-state.json`, `guard.LOCK=/tmp/guard-test.lock` — fixed,
world-writable paths, not a `mkdtemp`. After the run I measured they remain: `/tmp/guard-policy.yaml`,
`/tmp/guard-config.yaml`, `/tmp/guard-state.json`, `/tmp/guard-test.lock`, **plus 3 accumulated
`.bak-model-guard`/`.bak-guard`/`.bak-guard-floor` backups**. The test even removes `OUT`/`LOCK` at start
("a state file left by an earlier run would start this one already on limit") — an acknowledgement that the
fixed paths collide. Two concurrent runs (CI + local, or two users) write each other's files and change the
verdict. Violates rule 12 (fresh `mktemp -d`).

**Resolved 2026-11-29, `fix/tests-tmp-leftovers`:** the four paths sit in the test's own
`mkdtemp` now, beside the plan lock and the bench file it already kept there, and `atexit` removes
the directory, pass or fail. The stale-file removal at start is gone with the fixed paths. Measured
clean by `tests/tmp-leftovers.py` from a cold /tmp: `rc=0 new=0`, and no `/tmp/guard-*` after.

### 5.4 [HIGH] `tests/local/*.py` are not tests: 0 assertions, non-reproducible, one reads a host secret

All three print-only probes have **no assertion and no failure path**, so they *cannot fail* — a green is
meaningless and a regression they would have caught is invisible. Concretely:
- `local-task-analysis-real.py:8–15` hard-codes `/tmp/ta-test` (`sys.path.insert`, `os.chdir`) and reads a
  scratch `real-tasks.json` that is not in the tree → not reproducible.
- `task-analysis-bench.py:31` uses `TA_TEST_DIR` (default `/tmp/ta-test`) and `os.chdir`.
- `task-analysis-bench-lanes.py` reads `/etc/litellm/.env` for `LITELLM_MASTER_KEY` — a rule-7 boundary
  ("never touch `/etc/litellm`"), acceptable only because it is explicitly a gateway-host probe, but it still
  sits under `tests/`.

**Resolved 2026-11-29, `fix/tests-tmp-leftovers`:** the probes are not tests, so they no longer sit
under `tests/` (no `tests/*.py` glob, no CI): they moved to `local-probes/` with a README saying what
they are, `local-task-analysis-real.py` takes `TA_TEST_DIR` like its sibling instead of a hard-coded
`/tmp/ta-test`, and `docs/task-analysis.md` and `CHANGELOG.md` point at the new path. The remaining
complaint (no assertion, no failure path) is by design for a probe: it is a measurement for a person
to read, and the directory name says it is not the suite. The finding's other mentions in this doc
describe the audited state and stand as measured.

### 5.5 [HIGH] 56 of 135 Python tests leave their temp directories behind

Measured per-test (before/after `/tmp` diff, each run attributed to its file, other sessions' artifacts
excluded): **56 tests leave ≥1 `/tmp` entry; 68 entries per full suite run** (reproducible total ≈ 1.1 MB,
largest: `registry-publish.py` 288 KB, `policy-loop.py` 132 KB). Example offenders: `bench-key.py`,
`day-pace.py`, `guard-state-machine.py`, `key-rpm-cap.py`, `registry-publish.py`, `task-analysis-benchmark.py`
(5 dirs), `workstation-key-lanes-from-roles.py` (2). This directly contradicts rule 12 ("a test builds its
fixtures in a temporary directory and deletes them, pass or fail") and the `Checks` section's own promise.
It is a hygiene/CI-disk issue, not a correctness one.

**Resolved 2026-11-29, `fix/tests-tmp-leftovers`:** re-measured on the tip from a cold `/tmp` by the
new `tests/tmp-leftovers.py` guard (136 target tests, the three `skip:` tests excluded by their own
exit 0): **53 tests left 66 entries**, not the audit's 56/68 — the base differed (2c93b4a vs the tip,
and `tests/local/` is no longer among the targets). Each offender's `mkdtemp` now has an
`atexit.register(shutil.rmtree, ..., ignore_errors=True)` beside it, so its directory goes pass or
fail; only the fixtures' lifetime changed, never an assertion, a measured value or a timing. The
guard names only entries that did not exist before the run, are owned by the invoking user and
carry an mtime inside the run's window, so a concurrent suite's leftovers are not counted against
a test; a fixed path that merely pre-exists a run is documented as its known limitation. The check
is durable: `checks.yml` runs every `tests/*.py`. Measured after the fixes: **136 tests in 47.2 s,
0 entries, 0 non-zero exits, `GUARD_RC=0`.**

### 5.6 [MEDIUM] Drift/snapshot tests that re-assert the code's own state, not behaviour

These pass as long as code and copy agree; they detect a *change*, not a *wrong value*:
- `tests/free-variant-lanes-hold-only-free-rows.py:111–122` — `POOLS` is a hand copy of `lane_roles.POOLS`;
  `check("the POOLS literal is unchanged", lane_roles.POOLS == POOLS)`. Adding a lane to `POOLS` fails the test
  with no product bug, and a *wrong* pool would pass.
- `tests/identity-corpus.py:325–339` — recomputes `rating_match.QUANT`/`SNAPSHOT`/planner regexes from the
  repo's own `providers-registry.json` `model_words` and compares to the compiled source. Catches code↔data
  drift but cannot catch a *wrong word list* (no independent fixture asserts the right answer).
- `tests/test-runner-shape.js` — a frozen 214-name method list of `RunManager.prototype` + a
  `runner.js ≤ 900 lines` ceiling (measured 846). A legitimate architecture guard, but every deliberate refactor
  forces editing the list in the same commit, and it asserts *names*, not behaviour.
- `tests/test-module-shape.js`, `tests/test-package.js` (final block: re-asserts `package.json`
  `main`/`exports`/`files`/`scripts.prepack` against literals), `tests/function-size.py` (`MAX_LINES=90` on a
  named list) — same class.

### 5.7 [MEDIUM] Two-sided ratchets that fail on *improvement*

- `tests/settings-empty-value.py:156` — `check("the baseline is not stale ...", not fell, ...)` **fails when a
  reader count FALLS**; a genuine fix that removes an `os.environ.get(NAME, default)` reader turns the suite red
  until someone runs `--update` to lower `tests/environ-default.baseline`.
- `tests/day-boundary-scan.py` and `tests/env-file-reader.py` are the same pattern (a fall = "the list is stale,
  lower it").
- `tests/private-refs.sh` / `tests/install-retired.sh` / `tests/contract-level.py` are honest ratchets, but the
  two-sided ones above mean a correct change is blocked by CI by default.

### 5.8 [LOW] Green can depend on the host (PATH, clock, real timers)

- `test-package.js` spawns `npm` from `PATH` (not `process.execPath`); it failed on this host because WSL's
  `PATH` resolves `npm` to the Windows build. Any host where `npm` is not a working Node install fails it —
  a host-dependent green.
- 7 JS tests use **real** `setTimeout`/`await new Promise` (no `MockTimers` under `tests/`): `test-assessment.js`,
  `test-child-retry.js`, `test-durable-runner.js`, `test-p6.js`, `test-resume-and-locks.js`, `test-run-manager.js`,
  `test-stage-timeout.js`. `test-resume-and-locks.js` took 18.2 s (the longest by far); under CI load these are
  the likely flake
  source.
- `tests/interactive-lane.py:71` uses `datetime.now(timezone.utc).date()` to build a store key — a date that
  flips at midnight; the assertions are date-relative so it is safe today, but it reads the host clock.

### 5.9 [LOW] Two real JS tests are outside `npm test`; one Python smoke test covers only 2 tools

- `test-orchestration-boundaries.js` is registered nowhere in `npm test` at the audited base — it only runs if
  invoked by name. **Already fixed upstream**: at `e95a3e3` the `npm test` chain includes it (between
  `test-stage-timeout.js` and `test-problems.js`). `test-offline-smoke.js` is deliberately manual.
- `tests/tools-with-a-module-path-start.py` runs `--help` on only two tools (`model-widen`,
  `openrouter-tools-declared`) and asserts `returncode 0` — a narrow smoke check.

### 5.10 [INFO] What is NOT a defect (to keep the review honest)

- The `check("...", True)` idiom (9 sites, e.g. `spend-window.py:80`, `model-plan-replay.py:92`,
  `task-analysis-model-mode.py:271–294`) is a `try:` / `except SpecificError:` idiom: the `True` branch is
  reached only when the expected exception was raised; the `False` branch (or an uncaught exception) fails. It is
  *not* tautological. (Caveat: an `except` that names a specific error will let a *different* error escape as an
  uncaught crash rather than a named failure.)
- No test in `tests/*.py` hit the network or read a real secret; every `127.0.0.1` URL is a loopback stub and
  the live-gateway calls are patched (`guard-state-machine.py` documents `proxy_ready` stubbed). No test touches
  `/etc/litellm` except the explicitly-labelled `tests/local/` probe (§5.4).
- All 5 of the "5 previously-failing" JS files were confirmed to be missing declared devDependencies, not product
  failures (§2.3).

## 6. Fixes made during the audit

None to the product (read-only audit). Tree-level actions, all recorded in the header:

1. `git fetch origin` + `git rebase origin/future` — base moved `0c3a173` → `2c93b4a` (docs-only delta).
2. `git checkout -- agent-tools/opencode/fl-orchestrate/package-lock.json` — reverted the earlier session's
   `npm install` modification. The committed lock is still wrong (that is finding §5.1); reverting restores the
   *committed* (broken) state, which is what an audit must preserve, not fix.
3. Kept `node_modules` (gitignored) so §2.3–2.4 could be measured.
4. Scratch in a fresh temporary directory (scripts + per-file outputs); removed at the end. The test-run
   leftovers the Python suite itself leaves in `/tmp` (§5.5) were swept for the ones this audit created.

Note: a *second, unrelated* session was concurrently running its own test suite on this host and was writing its
own `/tmp` artifacts (500+ snapshot dirs, per-user pytest dirs). Those were **excluded by name** from the §5.5
leftover measurement and not touched. This is the reason an earlier naive before/after `/tmp` diff over-counted;
the per-test attribution in §5.5 is the reliable one.

## 7. Handoff for independent review

- **Base**: `2c93b4a77e87da80a7660a0214d02b9917abd7cd` (`origin/future` at audit time). Worktree: a task
  worktree from that base, branch `test-audit/2026-11-29`. Report is the only
  untracked file; `package-lock.json` and the rest of the tree are clean.
- **Upstream delta since the base** (`2c93b4a..e95a3e3`, 10 commits, measured 2026-11-29 ~02:40; one further
  docs-only commit `b1cb24d` landed before publication, changing no test): new
  `tests/quickstart-one-key.py` (+146; the core inventory grows 135→136), `tests/release-cut.py` rewritten
  (+375, still Python 3.11+ so no verdict on this host at either SHA), 10 fl-orchestrate test files changed
  (`test-classification`, `-reask`, `-durable-runner`, `-gates`, `-managed-config`,
  `-orchestration-boundaries`, `-questions`, `-resume-and-locks`, `-run-manager`, `-verification`), source
  changes in `runner.js`/`v2.js`/`verification.js`/`plan-exec.js`/`resume-locks.js`/`run-store.js`, and
  `test-orchestration-boundaries.js` added to the `npm test` chain (§5.9 closed). **Not changed by the delta**:
  `package-lock.json` (§5.1 open), `.github/workflows/checks.yml` (§5.2 open), `tests/guard-state-machine.py`
  (§5.3 open), `tests/local/` (§5.4 open). A reviewer re-basing onto the tip must re-run the JS suite and the
  two new/changed core tests; every verdict in this report is for `2c93b4a` only.
- **Host**: WSL Ubuntu-24.04, Python 3.10.12, Node v22.23.1 (nvm). `gh` not installed; `git`+`ssh-keygen` present.
- **Coverage table** (per-file exit codes captured; wall times on this host):

| suite | files | green | no-verdict | env-fail | manual | wall |
|---|---:|---:|---:|---:|---:|---|
| Core Python `tests/*.py` | 135 | 132 | 3 (skip, Py 3.10) | 0 | 0 | 40.6 s |
| `smoke-install.sh` | 1 | 1 | 0 | 0 | 0 | 4.28 s |
| `install-retired.sh` | 1 | 1 | 0 | 0 | 0 | 0.19 s |
| `private-refs.sh` | 1 | 1 | 0 | 0 | 0 | 2.2 s |
| JS `tests/test-*.js` | 43 | 41 (42 with `npm` on `PATH`) | 0 | 1 (`test-package.js`, host PATH) | 1 (`test-offline-smoke.js`) | ≈57 s per-file (57.6 s via `npm test`) |
| `tests/local/*.py` | 3 | — (classified, not run) | — | — | 3 | — |
| `checks.yml` | 1 workflow | re-derived, not executed end-to-end | — | — | — | — |

  Slowest single tests: Python `favour-room-start.py` 3.82 s; JS `test-resume-and-locks.js` 18.2 s.

- **Findings ranked** (full text in §5): 5.1 broken lock / `npm ci` fails (**blocker**); 5.2 CI runs no JS tests
  (**blocker**); 5.3 `guard-state-machine.py` fixed `/tmp` paths (**high**); 5.4 `tests/local/*` cannot fail +
  reads a host secret (**high**); 5.5 56/135 tests leave temp dirs (**high**); 5.6 drift/snapshot tests
  (**medium**); 5.7 two-sided ratchets that fail on improvement (**medium**); 5.8 host-dependent green — PATH,
  real timers, clock (**low**); 5.9 `test-orchestration-boundaries.js` missing from `npm test` (**low**);
  5.10 non-defects (for the reviewer).
- **Blockers for "can this be trusted for a GitHub release"**: 5.1 and 5.2. Both are release-process gaps, not
  demonstrated product defects — the audit found no product bug that a test proved; every non-green run was
  classified as environment or manual.
- **Blockers for a *CI-verifiable* release**: fix 5.1 (commit a working lock) and 5.2 (add a `node 22 +
  npm ci + npm test` step), plus add `test-orchestration-boundaries.js` to `npm test` (5.9) so the JS gate is
  complete. 5.3/5.5 are CI-host hygiene that will bite as the suite is used concurrently (disk + cross-run
  contamination) and should be fixed before the JS suite joins CI, or the new CI step will leave `/tmp` behind.

### Answer to "can this test suite be trusted for a GitHub release?"

**The core (Python) suite: yes, with caveats.** 132/135 are real, offline, per-file exit-coded checks on this
host; the 3 no-verdict ones are honest `skip:`s on Python 3.10 and run on CI's 3.11/3.12. The caveats are that
many are drift/ratchet/snapshot guards (5.6, 5.7) rather than behaviour tests, that a large share leave temp
dirs (5.5), and that one hard-codes `/tmp` (5.3) — none of which change the fact that a red is a red.

**The plugin (JS) suite: not yet, as it stands today.** 42/43 files are green and meaningful, but they are not
reproducible from a clean checkout (`npm ci` fails, 5.1) and CI never runs them (5.2). Until those two are fixed,
a green `main` says nothing about the plugin that is actually shipped. So: the repository's *CI* cannot be
trusted to gate a release of the plugin today; the plugin's correctness rests on a locally-run, hand-installed
JS suite.

*End of report. The audit's scratch directory and this session's test-run leftovers were removed at the end;
the concurrently-running session's `/tmp` artifacts were left in place.*
