# Toolchain packs: one folder per language or tool (design, rev. 2, 2026-10-25)

Status (2026-10-25, evening): s0-s9 built; s6-s8 on a branch of `installed` 1716d297, not shipped - node22 and php83 on the built-in
runners through one suite table (`packspec.BUILTIN_SUITES`), D1-D8 and P1 taken, node20/24 and php82/84 dropped, the node/php result chain
moved into the parser registry after the corpus replay, go127 and `prepare_from` with devilboxLauncher's declaration as the example
(docs/OPERATOR.md, "The app host's images: toolchain packs" and "Tests only on CT 109 / VM 105 slots"); section 13 measured. Below, the
design as it was written (rev. 2): DESIGN, read-only on code and hosts. *measured* = read on VM 105 or from the publisher on 2026-10-25;
*estimate* = to be measured in the step that names it. Line references are to the main checkout at `5feaa42d` (the landing gate, `a6cea710`,
included). Rev. 2 takes in the independent review and the owner's install rule (everything by the repo's own scripts, section 10); where the
code said otherwise, see "Review answers" at the end.

The owner's ask (2026-10-25): make test images "universal - for any languages, tools - maybe with templates, so users can easily add what they
need". Trigger: `kontrl-mobile` (Flutter). Owner's choice for Flutter on VM 105: `flutter analyze` + `flutter test` + `flutter build web`; no
Android SDK, no iOS (the project's GitHub CI keeps them). Addendum: node and php are first-class packs now; the owner's Go projects (three Wails v2
GUIs, a win32 GUI, a plain module) are covered, including Windows cross-builds and what of a GUI can be tested headless.

Shape of v1, kept light on purpose: **node and php keep their runners** (today's code, moved into one place, behind pack names); the
**declarative command form is for new packs** (flutter, go). A pack is a folder with an image and a short manifest; a template is a pack to copy.

## 0. What exists, and what blocks a new kind of project

| piece | where | decides |
|---|---|---|
| image table | `app-host-scripts/rig-images.conf:10-32` | allowlist (node20/22/24, php82/83/84), `ROLE_NODE=node22`, `ROLE_PHP=php83`, alias, build stage, owner keep list |
| reader + builder | `rigimages.py:100-195` | `rig-<name>:<md5-12 of the Dockerfile>`, flock build; `keep()` protects ROLE images only (`:187-195`) |
| slot runner | `proj-test` | node suites (`:63-77`); a project must have `package.json` (`:85-90`); php delegated to sk-run (`:106-140`) |
| room runner | `sk-run`, `sk-run-{tools,verbs,deps,e2e}.sh` | forced command; `tool_of` (`sk-run-tools.sh:147-159`), `tool_mounts`/`tool_run` (`:363-492`), verbs |
| rig side | `checkplan.py`, `measure.py`, `taskready.py`, `gate/tests.py`, `gate/e2e.py`, `gate/landing.py`, `onbase.py`, `actions/result.py` | check lines, measurability, gate suites, reading output |
| room tools | `serverkit-mcp/server.py:556-711` | `run_tests`, `run_phpunit`, `run_npm_script`, `run_unit_spec`, `run_e2e`, `install_deps` (MCP tools, per profile in `etc-openhands/worker-tool-profiles.json`) |

Three facts the design must change, not just extend:

- **A top-level project without a stack is unreachable** (B1). sk-run admits a top-level name only with `/opt/stacks/<name>` (`is_application`,
  `sk-run:51-67`, checked at `:307-312`), `tool_workdir` knows only `/components` and `/libs` (`:82-84`); proj-test needs `package.json`
  (`:85-90`); `measure.kind_of` calls everything outside components/libs an `application` (`measure.py:40-43`); the gate sends every
  non-library project to `run_tests` = `php artisan test` (`gate/tests.py:167-186`, library test `records.is_library_project`, `records.py:1327`).
  kontrl-mobile is exactly such a project.
- **Applications are gated by `run_tests` alone** (B2): `project_runners` (`gate/tests.py:741-772`) is reached only on the library path
  (`:659-738`). Their node verbs run INSIDE the compose stack (`sk-run-verbs.sh:111-127` build + ssr restart, `:206-210` install, `:226-228` unit;
  application e2e with its lease, `sk-run-e2e.sh:260-315`). This stays.
- **sk-run's generic argument filter refuses `,` and `@`** for every verb (`sk-run:332-336`), before `component_e2e`'s own comma grammar
  (`sk-run-e2e.sh:216`): the gate's multi-spec e2e call (`gate/e2e.py:132-134`, `",".join(specs)`) and an `@scope` path in `unit` cannot pass.
  A separate fix now; the `suite` verb below validates its argument against the suite's own pattern.

VM 105 (*measured*): root 71 GB, **18 GB free**; 4 CPUs, 10.9 GB RAM; images 7.85 GB (`rig-node22:52b90476ef42` 272 MB, `rig-php83:763c3c052138`
= `rig-php-demo:8.3` 703 MB); build cache 3.5 GB (3.3 reclaimable); volumes 5.1 GB (`sk_pw_browsers` 659 MB, `nodedeps_*` 1.41 GB).
kontrl-mobile (*measured*): git on `main` at `9373e28`, mirrored (`mirror-sync.conf`, 5feaa42d), `.dart_tool` in `.megaignore` and `.gitignore`,
no `*.g.dart` committed (codegen is required before analyze); CI pins `FLUTTER_VERSION: "3.44.6"` and runs pub get → build_runner → gen-l10n →
format → analyze → test. Go projects (*measured*, `D:\Develop`, none under Domains): devilboxLauncher (go 1.23, Wails 2.12, Vue, 4 test files,
per-OS files), auto-scroll (go 1.23, Wails, Svelte, untagged `winapi.go`), CYD companion (go 1.25, Wails + energye/systray), mmonitor (go 1.24,
getlantern/systray + gonutz/wui, win32 only, CI on `windows-latest`), goinsta (go 1.16, plain).

## 1. Project kinds (B1)

| kind | rule | runs where | gate |
|---|---|---|---|
| library | `components/*`, `libs/*` (today) | its pack's image, tree at `/components/<n>` or `/libs/<n>` | `component_gate_run` (today) |
| application | top-level dir + `/opt/stacks/<n>/docker-compose.yml` (today) | its own compose `app` service | `run_tests` only (today, B2) |
| **standalone** (new) | top-level dir, no stack, at least one resolved pack | its packs' images, tree at `/src/<n>` | the library path: the packs' gate suites |

Where the kind is decided, once: sk-run `project_kind` (beside `is_application`; `is_project_app`, `app_source`, `tool_workdir`, `name_ok`'s strict
top-level rule and the component verb allow-list `sk-run:324-327` read it; a standalone takes the component verbs plus `suite`); sk-run `apps`
prints `kind=library|application|standalone`; rigcore's one reader is `records.project_kind(project)` from that list (cached like today's
`apps`), used by `measure.kind_of`, `records.is_library_project`'s callers in the gate (`gate/tests.py:145,167`) and `onbase._suite_steps`
(`onbase.py:105-114`). proj-test's `project_dir` (`:85-90`) accepts a top-level directory whose packs resolve. Shipped in s4 (host) and s5 (rig).

## 2. The pack

```
devtools-stacks/app-host-scripts/toolchains/
  node22/  node20/  node24/  php83/  php82/  php84/     pack.toml (+ Dockerfile for node22, php83): built-in runners
  flutter344/  go127/                                   pack.toml, Dockerfile, fixture/, fixture-red/: declarative
  _templates/blank/                                     the declarative skeleton (go127 and flutter344 are templates too)
```

rig-ship installs the folder to `/usr/local/lib/sk-toolchains/` on 105 (replacing `/usr/local/lib/sk-images/` and the TOOLCHAIN/ROLE/ALIAS/IMAGE
lines) and, as rigcore package data, to CT 109. Format: TOML (`tomllib` is stdlib in both hosts' Python 3.13, *measured*; bash asks
`rigpacks.py`). Every run prints `pack@<md5-8 of pack.toml>`; when it differs from 109's copy, rigcore records the run **unmeasured** ("the two
installs of <pack> differ: re-ship"), never green or red.

### 2.1 Built-in packs (node, php): image + detection + suite names

```toml
schema = 1
[pack]
name = "node22"                 # ^[a-z][a-z0-9]{1,15}$; what `.freellm/toolchain` names
family = "node"
default = true                  # was ROLE_NODE (rig-images.conf:20)
runner = "builtin:node"         # the moved functions (2.2); the manifest does not re-encode them
budget_mb = 400                 # measured 272 MB
[detect]
files = ["package.json"]        # tool_of (sk-run-tools.sh:156)
[image]
base = "node:22-slim@sha256:83f487e0a63425e5b4d146fb5e5be574bcbe1b7b843d3ebafdd95eaf7767a7e5"
dockerfile = "Dockerfile"       # images/node22/Dockerfile moved byte for byte: the tag stays rig-node22:52b90476ef42
suites = ["deps", "unit", "typecheck", "build", "lint", "script", "e2e-desktop", "e2e-mobile"]
```

`php83` is the same shape: `runner = "builtin:php"`, `files = ["composer.json"]`, base `php:8.3-cli@sha256:83024bef...`, its Dockerfile,
`aliases = ["rig-php-demo:8.3"]`, `build_stages = ["composer:2"]`, `suites = ["deps", "tests", "phpunit", "lint"]`: `tests` (`php artisan test`,
stack) and `phpunit` (`vendor/bin/phpunit`) stay **two suites**, as `run_tests` and `run_phpunit` are (M8). `node20`, `node24`, `php82`, `php84`
are four lines each (base image only, no Dockerfile, as today) so `test_sk_run_helpers.py:41` and sk-demo's families (`sk-demo.py:406-419`)
keep working (Q7 asks whether to drop them).

Image tag: md5-12 over the Dockerfile bytes when the pack has no `args` and its build context holds only the Dockerfile (today's tags unchanged);
otherwise md5-12 over the Dockerfile, the sorted args and every context file.

### 2.2 What the built-in runners are (moved, not rewritten)

`builtin:node`: `tool_mounts` with the `nodedeps_*` volumes, `.sk-lock-sha`, `tree_lacks_deps`, `nm_fallback_guard`, the slot `nm_cache`
(`sk-run-tools.sh:9-11,39-130,336-479`, `nodedeps.py`, `slotenv.nm_cache_*`); verbs npm (allowed scripts), install (incl. `install <component> tree`,
`sk-run-verbs.sh:160-178`), unit, refresh-deps refusal for node; the application branches in the compose stack with the ssr restart (B2); the
component e2e (`pw_select`, script mode = `npm run test:e2e -- --project=... --workers=2 <specs>`, `sk-run-e2e.sh:117-258`); proj-test's suites.
`builtin:php`: `install_php` keyed cache, `lib_unlocked`, `vendor_provider`, `refresh_canonical_deps`, `refresh_app_deps`, the application
composer cache keyed `<app>-app` (`sk-run-deps.sh:6-240`, `sk-run-tools.sh:246-334`), `ensure_test_db`, the `tests`/`phpunit` verbs
(`sk-run:451-494`). One list of npm scripts: `checkplan.NPM_SCRIPTS` (`checkplan.py:17-18`) is the owner; sk-run's case (`sk-run-verbs.sh:82-92`)
and the hook's copy (`canvas-workspace/deny-test-runner.py:35-36`) are generated from it at ship time, a test holds them equal (`lint:fix` is in
sk-run's list only today).

Deltas when node and php move (each pinned by a test in s6/s7):

| | today | after |
|---|---|---|
| D1 | proj-test containers have no `NODE_OPTIONS`/`CI`; sk-run's have them (`sk-run-tools.sh:491`) | both have them |
| D2 | proj-test `npm run --if-present test` (`proj-test:324`): no `test` script = PASS | "no suite" (unmeasured, gate fallback), as sk-run |
| D3 | proj-test e2e-desktop: no memory cap, no `--workers`; sk-run: 3g/3 cpus/2 workers (`sk-run-e2e.sh:250`) | sk-run's caps for both; e2e-mobile keeps 3g + 2 workers, slots only |
| D4 | proj-test `--grep`; sk-run e2e has none | kept, proj-test only |
| D5 | sk-run component `npm test` takes no heavy lock (only build, `sk-run-verbs.sh:99`); proj-test unit takes `-s` | `-s` in both (Q11) |
| D6 | tree at `/work` in proj-test, `/components/<pkg>` in sk-run: a node_modules installed in one carried `/work/...` links into the other (OPERATOR.md:2282-2288) | one path per project for both runners; OPERATOR.md's note updated in s6 |
| D7 | proj-test e2e: `--network host` + `port_alloc`, pie-js literals `packages/element/playwright.config.ts`, `prepare.mjs` (`proj-test:395-421`) | bridge, the project's own `test:e2e` script (pie-js's is exactly that command, *measured*), its webServer port inside the container's own network |
| D8 | `tool_run` puts `NODE_OPTIONS`/`CI` into php containers too | node only |
| P1 | `COPY --from=composer:2` unpinned (images/php83) | `composer:2@sha256:` in s7: the php83 tag moves once, the alias with it |

The proj-test output contract stays: `testing sha:`, the last 4000 characters, `--- <p> <s>: PASS|FAIL in Ns ---`, `--json` =
`{project, suite, slot, rc, seconds, sha}`, the whole log beside the slot (node keeps `dist/proj-test-last.log` until s6).

### 2.3 Declarative packs: the schema

```toml
schema = 1
[pack]
name = "flutter344"; family = "flutter"; default = true; summary = "..."; budget_mb = 2500
[detect]
files    = ["pubspec.yaml"]
contains = { "pubspec.yaml" = 'sdk:\s*flutter' }                     # optional
version  = { file = "pubspec.yaml", regex = '...', must_allow = "3.44.6" }   # refuse when the project's own constraint excludes the pack
[image]
base = "...@sha256:..."; dockerfile = "Dockerfile"; args = {}; build_timeout_s = 900
[run]                       # defaults for every suite
network = "none"            # none | bridge
limits  = { memory = "2g", swap = "2g", cpus = 2, pids = 2048 }   # memory = swap: no swap escape
env     = {}                # ^[A-Z][A-Z0-9_]*$ keys
params  = {}                # key -> {pattern, default}: what a project may set in `.freellm/suites`
[deps]
lock    = "pubspec.lock"
volumes = [{ name = "pub", path = "/rigcache/pub", cap_mb = 600 }]   # docker volume rigcache_<pack>_<name>
overlay = [".dart_tool", "build"]                                    # room trees only (6)
[suite.<name>]              # generic names: deps, prepare, analyze (alias typecheck), lint, unit, build
cmd      = "..."            # `sh -c` INSIDE the container; @param@ filled only with validated, shell-quoted values
arg      = { name = "spec", pattern = '^...$' }   # optional; checked by rigpacks, not by sk-run's generic filter
after    = []               # suites run first when their stamp is stale
inputs   = []               # globs whose sha256 is the suite's stamp (prepare: rerun only when its inputs changed)
writes   = false            # false: the tree is mounted read-only; true: read-write, as the tree's owner
parser   = "flutter-test"   # a name of the registry (8)
heavy    = "s"              # s | x (slotenv.heavy_acquire / heavy_guard)
timeout_s = 900
gate     = false            # true | "fallback" (the gate's run when the project has no unit suite)
rooms    = true
advisory = false            # warnings only
network  = ""               # override; only deps may be bridge
limits   = {}               # override
check    = [ { form = "flutter test", suite = "unit", arg = "spec" } ]   # task-file check commands -> suites
[validate]                  # validate_code per extension: a suite run read-only on the given files (5)
".dart" = { suite = "analyze", files = true }
```

No `variants`, `when`, `hook`, `stack`, `[project]`: a conditional step is a shell `if` inside `cmd`, stacks are php's built-in runner, and the
hygiene/code lists get the new names appended where they live (9).

### 2.4 flutter344

```toml
schema = 1
[pack]
name = "flutter344"
family = "flutter"
default = true
summary = "Flutter 3.44.6 / Dart 3.12.2: analyze, test, build web; no Android SDK, no iOS"
budget_mb = 2500
[detect]
files = ["pubspec.yaml"]
contains = { "pubspec.yaml" = 'sdk:\s*flutter' }
version = { file = "pubspec.yaml", regex = '(?m)^\s+flutter:\s*"?([^"\n#]+)', must_allow = "3.44.6" }
[image]
base = "debian:bookworm-slim@sha256:<pinned by rig/toolchain pin>"
dockerfile = "Dockerfile"
args = { FLUTTER_VERSION = "3.44.6", FLUTTER_COMMIT = "ee80f08bbf97172ec030b8751ceab557177a34a6" }   # releases_linux.json
build_timeout_s = 1800
[run]
network = "none"
limits = { memory = "2g", swap = "2g", cpus = 2, pids = 2048 }
env = { PUB_CACHE = "/rigcache/pub", FLUTTER_SUPPRESS_ANALYTICS = "true", CI = "true", HOME = "/tmp" }
[deps]
lock = "pubspec.lock"
volumes = [{ name = "pub", path = "/rigcache/pub", cap_mb = 600 }]
overlay = [".dart_tool", "build"]

[suite.deps]
cmd = "flutter pub get --enforce-lockfile"
inputs = ["pubspec.yaml", "pubspec.lock"]
writes = true                   # .flutter-plugins-dependencies, .dart_tool
network = "bridge"
heavy = "x"
timeout_s = 600

[suite.prepare]                 # what CI runs before analyze: build_runner (*.g.dart are not committed) and gen-l10n
cmd = "if grep -Eq '^\\s+build_runner:' pubspec.yaml; then dart run build_runner build --delete-conflicting-outputs; fi; if [ -f l10n.yaml ]; then flutter gen-l10n; fi"
after = ["deps"]
inputs = ["pubspec.lock", "build.yaml", "l10n.yaml", "lib/**/*.dart", "lib/**/*.arb", "!lib/**/*.g.dart", "!lib/**/generated/**"]
writes = true
heavy = "x"
timeout_s = 900

[suite.analyze]
cmd = "flutter analyze --no-pub"
after = ["deps", "prepare"]
parser = "dart-analyze"
gate = true

[suite.lint]
cmd = "dart format --output=none --set-exit-if-changed lib test"
parser = "dart-format"
advisory = true

[suite.unit]
cmd = "flutter test --no-pub --reporter expanded --concurrency=2 @spec@"
arg = { name = "spec", pattern = '^test/[A-Za-z0-9_./-]+_test\.dart$' }
after = ["deps", "prepare"]
parser = "flutter-test"
limits = { memory = "3g", swap = "3g" }
gate = true

[suite.build]
cmd = "flutter build web --no-pub --release"
after = ["deps", "prepare"]
parser = "build"
limits = { memory = "3g", swap = "3g", cpus = 3 }
heavy = "x"
timeout_s = 1200
gate = "fallback"

check = [ { form = "flutter test", suite = "unit", arg = "spec" }, { form = "flutter analyze", suite = "analyze" },
          { form = "flutter build web", suite = "build" }, { form = "dart format", suite = "lint" } ]
[validate]
".dart" = { suite = "analyze", files = true }
```

Dockerfile (sketch). The warm-up makes `network = "none"` hold; `chmod` lets a suite run as the tree's owner (uid 10001 for a room tree, root
for a slot) on a flutter whose `bin/cache` it writes stamps into:

