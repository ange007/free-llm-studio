# Can every project run its tests from a room tree, driven by the project and not its name?

Date 2026-10-11. Read-only audit. Sources: VM 105 `/opt/data/cloud/mega/Domains` (listing, manifests,
`SSH_ORIGINAL_COMMAND=apps sk-run`, `docker images`, `docker volume ls`), `devtools-stacks/app-host-scripts/{sk-run,proj-test,slotenv.py}`,
`devtools-stacks/rig-core/rigcore/common/{measure,checkplan}.py`. No suite was run. "Probable" below means read from code, not executed.

## 1. What exists today (facts from the code)

- Toolchain choice, `tool_of` (sk-run:259): `.freellm/toolchain` (read from the canonical checkout, never the room tree) else
  `package.json` -> `node22`, else `composer.json` -> `php83`, else empty -> DENIED "declares no toolchain".
  `package.json` wins when both exist, so a PHP+npm project is a node project.
- Image allowlist, `tool_image` (sk-run:117): `node20|22|24`, `php82|83` only. A name outside it is refused. `node22` is a rig-built image
  (`/usr/local/lib/sk-images/node22`, DejaVu fonts); `node24` and `php*` have no Dockerfile (plain upstream images). `php:8.3-cli` has no composer.
- Deps, node (corrected 2026-10-11 by an independent review): a component's room tree has its own `node_modules` or borrows the shared
  volume `nodedeps_<pkg>` read-only (sk-run, `tool_mounts`). `install --in=<key>` already exists and is the only install path:
  `install_deps` -> `sk-run install --in` runs `npm ci` against the tree's own lock, seeded from and published to the slotenv cache
  (`nm-get`/`nm-put`, keyed by the lock's sha256); `deny-npm-install` sends rooms there and the gate calls it per component base tree
  (`rigcore/gate/base.py`). proj-test uses the same slotenv key. The duplication is inside sk-run: the volume AND the slotenv cache.
  Before this change nothing compared the tree's lock with what the volume was installed from.
- Deps, PHP package: the canonical `vendor/` was mounted read-only at `<tree>/vendor` and `install` answered "nothing to install".
  Not lockfile-keyed. Now: `install --in` = composer install from the tree's own composer.lock into the keyed cache (stage B).
- Deps, Laravel apps (kontrl, vicus): the compose overlay `docker-compose.worktree.yml` mounts the canonical `vendor`, `node_modules` and
  `public/build` read-only (not "baked into the stack"). The per-room test database already exists (`TEST_DB=${app}_test_${WT_KEY}`,
  `ensure_test_db`), so "DB per room" is not a gap.
- Verbs: `KIND_VERBS` has one entry, `component` -> `npm install unit phpunit init-demo tree-rm validate lint fix` (measure.py:30; duplicated
  from sk-run `is_component` branch, sk-run:1004). Kind comes from the path prefix `components/|libs/` (`checkplan.is_library`), not a manifest.
- `checkplan` only plans vitest, playwright, phpunit and an npm-script allowlist (`NPM_SCRIPTS`, checkplan:15). `unit` takes one vitest spec; `phpunit` takes one `--filter`.
- Rooms cannot install (`deny-npm-install`), `composer install` is "the rig's, not this verb's"; there is no verb that runs a composer install at all.
- Python (pytest, uv), Go, Rust, Playwright for a component: no image, no verb, no checkplan tool.

## 2. Inventory and verdict per project

Projects root has 7 apps/dirs, 13 components, 2 libs, plus `test_setup` (scratch, refused `name-shape`). No project has a Python, Go or Rust
manifest, and no `.freellm/toolchain` except pie-js (`node22`) and poster-gen (`kind: php`, a demo spec, not a toolchain). The rig repos
(`free-llm`, `free-llm-core`) are python/shell and refused `no-stack`; their tests are run only in 109/105 slots by design.

| Project | Kind | Manifests / languages | Runner(s) | `.freellm` | Room tree can test today? | What is missing |
|---|---|---|---|---|---|---|
| kontrl | app | composer + package-lock, PHP/Laravel + Vue | phpunit (pgsql), vitest, playwright | none | PHP: yes via compose (`phpunit`, `tests`). vitest: yes via `npm test`. e2e: partial | a branch changing composer.lock saw the canonical vendor (fixed by stage B); a branch changing package-lock.json still has no keyed node install for apps; browsers only via playwright image path |
| vicus | app | composer + package-lock, PHP/Laravel + Vue | phpunit, vitest workspace (unit/browser), playwright | none | Same as kontrl | Same; `vitest --project browser` needs browsers; two stacks compete for one host |
| piaro-online | app | composer (laravel 5.6, php>=7.1), bower, gulp, package.json no scripts | phpunit/phpspec (2 trivial tests) | none | No: `no-stack`, no `vendor/`, php:8.3 cannot run laravel 5.6 | legacy PHP image (7.x), composer install, DB; low value, mark `tests: none` |
| auctia | app | package.json (no scripts), gulp, Java `nbproject` | none | none | No tests exist | nothing to run; builds only (gulp) |
| dx12-probe | app | none (index.php) | none | none | Nothing to test; has a stack (`managed=yes`) | nothing |
| libs/php-foundation | lib | composer, phpunit.xml, tests/{Unit,Feature,Billing} | phpunit | none | Yes, if tree `vendor` untouched (ro mount); `phpunit [filter]` only, whole suite or one filter | branch that edits composer.json breaks (stale canonical vendor); sqlite/pgsql extension use unverified in `php:8.3-cli` (no `pdo_pgsql`, no composer) |
| libs/@foundation | lib | package.json + lock, 4 sub-packages (`test` loops them) | vitest per package | none | Yes (`nodedeps__at_foundation`) | `npm test` loops are allowed; per-sub-package `node_modules` shadowing is handled only for link layout |
| components/pie-js | component | package-lock, TS, workspaces | vitest, playwright (desktop only), typecheck | `node22` | Yes (best covered: slot cache, fonts, e2e via proj-test) | e2e not reachable from a room via sk-run (only proj-test), mobile e2e banned on purpose |
| components/vue-block-builder | component | package-lock, TS/Vue | vitest, vue-tsc, eslint | none | Yes (`unit`, `npm test/lint/build`) | nothing structural |
| components/vue-edit-form-inputs | component | package-lock, Vue 2+3 | vitest with `--config` vue3/vue2 | none | Partly: `npm test`, `npm run test:vue2` allowed; `unit <spec>` ignores the `--config` path | spec runner does not take the project's vitest config; `npm test` only |
| components/vue-image-crop | component | package-lock | none (build only) | none | No tests exist | nothing to run |
| components/ep-builder | component | package-lock, gulp | none | none | No tests exist | nothing |
| components/JQueryFormStyler-Modern | component | package-lock + composer + bower, gulp | none | none | No tests; `package.json` wins so the composer side is invisible | nothing |
| components/jQuery.myData | component | package-lock + composer + bower, gulp | none | none | same | nothing |
| components/JQueryLogViewer | component | package.json, no lock, bower, gulp | none | none | No tests; no lockfile so `install` refuses (needs `package-lock.json`) | lockfile |
| components/poster-gen | component | composer.json only, no phpunit.xml, no `tests/` | none (demo served) | `kind: php` | No tests exist; `phpunit` denied for lack of config | if tests are added: vendor, GD/imagettftext in the image (`rig-php-demo:8.3` exists, `php83` does not use it) |
| components/bludit-posters, html-visual-editor | component | no manifest (bludit plugin PHP, static html) | none | none | `tool_of` empty -> DENIED | a `tests: none` answer instead of a deny |

Summary: of 22 entries, 9 have real automated tests (kontrl, vicus, php-foundation, @foundation, pie-js, vue-block-builder,
vue-edit-form-inputs, plus piaro-online's trivial pair and kontrl/vicus e2e); 7 have none. Those 9 can run their primary suite from a room tree today;
the exceptions are browsers and any branch that changes composer dependencies.

## 3. Universal design: a toolchain descriptor derived from manifests

### 3.1 One resolver, one output
A single function `describe(tree, canon)` returns a descriptor; everything else reads it. Order of precedence: `.freellm/toolchain` (canonical
checkout only, as today) over manifest detection.

```
lang:      node | php | python | go | rust | none
image:     node22 | php83 | py312 | go122 | ...        (allowlist name, built image if a Dockerfile exists)
deps:      kind (nm | vendor | venv | gomod | cargo), lockfile, cache key = sha256(lockfile + image tag)
test:      verbs the project can answer (unit, phpunit, pytest, gotest, e2e)  -> feeds checkplan
build:     optional
services:  none | db(pgsql|mysql) | browsers
```

Extended `.freellm/toolchain` stays one line by default (`node22`) and grows optional `key: value` lines (same file, backward compatible:
a single bare token is the image). Example: `image: php83`, `test: vendor/bin/phpunit`, `services: pgsql`, `deps: composer`.
Detection when absent: `composer.json`+`package.json` -> both languages, primary decided by presence of a test config
(`phpunit.xml*` -> php tests, `vitest.config*|"test"` script -> node tests); `pyproject.toml|requirements*.txt` -> python; `go.mod`; `Cargo.toml`;
none -> `lang: none`, answer "no tests" and do not DENY.

### 3.2 Dependencies without writing the main tree
One cache layout for every language, keyed by the lockfile hash (slotenv `nm_cache_*` generalised):

| Lang | Lockfile | Cache dir (shared, host 105) | Provision into a room tree | Rooms may install? |
|---|---|---|---|---|
| node | package-lock.json | `caches/node/<hash>/node_modules` | read-only mount (today's volume) or `cp --reflink` copy for branches that change the lock | no (deny-npm-install stays) |
| php | composer.lock | `caches/composer/<hash>/vendor` | read-only mount at `<tree>/vendor`; if tree's `composer.lock` hash differs from canonical, a rig `composer install --no-scripts` fills a new key, then mount | no |
| python | uv.lock / requirements*.txt | `caches/py/<hash>/venv` | read-only venv mount, `PYTHONDONTWRITEBYTECODE=1` | no |
| go | go.sum | `caches/go/<hash>/{pkg,mod}` | `GOMODCACHE` ro + `GOFLAGS=-mod=readonly` | no |

Fix for the known hole (implemented, stages A and B, 2026-10-11): the PHP key is the tree's own composer.lock hash + the toolchain's NAME
(`php83`, or the app image name `kontrl-app`; never a rig-built image tag), under `/var/lib/rig-cache/composer/`. A test verb compares the
tree's lock with the provider's and refuses with "run install_deps" on a mismatch; it never installs. `install --in` does the install under
`heavy_guard`, re-checks the cache after the queue, makes room (free-space floor, LRU cap, also run by `slotenv gc`), installs with
`--no-scripts --no-plugins` into a temp directory and publishes with one rename (first writer wins). The same check exists for the node
volume. Node for an application tree has no keyed install yet (docs/TASKS/proposed).

### 3.3 Services and browsers
A descriptor `services:` entry selects an ephemeral sidecar (pgsql on a per-room network and database name `test_<cid>`), or the playwright image
matching the project's `@playwright/test` version (already done for proj-test). Laravel apps keep compose stacks but gain a per-room DB name.

## 4. Concrete changes

sk-run (`devtools-stacks/app-host-scripts/sk-run`)
1. `tool_of`: read extended descriptor; add `py312`, `go122`, `rust` to `tool_image`; stop letting `package.json` shadow `composer.json` when the
   test config is PHP's; return a non-error "none" for manifest-less projects (`bludit-posters`, `html-visual-editor`, `dx12-probe`).
2. One `deps_provide <lang> <lockfile>` replacing the node volume branch (sk-run:380-422) and the vendor branch (:364-369); hash-key both,
   verify hash equality tree vs cache, miss -> rig install under `heavy_guard`.
3. Make `phpunit` accept a spec path as well as `--filter`; make `unit` honour `package.json` `test` vitest `--config` (vue-edit-form-inputs).
4. Add `pytest`/`gotest` verbs (and the generic `test` verb that runs the descriptor's command), allowlisted, same memory cap and `MAX_SECONDS`.
5. Move the `is_component` verb allow-list out of the code into the descriptor (verbs follow `lang`, not path prefix).

proj-test: replace its private node-only flow (`_node_image`, `_docker_run`, `DEFAULT_NODE_IMAGE`) with a call to the shared descriptor/provider;
keep suites `unit|typecheck|build|e2e-desktop`, add `phpunit`/`pytest`; its slot cache already is lockfile-keyed, reuse it as the single store.

slotenv.py: generalise `nm_cache_get/put` to `dep_cache_get/put(lang, lockfile)` and add a per-language eviction.

measure.py: derive `KIND_VERBS` from the descriptor (`lang` -> verbs) instead of the one `component` row; `kind_of` stops using the
`components/|libs/` prefix and uses "has artisan/compose stack" (already how sk-run reports `kind=`). Add a `no_tests` classification so a
project with none yields `unmeasurable` with a reason instead of `verb_refused`.

checkplan.py: add `run_pytest`, `run_gotest`, a generic `run_declared_test`; `NPM_SCRIPTS` becomes "scripts named in the descriptor plus today's list";
`is_library` reads the descriptor kind. `runner_facts` learns `pyproject`, `go.mod`.

Not changing: `deny-npm-install` (stays), `.freellm/toolchain` read from the base only (stays: a room must not choose its own container).

## 5. Staged plan

1. Describe (read-only): a `sk-run describe <project>` verb printing the descriptor for every project; add a test asserting the 22 rows above. No behaviour change. 0.5 day.
2. Close the stale-deps hole: lockfile-hash check for PHP vendor and node volume; rig-run install into the keyed cache on a miss. Fixes the 2026-10-11 regression. 1 day.
3. Unify node/PHP providers across sk-run and proj-test; add `none` answer for manifest-less projects. 1 day.
4. Descriptor drives `KIND_VERBS` and checkplan; `phpunit <path>`; `unit` honouring a vitest `--config`. 1 day.
5. Services: per-room Postgres database for kontrl/vicus; Playwright for apps from a room (heavy guard). 1-2 days.
6. Add python/go/rust images only when a project that needs one appears (no such project today): the descriptor makes it one image line plus one cache dir.

## 6. Top gaps
1. Dependencies are not keyed by the tree's own lockfile: PHP vendor is the canonical one (a composer-changing branch tests the wrong code) and node only
   checks presence. No path exists to install deps for a changed lockfile at all.
2. Capability is chosen by path/name (`components/|libs/` -> verbs; `package.json` shadows `composer.json`; one-row `KIND_VERBS`), so manifest-less or
   mixed projects (`bludit-posters`, `jQuery.myData`, `poster-gen`) are DENIED instead of "no tests", and no non-node/PHP language is expressible.
3. Services and runners are thin: Laravel apps share one `test` database across rooms, e2e/browsers reach only pie-js through proj-test,
   `php:8.3-cli` lacks composer and extensions, and `unit` ignores the project's own vitest config (vue-edit-form-inputs).
