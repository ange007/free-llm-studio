# A project's demo: `compose.demo.yaml`

How a project is built and served on the app host (sk-run, VM 105). One mechanism, one file, in the
project's own root.

## The file

`compose.demo.yaml` is plain, portable docker compose. It must run anywhere with

    docker compose -f compose.demo.yaml up -d --build

so: an `image:` or a `build:` with a relative context (an inline `dockerfile_inline:` keeps it to one
file), its own ordinary port publish (`"${DEMO_PORT:-8080}:80"`), no Traefik labels, no external
networks, no absolute host paths, nothing named after this rig, no secrets (write `${NAME}`). The build
runs inside the image on every bring-up, so the demo is always the code in the tree and nothing is ever
written into the MEGA-synced project. Example: `components/pie-js/compose.demo.yaml`.

`sk-run init-demo <project> [--in=<key>]` (MCP `init_demo`) writes a **draft** from package.json /
composer.json (engines.node or require.php -> image, lockfile -> install, scripts.demo/build -> build,
scripts.preview/start/serve or a static directory -> serve). It never overwrites a file. Review it,
commit it.

## What the host does with it

`new-app <project>-demo` (MCP `create_app("<project>-demo")`, `serve_for("<project>-demo", minutes=N)`)
and `preview` never edit or copy the project's file. `/usr/local/lib/sk-demo.py` checks it, then writes
the rig's half beside the stack:

    /opt/stacks/<stack>/docker-compose.yml       include: [<project>/compose.demo.yaml, freellm.override.yaml]
                                                 project_directory: <project or room tree>, env_file: .env
    /opt/stacks/<stack>/freellm.override.yaml    our port (!override), Traefik labels, the proxy network,
                                                 restart "no", mem_limit 1g, every bind mount read-only
    /opt/stacks/<stack>/.env                     `${NAME}`s whose name sounds secret get a generated value

**Refused** (whole file, with the reason): a host path outside the project (binds, build context,
Dockerfile, env_file, secrets/configs files), external/named/driver-backed volumes, `include`/`extends`,
secret-looking literals (environment, build args, inline Dockerfile ENV/ARG), `privileged`, `cap_add`,
`devices`, host namespaces (`network_mode`/`pid`/`ipc`/`uts`/`cgroup: host`), `security_opt`,
`volumes_from`, `userns_mode`, `sysctls`, `cgroup_parent`, `runtime`.
**Warned and overridden**: Traefik labels, external networks, `container_name`, absolute paths, rig names.

`up <stack>` renders again and runs `up -d --build`: a changed tree is rebuilt; a failed build (or a
file that no longer passes) leaves the containers of the last good build serving. `remove-app` and the
`expire` sweep run `down --rmi local -v`.

## Previewing a room's branch

`sk-run preview <project> <worktree-id> [--for=Nm]` (MCP `serve_for("<project>", ref="<id>")`) serves
`.worktrees/<id>/<project leaf>` with the tree's own `compose.demo.yaml`, or the project's when the tree
has none, as stack `<leaf>-pv-<id8>`, for 60 minutes by default. A project with only a legacy
declaration is previewed the legacy way (its `serve:` directory of the tree, unbuilt).

## The card a room ends with

The verdict card and the merge card (`bridge.py` `send_card`) are recorded in
`data/run-snapshots/cards/<cid>.json` on LXC 109: message id, chat, topic, text, keyboard, head. Later
notes reply under the card by that id (`card_note`), and the card's last line is edited in place
(`card_refresh`). Its own file, not the goal record: goal-watch writes the goal record back from a copy it
read before the card went out.

What the card carries now: the merge target (`Ціль злиття`), the bridge's own run (`Прогін (міряв місток)`,
or `не виміряно - <why>`), the gate's answer (`Ворота злиття`), and - when the project has a demo
(compose.demo.yaml in the tree or the project, or a legacy `.freellm/deploy`) and the room has a tree - a
preview line. The bridge's events loop (`drive_cards`, one build at a time) then calls
`serve_for(<leaf>, ref=<tree id>, minutes=240)`, probes the published-port URL, edits the line to the
`.local` and port URLs with the expiry, and replies under the card with the same. A failed build goes onto
the card with its first error lines (it is a finding about the branch); a refusal goes there verbatim. A
`git merge-tree` note says whether the branch lands cleanly on its target.

Lifetime: 240 minutes, sk-run's ceiling, and no renewal timer - each preview is an image and a 1 GB
container on the host that serves the live sites, and a card can wait for days. It is rebuilt when a card
goes out for a new head, removed when the card is answered (fix / task / minors / park) or the branch is
merged or gone, and brought back by the `підняти прев'ю` button in the note posted under an open card when
it expires. `resend_card(cid)` re-renders a room's current card from its record.