```dockerfile
FROM debian:bookworm-slim@sha256:<pin>
ARG FLUTTER_VERSION FLUTTER_COMMIT
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl git unzip xz-utils && rm -rf /var/lib/apt/lists/*
RUN git clone --depth 1 --branch "$FLUTTER_VERSION" https://github.com/flutter/flutter.git /opt/flutter \
 && test "$(git -C /opt/flutter rev-parse HEAD)" = "$FLUTTER_COMMIT"
ENV PATH=/opt/flutter/bin:/opt/flutter/bin/cache/dart-sdk/bin:$PATH FLUTTER_SUPPRESS_ANALYTICS=true CI=true
RUN flutter config --no-analytics --no-cli-animations --no-enable-android --no-enable-ios --no-enable-linux-desktop \
      --no-enable-windows-desktop --no-enable-macos-desktop && dart --disable-analytics \
 && flutter precache --web --no-android --no-ios --no-linux --no-windows --no-macos --no-fuchsia \
 && flutter create --platforms=web /tmp/warm && cd /tmp/warm && flutter test && flutter analyze && flutter build web \
 && rm -rf /tmp/warm /root/.pub-cache && git config --system --add safe.directory '*' && chmod -R a+rwX /opt/flutter
```

Not a published image: `ghcr.io/cirruslabs/flutter:3.44.0` is **2.28 GB compressed** (*measured*, amd64 manifest; 3.27.0: 1.20 GB) because it
carries the Android SDK; the release archive `flutter_linux_3.44.6-stable.tar.xz` is **1.54 GB** compressed (*measured*; 3.27.0: 0.70 GB). The
shallow clone with `precache --web` only: *estimate* 1.3-1.9 GB, budget 2.5 GB, measured in s3. kontrl_mobile uses `google_fonts`, which fetches
fonts at run time: a widget test that renders with it fails under `network = "none"`; that is the project's to fix
(`GoogleFonts.config.allowRuntimeFetching = false` in tests), and the first s4 run will say whether it bites.

