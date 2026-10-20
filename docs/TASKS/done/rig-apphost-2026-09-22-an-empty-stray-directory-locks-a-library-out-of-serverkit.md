---
id: rig-apphost-2026-09-22-an-empty-stray-directory-locks-a-library-out-of-serverkit
project: free-llm
source: measurement
severity: major
evidence:
  - "`sk-run`'s gate, run verbatim on the app host (the function lifted out of the live script, directory
    tests only, nothing started): `kontrl` ALLOWED, `vicus` ALLOWED, `dx12-probe` ALLOWED,
    `php-foundation` ALLOWED, `pie-js` ALLOWED, `JQueryFormStyler-Modern` ALLOWED, `traefik` denied,
    `serverkit` denied - and **`@foundation` denied**, while its sibling `php-foundation`, living beside
    it in the same `libs/`, is allowed."
  - "The cause is an ordering bug in `is_project_app` (`app-host-scripts/sk-run:43-59`):
    `if [ -d \"$PROJECTS/$1\" ]; then [ -d \"$STACKS/$1\" ] || return 1` - the first branch returns
    **before** the `elif` that accepts `components/<name>` and `libs/<name>` is ever reached. So any
    name that exists both at the top level and under `libs/` or `components/` is denied on the strength
    of the top-level one, whatever is in it."
  - "What shadows it: `/opt/data/cloud/mega/Domains/@foundation` - **8.0K, owned by uid 10001, created
    2026-09-21 17:30, not a git repository, and containing exactly one empty subdirectory,
    `theme-core`**. The real library is `/opt/data/cloud/mega/Domains/libs/@foundation` (root-owned, 14
    entries). The stray one is debris from a room that resolved a relative path against the projects
    root instead of its own worktree - and `theme-core` is precisely what room `acebee9f` was reading
    when it wrote *\"the navbar search data from theme-core\"*."
  - "So a library that the toolchain fully supports is locked out of every ServerKit verb by an empty
    8K directory, and nothing reports it: the gate answers a plain refusal with no hint that a
    same-named directory elsewhere caused it."
acceptance: "`is_project_app @foundation` answers allowed on the app host while the stray top-level
  directory still exists - i.e. the gate tries `libs/` and `components/` before refusing on a top-level
  directory that has no stack - and `traefik`, `serverkit` and the other infrastructure stacks are still
  denied, proven by running the live function against the same list as the evidence above."
generated_by: measurement
proposed_on: 2026-09-22
---

# An empty stray directory locks a library out of ServerKit

Found while answering whether ServerKit is bound to `kontrl`/`vicus` by name. It is not - the reach is
derived, exactly as `sk-run`'s own comment claims: *"Which stacks the key may touch is derived, not
listed: a stack is a development project when it has source under `$PROJECTS`. Infrastructure sharing
this host — traefik, dnsmasq, rclone, serverkit — has no such directory and therefore stays out of
reach, on any rig, with nothing to configure."* That is a good rule and it works: `dx12-probe` is
reachable, all eleven components are, and so is `php-foundation`.

`@foundation` is not, and the reason is eight kilobytes of nothing.

## The ordering

```sh
if [ -d "$PROJECTS/$1" ]; then
    [ -d "$STACKS/$1" ] || return 1        # <- refuses here
elif [ -d "$PROJECTS/components/$1" ] || [ -d "$PROJECTS/libs/$1" ]; then
    :                                      # <- never reached for such a name
```

A top-level directory is treated as a claim that the name is an *application*, and an application
without a stack is refused. The library branch below it is unreachable for any name that has both. The
rule intends "is this a development project anywhere in the workspace"; what it implements is "is this
an application, and if not, is it a component".

## Why it will keep happening

The shadowing directory was not placed by a person. It is `uid 10001` - the sandbox user - dated
2026-09-21 17:30, holding one empty `theme-core`. A room resolved a relative path against the projects
root instead of its own worktree and created it. That will recur, because nothing stops it and nothing
notices it; the only symptom is a library quietly losing its whole toolchain.

