---
id: rig-apphost-2026-09-22-a-project-should-declare-that-it-wants-to-be-deployed
project: free-llm
source: analysis
severity: major
depends_on:
  - rig-apphost-2026-09-22-an-empty-stray-directory-locks-a-library-out-of-serverkit
  - rig-panel-2026-09-22-the-profile-is-chosen-by-where-the-code-lives-not-by-what-acceptance-runs
evidence:
  - "Three places answer 'may this project use ServerKit' today, and they disagree. `sk-run`'s
    `is_project_app` derives it from source layout (measured live: `kontrl`, `vicus`, `dx12-probe`,
    `pie-js`, `php-foundation`, `@foundation` all allowed; `traefik`, `serverkit` denied). The bridge
    derives a **tool set** from `project-shapes.json`. The dispatcher, since `8064682` (archive: «fix: a task chooses its own agent profile, and a roomkey profile does…»), derives an
    **agent profile** from the directory the task file sits in. None of the three asks the project."
  - "The declaration mechanism the owner was thinking of already exists and is barely used:
    **`.rig/toolchain`**, read by `sk-run:97-108` - a one-line file naming the container image a
    project's commands run in, validated against an allowlist (`node20|node22|node24|php82|php83`),
    with derivation from `package.json`/`composer.json` as the fallback. Its own comment states the
    principle this task extends: *\"What the project says it needs, or what its files imply. A one-line
    `.rig/toolchain` keeps the choice in the repository, where the code that needs it lives.\"*
    Exactly **one** project on the rig has one: `components/pie-js/.rig/toolchain`, containing
    `node22`."
  - "`project-shapes` already does file-based detection and publishes it where the bridge can read it:
    `php` from `composer.json`, `js` from `package.json`, `e2e` from `playwright.config.*` or
    `tests/e2e`. It has no notion of 'deployable'. **And the published file is stale by six weeks** -
    `/opt/stacks/oh-telegram/data/project-shapes.json` was written **2026-08-10 16:16 UTC** and nothing
    on the rig runs it since: `systemctl list-timers` matches no shape/apply-config/workspace unit. A
    fresh run differs from what the bridge is reading: `components/PosterGen` is published but gone from
    disk, while `auctia`, `piaro-online` and **`libs/@foundation`** exist on disk and are absent from
    the file. So every room on those projects has had its tool set chosen from an empty shape."
  - "The operation that would act on a declaration also already exists: `sk-run new-app <name> <kind>
    <subdir>` (four positional arguments, the only verb that takes four - `sk-run:204-206`), exposed
    through the MCP as `create_app(name, kind, project_dir)`."
acceptance: "a project that carries a `.rig/` deployment declaration is reachable by ServerKit and is
  granted the serverkit tool set, and a project that carries none is not - both read off a live room's
  own `mcp_config` and off `sk-run`'s own gate, not off the code that sets them; the published
  project-shapes file is no more than one dispatch old, shown by its mtime against the dispatch that
  preceded it; and the workspace skill a room is given states how to make a project deployable, in
  enough detail that a room can do it without being told again."
generated_by: analysis
proposed_on: 2026-09-22
---

# A project should declare that it wants to be deployed

The owner asked whether to keep a list of ServerKit projects in the panel, or to detect it from a file
in the project - and said we had added something like that already. We had. This is mostly about
finishing it.

## Which of the two, and why

**The file, not the panel list.** Not a matter of taste - the rig has already made this decision once
and written the reason down. `sk-run` carries an `ALLOWED_APPS` override in `/etc/sk-run.conf` for
exactly the "explicit list" design, and it is deliberately unused; the comment above it says *"Which
stacks the key may touch is derived, not listed ... on any rig, with nothing to configure."* A list in
the panel is a second registry that lives away from the thing it describes, drifts the moment a project
is renamed or added, and has to be maintained per rig. A file in the project travels with the project,
through git, through MEGA, onto any rig that ever checks it out.

And the counter-example is right here in this task: `project-shapes.json` **is** a central list, and it
has been wrong for six weeks without anybody noticing.

## What already exists, so that nothing is reinvented

| piece | where | what it does today |
|---|---|---|
| `.rig/toolchain` | `sk-run:97-108` | one line, names the container image; declaration beats derivation |
| `project-shapes` | its own script on 109 | derives `php`/`js`/`e2e` from files, publishes for the bridge |
| `is_project_app` | `sk-run:43-59` | derives reachability from source layout |
| `new-app` / `create_app` | `sk-run:204`, `server.py:262` | creates the stack |

Four pieces of the same idea, none of them talking to each other.

## The shape of it

**1. `.rig/` becomes the project's declaration directory, which it already half is.** Add one member
beside `toolchain` - `.rig/deploy` - carrying what `new-app` needs and nothing more: the kind
(`php`/`node`/`static`), the subdirectory the app is served from, and the domains it wants. Its
presence *is* the statement "this project is meant to run as an application". Absence keeps today's
behaviour exactly.

**2. `project-shapes` learns to read `.rig/`** and publishes `deploy` as a kind alongside `php`, `js`
and `e2e`. Nothing else changes: the bridge already picks a tool set from the shape, so granting
serverkit becomes a one-line consequence rather than a new mechanism. While in there, `.rig/toolchain`
should feed the shape too, so a project that declares `node24` stops being described by whatever its
`package.json` happens to imply.

**3. `new-app` reads `.rig/deploy` instead of four positional arguments.** Then the file genuinely is
the template the owner described, rather than a second copy of the same facts that can disagree with
the command line. Keep the positional form working for the case with no file yet.

**4. The room is taught, once, in the workspace skill.** "To make a project deployable, write
`.rig/deploy`; here are the fields; then ask for `create_app`." This is the part the owner asked for
explicitly and it is the part most easily forgotten - a declaration nobody knows how to write is the
same as no declaration.

**5. The staleness is fixed, or none of the above works.** A published file six weeks old is worse than
no file, because it answers confidently and wrongly. `project-shapes` must run when the workspace
changes - the natural moment is the same one that already regenerates the project list, and the same
moment the already-filed symbol-index rebuild wants: **room start**. Until it does, every improvement
here is written into a file nobody re-reads.

## What this deliberately does not do

It does not let a project grant itself reach it should not have. `is_project_app` still decides, and
infrastructure (`traefik`, `dnsmasq`, `rclone`, `serverkit`) has no source directory under `$PROJECTS`
and so stays out of reach whatever it declares. A declaration can ask for a stack; it cannot forge one.

---

# Done, 2026-09-22 — and five things this file got wrong

Installed as five idempotent patch scripts, all re-run once and reporting "already installed, nothing
to do": `rig/a-project-declares-that-it-wants-to-be-deployed-{shapes,panel,bridge,skrun,skill}.py`.
md5 parity between every repo copy and its host copy is recorded in the commit.

## The declaration, as built

`.rig/deploy`, one `key: value` per line, `#` comments, parsed and never sourced:

```
kind: php        # php or static — those two
serve: demo      # optional, relative to the project root
name: <stack>    # optional, default the project's own directory leaf
```

The fields were read off `new-app`'s real argument handling (`sk-run:218-240`), not chosen:

* **`kind` is `php|static`.** This file proposed `php`/`node`/`static`. There is no `node` kind:
  `sk-run:239` is literally `case "$kind" in php|static) : ;; *) deny "kind must be php or static"`.
  A node project is served as `static` from its build output.
* **There is no `domains` field, and cannot be one.** `new-app` takes no domain argument. It derives
  `Host("<name>.$DEV_DOMAIN")` for traefik and publishes `${name%-demo}.$DEMO_DOMAIN` over mDNS, both
  from the name, with the two suffixes coming from `/etc/rig.conf` because they are per-installation
  facts. A `domains:` field would be a second place for the same string to be wrong in.
* **`name` is load-bearing, not cosmetic.** `sk-run:225` refuses a name `is_project_app` already
  answers for, so a component's stack can never be called after the component. That is why the demo
  already standing on the app host is `/opt/stacks/pie-js-demo`.

## What this file got wrong

1. **`create_app` cannot take a subdirectory.** This file says `new-app <name> <kind> <subdir>` is
   "exposed through the MCP as `create_app(name, kind, project_dir)`". `create_app` accepts
   `project_dir` and then drops it: `server.py:266` is `return _remote("new-app", name, kind)`. The
   tool that passes a subdirectory is `create_demo`. Unchanged by this task, and already recorded in
   `rig/.serverkit-demo.py`'s own docstring.
2. **The bridge is not the only reader, and since `8064682` (archive: «fix: a task chooses its own agent profile, and a roomkey profile does…») it is not the one that matters.** This
   file's step 2 assumes granting serverkit is "a one-line consequence" because the bridge picks a
   tool set from the shape. True for Telegram rooms. A *dispatched* room gets its MCP set from
   `agent_profile_for()` in `review-server` — two hard-coded tuples, `SERVERKIT_APPS` and
   `LIBRARY_TREES`, i.e. exactly the central list this task argues against, added hours earlier the
   same day. Without patching that too, the acceptance could not have been met on any panel room.
3. **Reachability has two keys, not one.** `is_project_app` is one; `[ -f "$STACKS/$app/.sk-managed" ]`
   is the other. A stack `new-app` creates is reachable through the marker file, never through
   `is_project_app` — `pie-js-demo` measures `is_project_app DENY, .sk-managed yes, verdict ALLOW`.
   The principle this file states still holds exactly; the mechanism is the marker.
