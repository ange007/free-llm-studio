# PLAN: an actions layer - one registry for test_run, install, build and the like

Status: design, awaiting independent review (2026-10-06). Not implemented.

## Why
Rooms today run tests, installs and builds through several unrelated paths:
- ServerKit MCP tools (`run_tests`, `run_npm_script`, about 20 more);
- `sk-run` verbs;
- the bridge measuring a run on its own (`note_test_result`, "прогін міряв місток");
- the scout validating that a task's `check:` can run;
- sub-agents with a bare terminal.

Measured on 2026-10-06:
- Sub-agent jobs: 25% useful before today's changes, 0 of 65 installs succeeded, up to 30 iterations and 300–800k prompt tokens per job, and the parent redid the run itself.
- 123 test/build outputs over 6,000 characters entered room contexts.
- `obs-cap.py` already trims output, but it is pilot-only.

Owner, 2026-10-06:
- one-call tools such as `test_run(scope)`, where the tool works out how to run from the project, and a small model at most summarises;
- «як це все зробити правильно і універсально та розширювано в майбутньому»;
- standing rule: universal and self-configuring for a fresh install with no agent to tune it; no provider, model or project names in code; light code, one source of truth, a replacement deletes what it replaces.

## Design
1. **An action is data.** One registry, e.g. `rigcore/actions/registry.yaml` plus a per-project overlay. Each entry holds:
   - `name` and `inputs` (a JSON schema);
   - `resolve`: which project facts decide the command;
   - `run`: which executor;
   - `shape`: which output parsers apply;
   - `summarize`: an optional small-model summary over a size cap;
   - limits per room (calls per day, wall time);
   - `exposes`: room tool / CLI / panel / check.

   Starting actions: `test_run(scope)`, `install()`, `build()`, `typecheck()`, `lint()`. Adding `e2e`, `migrate` or the like is one entry.
2. **Project facts are derived, not configured.** How to test, install or build comes from the project's own files: `package.json` scripts, workspaces, `composer.json`, `phpunit.xml`, vitest/jest/playwright configs, compose files, and the ServerKit stack the rig already maps.
   - A project may add `.freellm/actions.yaml` to override or extend. That file lives in the project, not in rig code.
   - The facts are cached per project head.
   - This reuses and replaces the scout's runnable-check validation and `sk-run`'s verb table, so there is one resolver.
3. **Executors are adapters behind one interface:** `run(command, cwd, project, timeout) -> {exit, stdout_path, duration}`. ServerKit/`sk-run` is ours; plain docker and a local executor are the obvious others. The adapter is chosen by config.
4. **Output shaping is plugins with one result schema:** `{ok, exit, counts, failures: [{name, file, line, message}], first_error, raw_log_path, truncated}`.
   - Parsers ship for vitest, jest, phpunit, pytest, tsc, eslint, npm and composer.
   - Unknown output gets the generic head/tail/failure-line trim, which is `obs-cap.py`'s logic, moved into the layer and deleted from the hook.
   - A new tool's format is one parser file.
