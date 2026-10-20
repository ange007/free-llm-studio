# A library change is proven on its consumers by the gate, not by the room

Date: 2026-10-14. Status: design, revision 2 after an independent review (verdict: implement after changes); nothing implemented.
Task this answers: `docs/TASKS/proposed/rig-dispatch-2026-10-14-a-library-task-asks-for-app-e2e-its-room-cannot-run.md`.
Paths are relative to the repo root; line numbers are from branch `rc-all`. Host facts were read on VM 105 (read-only) on 2026-10-14.

## 0. In one paragraph

(Revision 2 replaces sections 2 to 7 of the first draft and adds 1.6. Section 1 is kept.)

A task in `libs/@foundation` (foundation-i18n-15) has the acceptance "both apps' full e2e green". Its room cannot run that: the `lib` profile has no
`run_e2e` (`devtools-stacks/etc-openhands/worker-tool-profiles.json:8-14`), and the acceptance reaches the room verbatim as its DONE WHEN
(`rigcore/common/prompts.py:105-107`). Room 7bdf6009 spent 479 calls on it. The fix has two halves. The room never sees another project's suite as its
obligation. The merge gate runs each consumer's suite against the candidate library branch, holds the merge on a new red, and sends the consumer's
failing test names back as an ordinary fix round. The gate half needs one thing the rig does not have today: a way to run a consumer with the library
taken from a branch. This document says how.

## 1. How the system works today

### 1.1 The rig knows consumers only as prose

- `devtools-stacks/host-scripts/shared-map-gen` builds the map from `composer.json` path repos, `package.json` file:/link:/workspace: deps, vite/webpack
  aliases and bare imports (docstring, lines 1-27; `affected_by` closure about lines 215-240). It writes ONLY Markdown to
  `<PROJECTS_ROOT>/free-llm/shared-map.md` (`OUT`, line 40; the write at the end of `main`). `devtools-stacks/systemd/shared-map.service` runs it daily.
- Its readers are agents, through skills (`devtools-stacks/openhands-canvas/skills/cross-project-work/SKILL.md:18,166`). No rig code reads it:
  `grep shared-map rigcore/` is empty. The only consumer-aware gate code is a comment in `rigcore/gate/tests.py:77-83`, which says a shared edit is
  "proven by its consumers" but then loops over `row_projects(row)`, the task's own projects (line 117). A library task's consumers are never run.
- The live map (VM 105, `Domains/free-llm/shared-map.md`, generated 2026-10-13) says `libs/@foundation` -> kontrl, vicus (via vite alias) and
  `libs/php-foundation` -> vicus (composer path repo). The copy in this repo (`shared-map.md`, 2026-09-14) is older and lists vicus only: the map needs
  to be read from the live path, not from the repo.
- The map has no machine format. The `Applications to check: **a, b**` line is the only thing a parser could use.

### 1.2 How apps import a library on VM 105 (this decides everything in section 3)

- Composer: `vicus/composer.json` and `kontrl/composer.json` require `kontrl/foundation`, a path repo. In the vendor tree it is a symlink
  `vendor/kontrl/foundation -> ../../../libs/php-foundation` (measured: `kontrl/vendor/kontrl`). It resolves only when `/libs` exists next to `/app`.
- npm: not a package at all. `vicus/vite.config.ts:55-80` and kontrl's alias `@foundation/*` to `path.resolve(__dirname, '../libs/@foundation/<pkg>')`.
  Inside the app container `/app/../libs` is `/libs`.
- The app stack bind-mounts the canonical tree: `vicus/docker-compose.yml` lines 32, 82, 117, 157 mount `Domains/libs` at `/libs` in each service (the
  same for kontrl in `/opt/stacks/kontrl`). `components/*` the same way (`/components`).
