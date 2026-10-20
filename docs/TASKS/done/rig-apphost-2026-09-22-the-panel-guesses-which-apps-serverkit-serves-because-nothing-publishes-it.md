---
id: rig-apphost-2026-09-22-the-panel-guesses-which-apps-serverkit-serves-because-nothing-publishes-it
project: free-llm
source: analysis
severity: moderate
depends_on:
  - rig-apphost-2026-09-22-a-project-should-declare-that-it-wants-to-be-deployed
evidence:
  - "`review-server` still carries `SERVERKIT_APPS = tuple(... os.environ.get(\"PANEL_SERVERKIT_APPS\")
    or \"kontrl,vicus\" ...)` with a comment instructing a human to re-measure it by hand over the MCP
    and set the env var when it changes. It is the central list the declaration work argued against,
    kept as the fallback for projects that carry no `.rig/deploy`."
  - "It is kept for a real reason: the panel runs on 109 and the answer lives on 247. `is_project_app`
    decides from `$PROJECTS/<name>` plus `$STACKS/<name>`, and `/opt/stacks` is **not** visible from
    109 - `project-shapes` reads `/mnt/mega` and can derive everything about a project's source but
    nothing about whether a stack exists for it. So the panel cannot compute the answer and guesses it."
  - "`sk-run` has no verb that answers the question either. Its accepted verbs, read off the live
    script: `mem mem-free tests phpunit migrate-status routes npm install e2e up restart seed migrate
    migrate-test rollback-test status php-version remove-app php-cli logs` (plus `new-app` in a second
    case block). Nothing lists what the gate will accept, even though `is_project_app` and the
    `.sk-managed` marker already compute exactly that on every single call."
acceptance: "`SERVERKIT_APPS` is deleted from `review-server`, not merely overridden, and the panel's
  profile choice for a project with no `.rig/deploy` is shown to follow the app host's own answer -
  proven by adding a stack on the app host and seeing a room for that project get serverkit on the next
  dispatch without any file on 109 being edited, and by removing it and seeing the profile go back."
generated_by: analysis
proposed_on: 2026-09-22
---

# The panel guesses which apps ServerKit serves, because nothing publishes it

The declaration work closed the important half: a project that carries `.rig/deploy` asks for ServerKit
itself and gets it. What it left is the fallback for everything that carries no declaration, and that
fallback is still `"kontrl,vicus"` written into `review-server` with a comment telling a person to
re-measure it by hand.

That is not laziness in the previous change - the panel genuinely cannot compute the answer. The rule
lives in `is_project_app` on the app host and depends on `/opt/stacks`, which 109 cannot see. The panel
is guessing because nobody is publishing.

## The fix, in the shape the rig already uses

**Let the host that knows, say so.** Add a read-only verb to `sk-run` - `apps`, or `which` - that prints
what its own gate accepts: every name `is_project_app` allows, plus every `$STACKS/<name>/.sk-managed`.
It is a handful of lines because both answers are already computed on every call; nothing new is
decided, it is only spoken aloud.

Then `project-shapes`, which already runs on 109 at every dispatch and already writes the file the panel
and the bridge both read, calls it and folds the answer into the same file. `SERVERKIT_APPS` is deleted
rather than maintained, and "derived, not listed" - which `sk-run`'s own comment already claims as the
principle - finally holds across the host boundary too.

Failure shape, which matters more than the happy path: if the app host cannot be reached, the published
answer must go **stale, not empty**. An empty list would silently take serverkit away from every project
at once. Keep the previous answer and say how old it is.

## What this does not need to solve