A component or library room (`components/*`, `libs/*`) is measured by the gate with its own `npm test` in
the room's tree (`run_npm_script` -> sk-run `npm <leaf> test --in=<key>`, tool_run). The exit code decides
once the runner printed its summary; no summary, a refusal, or no tree of its own is "not measured", with
the reason on the card. Patch scripts: `rig/.a-room-ends-with-a-card-the-owner-can-open.py`, `-exit.py`.

**The panel is where the card lives; Telegram mirrors it.** The card record is written whether or not a
chat exists, and carries `facts` (branch, merge target, run, gate and why, verdict, findings, review note,
diff signs), `actions`, `merge_check`, `outcome` / `outcomes`, `teardown` and every note in full with
`sent` true or false. The review page (`/?cid=`) draws it above the comments, from `GET /api/card`, with a
button per action; `POST /api/decide` takes every card action (merge, park, overrule, fix, task, minors,
reviewer, preview). Both the panel's buttons and the Telegram buttons run `card_act()` in the bridge; its
outcome goes into the record, into `reviews/<cid>.decision.result` (the page waits for it) and into a note.
A merge is recorded as done only when `git_finish_branch()` says it merged; a refusal names what is in the
way (a dirty main tree: "основна тека <p> має незакомічені зміни: <files>") and leaves the decision
retryable. The bridge never stashes, commits or cleans a main tree.

Telegram is optional: no `TG_BOT_TOKEN`, `TELEGRAM_OFF=1`, or the flag file
`/opt/stacks/studio-bridge/data/telegram.off` (to switch it off on a live rig) make every Telegram call a
no-op, and the events loop - the panel's decisions, reviewer verdicts, cards, previews - runs anyway.

A merged room's tree is torn down for real: the canvas-side `git worktree remove` refuses a room tree's
relative pointer, so the admin entry naming exactly that checkout is dropped, then the branch, then the
files uid 10001 may delete; what is left (root's test output) goes through sk-run `tree-rm <leaf>
--in=<tree id>` (MCP `remove_room_tree`) as root on the app host, which refuses a still-registered tree. A
tree that survives is said under the card and kept in the record's `teardown`. Patch scripts:
`rig/.a-panel-merge-says-what-happened.py`, `.a-merged-room-tree-is-removed.py` (+ `-dereg.py`),
`.a-no-verdict-review-sends-no-card.py`, `.the-panel-is-where-a-card-lives.py`.

## The branch a room is cut from and merged into

A room's tree (bridge and panel dispatch, `sk-worktree add`) starts on the project's **working branch**,
and the merge card merges back into it. The rule, the same in `bridge.py` `base_branch_cmd`,
`review-server` `base_branch` and `sk-worktree add`:

1. the first line of `.freellm/branch` in the project's tree, when it names a local branch - the
   per-project override (for example `future` for `components/pie-js`);
2. else the branch the project's canonical tree has checked out, unless it is a room's own
   (`task/*`, `openhands/*`, `review/*`);
3. else `master`, else `main`.

Measured 2026-09-23: this gives `future` for pie-js and leaves every other project where it was
(kontrl, vicus, poster-gen `master`; libs/@foundation, free-llm `main`). Patch script:
`rig/.a-room-is-cut-from-the-working-branch.py`.

## Legacy

`.freellm/deploy` (`kind: php|static`, `serve:`, `name:`) and `.freellm/toolchain` still work, and
`.rig/` is read after `.freellm/` as a deprecated fallback. A legacy demo serves the tree as it stands,
with no build. `sk-run apps` names each project's mechanism (`demo=compose`, `demo=legacy-.freellm/deploy`,
`demo=legacy-.rig/deploy`) and prints a `deprecated=` line for every project still carrying `.rig/`.
kontrl and vicus keep their hand-made stacks.

Patch scripts: `rig/.a-project-ships-its-own-demo-{skrun,shapes,mcp,skill}.py`.

## The demo follows its base branch

A `<project>-demo` stack built from the project's own tree is rebuilt when that tree's HEAD differs from `.sk-built-head` in the stack dir (written after every successful build). `sk-run follow-demos` checks every such stack (timer `sk-follow-demos.timer`, every 3 min, and the rig after a merge); `sk-run rebuild-demo <stack> [force]` does one. At most one build per stack per `DEMO_FOLLOW_MIN` (10) minutes, a build that failed is not retried for the same head, the build runs under heavy_guard and the old container serves until the new image is built. Previews (`-pv-`, with a lifetime), room trees and app stacks (kontrl, vicus) are never followed.