5. **The summary is optional and the last step.** Only when the shaped result is still over the cap does one single-shot `ai_command` call run, on its own small-model lane (not the room condenser's `condense`). It writes 3–5 lines: what broke, where, the likely cause. No sub-agent loop, ever.
6. **One action, many doors, all generated from the registry:**
   - room tools in conversation-mcp, with versioned names per the client-tool rule;
   - the CLI;
   - panel buttons;
   - the task `check:`, which runs through `test_run` so the room and the gate see the same thing;
   - the bridge's own run measurement, which replaces `note_test_result`'s separate path.

   Spend and room metadata are carried on every model call.
7. **Sub-agents** stay only for multi-step jobs with their own context (a wide exploration that returns a map, an independent reviewer). They get the same action tools, never a bare terminal for install or test.

## Migration
Each step deletes what it replaces:
1. Build the registry, resolver and shaper, with tests on fixtures.
2. Ship the `test_run` room tool and switch the bridge's run measurement and the scout's check validation to it.
3. Ship `install` and `build`, and retire the ServerKit tools the rooms no longer need.
4. Fold `obs-cap.py` in and delete it.

## Open questions for review
- Is a separate resolver warranted, or should `sk-run`'s verb table simply be the registry?
- Where does the boundary between ServerKit (the app host) and the rig (devtools) belong, given rooms run on 109 and apps run on 105?
- How are per-room limits enforced without a new service?
- What about monorepos and multi-project tasks (one task touching @foundation and kontrl)?

## Owner, 2026-10-06: other ecosystems
«бо ще треба тести/збірки для go, python, android/ios і т. д.» The layer must not be a PHP/JS layer with extensions bolted on.
- **Ecosystems are detected by marker files, as data.** Each marker file maps to resolve rules: test, install, build, typecheck and lint, plus the report flags.
  - `go.mod` → `go test -json ./...`, `go build ./...`, `go vet`
  - `pyproject.toml`, `setup.cfg` or `requirements*.txt` → `pytest --junitxml`; uv, poetry or pip install
  - `build.gradle(.kts)` or `settings.gradle` → `./gradlew test` or `assemble`, with the JUnit XML under `build/test-results`
  - `pom.xml` → `mvn test`, surefire XML
  - `*.xcodeproj`, `*.xcworkspace` or `Package.swift` → `xcodebuild test` with `-resultBundlePath`, or `swift test`
  - `Cargo.toml` → `cargo test`
  - `*.csproj` or `*.sln` → `dotnet test --logger trx`
  - `package.json` and `composer.json` as today
  - polyglot repos and monorepos: several markers give several targets, and `scope` picks one
- **Machine-readable reports first, text second.** The shaper's primary inputs are the standard report formats: JUnit XML (gradle, maven, pytest, phpunit, vitest, jest, karma), `go test -json`, TAP, TRX, and xcresult (via `xcrun xcresulttool`). One JUnit XML parser covers most ecosystems. The resolver asks each tool for its report file; text parsers and the generic trim are fallbacks.
- **Executors declare capabilities.** These are OS, available toolchains (go, python, jdk/android-sdk, xcode, node, php), devices or emulators, and resource limits. The action routes to an executor that has what the target needs.
  - iOS/macOS builds need a macOS executor, for example a remote Mac runner adapter.
  - Android instrumented tests need an emulator-capable executor.
  - If no executor can serve the target, the action answers explicitly ("no executor for <toolchain>"). It never runs a command that cannot work.
- **Toolchain setup is an action too.** For example `toolchain(go@1.23)`, through the executor: a container image per toolchain, or the host's own toolchain if it has one. Versions come from the project files (`go.mod` go line, `.python-version`, `.nvmrc`, gradle wrapper, `.xcode-version`) where present.

## Independent design review, 2026-10-06 (Opus): GO with changes. This supersedes the design above where they differ.
What the design got wrong about today (verified):
- **A shared check resolver exists.** `rigcore/common/checkplan.py` and `measure.py` (`unmeasurable`, `runner_facts`, `TOOL_VERB`, `KIND_VERBS`) are used by dispatch, scout, splitter, onbase and gate/check. Grow the registry and resolver out of them.
- **Executors take only (verb, args) from a whitelist, never a command line.** `sk-run` is an ssh forced command running as root on the host that serves live sites. A free-form `run(command, ...)` would be a security regression.
- **The gate's verdict is the exit code.** Parsers add evidence, or downgrade a result to unmeasured. They never turn red into green, and "0 tests" or an unreadable report is unmeasured.
- **`note_test_result` is a note, not a measurement.** The bridge's real measurement is `gate_run`. Delete the note once rooms use `test_run`.
- **The real obstacle to other ecosystems:** every non-library project goes to `run_tests` (`php artisan test`), and "application" means "Laravel" in `gate_run`, `measure.py` and `worker-tool-profiles.json`.
- **Security:** the gate reads `.freellm/readignore` from the ROOM's branch (`merge/policy.py`), and `sk-run` reads `.freellm/toolchain` from the room's tree. A room can loosen its own gate.
  - The gate reads `.freellm/*` from the base branch only.
  - Diffs touching `.freellm/**`, test configs or `package.json` scripts are flagged to the reviewer and the owner.
  - `.freellm/actions.yaml` may only pick among registry options, never carry a command.

Over-engineered for now:
- executor adapters (there is one executor);
- capability routing, remote Mac and emulators;
- per-room limits in the registry;
- panel buttons;
- a separate toolchain action;
- the ai_command summary (later).

An "executor" stays a one-key config until a second one exists. Today's demand: all 29 `check:` lines are vitest, artisan, phpunit or playwright.

Revised plan. Each step deletes what it replaces:
1. **`rigcore/actions/result.py`** with `interpret(got)`, `shape()` and the schema, tested on real captured fixtures.
   - Delete: the 5 DENIED/error/exit interpret blocks (onbase.run_steps, check_gate_run, gate_run, component_gate_run, component_gate_fallback), the 4 excerpt pickers, the 6 summary readers (summary_line, component_summary, tests_reported, failed_files/failed_test_file_count, looks_red), and the dead `serverkit-mcp/sk_tools.py`.
   - No behaviour change.
2. **`actions/ecosystems.json`** (markers → actions → verb/args/report flag), and a resolver grown out of `measure`. The scout's own runner detection goes.
3. **`sk-run` reads the same JSON** (deployed with md5 parity), with generic verbs per action. The npm allowlist's four copies become generated.
4. **`test_run(scope)`** carries the room key in the dispatched mcp_config. `gate_run` and `component_gate_run` go through the resolver (no Laravel hard-coding), with the `.freellm` base-branch rule.
5. **Room tool profiles come from the marker table.** Delete `note_test_result`, `oh-subagents/test_runner.md`, unneeded per-suite tools, and `project-shapes`' own detection.
6. **Then:** install/build, JUnit flag injection (to a temp dir outside the tree), go/python rows when a project needs them, and the ai_command summary.
