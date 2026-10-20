---
id: rig-apphost-2026-09-22-the-name-check-refuses-four-libraries-before-the-gate-is-asked
project: free-llm
source: measurement
severity: moderate
evidence:
  - "`sk-run` validates the app name before it asks `is_project_app`: `case \"$app\" in *[!a-z0-9-]*|\"\") deny
    \"bad app name\"`. Run as the forced command on 192.168.1.247, 2026-09-22 20:04 UTC:
    `SSH_ORIGINAL_COMMAND=\"status @foundation\" sk-run` -> `DENIED: bad app name`, rc 2."
  - "`sk-run apps` (added the same evening) lists what that check refuses before the gate is reached:
    `refused=@foundation where=libs/@foundation why=name-shape`, `refused=JQueryFormStyler-Modern`,
    `refused=JQueryLogViewer`, `refused=jQuery.myData` - four of the thirteen libraries, all of which
    `is_project_app` itself answers ALLOW for."
  - "So `rig-apphost-2026-09-22-an-empty-stray-directory-locks-a-library-out-of-serverkit` was right that
    the gate had an ordering bug, and wrong that the stray directory was what locked `@foundation` out
    of 'every ServerKit verb': the name check locks it out whether the stray directory exists or not.
    The ordering is fixed (`rig/a-stray-directory-no-longer-shadows-a-library-skrun.py`); this is not."
  - "Widening the character class is not a one-line fix: `tool_run()` names the per-package dependency
    volume `nodedeps_$pkg` and skips any package matching `*[!a-zA-Z0-9._-]*`, so for `@foundation`
    there would be no volume and `npm install` would write `node_modules` into the MEGA-synced tree."
acceptance: "`sk-run apps` prints no `why=name-shape` line for a directory under `libs/` or `components/`,
  and `npm @foundation test` (or whatever name the room is told to use for it) runs in a container whose
  `node_modules` is a docker volume, not a directory in `/opt/data/cloud/mega/Domains/libs/@foundation` -
  shown by `docker volume ls` and by `ls` on the synced tree before and after."
generated_by: measurement
proposed_on: 2026-09-22
---

# The name check refuses four libraries before the gate is asked

Found while proving the stray-directory fix. The gate now says ALLOW for `@foundation` with the debris in
place - and the forced command still answers `DENIED: bad app name`, because the name is refused two
lines earlier by a character class that allows only `a-z0-9-`.

Four libraries are affected: `libs/@foundation`, `components/JQueryFormStyler-Modern`,
`components/JQueryLogViewer`, `components/jQuery.myData`. The MCP gives a room no hint: the tools take
an `app` string and the answer is a plain refusal.

## What a fix has to decide

* **The name a room uses.** Either the check admits `@`, `.` and upper case (and every place that builds
  a docker name, a volume name, a lock path or a log tag from `$app` is audited for it), or libraries
  get a canonical alias - `foundation` for `@foundation` - resolved in one function, printed by
  `sk-run apps`, and used everywhere after that.
* **The dependency volume.** `nodedeps_$pkg` must exist for the package, or the install writes into the
  synced tree. That is the failure that already happened once with `libs/vicus` and `libs/kontrl`.

## As built (2026-09-22, sk-run md5 c17493be -> 81d73d9e)

`rig/.a-library-is-named-by-its-own-directory-skrun.py`. The directory's own name, not an alias: a room
reads `ls libs/`, and an alias would be a second name to keep in step with it.

* `name_ok()` - the strict `a-z0-9-` shape for everything, plus, **only for a directory that exists under
  `components/` or `libs/`**, `@` as a scope prefix, either case, digits, `.`, `_`, `-`; no `..`, at most
  64. A component takes only `npm` and `install`, so such a name never reaches the verbs that build a
  database, a compose project or a lock path from `$app`, and it carries no glob character into
  `set -- $cmd`. `new-app` keeps `[a-z][a-z0-9-]*`.
* The gate and `sk-run apps` both ask `name_ok`, so the list cannot drift from the gate again.
* `dep_volume()` - `@` becomes `_at_` (`nodedeps__at_foundation`); every other package keeps the volume
  name it had (`nodedeps_pie-js` etc., shown unchanged in the run's mount list below).

## The proof (forced command on the app host)

    sk-run apps          app=@foundation kind=component source=libs/@foundation
                         app=JQueryFormStyler-Modern / JQueryLogViewer / jQuery.myData  kind=component
                         - no why=name-shape line left
    status Kontrl        DENIED: bad app name 'Kontrl' ... (applications keep the strict shape)
    npm @foo test        DENIED: bad app name '@foo'      (no such library)
    npm jQuery.myData/x  DENIED: bad app name
    new-app @foundation  DENIED: bad app name '@foundation'
    status @foundation   DENIED: '@foundation' is a component ... (components take: npm, install)

    docker volume ls     before: nodedeps_{ep-builder,pie-js,vue-block-builder,vue-edit-form-inputs}
    install @foundation  added 159 packages in 9s, ---EXIT:0---
    docker volume ls     after:  + nodedeps__at_foundation (133 entries, .bin/vitest present)
    npm @foundation test the logged run: -v nodedeps__at_foundation:/libs/@foundation/node_modules,
                         neighbours' volumes :ro as before
    synced tree          mtime, link count and entry count of libs/@foundation/node_modules and of the
                         four */node_modules: identical before install, after install and after the test

The pre-existing `libs/@foundation/node_modules` (133 entries, 2026-09-09, `.megaignore`d) is shadowed by
the volume inside the container and was left where it is.

## Found on the way, filed rather than fixed

`npm @foundation test` runs and ends `---EXIT:1---`: base-state cannot resolve `@casl/ability`,
`detect-node`, `pinia`, because its vitest config borrows them from `/workspace/kontrl` - a path that exists
in the canvas container and nowhere in the container `tool_run` builds. Filed as
`docs/TASKS/proposed/rig-apphost-2026-09-22-the-foundation-suite-borrows-kontrl-from-a-path-only-the-canvas-has.md`.