- sk-run already knows the trick for the library's OWN tests: it mounts the room's library tree on top of the canonical one at the package's own path
  (`/usr/local/bin/sk-run` lines 471-476: `mounts="-v $PROJECTS/components:/components -v $PROJECTS/libs:/libs"` then `-v $wt:$wt_at`; "Docker orders nested
  destinations itself"). So "the library path overridden by a bind mount" is a pattern the host already uses; it is just not available to the consumer's
  verbs.
- A room's tree is `Domains/.worktrees/<cid>/<leaf>`. Measured: `.worktrees/<cid>/@foundation`, `.../kontrl`, `.../vicus`, `.../pie-js`. The leaf is
  the project's own repo root, with no `libs/` parent, so a consumer worktree at `.worktrees/<k>/vicus` does NOT find `../libs/@foundation` by walking up.
  Today it finds `/libs` only because the compose file mounts it. A consumer worktree has no symlink or copy to give it the branch.

### 1.3 How e2e runs today

- Tool path: `serverkit-mcp/server.py:424-431` `run_e2e(app, spec, worktree, timeout)` -> `_remote("e2e", ...)` -> `ssh root@VM105 sk-run e2e <app> [spec] --in=<key>`
  (`server.py:196-234`). Default budget 960 s, cap 1800 s (line 205).
- `sk-run` verb `e2e` (`/usr/local/bin/sk-run:1971-2012`): `heavy_guard -s` (shared mode of `/var/lock/sk-heavy.lock`; memory floor `HEAVY_FLOOR_MB=1200`,
  lines 630-646), then `e2e_lease_take` (one e2e per APP at a time, because the run re-points the persistent `app`/`web` containers, which the live
  dev site is served from, at the room's tree: lines 1476-1563). It runs `docker compose exec ... npx playwright test` in the persistent container.
- THE trap for this design: the worktree overlay (`/opt/stacks/vicus/docker-compose.worktree.yml`, same for kontrl) mounts the CANONICAL
  `vicus/public/build:/app/public/build:ro`. An e2e `--in=<key>` therefore runs the branch's PHP and templates against the already BUILT canonical
  front-end bundle. A change in `@foundation` TypeScript or Vue code is invisible to e2e unless the consumer is rebuilt against it. Reading
  "run e2e with `--in`" as enough would give a green that proves nothing for exactly the change foundation-i18n-15 makes (the boot bundle).
- Seats: `slotenv.e2e_seat_acquire` (`app-host-scripts/slotenv.py:172-203`, `E2E_SEATS = 2`) is used by `proj-test` for a node project's e2e
  (`app-host-scripts/proj-test:165`), NOT by `sk-run e2e` for an app. The docstring of `common/measurejob.py:10-12` says a measurement "queues on ... its
  e2e seats"; for an app suite that is only true through `heavy_guard` and the per-app lease. Corrected in the plan (step 6).
- Duration: 10-16 minutes for a whole suite (`onbase.py:39` `WHOLE_E2E_TIMEOUT_S = 1500`; `measurejob.py` docstring). The vicus baseline is 61 passed / 18 skipped.
- Off-tick job runner (new, `rigcore/common/measurejob.py`): `job_ensure(jobs, key, spec, launch, usable)` returns `done | running | started | failed |
  unavailable`; one JSON file per key; `rig-measure-job@<key>.service` (`systemd/rig-measure-job@.service`, `TimeoutStartSec=2400`) runs
  `rig-autodispatch --measure-job <key>` (`onbase.run_job`, line 282). Attempts are counted (max 2), so a measurement that always dies does not hold a
  task for ever. `onbase.measure_on_base` (line 233) is the one caller; it keys by `job_key(project, base, cmd, want)`.

### 1.4 The merge gate

- `rigcore/merge/policy.py:296` `merge_gate(cid)` returns `(may, reason)`. Order: room outcome -> review ok -> review approval not stale -> `validate_gate` -> branch
  has a source change -> `check_gate` (the task's own `check:`) -> hygiene/overlap -> a green full run on the current head (`test_green`, lines 353-380) ->
  or docs-only escape (line 387). `merge_verdict` (line 485) wraps it with the stage-0 carry rule. Every merge path (button, command, watchdog) calls it.
- `rigcore/gate/tests.py:71` `gate_run` measures the task's own project(s). For a library it goes through `component_gate_run` (line 569), whose result
  is cached per branch head on the goal record (`test_head`, `test_green`, `test_line`, `test_vs_base`). A red run is pardoned when every failing test
  is red on the base too: `onbase.failures_on_base` (line 116, once per (project, base head)) + `onbase.red_only_where_base_is_red` (line 190, a
  failure with more occurrences than on the base is new) + `gate/tests.py:276` `base_red_line`.
- Holds that reach the owner are sentences in `merge_why`, mapped to codes by needles in `rig-autodispatch` `HOLD_CODES` (line 393 onwards, e.g.
  `check_measuring_on_base`, `check_measure_failed`). A new hold = a new sentence + a new needle.

### 1.5 Split, scout and DONE WHEN

- `split.py` and `scout.py` write stage files with `check:` and `acceptance:` (`split.py:224,337,493`; `scout.py:225,355`). A stage's own check is derived
  from its spec file when the model reused the whole-task check (`split.py:937`).
- `common/prompts.py:73-109` `done_when(check, acceptance, ...)`: with a check it prints ServerKit calls (each in the room's profile, enforced by
  `tests/test_done_when_is_a_call_the_room_can_make.py:44`); WITHOUT a check it prints the raw acceptance as "DONE WHEN: this is true: ...". That fall-through is
  the defect. foundation-i18n-15 has a `check:` (a vitest spec), but its `acceptance:` carries the app-e2e clause, and the task text and the plan
  quote the acceptance too (`ACCEPTANCE_CHARS = 700`, `prompts.py:21`).
- `common/checkplan.py:84-88` already maps a `e2e <app>` or `proj-test <p> e2e-desktop` segment to `run_e2e`; for a library project that tool is not in the
  profile, and `measure.unmeasurable` refuses such a check (the test at `test_done_when_is_a_call_the_room_can_make.py:61`). The splitter is therefore already
  forbidden to write a library `check:` that needs `run_e2e`; the hole is the free-text acceptance.

### 1.6 Revision 2: what the review claimed and what the host says

Each claim was checked on VM 105 on 2026-10-14. "Held" means measured as stated.

| Claim | Result |
|---|---|
| `web` mounts the canonical app read-only and nginx serves `/app/public` | Held. `docker-compose.yml` `web` binds `Domains/<app>` (canonical, not `${SRC}`) at `/app`, `read_only`; `nginx.conf` has `root /app/public`. Only `app` follows `SRC`. |
| `docker-compose.worktree.yml` mounts canonical `public/build` read-only | Held (kontrl overlay, `.../kontrl/public/build:/app/public/build:ro`; the vicus overlay config shows the same). A build cannot write, and the browser is served the canonical bundle. |
| `sk-run e2e` starts only `db app web` | Held (`sk-run:2002`). |
| kontrl `ssr` keeps the canonical `dist/server` and `/libs` | Partly. `ssr` mounts `${SRC:-canonical}`, but `e2e` never recreates it and the `up` verb unsets `SRC`, so the running `kontrl-ssr-1` is on canonical. Same effect, a different cause. |
| Dirty trees: vicus 6, kontrl 10, `@foundation` 17 | Held exactly (`git status --porcelain`). `php-foundation` is clean (0). |
| kontrl `public/build` is from 09-27 | Held: its newest file is 2026-09-27. vicus's is 2026-10-12. |
| `auctia` and `piaro-online` have no stack | Held. They sit under `Domains/` and not under `/opt/stacks`. |
| prefix tests `components/` / `libs/` in `checkplan.py:160`, `records.py:1076` | Held, with corrected paths and more sites: `rigcore/common/checkplan.py:160-161`, `rigcore/records.py:1077-1078`, `rigcore/dispatch.py:124`, `rigcore/panel/stores.py:58`, `rigcore/common/measure.py:37`, `rigcore/merge/finish.py:325`, and `sk-run` `is_component` (66, 86-88). |
| `JOB_MAX_AGE_S` (2700) is below the unit timeout | Did NOT hold today: `measurejob.py:25` is 2700 and `rig-measure-job@.service` has `TimeoutStartSec=2400`, so the age is above it. It would have been below the 3000 s the first draft proposed for consumer jobs, so the review's point stands against the design; the fix is a test that ties the two (3.6). |
| `JOB_MAX_ATTEMPTS` counts lease and memory refusals | Held as a consequence: `job_ensure` counts every launch (`measurejob.py:26,77`), and `heavy_guard` refuses by exiting non-zero (`sk-run:630-646`). |
| `heavy_guard -s` starves builds; no FIFO | Not measured under contention. It follows from `flock`, which has no writer preference and no queue (`sk-run:630-646`, `flock -w 900`). Treated as true; step 11 measures it. |
| `sk-run` cuts `WT_KEY` to 8 chars | Held (`sk-run:1394`; the test DB is `<app>_test_<8 chars>`). |
| The room tree's `node_modules` symlink points at itself when mounted | Held. `.worktrees/<cid>/@foundation/node_modules -> ../../../libs/@foundation/node_modules` is relative: canonical on the host, the mount itself inside a container. Another room's tree has a real (empty) `node_modules` directory. |
| Composer classmap, autoload `files`, providers in `packages.php` | Held. Both `composer.json` set `optimize-autoloader: true`; `vicus/vendor/composer/autoload_classmap.php` has 111 `kontrl/foundation` entries, `autoload_files.php` 1, `bootstrap/cache/packages.php` 1 (a provider). |
| A composer path repo with `symlink:false` | Not the case today: both `composer.json` use `"symlink": true` and `vendor/kontrl/foundation` is a symlink to `../../../libs/php-foundation/`. The risk is real for a future app, so the edge class stays (2.1). |
| review-server picks the profile | Corrected: the one choice is `rigcore.dispatch.profile_for` (`dispatch.py:136-190`: library prefix, a task file's `tools:` override, then `app`). |
| (New, not in the review) a profile hides a tool from a room | It does not. `serverkit-mcp/server.py:75-90`: the profile narrows only the LISTING (`_tools_wanted`); the docstring says "a call by name still reaches any tool". The guard in 2(c) therefore has to be at call time. |

## 2. Design, room side (replaced: no clause classifier, no new front-matter field)

Nothing parses an acceptance. The room is told once, for every library room, what it is not responsible for, and the tools back that up.

(a) One universal sentence, in the library-room task block (`rigcore/common/prompts.py`, next to the DONE WHEN text) and in the reviewer brief (`review-server`):

> The rig proves this change on the projects that import this library after you finish; do not run their suites.

It names no project, suite or tool. It is added for every room whose profile is `lib` (chosen by `profile_for`, not by a name list) and stays true when the library has no consumer (then nothing is run).

(b) `devtools-stacks/openhands-canvas/skills/cross-project-work/SKILL.md`, lines 65-79 ("After changing shared code, verify every consumer": `run_tests app=<project>` per consumer) and 118-123 (`serverkit_run_tests app="kontrl" worktree=...`, "both applications are green"). Rewrite for the lib profile:

- a room in a library tree reads the map to NAME the consumers in its outcome note and does not run them: the gate does;
- a room in an application keeps the rule, for its OWN application only;
- "one not run is unknown, and unknown is not green" is kept, and moved to the gate (the card says it).

(c) A runtime guard in the `serverkit-lib` MCP (`devtools-stacks/serverkit-mcp/server.py`). The listing narrowing does not stop a call by name (1.6), so the guard sits in the call path:

- the lib entry's URL carries its profile (`canvas-worker-profiles` writes `?profile=lib` next to `?tools=`); `_ProfiledServer` already reads `ctx.request.url.query` when listing, and the same is read on a call (step 3 confirms the context holds it on `call_tool`);
- for the `lib` profile `run_e2e` is a stub that does nothing and answers "the gate runs consumers after you finish";
- for the `lib` profile any call whose `app=` is not the room's own project answers the same sentence. "Own project" is the leaf of the room's tree: the `worktree=` key resolves to `Domains/.worktrees/<key>/<leaf>` (the rule `sk-run` applies at `sk-run:1345-1362`). No project name appears in the code;
- `sk-run` repeats the refusal for a lib key whose `app` differs from the tree's leaf, so a second route (the terminal over `ssh`) is not open either.

(d) Tier-1 invariant (extends `tests/test_done_when_is_a_call_the_room_can_make.py`; no host, no model). For every text a room can be shown (`done_when` in all modes, `task_block`, fix-round text, handover note, split/scout stage lines, the new sentence, a corpus of real acceptances), against the profile chosen THE WAY THE RIG CHOOSES IT (`rigcore.dispatch.profile_for(role, project, meta)` with `meta["tools"]` honoured, never a copy of its rules):

1. every ServerKit tool named in the text is in that profile's `serverkit` list;
2. every `app="..."` in a tool call is the room's own project (its leaf) or the template placeholder;
3. the guard of (c) answers the sentence to a lib-profile `run_e2e` and to a foreign `app=` (a unit test on `server.py` helpers, importable without a host);
4. it FAILS on `main` today for the foundation-i18n-15 acceptance rendered as a no-check DONE WHEN: the test of the test.

No code rewrites the acceptance of an already written task. The acceptance of foundation-i18n-15 is edited once, by hand, in the migration (section 6).

### 2.1 Machine-readable map, with edge classes

`shared-map-gen` also writes `shared-map.json` beside the Markdown (same atomic write; both rendered from one structure, so they cannot disagree). Per node: `consumers: {name: {edges: [{kind, file, class}]}}`. `class` is:

- `overridable`: the consumer resolves the library by a PATH a bind mount can replace: a vite/webpack/tsconfig alias into the library directory, a composer path repo with `symlink` true or absent (composer then symlinks), an npm `link:` or `workspace:` entry resolving into the library directory;
- `non_overridable`: a composer path repo with `symlink:false` (a copy), an npm `file:` dependency installed as a copy, an import of the library's `dist/`, a package copied into the consumer's `node_modules`, a vitest config that lacks the alias the build has;
- `grep_only`: a bare import found by text search, no structural evidence.

Reader `rigcore/common/sharedmap.py`: `consumers_of(project)`, `age_s()`, `runnable(name)` = `$STACKS/<name>` exists (the one rule the rig already has for "can run it"). It reads the live path, not the repo copy (1.1).

## 3. Design, gate side

### 3.1 Who is a library, who is a consumer (universal rules)

- A consumer is a map node the rig can run: `$STACKS/<name>` exists. A node with no stack (the host has two) is REPORTED on the card ("not verifiable here: no stack"), never held and never run. The test `"/" not in key` is gone.
- A library is any project with at least one consumer in the map. This design adds no `components/` or `libs/` prefix test and calls none of the existing copies.
- A `grep_only` edge never holds a merge on its own; it is listed on the card. A task whose only edges are `grep_only` gets no consumer check.
- A check is required when: the project is a library, a runnable consumer has an `overridable` or `non_overridable` edge, and the branch diff has a non-test, non-doc file (`gate/rounds.is_test_path`, the `diff_is_docs_only` rule; an unreadable diff is "required", as `policy.py:228` does).
- A runnable consumer with only `non_overridable` edges cannot be proven by this mechanism: `consumer_unverified`, which HOLDS (3.7). It is never green.
- Library-to-library chains stay the map's job: only runnable ends are checked.
- Tiers: `unit` always; `e2e` when the diff has a runtime file (under the package, not under test/doc paths) and the consumer has a playwright config (read from its tree).
- Exempt: stage-0 rooms (red on purpose, never merged alone, `policy.py:485`), docs/test-only diffs.
- The consumer list is the union of the map and what a person recorded (3.7). A task's front matter or a model's text never narrows it.

### 3.2 The mechanism, chosen: a disposable compose project per run

The reviewer's simpler alternative is adopted. I looked for a concrete reason not to, and found none that blocks it; two real costs are listed below. Nothing in the rig names `/libs`, `public/build`, a service or a project.

For one check of consumer C with library L at head `H`:

1. Export, never mount a tree. `git archive <H> | tar -x` of L into `/var/lib/sk-e2e/cc/<key>/lib/`, and of C at its pinned base (3.5) into `.../app/`. This is the pattern of `demo_make_context` (`sk-run:~665`). A room's tree is never used: it holds uncommitted edits, its `node_modules` symlink points at itself when mounted (1.6), and it may have a real install.
2. Read the stack as data: `docker compose -f <stack>/docker-compose.yml -f <stack>/docker-compose.worktree.yml config --format json`, with `SK_VENDOR` set as `sk-run` sets it. Measured on both stacks: the output gives absolute bind sources (`Domains/vicus`, `Domains/libs`, `Domains/components`, `/opt/stacks/vicus/nginx.conf`) for every service, and no `container_name`.
3. Rewrite the binds in a pure Python function, tested on saved `config` JSON with no docker:
   - a bind whose source equals C's canonical path becomes `.../app/`, in every service in one pass (`app`, `web`, `queue`, `ssr`, ...). nginx then serves the candidate `public/` and `app` and `ssr` see the candidate source. No service list is written down;
   - a bind whose source is an ANCESTOR of L's canonical path (measured: `Domains/libs` at `/libs`) keeps its mount and gains a nested bind of `.../lib/` at `<target>/<relative path>` (docker orders nested destinations; `sk-run:471-476` relies on it); a bind whose source equals L's path is replaced;
   - the overlay's dependency mounts stay (vendor from `SK_VENDOR`, `node_modules`, read-only; the lock check of `sk-run:433` still applies and a differing lock is `unmeasured`);
   - the overlay's mount of the canonical `public/build` is dropped. The export is complete and writable, so a build writes where nginx reads. This is the fix for the stale-bundle trap by construction.
4. Make it disposable: remove `ports`, traefik labels and the external `proxy` network; give volumes and networks a project-scoped name (the config pins `name: vicus_db_data`, which would share the live database volume); put the database on tmpfs (`sk-run:1340` says there is no disk for a second Postgres; a tmpfs one needs none). The shared browsers cache volume is kept (a cache).
5. `docker compose -p cc-<key> -f <generated> up -d <services>` where the service list is READ from the existing e2e verb (today `db app web`, `sk-run:2002`), not copied. Migrate and seed the one throwaway DB with the seeding `sk-run e2e` does (`sk-run:2010-2020`), identical on base and candidate. `PLAYWRIGHT_BASE_URL=http://web` as today, so the browser never reaches the live site.
6. When the tier is e2e and the consumer has a build script: `docker compose -p cc-<key> run --rm app npm run build` (exclusive heavy lock, 1 GB heap). The bundle lands in the export and the same project's nginx serves it.
7. Effectiveness probe, always, before the verdict is read:
   - canary: take one runtime file the diff changed or added in L, `md5sum` it INSIDE the consumer's `app` container at the path the mount gives it, compare with the export. A mismatch is "override not effective";
   - when the tier has a build and the diff has runtime files, the candidate build tree must differ from the base build tree (compared by content with the hashed file names removed). Byte-identical means the override did not reach the bundle: "override not effective".
   - A failed probe gives `consumer_unverified` and a line on the card, never green.
8. Cleanup: `docker compose -p cc-<key> down -v` and `rm -rf /var/lib/sk-e2e/cc/<key>` from the verb's single EXIT trap. This verb takes no e2e lease, so there is no `e2e_lease_release` to hook; the backstop is `sk-worktree gc` (it already reads the leftovers of `kill -9`, an OOM kill and a reboot, `sk-worktree:26`), extended to remove `cc-*` projects and `.../cc/<key>` directories older than the unit timeout plus slack. No second trap in any shared path.
9. Key scheme: the run key is 8 hex characters (`sha1(L head, C pin, tier, kind)[:8]`), so it survives `cut -c1-8` unchanged where a DB name or a tree key is built from it; `cc-` lives only in the compose project name.

The same pipeline with the BASE exports is the base run (3.4). The live stacks, their lease, the persistent containers and the owner's dev site are never touched.

Real costs of this choice, and why they are accepted:

- Memory: one more `db + app + web` (about 1 to 1.5 GB) beside the live stacks (VM 105: 10.9 GB total, 8.2 GB available). `heavy_guard` refuses under `HEAVY_FLOOR_MB`; the job treats that as "deferred" (3.6). Cap 1 keeps it to one extra stack.
- If a consumer's pages need a service beyond the e2e verb's list (kontrl runs an `ssr`), its BASE run is red where the canonical one is green. That shows on the first base run (step 11); the answer is to start that service in the project too. A service that cannot run beside the live one makes the consumer `consumer_unverified`, never silently green.

### 3.3 PHP libraries

The classmap is built for the base layout (111 entries measured). Changed file contents work through the mount, but a moved or deleted class, a new class, a changed autoload `files` list or a new provider do not. Rule: when the diff touches `composer.json`, or adds, moves or deletes a PHP file under the library, the run first makes a keyed COPY of the consumer's `vendor` (about 142 MB), points the override at it, and runs `composer dump-autoload --optimize` and `php artisan package:discover` in it. If it cannot (no composer in the image, a differing lock) the result is unmeasured and holds (3.7). A content-only change keeps the shared read-only vendor.

### 3.4 Baseline: the base goes through the same pipeline

The first draft compared the candidate with the canonical stack. Measured, that is not a base: the canonical trees are dirty (vicus 6 files, kontrl 10, `@foundation` 17), kontrl's `public/build` is 09-27 and the canonical e2e runs on the dev DB while `--in` runs on a seeded test DB.

- Base run = the identical pipeline: C exported at its pinned base head, L exported at its base head (merge-base with the dispatch base), a fresh build, a fresh throwaway DB seeded the same way. Failures are read as `failing_ids`.
- Base key: `(C, C pin, L base head, tier, the head of every OTHER sibling tree the stack mounts)`. The sibling heads come from the same `config` read: every bind source under the projects root that is neither C nor L, `git rev-parse HEAD` of it; an unreadable head enters the key as `unknown` and the base is not shared.
- Candidate run: the same pipeline with L at `H`. Judge with `onbase.red_only_where_base_is_red` (a failure with more occurrences than on the base is new).
- The card lists the tests "already red on base" with their count (m11), not a pardon line.
- Flakes: a candidate-only failure is re-run once, narrowly. A pass on retry is pardoned ONLY if the test has a recorded flake history for that consumer (a stored fail/pass flip over two base runs of one pin, or an earlier retry-pass; `flake-history.json`, 30 days). With no history it is red. A flip is recorded either way, so the history grows from data, not from a list.
- A base that cannot be read or whose suite dies loading (`basebroken.py`): `consumer_base_red`, shown; the consumer is unverified for this run (3.7 holds it).

### 3.5 Key, pin and reuse

The first draft keyed on the consumer's base head, which moves with every consumer merge and would restart everything. Now:

- The consumer base is PINNED when the first check for a library head is queued: `pin = C's base head at that moment`. Result key: `(L head, L base head, C, C pin, tier)`.
- At merge time the gate compares the pin with C's current base. If `git diff --name-only <pin>..<now>` in C is docs-only, or touches neither a file that imports L (the files in the map's edge evidence plus a text search for the library's specifiers, computed once per pin) nor a manifest, lock or config of C, the result is reused with the note "consumer moved N commits not touching the library". Otherwise the check is queued again.
- This rule is a heuristic, so shadow mode (3.9) measures it. It is kept only if the post-merge base runs agree with it; if they do not, it is deleted and the key reverts to the full head.
- The result is kept on the goal record: `consumer_checks: {C: {state, line, head, pin, tier, at, probe}}`; `merge_gate` accepts it only for the current library head.

### 3.6 Capacity

- One host-wide consumer lock and a cap of 1 (`flock` on `/var/lock/rig-consumer.lock`, separate from `sk-heavy.lock`). Raised only from the measurement in step 11.
- FIFO: a queue file `/var/lib/rig/consumer-queue`, one line per key, appended under `flock` when the gate enqueues. A job is launched only when its key is at the head; the card says "queued (position n)". The line is removed when the job ends.
- Start early: the gate enqueues the consumer checks as soon as the library's own suite is green on the head (the `test_green` record), in parallel with the reviewer, not at merge time.
- Waiting is not an attempt: `job_ensure` is not called until the key is at the head. A job that finds the host short of memory, or the build lock busy for 15 minutes, writes `deferred` and exits; `measurejob` gains `job_defer(key)` that keeps the record and does not add to `tries`. `JOB_MAX_ATTEMPTS` then counts only runs that did work.
- Timeouts: base and candidate are separate jobs (kinds `consumer-base`, `consumer`), each unit + build + e2e at the slow end (about 3 + 3 + 16 minutes), so `TimeoutStartSec=2400` stays. `JOB_MAX_AGE_S` is derived from a table `JOB_UNIT_TIMEOUT_S` per kind plus 300 s, and a test reads `rig-measure-job@.service` and fails when the age is not above the unit's timeout. A kind that needs more raises both through that one table.
- Fairness: the build holds `heavy_guard -x`; `-s` holders have no queue, so a build can wait behind a stream of suites. `heavy_guard -s` refuses to START while the marker `/var/lock/sk-heavy.x-waiting`, written by a waiting `-x` and removed when it gets the lock, is younger than 20 minutes. Scoped and measured in step 11.

### 3.7 What holds the merge: unknown means hold

| code | meaning | blocks |
|---|---|---|
| `consumer_pending` | queued or running | yes |
| `consumer_red` | new failures against the base run | yes, a fix round (3.8) |
| `consumer_unverified` | no verdict: `non_overridable` edge, override not effective, base red, lock differs, unmeasured, or the job failed after real attempts | yes |
| `consumer_unavailable` | rig fault: the job unit cannot start, map missing or unreadable, host memory deferral | yes |
| `consumer_info` | grep-only edges, consumers with no stack, tests red on base | no (card only) |

Rules:

- The first draft's "an unreachable measurement holds nothing" is removed for consumers. `consumer_unavailable` and `consumer_unverified` hold, and after an age (setting, default 24 h) they are raised to the owner once, in one sentence saying what is unknown (rig-notify).
- A missing or stale map: the gate asks `shared-map-gen` to regenerate once. If it still cannot read one, tasks with a runtime diff hold as `consumer_unavailable` and escalate. The daily `shared-map.service` ships with the rig, so a fresh install has a map after its first run.
- `consumers: none` or a narrowed list counts only when a PERSON recorded it. It lives in the goal record (`consumers_override: {who, when, list}`, set from the panel under a person's name), not in front matter a model can write. Without it the list is the union of the map and any list in the task.
- One red-base or unverified consumer is a hold. The other consumers' greens do not cover it (the first draft let the rest carry).
- An owner cannot overrule a red consumer. An intended API break is merged through a PAIRED consumer branch: the follow-up consumer task (filed from the `consumer_red` note into the consumer's `docs/TASKS/proposed/`) supplies C's tree for the library check (its branch head replaces `C pin`), and both merge in one action after both are green. Until step 10 exists, an intended break stays held and visible.
- The owner overrule of `consumer_unverified` and `consumer_unavailable` is kept ("merge anyway", person and head recorded, the shape of `hygiene_overruled`), offered only after the age above.

Each code gets a needle in `HOLD_CODES` (`rig-autodispatch:393`), a sentence in `i18n.py` and a line on the card.

### 3.8 Fix round note

Same shape as the first draft: at most 8 failing test ids, the first three lines of each message, the raw-log path; it names failing tests only, never says "run e2e", counts against `fixbudget`, and a second identical red on the same head starts no round. It opens with "The gate ran <consumer>'s suite with YOUR library head; these pass on its base and fail with your change." The room fixes with the tools of its own project only (invariant 2(d)).

### 3.9 Shadow mode

Setting `gate.consumer_checks = off | shadow | on`, default `off`. In `shadow` for one week the checks run, verdicts and probe results go to the goal record and `consumer-shadow.jsonl`, and NOTHING is held. After each merge the rig's post-merge base measurement of each consumer is compared with the shadow verdict: a shadow green with a later red at the same test ids is a miss; a shadow red with a clean post-merge base is a false alarm. `on` only with no miss, false alarms under a threshold, and no unexplained "override not effective" on a runtime diff. If the week holds no library merge, a synthetic branch repeats it (step 12).

## 4. Cost and risk (replaces the first draft's section 5)

1. Capacity. Per library task and runnable consumer: a base run once per pin (shared) and a candidate run per library head, each 20 to 25 minutes with a build. Cap 1 with a FIFO means about 1.5 hours of serial host time for two consumers and one fresh base. Library merges are rare (about 10 tasks open and done); step 11 measures before the cap is raised.
2. Memory. A second stack beside the live ones (3.2); a refusal is `deferred`, not an attempt, not red.
3. Flakes. One narrow retry, pardon only with recorded history, shown on the card; a spec that flips 3 times in a week is proposed as a task (the `docs/TASKS/proposed/` path).
4. Dependence on the compose `config` output. A changed stack (a new service, a renamed mount) is followed from the data. A mount the rule cannot classify is left as it is and the run is `unmeasured`, never green.
5. Concurrent library branches are not tested together. The second to merge is re-gated when its pin drifts through files touching the library (3.5).
6. The effectiveness probe is the net under every "the override took" assumption; a probe that cannot run is `unverified`.
7. Baked-image stacks: the `server.py` guard needs an image rebuild (memory: baked-image-stacks-need-rebuild); verify the md5 inside the container.
8. A library worktree has no `node_modules`. This path never runs the library's own tests; the consumer runs with its own `node_modules`, and the library falls back to the canonical one only through the mount (as `sk-run:483-489`).

## 5. Alternatives considered (updated)

- Mount the room's tree over `/libs/...` in the live stack with `--lib` (the first draft). Rejected after the review: it needs a per-stack service list, repoints the persistent containers the owner's site is served from, cannot write a build (read-only `public/build`), tests the old bundle, and ties the verdict to a dirty canonical base.
- Give library rooms `run_e2e`. Rejected: the machinery is not saved, and a room would run a 10 to 16 minute heavy tool 20 to 480 times (measured on 0c453112 and 7bdf6009).
- Run consumer checks only after merge with an auto-revert. A complement only: the post-merge base run feeds shadow mode and files a task naming the merge.
- Consumer unit tests only. Rejected as the only tier (a boot-bundle failure is a browser failure); accepted as tier 1.
- An env var in each consumer's config. Rejected: a change in every app.

## 6. Migration of open tasks

Searched on VM 105, `Domains/{libs/@foundation,libs/php-foundation,components/*}/docs/TASKS/*.md` (open, not `done/`):

- `libs/@foundation/docs/TASKS/foundation-i18n-15-locales-in-the-boot-bundle.md`: the acceptance holds "both apps' full e2e green (vicus baseline 61 passed / 18 skipped, kontrl its own)". One hand edit: remove that clause (the gate proves it, and the 2(a) sentence tells the room) and clear the "blocked: waiting for a person to settle the contradiction" marker. Its `check:` (a vitest spec) is unchanged.
- `foundation-test-12-*`, `foundation-test-15-*`: kontrl is WHERE the tests run now, not an acceptance. No change.
- `components/pie-js` tasks 14 and 15: e2e of pie-js itself. No change.
- `components/vue-block-builder`, `vue-edit-form-inputs`, `libs/php-foundation`: nothing open.

Mechanics: `rig/edit-foundation-i18n-15.py`, dry run by default; `--apply` edits that one file in the canonical tree (rooms read the MEGA project trees; a mirror-only edit never reaches the rig) and commits ONLY that task file in its repo. No code path edits task files otherwise.

## 7. Implementation plan

Small ordered steps, each committed alone, each with files and tests. Steps 1 to 10 are rig code with no host change and no e2e run; begin there. Host steps are proven in the 105/109 test slots (memory: no local test runs, max 2 agents); narrow iteration per step, full suites once per batch.

1. Tier-1 invariants and corpus. Files: `tests/test_done_when_is_a_call_the_room_can_make.py` (extend per 2(d) items 1, 2 and 4), `tests/fixtures/library-acceptances.json` (foundation-i18n-15, pie-js-14, kontrl-e2e-61 lines). The profile comes from `rigcore.dispatch.profile_for` with `tools:`. The test fails on `main` for foundation-i18n-15; it lands together with step 2.
2. Room-side text. Files: `rigcore/common/prompts.py` (the 2(a) sentence in the library task block), the reviewer brief in `devtools-stacks/host-scripts/review-server`, `devtools-stacks/openhands-canvas/skills/cross-project-work/SKILL.md` lines 65-79 and 118-123. Tests: the step-1 invariant passes; the sentence is in a lib room's task block and absent from an app room's.
3. Call-time guard. Files: `devtools-stacks/serverkit-mcp/server.py` (`?profile=` read on calls, lib `run_e2e` stub, foreign `app=` refusal as a pure helper), `canvas-worker-profiles` (writes `?profile=<key>`), `devtools-stacks/app-host-scripts/sk-run` (the app-vs-tree-leaf refusal for a lib key). Tests: `tests/test_serverkit_lib_guard.py` (2(d) item 3); on host after the image rebuild, md5 inside the container, and an `app` profile still runs `run_e2e`.
4. Machine map with edge classes. Files: `devtools-stacks/host-scripts/shared-map-gen` (`shared-map.json`, edge `class`), `rigcore/common/sharedmap.py`. Tests: `tests/test_shared_map_json.py` (a temp tree with an alias edge, a path repo with `symlink:false`, a grep-only edge and a project with no stack: classes, `runnable`, JSON and Markdown agree; a missing or old file is "unknown").
5. Compose rewrite, pure. Files: `devtools-stacks/app-host-scripts/cc_compose.py` (reads `config --format json`, returns the generated project: rebase, nested bind, drop ports/labels/external network, project-scoped names, tmpfs DB), `tests/fixtures/compose-config-*.json` (saved from the two stacks on VM 105), `tests/test_cc_compose.py` (every service rebased, an ancestor mount gains a nested bind, the overlay's `public/build` is dropped, no host port, no volume shared with the live project, an unclassifiable mount gives "unmeasured").
6. Gate decision and keys, no host. Files: `rigcore/gate/consumers.py` (needed, judge, key and pin, reuse rule, codes and sentences), `rigcore/merge/policy.py` (the step after the library's own green), `rig-autodispatch` `HOLD_CODES`, `rigcore/common/i18n.py`, setting `gate.consumer_checks`. Tests: `tests/test_consumer_gate.py` with a fake runner (no-stack and grep-only never hold; non-overridable and a failed probe hold as unverified; unknown holds; red on base and candidate pardoned only with history; stage-0 and docs-only exempt; pin reuse and drift).
7. Queue and job accounting. Files: `rigcore/common/measurejob.py` (`job_defer`, `JOB_UNIT_TIMEOUT_S`, per-kind age), `rigcore/gate/consumers.py` (FIFO file, the lock, start on the library's own green), `devtools-stacks/systemd/rig-measure-job@.service`. Tests: `tests/test_consumer_queue.py` (FIFO order, waiting is not an attempt, a deferred job is not failed, the age test reads the unit file).
8. Person-recorded override and escalation. Files: `rigcore/gate/consumers.py`, a panel action in `rigcore/panel`, the rig-notify call. Tests: a model-written `consumers: none` is ignored; the person's record is honoured; a hold escalates after the age.
9. Fix-round note and shadow bookkeeping. Files: `rigcore/gate/consumers.py` (`consumer_fix_note`, shadow writer and comparer), `rigcore/gate/rounds.py`. Tests: `tests/test_consumer_fix_note.py` (cap of 8, no tool names, the budget), `tests/test_consumer_shadow.py` (miss and false-alarm counts).
10. Paired consumer branch. Files: `rigcore/gate/consumers.py`, the follow-up task filing. Tests: a paired branch head replaces the pin; both merge only when both are green.
11. Host verb `sk-run consumer-check` (the one risky host change). Files: `devtools-stacks/app-host-scripts/sk-run` (export, `config` read, generated project from step 5, up, seed, build, probe, base and candidate runs, one EXIT trap, the fairness marker), `devtools-stacks/app-host-scripts/sk-worktree` (gc of `cc-*`). Proof in the slot: a throwaway library branch with a marker file is seen inside the consumer container (canary); canonical trees are untouched (md5 before and after); the candidate bundle differs from the base bundle for a runtime edit; the probe fires when the mount is deliberately broken; nothing is left after gc. This proof covers the build and web path, the one the first draft missed. Record duration and peak memory per tier; set the cap and the fairness rule from them.
12. Shadow week, then enable. Set `shadow`, collect a week, compare (3.9), set `on`. A synthetic branch (comment-only, a deliberate break, a harmless runtime edit) runs when no real library merge happens.
13. Migration of foundation-i18n-15 (section 6), committing only that task file.