### 2.5 go127

```toml
schema = 1
[pack]
name = "go127"
family = "go"
default = true
summary = "Go 1.27.3, CGO off: vet, test (native), build (any GOOS)"
budget_mb = 450
[detect]
files = ["go.mod"]
version = { file = "go.mod", regex = '(?m)^go (\d+\.\d+)', at_most = "1.27" }    # a `toolchain` line above 1.27 is refused too
[image]
base = "debian:bookworm-slim@sha256:<pin>"
dockerfile = "Dockerfile"        # ca-certificates, git, curl; go1.27.3.linux-amd64.tar.gz checked by sha256
args = { GO_VERSION = "1.27.3", GO_SHA256 = "65efbc80fdc1fa2cd2631cad5b481777a68e8725f34e89f50fc6ac714e379b40" }   # go.dev/dl, 70.6 MB
[run]
network = "none"
limits = { memory = "2g", swap = "2g", cpus = 2, pids = 4096 }
env = { GOTOOLCHAIN = "local", GOFLAGS = "-mod=readonly", GOPROXY = "off", CGO_ENABLED = "0", HOME = "/tmp",
        GOMODCACHE = "/rigcache/gomod", GOCACHE = "/rigcache/gobuild" }
params = { target_os = { pattern = '^(linux|windows)$', default = "linux" },
           build_tags = { pattern = '^[a-z0-9_]+(,[a-z0-9_]+)*$', default = "" },
           unit_tags = { pattern = '^[a-z0-9_]+(,[a-z0-9_]+)*$', default = "" },
           prepare_from = { pattern = '^node22@[a-z0-9][a-z0-9_-]{0,31}:build$', default = "" } }
[deps]
lock = "go.sum"
volumes = [{ name = "gomod", path = "/rigcache/gomod", cap_mb = 1000 }, { name = "gobuild", path = "/rigcache/gobuild", cap_mb = 500 }]

[suite.deps]
cmd = "go mod download"
inputs = ["go.mod", "go.sum"]
env = { GOPROXY = "https://proxy.golang.org,direct", GOFLAGS = "-mod=mod" }
network = "bridge"

[suite.analyze]
cmd = "GOOS=@target_os@ go vet -tags=@build_tags@ @packages@"          # type-checks test files too, for the target OS
arg = { name = "packages", pattern = '^\./(([A-Za-z0-9_-]+/)*\.\.\.|[A-Za-z0-9_/-]+)$', default = "./..." }
after = ["deps"]
parser = "go-vet"
gate = true

[suite.unit]                     # always native linux: a Windows test binary cannot run here
cmd = 'p=$(go list -tags=@unit_tags@ -f "{{if or .TestGoFiles .XTestGoFiles}}{{.ImportPath}}{{end}}" @packages@); [ -n "$p" ] || { echo "rig: no test files"; exit 5; }; exec go test -json -count=1 -tags=@unit_tags@ @run@ $p'
arg = { name = "run", pattern = '^Test[A-Za-z0-9_]*$', as = "-run=@run@" }   # one test-name prefix; no regex alternation
after = ["deps"]
parser = "go-test"
gate = true

[suite.build]
cmd = "GOOS=@target_os@ GOARCH=amd64 go build -tags=@build_tags@ -o /tmp/rig-out/ @packages@"
after = ["deps"]
parser = "build"
heavy = "x"
gate = "fallback"

check = [ { form = "go test", suite = "unit", arg = "packages|run" }, { form = "go vet", suite = "analyze", arg = "packages" },
          { form = "go build", suite = "build", arg = "packages" } ]
[validate]
".go" = { suite = "analyze", files = "dirs" }
```

Every go suite mounts the tree read-only (`writes = false`): output goes to the cache volumes and to `/tmp/rig-out` inside the container.

Versions (M6): one pack covers the `go` lines 1.16-1.25 of the five projects (the line is a minimum; `GOTOOLCHAIN=local` stops a download).
Compatibility is measured, not assumed: when a project is onboarded, `analyze` + `unit` run once on go127; a project red where its own CI is green
gets an older `goNNN` pack made from the go127 template (`.freellm/toolchain: go116`), and the panel shows which. CGO off: none of the five needs it
for its Windows target; a cgo project gets a `cgo` variant from the template (gcc, *estimate* +0.2 GB).

