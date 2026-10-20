---
id: rig-apphost-2026-09-22-nothing-serves-a-project-for-twenty-minutes-and-takes-it-down-again
project: free-llm
source: analysis
severity: minor
evidence:
  - "Three ways to run a project's code exist on the app host, and they cover two of the three cases a
    room actually has. **Run a command once** - `tool_run()` (`sk-run:151`, *\"One container for one
    call\"*) builds a container from `.rig/toolchain`, mounts the source, runs `tests`/`npm`/`php-cli`/
    `e2e`, and is gone. No stack, no declaration, no registration. **Run an application permanently** -
    `new-app <name> <kind> <subdir>` creates a stack under `/opt/stacks`, marks it `.sk-managed`, gets a
    Traefik route at `<name>.$DEV_DOMAIN`, and stays until `remove-app`."
  - "There is nothing between them. A room that needs a page **served** so a browser can look at it -
    which is exactly what a `browser_tool_set` room is for, and what acceptance clauses like *\"a page
    that renders the navbar search data reports 0 failed requests and 0 console errors\"* require - has
    only the permanent pair. `new-app` then `remove-app`, with nothing reaping the stack if the second
    call never happens: the room runs out of steps, is interrupted, or simply forgets."
  - "The evidence that this is not hypothetical is `/opt/stacks` itself: `pie-js-demo` exists as a
    managed stack for a component whose own name the gate refuses, created for exactly this purpose and
    now permanent. And the worktree gc has already been bitten by the same shape once -
    `rig-host-2026-09-22-the-worktree-gc-cannot-see-that-a-trees-task-is-already-done`."
acceptance: "a room can ask for its project to be served, get a URL, and have that stack disappear on
  its own within a stated lifetime without anyone calling `remove-app` - shown by asking for one,
  reading the page over HTTP, and then showing `/opt/stacks` back to its previous contents after the
  lifetime expires, with no leftover Traefik route and no leftover avahi publication."
generated_by: analysis
proposed_on: 2026-09-22
---

# Nothing serves a project for twenty minutes and takes it down again

Raised by the owner while deciding how ServerKit should know which projects it serves: *"для demo або
тимчасових серверів це явно не підходить, коли треба php/js запустити для тесту/перевірки"*.

Right, and the shape of the gap is narrower than it first looks. Two of the three cases are already
covered well:

| what a room needs | what it uses today | fine? |
|---|---|---|
| run a command once | `tool_run()` - one container per call, from `.rig/toolchain` | yes, and needs no declaration |
| run an application permanently | `new-app` + a `.rig/deploy` declaration | yes, since today |
| **serve it for a few minutes and look at it** | `new-app` … and hope somebody calls `remove-app` | **no** |

The third is the one a browser-carrying room hits, because a page that is never served cannot be
measured, and several task acceptance clauses on this rig are written in terms of what a page reports.

## What it should probably look like

A lifetime, not a promise. `new-app --for 20m`, or a separate `serve` verb, that writes the expiry
beside the stack the way `.sk-managed` is already written beside it, and a sweep - the rig already runs
several - that takes down anything past its expiry. The room does not have to remember, and a room that
dies mid-step costs a stack that removes itself rather than one that survives until somebody notices
`/opt/stacks` has grown.

Worth deciding at the same time: whether a temporary serve should be reachable from outside the app host
at all, or only from the canvas container that asked for it. A demo that only the asking room can see is
a smaller thing to get wrong.

---

# Done, 2026-09-22

Installed by `rig/serverkit-serves-a-project-for-a-while-skrun.py` (sk-run and the timer, on
192.168.1.247) and `rig/serverkit-serves-a-project-for-a-while-mcp.py` (the serverkit MCP on
192.168.1.232, image rebuilt). Both re-run as "already installed, nothing to do".

## As built

* **`new-app ... --for=<N>m`** (`<N>h`, or bare minutes; 1-240), pulled out of the command line the way
  `--in=<key>` already is, refused on any other verb. The expiry is written as `$STACKS/<name>/.sk-expires`
  (epoch seconds) right after `.sk-managed` and **before** `docker compose up`, so a call killed half-way
  still leaves a stack that removes itself. The answer carries an `EXPIRES:` line.
* **`remove_stack()`** - `remove-app`'s body moved into one function: compose down, the Traefik route,
  the avahi unit, the directory. The sweep calls the same function, so the two cannot disagree on what
  "removed" means.
* **`expire`**, the sweep, as a verb: only a stack carrying *both* `.sk-managed` and `.sk-expires` is ever
  touched; an empty or garbled expiry counts as passed (an unclean stop of this VM empties files). One
  sweep at a time (`flock -n`). **`sk-serve-expire.timer`** runs it every minute and two minutes after
  boot (mirrored at `devtools-stacks/app-host-scripts/sk-serve-expire.{service,timer}`).
* **`serve_for(name, subdir, minutes=20, kind="static")`** in the serverkit MCP - a new tool rather than a
  new parameter on `create_demo`, so rooms holding the old schema are unaffected. `_remote()` gained
  `lifetime`, turned into `--for=<N>m` from an int, never from caller text.

**Reachable from where** (the question left open above): the same three addresses a demo gets. The
browser a room drives runs in the canvas on 109, not on the app host, so "only the asking container" is
not something the app host can express.

## The proof - through the room's own path, the serverkit MCP on 109

`/opt/stacks` before, 20:02:00 UTC: `. .. .images dnsmasq dx12-probe kontrl lampac pie-js-demo
proxmox-mcp-http rclone serverkit traefik vicus`; 23 Traefik routers, none `vic_look_*`; avahi units
`dx12-probe kontrl pie-js-demo serverkit vicus`.

1. `tools/call serve_for {"name": "vic-look", "subdir": "components/vue-image-crop", "minutes": 6}` ->
   command `new-app vic-look static components/vue-image-crop --for=6m`, exit 0, `URL:
   http://192.168.1.247:8400`, `EXPIRES: 2026-09-22T20:08:10Z`. `/opt/stacks/vic-look` held
   `.sk-expires .sk-managed .sk-port docker-compose.yml`; router `vic_look_now` and
   `avahi-publish-vic-look.service` present.
2. **Read over HTTP**: `GET http://192.168.1.247:8400/README.md` -> `200 2290B`, body `# vue-image-crop ...`.
3. Nobody called `remove-app`. The timer's journal: `expire: vic-look expired at 2026-09-22T20:08:10Z,
   removing` -> container stopped and removed -> `route removed: vic-look.demo.local and vic-look.now` ->
   `mdns name withdrawn` -> `swept: 1`.
4. **After**, 20:09:16 UTC: `/opt/stacks` exactly the list above; the 23 routers exactly as before; the
   avahi units exactly as before; 0 containers named `vic-look`; the old port answers nothing.

## Found on the way, filed rather than fixed

**The Traefik names of `new-app` stacks do not answer.** `vic-look.now` returned 404 through Traefik
while its router was in the file - and so do the long-standing `pie-js-demo.now` and `dx12-probe.now`
(http timeout / https 404), while hand-written `kontrl.now` answers 200. The published port is what
works. Filed as
`docs/TASKS/proposed/rig-apphost-2026-09-22-a-demo-stack-answers-on-its-port-and-not-through-traefik.md`.