The owner's question when this was raised: does a declaration file make sense for *demo or temporary*
servers - "just run php/js to check something"? It does not, and it does not need to, because that case
is already solved by a different mechanism and has been all along. `tool_run()` (`sk-run:151`, *"One
container for one call"*) builds a throwaway container from `.rig/toolchain` with **no stack, no
declaration and no registration** - that is what `tests`, `npm`, `php-cli` and `e2e` run inside, for any
project the gate accepts. Declarations are for the persistent case only.

The genuine gap is neither of those two, and is worth a file of its own rather than being smuggled in
here: **"serve this for twenty minutes so a browser can look at it."** Today that means `new-app`
followed by `remove-app` - a permanent-shaped pair used temporarily, with nothing that reaps it if the
second call never comes.

---

# Done, 2026-09-22

Installed by three idempotent patch scripts, each re-run as "already installed, nothing to do":
`rig/serverkit-says-which-apps-it-serves-{skrun,shapes,panel}.py`.

## As built

* **`sk-run apps`** (192.168.1.247), no arguments, read-only. For every directory under `$PROJECTS`,
  `components/`, `libs/` and `$STACKS` it asks the three questions a real call asks, in the same order -
  the name check, `is_project_app`, the `.sk-managed` marker - and prints
  `app=<name> kind=application|component|stack source=<path> managed=yes|no expires=<epoch>|-`, plus
  `refused=` and `shadow=` lines. The live answer that evening: applications `kontrl vicus dx12-probe`,
  stack `pie-js-demo` (source `components/pie-js/examples`), ten components, and `refused=` for
  `auctia piaro-online free-llm free-llm-core` (no stack) and for `@foundation JQueryFormStyler-Modern
  JQueryLogViewer jQuery.myData` (the name check).
* **`project-shapes`** (192.168.1.232) asks it over the serverkit MCP's own key and forced command
  (`/opt/stacks/serverkit-mcp/id_sk`, `SK_SSH_HOST` read from that stack's `.env`, never printed) -
  0.4-0.6 s, bounded at 20 s. The answer goes into the same file under `.serverkit`, a key no project can
  take because the generator skips dot-names, with `served` keyed exactly like the shapes
  (`{"kontrl": ["kontrl"], "components/pie-js": ["pie-js-demo"], ...}`). Components are reachable but not
  *served*, so they are not in `served`. The bridge, the panel and `site-watch` all read the file safely
  with the extra key (each looks up project names, or skips entries without a `js` member).
* **`review-server`**: `SERVERKIT_APPS` and `PANEL_SERVERKIT_APPS` are **deleted** -
  `grep -c SERVERKIT_APPS /usr/local/bin/review-server` -> `0`. `serverkit_serves(project)` reads
  `.serverkit`; `agent_profile_for(project, shape, served)` stays pure. The leaf match went with the list,
  so a stray `libs/vicus` can no longer be mistaken for the application.

## The failure shape

Proved on a copy of the published file with `SK_SSH_HOST=192.0.2.1`: `fresh: false`, `error: ... ssh:
connect to host 192.0.2.1 port 22: Connection timed out`, `age_s: 46`, and `served` **kept** exactly as
the last good answer. An answer that names no application at all is treated as a failure too (kontrl and
vicus always stand). Never heard from at all is `served: null` - unknown, which changes no profile.

## The proof - a room's own `mcp_config`, no file on 109 edited between the dispatches

Project `components/vue-image-crop` (no `.rig/deploy`, shape `js`), task `imgcrop-01-crlf-drift`:

| when (UTC) | app host | panel's `why` (actions.log) | room | `tags.agentprofile` | `/agent/mcp_config` |
|---|---|---|---|---|---|
| 20:02:20 | temporary stack `vic-look` serving it | "ServerKit serves it (vic-look, as the app host said 0s ago) - it needs serverkit and the browser both" | `720a2b53` | `default` | `["serverkit"]` |
| 20:16:02 | `vic-look` expired and swept at 20:08 | "no ServerKit application exists for it (as the app host said 0s ago), so serverkit is dead weight ..." | `931ba153` | `frontend` | `["context7", "websearch"]` |

The stack was added and removed on the app host only - by `serve_for` and by the expiry sweep of
`rig-apphost-2026-09-22-nothing-serves-a-project-for-twenty-minutes-and-takes-it-down-again`. A dispatch
at 20:09:29 chose `frontend` the same way, but the panel dropped its room when the gateway timed out
minting its key (`POST /key/generate -> timed out`), hence the retry at 20:16.

All three rooms were stopped and deleted through the panel (keys revoked, `roomkey-*` profiles swept), and
their worktrees and branches in `components/vue-image-crop` removed after checking each branch sat at
`main` with nothing uncommitted. Room `720a2b53` was already in state `error` three seconds after
creation, before it was stopped; the canvas log did not say why.

## One thing this file got wrong

"Proven by adding a stack on the app host and seeing a room for that project get serverkit" is only
observable on a library-tree project. For a top-level project the profile is `default` with or without a
stack - `agent_profile_for` falls through to `PROFILE_FALLBACK` - so the list had exactly one effect:
keeping a `components/`/`libs/` name that matched it off `frontend`.