4. **`project-shapes` had no repository copy at all.** This file lists it among "what already exists,
   so that nothing is reinvented", with a host and a line number. It existed only at
   `/usr/local/bin/project-shapes` on 192.168.1.232 — the same shape as the already-filed
   `goal-watch.py had no repo mirror` finding. It is now mirrored at
   `devtools-stacks/host-scripts/project-shapes`, and the workspace-skill template beside it.
5. **The staleness was worse than "six weeks old".** Eight projects on disk were absent from the
   published file, not three: `auctia`, `piaro-online`, `libs/@foundation`, `dx12-probe`, `free-llm`,
   `free-llm-core`, `components/bludit-posters`, `components/html-visual-editor`. The last five are
   still absent after the fix and correctly so — they carry no `composer.json`, `package.json`, e2e
   marker, `.rig/toolchain` or `.rig/deploy`, so there is nothing to say about them. They therefore
   still land on `pick_profile`'s empty-shape answer, `full`. That is a separate finding, not this one.

## The staleness: where it now runs

Two callers, because the two moments answer different halves.

* `oh-apply-config` step **4b1a**, one line after the workspace skill — which is what the generator's
  own docstring already asked for and nobody had wired. This also puts it behind `oh-skills-sync.path`,
  so a template edit refreshes the shape too.
* `review-server`'s `dispatch_task`, immediately before it asks the canvas for a room. Bounded at 45 s
  (the projects mount is NFS and a wedged one has taken this hypervisor down twice), never fatal, and
  logged either way. This is **the same hook** the filed symbol-index task wants for "build the index
  when a room with a task starts": `dispatch_task` is the only place on that host which knows a room is
  about to exist, so `code-index` belongs beside this call rather than in a second mechanism.

## The proof

* **A live room's own `mcp_config`, same project, same task, 3.5 minutes apart.**
  `components/poster-gen` at 18:31:51 UTC, undeclared: *"agent profile chosen → frontend —
  no ServerKit application exists for it"*. Declaration written. At 18:35:20 UTC: *"agent profile
  chosen → default — it carries a `.rig/deploy` declaration, so it asked for serverkit itself —
  shape deploy,php"*, and room `1799f794` read back off the canvas carries
  `mcp_config: ['serverkit']`, tag `agentprofile: default`. The undeclared control is the live room
  `acebee9f` on `libs/@foundation`: `mcp_config: ['context7', 'websearch']`. The test room was
  stopped, deleted and its gateway key revoked immediately after.
* **`sk-run`'s own gate, run verbatim** on 192.168.1.247 by sourcing the installed function:
  `kontrl`, `vicus`, `dx12-probe`, `@foundation`, `php-foundation`, `pie-js`, `poster-gen` ALLOW;
  `traefik`, `serverkit`, `dnsmasq`, `rclone` DENY. Unchanged before and after.
* **`new-app` with one argument.** `SSH_ORIGINAL_COMMAND="new-app poster-gen-demo"` produced a stack
  whose compose file carries `image: rig-php-demo:8.3` + `php -S` (from `kind: php`) and mounts
  `components/poster-gen/demo:/app` (from `serve: demo`) — neither given on the command line.
  `remove-app poster-gen-demo` took it down again; `/opt/stacks` is back to its ten original entries
  and no `avahi-publish-poster-gen-demo` unit remains.
* **Freshness.** The published file's mtime is `18:35:20 UTC`, the same second as the dispatch that
  read it. Before this it was `2026-08-10 16:16:04 UTC` — 43 days.
* **The skill a room is given** carries the new section in
  `/root/.openhands-canvas/skills/01-workspace.md`, in the canvas container at
  `/home/openhands/.openhands/skills/01-workspace.md`, and in the stored snapshot
  (`/root/.openhands-canvas/settings.json`) that GUI conversations read.

## Two real declarations were written, both describing things that already exist

`components/pie-js/.rig/deploy` (static, `serve: examples`, `name: pie-js-demo`) describes
`/opt/stacks/pie-js-demo`, which has stood on the app host for weeks. `components/poster-gen/.rig/deploy`
(php, `serve: demo`, `name: poster-gen-demo`) describes the demo `sk-run`'s own `rig-php-demo:8.3`
comment records having served. Both are in MEGA-synced repositories of their own and are left for a room
in those projects to commit.

**The dependency did not block.** `rig-apphost-2026-09-22-an-empty-stray-directory-locks-a-library-out-
of-serverkit` is still open and was not needed: its branch ordering makes a top-level directory with no
stack refuse, which is precisely what lets `new-app` create the first stack for one.