Fixing the gate is the durable half. Removing the debris is the owner's call - it sits on the
MEGA-synced tree, so a deletion propagates - and it does not fix the next one.

## Two adjacent questions, not answered here

`piaro-online` and `auctia` are also denied, both for the honest reason: top-level source with no stack
in `/opt/stacks`. Whether they are meant to be deployable applications or are archives is not something
this file should decide.

---

# Done, 2026-09-22 — and what this file got wrong

Installed by `rig/a-stray-directory-no-longer-shadows-a-library-skrun.py` into `/usr/local/bin/sk-run` on
192.168.1.247; re-run reports "already installed, nothing to do".

## The fix

One predicate, `is_application` - a top-level directory **with a stack** - and all three functions that
carried the old rule ask it first and then fall through to `components/` and `libs/`:
`is_project_app`, `app_source` and `is_component`. Fixing the gate alone would have let `@foundation`
in and then sent it to the debris: `app_source` answered the top-level directory first, and
`is_component` answered "not a component" for any name with a top-level directory, after which every
verb demands a compose file.

`new-app` still creates the first stack of a top-level project: `auctia` (directory, no stack, no
library of that name) is still refused by the gate, so `SSH_ORIGINAL_COMMAND="new-app auctia bogus"`
gets past the "is a managed application" refusal and stops at `DENIED: kind must be php or static`,
creating nothing; `new-app php-foundation bogus` answers `DENIED: 'php-foundation' is a managed
application`. `libs/vicus`/`libs/kontrl` debris does not turn the applications into libraries - both
have a stack, so `is_application` answers first.

## The proof - the installed functions, lifted verbatim out of `/usr/local/bin/sk-run` (md5 `c17493be`)

**The stray directory no longer exists** - somebody removed `/opt/data/cloud/mega/Domains/@foundation`
between this file being written and it being taken. The acceptance asks for the measurement "while the
stray top-level directory still exists", so the condition was reproduced without writing to the synced
tree: a scratch projects root in `/tmp` holding a symlink to every real entry plus an empty
`@foundation/theme-core`, exactly the measured debris.

| name | live tree | reproduction (debris present) | the old gate, same reproduction |
|---|---|---|---|
| kontrl, vicus, dx12-probe, php-foundation, pie-js, poster-gen, JQueryFormStyler-Modern | ALLOW | ALLOW | php-foundation ALLOW |
| **@foundation** | ALLOW | **ALLOW** | **DENY** |
| traefik, serverkit, dnsmasq, rclone | DENY | DENY | - |
| auctia, piaro-online | DENY | DENY | - |

## What this file got wrong

**The stray directory is not what locks `@foundation` out of "every ServerKit verb".** `sk-run` refuses
the name two lines before it asks the gate: `case "$app" in *[!a-z0-9-]*|"") deny "bad app name"`.
`SSH_ORIGINAL_COMMAND="status @foundation" sk-run` -> `DENIED: bad app name`, debris or no debris. The
same check refuses `JQueryFormStyler-Modern`, `JQueryLogViewer` and `jQuery.myData`. The gate's ordering
bug was real and is fixed; the lock-out is a second finding, filed as
`docs/TASKS/proposed/rig-apphost-2026-09-22-the-name-check-refuses-four-libraries-before-the-gate-is-asked.md`
(not a one-line fix: `tool_run()` builds the `nodedeps_$pkg` volume name from it, and without a volume
`npm install` would write `node_modules` into the synced tree). The deploy-declaration task's closing
record ("`@foundation` ALLOW") measured `is_project_app` alone and never met the name check either.

**Nothing reported the shadowing - now something does.** `sk-run apps` prints
`shadow=<name> where=<name> note=top-level-directory-with-no-stack-ignored-in-favour-of-libs/<name>`
for any such directory, so the next piece of debris is visible from 109 instead of silent.
