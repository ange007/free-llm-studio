---
id: rig-apphost-2026-09-23-the-merge-request-carries-no-preview-link
project: free-llm
source: measurement
severity: major
status: done
closed: 2026-09-23
depends_on: []
evidence:
  - "sk-run gained `preview <project> <worktree-id> [--for=Nm]` and the MCP tool
    `serve_for(<project>, ref=<worktree-id>, minutes=N)` on 2026-09-23
    (rig/.a-project-ships-its-own-demo-skrun.py, -mcp.py). Measured: `serve_for(\"pie-js\",
    ref=\"0c6429f5\", minutes=5)` through the serverkit-mcp container answered exit 0 with
    `URL: http://pie-js-pv-0c6429f5.now`, `URL: http://192.168.1.247:8403`, `URL:
    http://pie-js-pv-0c6429f5.local` and an `EXPIRES:` line; a 2-minute preview of room e84755d6 was
    swept by `expire` at 17:52:08, stack, route, avahi unit and image all gone."
  - "Nothing at the end of a room calls it. The bridge's end-of-room commit/review/merge-request path
    (devtools-stacks/oh-telegram/bridge.py, goal-watch.py) was being fixed by another agent at the same
    time and was deliberately not edited."
---

# The merge request a room produces carries no preview link

## What to do

When the bridge prepares a room's merge request (after its commit and review), and the project has a
demo (`sk-run apps` line `demo=compose` or `demo=legacy-*`), call
`serve_for(<project>, ref=<the room's worktree id>, minutes=120)` and put the first `URL:` line and
the `EXPIRES:` line into the merge request / the owner's notification. A refusal (`DENIED:` or
`REFUSED:` - e.g. the tree's compose.demo.yaml reaches outside the project) goes into the request
verbatim instead: it is a finding about the branch.

Worktree ids are the canvas's own directory names under /opt/data/cloud/mega/Domains/.worktrees/; a
unique prefix of 8 characters is accepted. The stack is named `<leaf9>-pv-<id8>`; a second call for the
same room is refused with "stack already exists" until the first one expires or `remove_app` is called.

## Acceptance

- A room that ends on a pie-js branch produces a merge request whose text contains a
  `http://pie-js-pv-<id8>.local` URL that answers 200 at the moment the request is created.
- A project without a demo produces a merge request with no preview line and no error.
- After the TTL `sk-run apps` lists no `-pv-` stack for that room.

## Closed 2026-09-23 - `rig/.a-room-ends-with-a-card-the-owner-can-open.py` (+ `-exit.py`, `-keep.py`)

Both cards a room ends with (the review verdict and the merge question) now go through `send_card`,
which records the message and decides the preview; the bridge's events loop (`drive_cards`) builds it
with `serve_for(<leaf>, ref=<tree id>, minutes=240)`, edits the card's preview line and replies under the
card. Lifetime 240 min (sk-run's ceiling) with no renewal timer - the reasons are in the patch's comment
and in docs/demo-compose.md "The card a room ends with"; an expired preview of an open card is offered
again by a `підняти прев'ю` button under it.

Measured on LXC 109 / VM 105:

- pie-js, room 0c6429f5 (card re-sent 20:42, message 13617): built as `pie-js-pv-0c6429f5` in 16 s, the
  card's last line became `Прев'ю гілки (до 00:43 UTC): http://pie-js-pv-0c6429f5.local ·
  http://192.168.1.247:8403`, the bridge's probe of the port URL answered 200, and
  `http://pie-js-pv-0c6429f5.local/` answered 200 from the owner's Windows machine (mDNS).
- pie-js, room 902c23b8 (message 13616): the build failed, and the card and the note under it carry the
  first error lines: `../element/src/pie-editor/overlays.ts(75,9): error TS2304: Cannot find name
  'DrawMode'.`, `(107,9)` the same, `(178,24) Cannot find name 'freehandSegments'`, `pie-editor.ts(2483,21)
  error TS2339: Property 'pathPreview' does not exist`. sk-run reported that failure as `---EXIT:0---`
  (`remove_stack` overwrote `rc`); fixed in sk-run by `-exit.py`.
- vicus, room decbf9ea (message 13615): no preview line and no error.
- pilot room f148b92e (components/poster-gen, dispatched through the panel as `pilot-card`, legacy
  `.freellm/deploy`): `poster-ge-pv-f148b92e` up in 6 s, probe 200, served `<title>poster-gen demo
  (pilot-card)</title>` from the room's branch; the second card for the same head reused it; answering the
  card (park) removed the stack, its route and its avahi unit (`drive_cards` -> `remove_app`, 21:34:25) and
  the card's line became `Прев'ю прибрано: картку вирішено.`

Not proven here: the 240-minute expiry of a card's preview and the `підняти прев'ю` button (no card has
been open that long yet). The expiry sweep itself is the one measured in the evidence above (e84755d6).