Cross-compiling: `target_os: windows` (the only non-native target in v1, always CGO off) makes `analyze` and `build` run with `GOOS=windows`
(Wails v2's `go-webview2`, getlantern/systray's and gonutz/wui's Windows code are syscall-only). `unit` stays native with `unit_tags` (default
empty, so `desktop`/`production` tags never pull the Wails/systray GUI into a Linux test build); `go list` leaves out the packages build
constraints exclude; a test package that builds only for Windows fails to build and reads as "did not load", never green. Linux GUI builds (cgo +
webkit2gtk/gtk) are refused with that reason.

Check forms (M6): `./...` contains `..` and is refused by `checkplan._spec_ok` (`checkplan.py:37-38`); `-run 'A|B'` and `^$` hit sk-run's
metacharacter ban (`sk-run:168-170`). So a go check form's argument is parsed by the pack (`packages`: `./...`, `./x/...`, `./x/y`; `run`: one
`Test...` prefix) and travels as the `suite` verb's own argument, checked against that pattern by rigpacks, not by the generic `[A-Za-z0-9_./:-]`
filter. Anything else is "no runner".

### 2.6 Wails without a composite (deferred), and GUIs

A Wails project declares two lines and one parameter:

```
# .freellm/toolchain                 # .freellm/suites
node22@frontend                      go127.target_os:    windows
go127                                go127.build_tags:   desktop,production
                                     go127.prepare_from: node22@frontend:build
```

`prepare_from` runs `node22`'s `build` in `frontend/` (its `npm ci` first, a room-tree overlay for `frontend/node_modules`) before any go127 suite,
stamped by the frontend's inputs, because `//go:embed all:frontend/dist` needs `dist` even to vet. The Wails CLI is not needed:
`frontend/wailsjs` is committed in all three apps (*measured*) and the build is `go build -tags desktop,production -ldflags=-H=windowsgui`.

| what | how on VM 105 | for |
|---|---|---|
| Go logic | `unit`, native | devilboxLauncher (4 test files), any project that adds tests |
| the Windows build compiles | `analyze` + `build`, `GOOS=windows` | all five; the whole gate for mmonitor and auto-scroll |
| the frontend type-checks and bundles | node22 `build` in `frontend/` (`vue-tsc --noEmit && vite build`) | the three Wails apps |
| frontend behaviour | node22 `unit` / `e2e-desktop` against vite with `wailsjs` mocked, once the project has them | Wails apps |
| the real window | not on 105 (Q8): a Linux build needs cgo + webkit2gtk-4.1 + gtk3 + Xvfb, *estimate* +0.6-0.9 GB | - |
| a win32 GUI | cannot run here | GitHub `windows-latest` (mmonitor's `build.yml` already runs `go vet`/`go test`) |

### 2.7 What a project declares, and from which commit it is read (M1)

- `.freellm/toolchain`: one pack per line, `<pack>[@<dir>]`, `#` comments; today's `node22` one-liner keeps working. `@dir` must match
  `^[a-z0-9][a-z0-9_-]{0,31}(/[a-z0-9][a-z0-9_-]{0,31}){0,2}$`, exist on the read commit, and resolve (realpath, no symlink) inside the tree.
  Without the file: every default pack whose `detect` holds at the root. kontrl resolves to `php83, node22` as today.
- `.freellm/suites`: `<pack>.<key>: <value>` lines, parsed not sourced (the `.freellm/deploy` rule, `sk-run-tools.sh:161-177`), only keys the pack
  declares in `params`, each value matched by its pattern. Values reach the container's command line only. No `e2e_config`/`e2e_prepare`: the
  project's own `test:e2e` script already is that (script mode, `sk-run-e2e.sh:239-243`).
- Read from the **merge target's head** (`land["target"]`, `gate/landing.py`), never from the branch or the scratch merge commit: toolchain, suites,
  `e2e-smoke`, `known-red`. Today `gate/e2e.py:81-88` and `project_runners` read `ref or branch` (`gate/tests.py:716,729`), where `ref` is the scratch
  merge commit, so a branch's own edit to `.freellm/e2e-known-red` or `e2e-smoke` counts. Detection of a NEW suite (a `test:e2e` the branch adds)
  may still read the merge commit: it can only add runs. sk-run already reads the toolchain from the canonical checkout (`sk-run-tools.sh:144-149`).
- Neighbour mounts: read-only for every pack except `builtin:node` libraries, whose `pretest` builds a sibling in place (`proj-test:288-291`);
  that exception is Q4.

## 3. One executor

`rigpacks.py` (stdlib, beside slotenv.py on 105) replaces rigimages.py: `resolve`, `lint`, `tag`, `ensure`, `keep`, `validate`, `run`.

- `proj-test <project> <suite> [--arg A] --slot K` is its CLI; sk-run gains `suite <project> <suite> [arg] --in=<key>` (four tokens: added to
  `sk-run:220`'s exceptions; the argument skips the generic filter at `sk-run:332-336` and is checked by rigpacks against the suite's pattern;
  the metacharacter ban at `:168-170` still applies). sk-run's gatekeeping (`:228-426`: `--in`, library rooms, retired trees) is unchanged.
- A run: resolve the packs from the base → pick the suite (`<pack>:<suite>` or every resolved pack's) → `after` suites whose `inputs` stamp is
  stale → `ensure` image → mounts (tree `:ro` unless `writes`; `writes` runs as the tree's owner, `--user <uid>:<gid>`, `HOME=/tmp`, as
  `install <component> tree` does today, `sk-run-verbs.sh:174-177`) → `docker run --rm --name rigsuite-<pack>-<suite>-<pid>` with limits,
  env, network, `--security-opt no-new-privileges`, `--pids-limit`, the heavy lock and e2e seat → the first line
  `---SUITE pack=<name>@<md5-8> suite=<s> parser=<p> tree=<sha>---`, the output, `---EXIT:n---`.
- Every container is named and removed: a trap on EXIT/HUP/INT/TERM and on the timeout runs `docker rm -f <name>` (M9): killing the docker
  client on a timeout leaves the container running; today only the component e2e does this (`sk-run-e2e.sh:236-237`).
- Libraries and standalone projects run in the pack's image; applications keep their compose stack (builtin runners, B2).

## 4. Templates and validation

`rig/toolchain` is an AUTHORING tool (it writes repo files before a commit, like an editor; no host is configured by it): `new <name> --from
<template>` (copy and fill version + checksums), `pin <name>` (asks 105's registry access for the base tag's digest and writes it into
`pack.toml`), `check <name>` (a dry validation in a staging dir on 105, removed after). Installing a pack is only ever rig-ship (section 10).

Templates in v1: `blank` (the declarative skeleton with a one-test fixture), `go` (= go127), `flutter` (= flutter344). Python is left out
(`rig-test-env` serves the rig's own Python); rust, jvm, dotnet, plain dart wait until a project asks.

Before a pack is allowed:

1. **lint** (pure): schema; name; every `FROM` and `COPY --from` names a digest (php83 until P1: listed exception); every download checked by
   sha256 or commit; limits within the host ceilings (memory <= 4g, cpus <= 3); network `none`, `bridge` only on `deps`; every parser exists;
   every `check` maps to a suite; every placeholder declared; budget set.
2. **space**: on 105, refused when `free - budget_mb - Σ cap_mb of its volumes < DISK_GC_MIN_FREE_GB` (15), after `fstrim -v /`; rig-ship's
   post-action that triggers a validation first reads serv1's thin pool (rig-storage-guard's state; refused at `POOL_DATA_WARN_PCT`, 80). A
   validation on first use (below) has the guest check only; the pool stays rig-storage-guard's own alarm.
3. **build**: a result above `budget_mb` is removed and the pack refused with the sizes.
4. **fixture**: every suite on `fixture/` in a throwaway slot as root AND as uid 10001 (the two owners a tree has): green, the parser counts the
   fixture's tests exactly; `fixture-red/`: red, the failing test named. Recorded in `/var/lib/rig-packs/validated/<pack>.json` with the manifest
   md5 and the image size. A pack runs only when installed AND validated for that md5: the allowlist. Nobody starts a validation by hand: rig-ship
   triggers it after installing a changed pack folder (a `post_actions` entry, `rig/rig-ship:1103`), and `rigpacks.py ensure` runs it on first
   use when no record matches (a fresh install, or a ship that could not reach the pool); the result goes to rig-notify only when it fails.

Panel: the projects page shows each project's kind, packs, validation state and image size; the new-project wizard (`panel/projectnew.py:12`,
`NOT_DONE` "suite") gets a toolchain step (detected packs, writes `.freellm/toolchain`); an "add a toolchain" form files a task in
`docs/TASKS/proposed/` only (Q6). An EXISTING folder is taken in by an **adopt** action on the projects page (`rigcore.common.newproject.adopt`,
beside `new_project`): `git init` and a first commit when there is no `.git` (never a push; `mirror-sync` makes the mirror once the project's
line is in `mirror-sync.conf`, `mirror-sync:24`), and the resolved packs' `overlay` directories appended to the project's `.megaignore` and
`.gitignore` when missing, as one commit the owner sees. Idempotent: on a project that has all of it, adopt changes nothing.

## 5. Safety

- The image runs as root on the host's docker: packs are rig code (repo, review, ship). A project names a pack and gives pattern-checked values;
  nothing of a project reaches a Dockerfile, a build context, a docker argument, a mount or the network.
- Host-side logic is never pack code: built-in runners, deps handling, `pw_select`, sk-validate's checkers are the rig's.
- `validate_code` with a pack's `[validate]` (M4): the pack's suite on the given files, tree read-only, `--network none`, no `after`; when the
  deps it needs are absent (no overlay `.dart_tool`, empty module cache) the file is `REFUSED: dependencies not installed - run install_deps`,
  never FAIL.
- Network: build on (checksummed downloads); `deps` bridge; every other declarative suite none; node/php bridge as today (Q3).
- Caps: memory = swap, cpus, pids, `no-new-privileges`, heavy lock with its memory floor (`sk-run:148-163`), e2e seats, 1800 s ceiling.
- `writes` suites run as the tree's owner, never on the canonical checkout (the e2e rule, `sk-run-e2e.sh:212`).

## 6. Disk (M7)

Before s3, in s1, all through shipped code: rig-apphost-gc's default `DEFAULT_CACHE_GB` 3 → 1 (`rig-apphost-gc:68`; about 2.3 of the
3.3 GB reclaimable build cache; `/etc/rig.conf` may still override), its next deep run removes the images no stack or table names (its own rules,
owner's images untouched) and runs `fstrim`; `images/node22-e2e` leaves the repo and the `retired` list (G5, 10.1) removes
`/usr/local/lib/sk-images/node22-e2e`.

| what | cap | counted by |
|---|---|---|
| flutter344 image | 2.5 GB budget (*estimate* 1.3-1.9) | build space check |
| `rigcache_flutter344_pub` | 0.6 GB | build space check; wiped by rig-apphost-gc above its cap |
| go127 image | 0.45 GB (*estimate* 0.3) | build space check |
| `rigcache_go127_gomod` / `_gobuild` | 1.0 / 0.5 GB | same |
| `.dart_tool` + `build` of a slot | inside the slot (`/var/lib/rig-slots`, not MEGA): about 0.5 GB each (*measured* 506 MB canonical) | `SLOTS_MAX_GB` (8) |
| overlays of room trees (`rigtree_<key>_<dir>`) | `OVERLAYS_MAX_GB` 2 total, LRU | rig-apphost-gc hourly; removed by `tree-rm` |

Worst case after both packs: 18 + 2.3 - 2.5 - 0.6 - 0.45 - 1.5 - 2 = about 13 GB free: under the deep-GC floor (15) only when every cache and
overlay is full. The space check refuses a build that would go below 15 at its own caps.

Keep rule: every installed pack's current tag, base, aliases and build stages are kept; anything else `rig-*` follows today's rule (unused, older
than 2 days, `rig-apphost-gc`); deleting a pack frees its images. `rigcache_*` of a deleted pack and orphan `rigtree_*` go on the deep run.
(Rev. 1's layer-sharing claim is dropped: the bases' layer digests are not known to match.)

## 7. Room tools

`run_suite(app, suite, arg="", worktree="", timeout=0)` and `list_suites(app, worktree="")` are new **serverkit MCP tools** (not canvas client
tools). They go into every profile of `etc-openhands/worker-tool-profiles.json` that lists test tools (`:12-47`); the library guard
(`server.py:260-276`, today `run_e2e` only) covers `run_suite` with an `e2e*` suite; `TRIMMED_VERBS` (`:449`) gains `suite`. The old five keep their
schemas and run on the moved runners. They are deleted in s10 when all three hold: (a) a grep test finds no name in rigcore, hooks, skills,
profiles, subagents; (b) no open conversation was created before s5's install (canvas conversation list, `created_at`); (c) seven days of
serverkit logs show no call of an old name. A CLIENT tool (bridge) that later needs a suite field gets a new versioned name.

## 8. Results parsing: one registry (M2)

`rigcore/actions/parsers/<name>.py`, pure stdlib; `result.shape(said, exit, parser=None, raw_log_path="")` dispatches on the header's
`parser=`; without a header, today's chain (kept until s9). A parser reads the raw log when serverkit named one (`raw_log`,
`/var/lib/rig/sk-raw` on 109), else the trimmed text:

```python
NAME = "go-test"
KEEP_LINE = re.compile(...)                 # failure, file:line and summary lines obs_trim must keep
def summary(text): ...                      # {"passed", "failed", "skipped", "files_total", "files_failed", "reported": bool}
def failing(text): ...                      # ([{"id", "file", "line", "message"}], complete) - complete False when fewer ids than `failed`
def load_site(text): ...                    # [{"file", "line", "why"}]: did not load or compile (crashed, load_storm, basebroken)
def not_collected(text): ...                # the name given selected nothing
def missing(text): ...                      # no suite here: npm Missing script, `rig: no test files`, no test/ directory
def line(summary): ...                      # the sentence a person reads
def excerpt(text, limit=12): ...            # the failing lines and why files did not load
```

Parsers: vitest, jest, phpunit (+ Pest), pytest, playwright (extracted from `result.py:25-60,205-300,348-410` and `gate/e2e.py:43` as they are);
flutter-test (`+N -M: Some tests failed.`, `[E]` lines, `Failed to load "x_test.dart"`), dart-analyze (`error • msg • lib/x.dart:12:3 • code`,
`No issues found!`), dart-format, go-test (`go test -json` events: per-test pass/fail/skip, a package `fail` with no test = build failure,
`Output` lines for the excerpt), go-vet and build (`file:line:col: message`, exit code). The verdict stays the exit code; `reported` False is
unmeasured; incomplete `failing` stays red (today's e2e rule).

obs_trim runs alone in the serverkit container (`canvas-workspace/obs_trim.py:32-49`): rig-ship writes `obs_keep.json` (the union of `KEEP_LINE`)
beside it and obs_trim adds it to `FAILURE_RE`/`SUMMARY_RE`; a test holds the file equal to the registry. `.freellm/e2e-known-red` generalises to
`.freellm/known-red` (`<suite>: <id>`; the e2e file read too until s10). Before the old chain is deleted (s9): a corpus test replays every saved log
in `/var/lib/rig/sk-raw` through the old chain and the registry; state, counts and failing ids must be identical.

## 9. One owner per decision: what moves, what is deleted

| today | moves to | deleted |
|---|---|---|
| `rig-images.conf:10-28`, `rigimages.py:100-195` (callers: proj-test:59,232; sk-run-tools.sh:17-37; sk-run-verbs.sh:66-67; sk-validate.py:39,385-386; sk-demo.py:52,406-419,566; sk-run-newapp.sh:116; rig-apphost-gc:66) | `toolchains/*/pack.toml`, `rigpacks.py` | the lines (KEEP_IMAGES stays); rigimages.py after a one-release shim |
| `sk-run:51-84,307-327`, `proj-test:85-115`, `measure.py:40-43`, `records.py:1327`, `gate/tests.py:145,167`, `onbase.py:102-114` | project kinds (1) | per-file kind rules |
| `sk-run-tools.sh:147-159` tool_of | `[detect]`, `.freellm/toolchain` lines | the two implied lines |
| node/php verb bodies, `tool_mounts`, deps code (2.2) | `builtin:node`, `builtin:php` (moved) | the copies left behind |
| `proj-test:63-77,143-223,395-421` | executor + builtin:node | node branches, pie-js literals |
| `sk-validate.py:50-58,385-386` | builtin checkers + packs' `[validate]` | the image-name regex |
| `slotenv.py:485,1225` dep kinds / cache list | builtin runners + `rigcache_*` | - |
| `checkplan.py:17-18` NPM_SCRIPTS (+ copies `sk-run-verbs.sh:82-92`, `deny-test-runner.py:35-36`) | stays the owner; copies generated | hand copies |
| `checkplan.py:70-91` whole-suite forms (`proj-test <p> <suite>`, `tests <app>`, `e2e <app>`), `:94-148` per-runner forms | stay for node/php; declarative packs add `check` forms; `proj-test <p> <suite>` maps to `run_suite` for any pack | `_PROJ_SUITES` |
| `measure.py:27-32,65-97` TOOL_VERB, KIND_VERBS, runner_facts, `_absent` | + `run_suite`→`suite`; standalone kind; facts from packs | - |
| `taskready.py:34,49` CHECK_COMMANDS | stays a superset: + `flutter test`, `flutter analyze`, `go test`, `go vet`, `cargo test`, `make test` (pytest, slot-test kept) | - |
| `gate/tests.py:716-772` runner choice, `:877,895`; `gate/e2e.py:63-88` | pack gate suites for standalone/new packs; declarations from the target head (2.7) | `ref or branch` reads of `.freellm` |
| `gate/hygiene.py:130,680`, `gate/tests.py:895`, `merge/policy.py:1072-1074`, `gate/rounds.py:37-38`, `merge/finish.py:376` | append `analysis_options.yaml`, `dart_test.yaml`, `pubspec.yaml`, `pubspec.lock`, `go.mod`, `go.sum`, `.dart`, `.go`; lock pairs `pubspec.yaml→pubspec.lock`, `go.mod→go.sum` | - |
| `split.py:244-249`, `scout.py:684-770` | + the new packs' sentences | - |
| `actions/result.py:25-410` | parser registry (8) | after the corpus test |
| `obs_trim.py:32-49` | + `obs_keep.json` | - |
| room tools and every list naming them: `server.py:556-711`; `worker-tool-profiles.json`; `deny-test-runner.py`, `deny-main-tree-writes.py`, `skill-on-tool.py:38-39`; `host-scripts/room-tool-block`, `oh-apply-config`, `oh-verify-infra`, `site-watch`; `common/prompts.py`, `common/i18n.py`, `panel/brief.py`, `review/sweeps.py`, `loop.py`, `git.py`, `gate/check.py`, `gate/base.py`, `supervise/nudges.py:332,353`, `supervise/testloop.py`, `audit/stranded.py:16`, `common/testruns.py:15`, `common/codewhere.py:27`; `oh-subagents/{bash,test}_runner.md` (x2 trees); nine skills in `openhands-canvas/skills` and `openhands/skills`, `oh-skills/01-workspace.md.tmpl` | `run_suite`/`list_suites` added beside the old names; one `rigcore.common.testtools.TEST_TOOLS` for the four rigcore tuples | old names in s10 (7) |
| `collected.py`, `gate/rounds.py`, `merge/finish.py`, `merge/policy.py:1075`, `confine.py`, `dispatch.py` + `host-scripts/project-shapes`, `task-forge` (manifest-name rules) | checked one by one in s5 for `pubspec.yaml`/`go.mod`; `project-shapes.shape_of` (`:196-226`) reports packs | - |
| `panel/projectnew.py:12` | toolchain step | `NOT_DONE` "suite" |

## 10. Installed by the rig's own scripts, and the migration

Owner rule (2026-10-25): images, volumes, caches, validation runs, the sk-run verb, room tool profiles and GC rules are installed and configured by
the repo's own scripts (rig-ship, rig-update, the installers), a fresh install gets them with no host step, and the user never runs a console
command. A manual host step in this design is a defect.

### 10.1 Who installs what

| artefact | repo | installed by | a fresh install gets it by |
|---|---|---|---|
| rigpacks.py, proj-test, sk-run + parts, slotenv, nodedeps, rig-apphost-gc | `app-host-scripts/` | rig-ship, 105 list (`rig/rig-ship:274-285`) | `setup.sh add app-host --apply` (after G4) |
| pack folders | `app-host-scripts/toolchains/<pack>/` | rig-ship, a resolver rule like `images/` (`rig/rig-ship:717-720`): 105 `/usr/local/lib/sk-toolchains/`, 109 rigcore package data | same, and the rigcore installer |
| pack images | - | `rigpacks.py ensure` on first use (as `rigimages.ensure` today) | first suite run |
| validation records | - | rig-ship post-action on a changed pack folder (a `RUN_ON_WRITE` row beside `RESTART_ON_WRITE`, `rig/rig-ship:432`); `ensure` on first use | first suite run |
| cache volumes, overlays | - | the executor (`docker volume create` on first use); GC by the existing `rig-apphost-gc.timer` (no new unit) | first suite run |
| disk prep | `rig-apphost-gc` | its code default (`DEFAULT_CACHE_GB`, `:68`) and its deep run | the timer |
| rig side (kinds, check forms, gate, parsers, adopt, wizard) | `rig-core/rigcore/` | the rigcore installer, run by rig-ship (`rig/rig-ship:479-481`) | the rigcore install |
| `run_suite`, `list_suites` | `serverkit-mcp/server.py` (baked into its image) | today REFUSED by rig-ship, operator runs `baked-files sync` (`rig/rig-ship:343-350`): **G1** | oh-provision builds the stack |
| room tool profiles | `etc-openhands/worker-tool-profiles.json` | rig-ship writes `/etc/openhands/` on 109 (`rig/rig-ship:327,494-496`); rendering it into the canvas profiles (`canvas-worker-profiles`) is not run by the ship: **G2** | oh-provision / oh-apply-config |
| skills, subagents, hooks.json | `openhands-canvas/skills`, `oh-subagents/`, `canvas-workspace/hooks.json` | today "installed by oh-provision / oh-hooks-apply" (`rig/rig-ship:357-358,376`): **G3** | oh-provision |
| `obs_keep.json` | `canvas-workspace/` | rig-ship 109 list (`rig/rig-ship:287-290`) + the serverkit stack's mount (G1) | oh-provision |
| a project's mirror | `app-host-scripts/mirror-sync.conf` (data) | rig-ship to `/etc` on 105 (`rig/rig-ship:308`); `mirror-sync` makes the bare repo (`mirror-sync:24`) | same |
| a project's git repo and ignore lines | - | the panel's adopt action (4) | the panel |
| removals (old image contexts, rigimages.py, table lines) | - | rig-ship never removes a live file (`rig/rig-ship:777`): **G5** | - |

Gaps this design needs closed, each a small step shipped before the step that needs it (until then that step is not shippable):

- **G1** rig-ship runs `baked-files sync --stack serverkit-mcp` itself for a BAKED row, then the `baked-files check` it already runs.
- **G2** a post-action runs `canvas-worker-profiles` when rig-ship writes `/etc/openhands/worker-tool-profiles.json`.
- **G3** a post-action runs the skills/subagents/hooks installer (the skills step of oh-provision, `oh-hooks-apply`) when those files change.
- **G4** `setup.sh add app-host` still asks the user to copy sk-run, make a key and write `/etc/sk-run.conf` by hand (`setup.sh:92-100`): Q13.
- **G5** a repo list `app-host-scripts/retired` (host, path, why) that the shipped code applies, with a backup under `/var/backups/rig-retired`: Q14.

The `proof` column below lists the operator's own checks after a ship (read-only), not installation steps.

### 10.2 Steps

| step | ships | installed by | tests (CT 109 slots) | proof |
|---|---|---|---|---|
| s0 | capture of the hand work of 2026-10-24: the adopt action (git init, first commit, overlay lines in `.megaignore`/`.gitignore`); the mirror line is already data (5feaa42d) | rigcore installer | adopt is a no-op on a complete project; makes git + ignores on a fixture folder; never pushes | adopt on kontrl-mobile changes nothing (git at `9373e28`, `.dart_tool` ignored) |
| s1 | disk prep (6); G5; `toolchains/` with the six built-in manifests; `rigpacks.py` resolve/lint/tag/keep; rigimages.py a shim | rig-ship (105 list, new `toolchains/` rule, `RUN_ON_WRITE`), rigcore installer | lint of every pack; tags equal today's; keep() ⊇ today's; test_apphost_disk_gc, test_sk_run_helpers | `rigpacks.py tag node22` = `rig-node22:52b90476ef42`, php83 = `rig-php83:763c3c052138`; free space after the deep run |
| s2 | G1; parser registry (old parsers extracted unchanged + flutter/dart/go); `obs_keep.json` | rigcore installer; rig-ship 109; serverkit via G1 | test_actions_result.py unchanged; per-parser fixtures; corpus test old = new | corpus run over `/var/lib/rig/sk-raw` |
| s3 | flutter344 pack | rig-ship; its post-action validates (pool, fstrim, size, fixtures as root and uid 10001) | lint; fixture expectations | the validation record and size (panel; rig-notify on failure) |
| s4 | executor `run`; proj-test for declarative packs; standalone kind in sk-run/proj-test; named containers | rig-ship 105 list | executor tests on a fake docker; kind rules | `proj-test kontrl-mobile` deps, prepare, analyze, unit, build: counts, peak memory, overlay size |
| s5 | G2, G3; sk-run `suite`; `run_suite`/`list_suites` + profiles + guard; rigcore standalone kind, check forms, declarations from the target head, taskready; skills/hooks texts | rig-ship; G1, G2, G3; rigcore installer | stage-check tests for flutter forms; gate parts for a standalone project; known-red from target | one room on a kontrl-mobile task file, through merge |
| s6 | node22 on `builtin:node`, D1-D7 | rig-ship | test_proj_test_neighbours, test_a_component_runs_its_desktop_e2e, test_the_gate_runs_a_components_desktop_e2e, test_whole_e2e_measures_in_a_job, test_stage_check_gate, test_sk_run_gate | counts equal before/after: pie-js unit/typecheck/build/e2e-desktop, kontrl unit (608) |
| s7 | php83 on `builtin:php`, D8, P1 | rig-ship; the new php83 tag built by `ensure`, its alias moved by `ensure` | test_sk_run_helpers, test_sk_run_dirty_tree, php gate tests | `phpunit php-foundation`, `tests kontrl` counts equal |
| s8 | go127 (+ two-line Wails) | rig-ship + validation post-action; a Go project enters through adopt (Q5) | fixtures: native unit, `GOOS=windows` vet/build, `prepare_from` order | onboarding measurement of the adopted project |
| s9 | templates, `rig/toolchain` (authoring), wizard toolchain step, panel pack state; old parser chain deleted | rigcore installer; templates are repo files | template lint; wizard tests | a pack made from `blank` validated in staging, then removed |
| s10 | old tool names (7's conditions), table lines, the shim, `e2e-known-red` reading | rig-ship + G5 | grep tests | full suite once (operator); md5 parity on 105 and 109 |

Each step ships alone and leaves the rig working; s0-s2 change no behaviour; node and php move only after Flutter has proven the executor.

Proofs of s6-s8 (VM 105, 2026-10-25, before = the installed proj-test, after = the branch's runner from a scratch copy, slots removed after):

| suite | before | after | note |
|---|---|---|---|
| pie-js unit | 115 files, 1216 passed, 1 skipped | the same | 1e28ff81 before, ba68617a after: pie-js moved between the runs |
| pie-js typecheck | 13 packages, 113 test files OK | the same | |
| pie-js build | PASS | PASS | |
| pie-js e2e-desktop (ba68617a both) | 512 tests (desktop): 9 failed, 37 skipped, 466 passed, 9.7 min | 518 tests (desktop 512 + wrappers 6): 8 failed, 37 skipped, 473 passed, 10.9 min | the same 8 fail in all three runs; the 9th is a flaky one (export, then toast before; none after, with CI's retry); wrappers is pwselect's second desktop project (D7) |
| kontrl unit (18ab2b57) | 1044+1 / 1045 / 1327 / 620+7 / 620+7 (five vitest runs) | the same | D1 (1 GB heap, CI=1) changes nothing here |
| phpunit php-foundation (8ab70f24) | OK (232 tests, 755 assertions) on rig-php83:763c3c052138 | the same on the P1 build | the P1 build is the same image (id af40169f265b): composer pinned to the digest it was built from |
| go127 | - | validated (as a scratch `s8go`): 241 MB, 9 fixture runs (root and uid 10001, the red unit named) | a Wails-shaped tree as uid 10001: node22's build in frontend/ first, then deps, vet GOOS=windows with `desktop,production`, unit native (TestAdd), build GOOS=windows; the second analyze skipped both (1 s) |

`tests kontrl` was not run on the app host: it is no slot run (sk-run on the canonical tree, the shared test database), and s7 changes only
its first output line (the suite header; the fake-host test pins it).
A fresh install: the app-host installer (G4) places `app-host-scripts/` with `toolchains/`, the rigcore installer the rig side, oh-provision the
stacks, profiles and skills; the first suite of each pack builds and validates its image. No pack has a step of its own.

## 11. Open questions for the owner

1. **Flutter version**: (a) 3.44.6 = the CI's `FLUTTER_VERSION`; (b) latest stable. *Recommend (a)*: rig and CI judge the same; a bump is a new pack.
2. **Flutter gate**: (a) analyze + unit, `build web` as fallback and on demand; (b) all three every time (+2-4 min, heavy x). *Recommend (a)*.
3. **Network for node/php suites**: (a) bridge as today; (b) none after measuring pie-js, vbb, kontrl once. *Recommend (a) in v1, (b) as its own
   task after s7*.
4. **Neighbour mounts for node libraries**: (a) read-write as today (vbb's `pretest` builds `../vue-edit-form-inputs`); (b) read-only, the sibling
   built into a per-run overlay. The shared rebuild is a known hazard (OPERATOR.md:2286-2287). *Recommend (b) as a follow-up task after s6*.
5. **Go projects' home**: they are on D:\Develop, not under Domains. (a) devilboxLauncher (it has tests) under Domains as the go proof; (b) all five;
   (c) none, fixture only. *Recommend (a)*.
6. **Who adds a pack**: (a) CLI only; (b) + a panel form that files a task; (c) a panel form that installs. *Recommend (a)+(b)*.
7. **node20/node24/php82/php84**: no project uses them and node20/24 have no fonts (task rig-apphost-2026-09-24). (a) keep as base-only packs;
   (b) drop in s6/s7 with `test_sk_run_helpers.py:41` and sk-demo's families updated. *Recommend (b)*.
8. **GUI execution**: (a) logic, builds and frontend only; win32 tests on GitHub; (b) a webkit2gtk + Xvfb variant for the Linux-capable apps
   (+0.6-0.9 GB); (c) wine. *Recommend (a)*.
9. **Disk prep**: (a) build cache 3 → 1 GB; (b) also remove `php-foundation-dev:latest` (561 MB, yours) if unused; (c) grow the disk.
   *Recommend (a), (b) if you agree*.
10. **Hardening of new packs**: `--cap-drop ALL` plus the caps a package manager needs, on top of `no-new-privileges`. *Recommend yes for
    flutter344/go127 from s3*, node/php later.
11. **Deltas D1-D8, P1**: in particular D5 (a sk-run `npm test` then waits behind a build for the heavy lock, up to 900 s). *Recommend accept
    all*: each makes the two runners one.
12. **The `,`/`@` refusal at `sk-run:332-336`** (0): fix now, before this work. *Recommend yes*, as its own task.
13. **G4, the app host's first install**: (a) `setup.sh add app-host --apply` does it over ssh (copy the scripts by the rig-ship list, make
    the forced-command key, write `/etc/sk-run.conf` from what it finds); (b) keep the printed instructions. *Recommend (a)*: otherwise every
    pack's "no manual step" stops at the first install.
14. **G5, removing live files**: rig-ship's rule is "never removes a live file" (`rig/rig-ship:777`). (a) a repo list `retired` applied by the
    shipped code with a backup; (b) rig-ship learns deletions (journaled, restored by rollback); (c) removals stay by hand. *Recommend (a)*:
    rig-ship's rollback guarantee stays as it is, and the replacement deletes what it replaces.

## Review answers

- **M1, merge-base**: taken with one change: declarations are read from the merge **target's head**, not the merge-base. The landing gate
  (`gate/landing.py`) already resolves the target and builds the scratch merge; the target head carries `known-red` entries the base added after the
  branch was cut, which the merge-base would miss. The branch's edits never count either way.
- **B1 line references**: the gate's library/application split is now at `gate/tests.py:145,167-186` (moved by `a6cea710`), not 219-239.
- **sk-run:332-336**: confirmed and wider than asked: it refuses `,` and `@` for every verb, so the gate's comma-joined e2e specs cannot pass today
  (Q12), whatever this design does.
- **s0**: the hand work of 2026-10-24 (git, mirror, `.megaignore`) is in place on 105; per the owner's install rule s0 is now the step that
  captures it in code (adopt action + the mirror-sync data line), proved by being a no-op on kontrl-mobile.
- **Install rule**: today's routes have five manual gaps this design depends on (G1-G5, 10.1); they are steps of this plan, not assumptions.
- **Overlays outside the slot cap (M5)**: for proj-test slots the generated directories now stay inside the slot (`/var/lib/rig-slots`, not MEGA,
  counted by `SLOTS_MAX_GB`); only room trees get volume overlays, bounded by `OVERLAYS_MAX_GB`.
- Every other finding is taken in as given.

## Appendix: sources

- VM 105 read-only (2026-10-25): `df`, `docker images`, `docker system df`, volume `du`, `free`, `nproc`; kontrl-mobile's pubspec, workflows,
  `.megaignore`, `.dart_tool` size, git log/branch/ignores; pie-js's `package.json` `test:e2e` and its Playwright config's port.
- `releases_linux.json` (3.44.6: Dart 3.12.2, commit ee80f08b, archive sha256 a6320fd7), archive `Content-Length` of 3.44.6 and 3.27.0;
  `ghcr.io/v2/cirruslabs/flutter` amd64 manifests of 3.44.0 and 3.27.0; `go.dev/dl/?mode=json` (go1.27.3 linux-amd64, 70,588,678 bytes,
  sha256 65efbc80).
- `D:\Develop`: go.mod, wails.json, frontend/package.json, build tags and workflows of the five Go projects.

## 13. Follow-up (owner, 2026-10-25): several versions of one tool without one image per version

Asked: can one image hold php 7.4 + 8.2 + 8.3 (and the same for node etc.) if that cuts disk sharply. To measure on VM 105 after s5, then decide:
- **php**: Debian + the sury repository installs `php7.4-cli`, `php8.2-cli`, `php8.3-cli` side by side (`/usr/bin/php8.3`...), each with its own
  extension packages; the base and system libraries are stored once, each version adds roughly tens of MB instead of a whole image.
- **node / go / flutter / python**: a version is a self-contained directory (node tarball, go toolchain, flutter SDK, `uv python`), so the
  stronger option is ONE runtime image per family (Debian + system libs: fonts, Chromium's libraries, git, build tools) plus an SDK store - a
  rig-managed volume `/opt/sdk/<tool>/<version>` (mise/asdf-style), mounted read-only, the version picked per project from its own files
  (`.nvmrc`, `.tool-versions`, `go.mod`, `pubspec.yaml`, composer `platform`). Images stay small; a version is downloaded once, shared by
  every project, and removed by the GC when no project names it.
- Trade-offs to weigh: one image rebuilt when any baked version changes (layer order: one layer per version, newest last), apt-managed php
  needs the image route (or static php builds for the store route); security updates per version; the allowlist then names (family, version).
- Measure: today's per-version images (`docker images`, shared base layers) vs a sury multi-php image and a node 20/22/24 SDK store.

### 13.1 Measured (VM 105, 2026-10-25 ~16:45, read-only: `docker images`, `docker system df -v`, `docker history`, the sury index)

Today (one version per family is used; node20/24 and php82/84 dropped in s6/s7):

| image | size | shared | unique | layers (`docker history`) |
|---|---|---|---|---|
| `rig-php83` (= `rig-php-demo:8.3`) | 703 MB | 532.8 MB (php:8.3-cli) | 170 MB | our extensions 167 MB + composer 3.6 MB |
| `php:8.3-cli` | 533 MB | | | debian trixie 78.8 MB + **build deps 347 MB** + php itself 93.6 + 13.2 MB |
| `composer:2` | 225 MB | 0 | 225 MB | kept only as the `COPY --from` stage |
| `rig-node22` | 272 MB | 227.3 MB (node:22-slim) | 44.8 MB | fonts + Chromium's libraries |
| `node:22-slim` | 227 MB | | | debian bookworm 74.8 MB + node 145 MB (binary 120, npm 19, headers 6.6) + yarn 7 MB |
| `rig-flutter344` (current) | 1.6 GB | 358.9 MB | 1.24 GB | the SDK is the unique part |
| `rig-flutter344` (previous tag, waiting for the 2-day GC) | 1.48 GB | 358.9 MB | 1.12 GB | filed: rig-apphost-2026-10-25-a-packs-superseded-image-waits-two-days-on-a-full-disk |
| kontrl-* x5, vicus-* x4 (the applications' own) | 1.35 GB each | 1.348 GB | 0 | one copy for all nine |

Layers ARE shared when two images build FROM the same base digest (the two flutter tags share 359 MB; the nine app images share 1.35 GB);
two official images of different versions share at most the distribution layer (78.8 MB for php, when both were built on the same Debian
snapshot; php 7.4's last images are on an older Debian and share nothing).

Estimates for three versions of a family (php 7.4 + 8.2 + 8.3, node 20 + 22 + 24):

| | per-version images (today's way) | one family image / SDK store |
|---|---|---|
| php | 703 MB + 2 x about 620 MB (another official base about 450 MB + our extension layer about 170 MB) = **about 1.94 GB** | sury on debian bookworm-slim: base 75 MB + shared libs (icu, gd, pq, zip, xml, curl) about 60 MB + git/unzip about 40 MB + composer 4 MB + per version (cli, common, opcache, readline, pgsql, zip, gd, bcmath, intl, mbstring, xml, curl, from the sury index's Installed-Size) **7.4: 15 MB, 8.2: 18 MB, 8.3: 19 MB** = **about 230 MB** |
| node | 272 MB + 2 x (node 145 + yarn 7 + our 45 MB) = about 670 MB when the debian layer is shared, about 820 MB when not | one runtime image (bookworm-slim + fonts + Chromium's libraries) about 120 MB + per version a node tree of about 146 MB in a rig volume = **about 560 MB** |

### 13.2 Recommendation

- **php: yes, when a second version is needed** - one sury-based php family image with the versions side by side (`/usr/bin/php8.3`, the
  project's version chosen from composer's `platform`/`require.php` or `.freellm/toolchain`) costs about 18 MB per version instead of about
  620 MB, because each official php image carries its own 347 MB of build dependencies and its own compiled php. Not now: only php83 is used,
  and the switch changes how php is built (Debian packages instead of docker-library's compile), so it needs its own parity run (`phpunit
  php-foundation`, the demo stacks) - one step that replaces `php83`'s Dockerfile, the allowlist already says (family, version).
- **node: no store for now** - the node binary (120 MB) is the bulk of every version and cannot be shared, so a store saves about 15-30 %
  for three versions; one image per version stays simpler. Do keep every node version's image FROM one pinned debian digest (as the
  templates do), so the base is stored once.
- **go, flutter**: the SDK is the image (go about 0.24 GB, flutter about 1.2 GB) and is per version either way; the win is the same as node's:
  one pinned base per family, plus removing a pack's superseded tag at once (the filed task: 1.12 GB on 2026-10-25).

## 14. On demand (owner, 2026-11-25)

Rule: a pack image (and its `rigcache_<pack>_*` volumes) is on the app host only while an ACTIVE task needs it - queued for dispatch (eligible),
dispatched, or a room holding its project; a proposal never is. This replaces section 6's keep rule for the packs that are not pinned.

- **One source of what is needed: the rig.** Every live dispatcher pass (`rigcore.dispatcher.warmup.report_pass`, from rig-autodispatch) resolves
  the active tasks' projects to packs (`packspec.resolve_project`, `common.ondemand.needed_resources`) and publishes `.worktrees/.needed`
  (`asof`, `grace_days` = `packs.idle_evict_days`, one `toolchain <pack> last=<epoch> by=<who>` line per pack the release knows; `packs.pinned`,
  node22 and php83 by default, always `last=asof`; a pack never needed is dated from the first pass that saw it). The app host only enforces
  it: `rig-apphost-gc` (hourly, `packdemand.plan_evictions`) evicts a listed pack idle past the grace, under the pack's build lock
  (`rigpacks.lock_path`); never a pack the file does not list, one any container uses (running or stopped, by id or created-from name), one
  a stack file names, one being warmed; nothing when `.needed` is missing or older than 6 h.
- **Prewarm:** the same pass calls `sk-run warm toolchain <packs>`; the host space-checks a missing image first (a refusal is a `failed`
  state at once: declarative packs keep validation's 15 GB floor, built-in ones the 5 GB critical floor), queues it for one transient job
  (`rigpack-warm`), which builds one pack at a time under the exclusive heavy lock.
- **Hold:** `eligibility.check_on_base` asks `warmup.warm_hold` first: "waiting for toolchain <pack>: being prepared since ..."
  (`resource_warming`), or "...: not ready - <why>" (`resource_failed`) when the warm-up failed or ran past `packs.warm_timeout_min`, told
  to the owner once a day. An application never holds (its suites run in its stack). A dry run and an app host that does not answer hold nothing.
- **A room's call** that meets a missing image (`tool_image_built`, `suite`, lint/validate) never builds inside the call: `rigpacks.py ready`
  queues the warm-up and the call is denied with "toolchain <pack> is being prepared (started <t>, typical <n> min); wait and retry, do not
  install it yourself or work around it". The workspace rules (12 and 37) say the same; the 300-word brief has no room for it.
- **Next kind:** an application's compose stack would be `stack` in `ondemand.KINDS`, a resolver in `warmup.RESOLVERS`, its lines in
  `.needed` and a case of `sk-run warm`; nothing is built or started for it yet.
