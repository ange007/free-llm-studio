---
id: rig-panel-2026-09-22-the-profile-is-chosen-by-where-the-code-lives-not-by-what-acceptance-runs
project: free-llm
source: measurement
severity: major
depends_on:
  - rig-canvas-2026-09-22-a-roomkey-profile-is-made-for-every-room-and-deleted-for-none
  - rig-apphost-2026-09-22-an-empty-stray-directory-locks-a-library-out-of-serverkit
evidence:
  - "Today's per-task agent-profile policy (commit `8064682` (archive: «fix: a task chooses its own agent profile, and a roomkey profile does…»)) maps `components/*` and `libs/*` to the
    `frontend` profile - `context7` + `websearch`, deliberately **no** `serverkit` - on the reasoning
    that ServerKit manages exactly three applications (`list_apps`: `postgresql`, `vicus`, `kontrl`),
    so eleven of the fourteen projects were being handed a tool server that could never apply to them."
  - "**That premise is wrong, and measuring it is what makes this major rather than minor.** `list_apps`
    reads the ServerKit *panel's* registry - things with a managed stack. The verbs a room actually
    needs (`run_tests`, `run_phpunit`, `run_npm_script`, `run_e2e`, `install_deps`) never touch the
    panel: `serverkit-mcp/server.py::_remote()` ssh's the name straight to `sk-run` on the app host,
    whose own gate is derived from source layout and **explicitly accepts components and libraries** -
    `app-host-scripts/sk-run:52-54`, *\"A component needs no stack: its container is created for the
    call from the toolchain it declares.\"* Running that live gate verbatim on the app host:
    `pie-js` ALLOWED, `JQueryFormStyler-Modern` ALLOWED, `php-foundation` ALLOWED, `dx12-probe`
    ALLOWED, `traefik` denied, `serverkit` denied. So serverkit was withdrawn from `components/*` and
    `libs/*` precisely where it works."
  - "Room `acebee9f` is the first live room under that rule: `tags.agentprofile: frontend`, project
    `libs/@foundation`, task `foundation-assets-13-file-url-in-ssr`, and its `mcp_config` read off the
    conversation itself is `{context7, websearch}` with no serverkit. Its task's acceptance line is:
    *\"no `new URL('@/assets/...', import.meta.url)` left in libs/@foundation; **kontrl and vicus both
    build**; a page that renders the navbar search data reports 0 failed requests and 0 console
    errors\"*."
  - "So the work lives in a library and the acceptance is measured on the two ServerKit apps. The room
    has no way to run it, and knows: its own reasoning, captured in six consecutive ActionEvents
    between 17:30 and 17:44, reads *\"There is no serverkit_run_tests, run_npm_script, run_e2e
    tool\"*, *\"So I cannot run `run_npm_script` or `run_e2e`. The previous room seems to have had them
    (the log shows those). This room does not.\"*, and *\"So I cannot run the acceptance measurement
    (builds and e2e) directly.\"* It then spent several further steps hunting for a CLI wrapper that
    does not exist."
acceptance: "a task whose acceptance names a ServerKit app is dispatched with serverkit in its toolset
  regardless of which directory the task file lives in - shown by reading `mcp_config` off a live room
  created for such a task, not off the dispatcher's code - and a task whose acceptance names no app
  still gets the leaner profile, so the saving the frontend profile was introduced for is kept."
generated_by: measurement
proposed_on: 2026-09-22
---

# The profile is chosen by where the code lives, not by what acceptance runs

The per-project profile rule that landed today is right about the thing it measured: ServerKit manages
three apps, and handing its schema to the other eleven projects every step was pure waste. The axis it
chose to cut on is the problem.

**Where a task's code lives and where its acceptance is measured are different questions, and for shared
libraries they have different answers.** That is not an edge case here - it is what `libs/*` and
`components/*` are *for*. A change to `libs/@foundation` is worth making precisely because `kontrl` and
`vicus` consume it, so its acceptance is almost always "the consumers still build". The rule routes
exactly those tasks to the one profile that cannot build a consumer.

The first room under the new rule hit it within fifteen minutes, and the transcript is unambiguous: it
knew what the acceptance wanted, knew it lacked the tools, and burned steps looking for a way around.

## And the premise was wrong twice over

The rule was built on `list_apps` returning three names. That is the ServerKit **panel's** registry -
what has a managed stack. It is not what the test and build verbs consult. Those go through
`_remote()` to `sk-run`, and `sk-run` decides by source layout, with components and libraries written
into the rule as a first-class case that needs no stack at all. Measured live: `pie-js`,
`JQueryFormStyler-Modern` and `php-foundation` are all ALLOWED; `traefik` and `serverkit` are denied,
as intended.

So the eleven projects were not being handed a tool server that could never apply to them. Most of them
could use it. The saving was real only for the handful with nothing to build.

## The correction

Two parts, and the second matters more than the first:

1. The dispatcher already reads the task's front matter - `severity`, `source`, `project`. The
   `acceptance:` line sits beside them, and "does acceptance name something that has to be run" is a
   better question than "which directory is this".
2. **`frontend` should not be `serverkit`-less.** The four profiles currently force a choice between
   "can look things up" (context7) and "can run the tests" (serverkit), and a shared-library task
   legitimately wants both - it is changing a library *because* consumers build on it. The cheapest
   honest fix may be to give `frontend` all three rather than to route around a profile that is missing
   one.

Note that `libs/@foundation` is blocked a second time, independently, by
`rig-apphost-2026-09-22-an-empty-stray-directory-locks-a-library-out-of-serverkit` - so fixing the
profile alone would not have let room `acebee9f` run its acceptance either.

## Closed 2026-10-13 (triage): obsolete

Reason: profile_for: task file `tools:`, project shape, `served`, `.rig/deploy` (dispatch.py:127-168); libs get worker-lib
