---
id: rig-panel-70-the-room-half-of-the-panel-is-gated-not-assumed
project: free-llm
source: decision
severity: major
depends_on:
  - rig-split-69-three-repos-not-two-and-a-staged-panel-boundary
evidence:
  - "Measured 2026-09-14: `review-server` is 7504 lines serving 25 routes. They divide cleanly by
    audience - roughly eight are gateway-facing (`/providers`, `/settings`, `/api/dash/provider`,
    `-key`, `/api/dash/rigconf`, `/api/dash/settings`, `/api/dash/routes`, and the provider/model/queue
    producers behind the `/api/dash/` prefix) and roughly thirteen are room-facing (`/api/dash/room`,
    `/api/dash/task`, `/api/tasks`, `/api/files`, `/api/diff`, `/api/dirty`, `/api/viewed`,
    `/api/comment`, `/api/comment/drop`, `/api/comments`, `/api/decide`, `/api/send`, and `/` the review
    page). The routes are not the entanglement."
  - "What is genuinely shared, and shared correctly: one HTML shell (`page_body`), one `panel.js`
    (31 733 bytes), one uk/en dictionary, one `X-Panel-Token` layer, one settings store, one `cached()`
    layer, one `rigconf` reader. Splitting the panel means first building a base both halves use - a
    refactor of a file that is in live production use on this rig, not a move."
  - "This codebase has already measured what happens when one rule gets two renderers: `rig-panel-49`
    (closed 2026-09-13) found the merge gate rendered separately in the overview row and the task-detail
    modal, drifting until one had a working button and the other had no markup at all. The fix was to
    collapse both onto one shared `gateBits()`/`room_gate()`. Splitting the whole panel now repeats that
    failure deliberately, at a much larger scale."
  - "The panel today assumes the canvas exists: `canvas(path)` is a bare wrapper over `fetch()` and a
    grep for any availability check (`canvas_up`, `canvas_ok`, `CANVAS_BASE` guard, …) returns **zero**
    matches across the whole file. `dash_rooms()` degrades ad hoc with a try/except returning
    `{\"error\": …, \"rows\": []}`. So a named notion of 'the integration is present' does not add a
    concept - it names one the file is already relying on by accident."
  - "The delivery mechanism for such a signal to the browser already exists and landed today: the
    `panel-defaults` meta tag (`rig-panel-07`), which `page_body()` writes and `panel.js` reads at first
    paint. One more field costs nothing architecturally."
acceptance: "with no integration configured, the panel serves every gateway-facing page and route exactly
  as it does today and the room-facing routes refuse in a way that names the reason (not a traceback, not
  an empty page), and the dashboard renders no tab whose backing routes are dormant; with the integration
  configured, behaviour is byte-for-byte what it is today - proven by exercising both configurations
  against the running panel, not by reading the diff."
generated_by: decision
---

# One panel, and the half that needs the integration says so

The owner's product shape (`rig-split-69`) is a base - a gateway that installs on a server and a panel
that configures it - plus an optional integration (canvas, Telegram, rooms). Today the panel is entirely
inside the integration half, which inverts the dependency: the base product would ship with no way to
configure itself, while the UI that configures *the gateway* lives in the optional layer.

Three roads were weighed and this one was chosen on the merits, not on cost:

* **Ship the whole panel with the integration.** Cheapest today, worst afterwards - the base keeps no UI,
  and nothing ever forces the two concerns apart.
* **Split the panel into two now.** The right destination, the wrong moment: the API the two halves would
  talk over does not exist yet, so splitting means inventing it under pressure - and the shared shell
  would either be duplicated (the `rig-panel-49` failure, deliberately) or abstracted first, which is the
  real cost being avoided.
* **Gate the room half at runtime.** Chosen.

The argument that decided it: **the gate is the specification of the future API.** Every route behind it
is, by construction, a route that needs the integration - so the gated set *is* the surface a later split
must expose, derived from working code rather than written up front and hoped for. One change does two
jobs: it removes the unwanted dependency now, and it writes the spec for the eventual separation.

## What to build

* One notion - "is the integration present" - decided from configuration, not from a live probe of the
  canvas (a panel that fails because a container is briefly down is not the same thing as a panel
  configured without an integration, and conflating them is how this becomes flaky). Read what
  `review-server` already knows: `CANVAS`, `BRIDGE_STATE`, `rigconf`. Cache it the way the file caches
  other derived state; do not ask on every request.
* Room-facing routes refuse clearly when it is absent - a named status and a sentence a person can act
  on, in both languages, not a 500 and not a silent empty list.
* `/dash` renders only tabs whose routes are live, using the existing `panel-defaults` meta channel to
  tell `panel.js` once at first paint.
* Gateway-facing routes and pages are untouched.

## What this is not

Not a split: no second codebase, no new repository, no module extraction, no API design. Not a
feature-flag system: one coarse gate over one subsystem, with a defined end state - when the split
finally happens, this gate becomes the module boundary rather than surviving as a flag. Resist the pull
to make it configurable per-feature.

## The risk worth naming

Feature gates ossify when they multiply and nobody removes them. The mitigation here is structural rather
than hopeful: there is exactly one gate, it covers one subsystem, and `rig-split-69` records what retires
it. If a second gate starts to seem necessary, that is the signal that the real split is due - not that
another flag is.

## Closed, 2026-09-14

`rig/.the-room-half-of-the-panel-is-gated.py` — one gate over one subsystem, installed to the live
`review-server` on LXC 109 (`/usr/local/bin/review-server`, `/usr/local/share/review-panel/panel.js`)
and to this repo's mirrors (`devtools-stacks/host-scripts/review-server`,
`devtools-stacks/review-panel/panel.js`). Live and mirror verified md5-identical afterwards
(`6d336d78584f100fc30de6aed62e9240` for the server, `a227ec37c1ca9f37aaaa20c19fb11560` for
`panel.js`; the other five static assets unchanged and still matching).

### The split, re-derived from the handler

Twenty-five distinct route paths, exactly as the evidence counted them. Fifteen of them cannot
answer without the canvas:

| route | why it is a room |
|---|---|
| `GET /` | the review page: one room's branch and nothing else |
| `GET /api/tasks` | `tasks()` -> `canvas_rows()` |
| `GET /api/dirty` | the review page's untracked scan, per room |
| `GET /api/files` | `changed_files(task_by_cid(cid))` |
| `GET /api/diff` | the room's branch against its base |
| `GET /api/comments` | one room's comment draft |
| `GET /api/dash/task` | `task_detail()`: the room gate and the room's own claim |
| `POST /api/dash/task` | dispatch: creates a conversation on the canvas |
| `POST /api/dash/room` | run / stop / delete / review, all against the canvas |
| `POST /api/comment`, `/api/comment/drop`, `/api/viewed`, `/api/send`, `/api/decide` | each begins `task_by_cid(cid)`, which is a room |
| `GET /api/dash/rooms` | `dash_rooms()` -> `/api/conversations/search` |
| `GET /api/dash/tasks` | `dash_tasks()`: the files are on disk, but the column that makes the table actionable - which room holds a task, its gate, its claim - is read from the canvas, and dispatch is the only thing the table does |

The first thirteen are the thirteen the task file measured, confirmed line by line. The last two are
inside the `/api/dash/<producer>` prefix, which the census counted once as a whole on the gateway
side; producer by producer, `rooms` and `tasks` are the two that call the canvas and the other nine
(`providers`, `catalogue`, `policy`, `usage`, `groups`, `health`, `demos`, `accounts`, `queues`) do
not. The remaining ten paths are gateway-facing and are untouched: `/providers`, `/settings`,
`/dash`, `/static/*`, `GET /api/dash/{settings,messenger,provider-key,routes}` and the producer
prefix, `POST /api/dash/{provider,messenger,rigconf,settings,demo}`.

`/api/dash/messenger` was left on the gateway side deliberately, against the reading that Telegram is
part of "the integration": what it configures is where `model-watch-notify` sends a *gateway* alert,
and a rig with no rooms still wants to be told its gateway is down.

### How presence is decided

Configuration, never a probe, in `rooms_state()` - cached 300 s through the file's own `cached()`,
the way every other derived reading in it is cached:

    PANEL_ROOMS=off|on   environment, else /etc/rig.conf   decides outright, either way
    CANVAS_URL named     environment, else /etc/rig.conf   present
    BRIDGE_STATE exists                                    present
    otherwise                                              absent

`CANVAS` itself could not be the test: it is `os.environ.get("CANVAS_URL", "http://localhost:8000")`,
so it is never empty and a base install that was never given an integration would read as configured.
What is read is whether anything *named* a canvas. `canvas()` now raises `RoomsAbsent` at once when
the gate is shut, so every existing `except Exception` degradation keeps working and stops paying a
timeout to learn something the configuration already said - measured: `/api/dash/health` answers in
**0.011 s** with the gate shut against **0.043 s** with it open, where before the patch the same
configuration would have sat on a 15-second canvas probe and a 45-second one inside `dash_tasks`.

`panel_defaults()` gained exactly one field, `rooms`, carried on the existing `panel-defaults` meta
(`rig-panel-07`). No second delivery mechanism, no round-trip. An absent field means "on", so a page
served by a server that predates the gate is unchanged.

### The refusal

HTTP **501**, `"status": "integration-absent"`, and the sentence in both languages - 501 and not 503
on purpose: 503 means "ask again shortly", which is exactly the conflation between "a container is
restarting" and "this panel has no integration" that the task file says makes this flaky.

> **en** - This panel is configured without the rooms integration, so it has no rooms, tasks, diffs or
> reviews to answer with. Everything gateway-facing - providers, settings and the dashboard - works
> here exactly as it always does. To switch the rooms half on, name the canvas in /etc/rig.conf as
> CANVAS_URL=http://&lt;host&gt;:8000, or set PANEL_ROOMS=on there if it is named already, then restart
> review-server.

> **uk** - Цю панель налаштовано без інтеграції кімнат, тож їй нема чим відповісти: немає ні кімнат,
> ні задач, ні дифів, ні рев'ю. Усе, що стосується шлюзу - провайдери, налаштування й дашборд -
> працює тут точно так само, як завжди. Щоб увімкнути половину з кімнатами, вкажіть canvas у
> /etc/rig.conf як CANVAS_URL=http://&lt;host&gt;:8000 або, якщо його вже вказано, задайте там
> PANEL_ROOMS=on, і перезапустіть review-server.

Each sentence says three things, to `rig-bridge-60`'s bar that a person can predict the consequence
from the words alone: what is missing, what still works, and the one edit that turns it on. The body
also carries `source`, which quotes what decided it. `GET /` serves the same two sentences as a page
rather than JSON.

### Both configurations, exercised against running panels

Neither is a simulation. The patched file was run twice, side by side, before anything touched live:
**A on :8199** with the live unit's own environment, **B on :8299** under `env -i` with no
`CANVAS_URL`, no `PANEL_ROOMS` and `BRIDGE_STATE` pointed at a path that does not exist.
`/etc/rig.conf` on this host carries neither `CANVAS_URL` nor `PANEL_ROOMS`
(`grep -icE 'canvas_url|panel_rooms' /etc/rig.conf` -> 0), so B's gate is genuinely shut by
configuration rather than by a switch flipped to make a test pass.

**B - no integration configured.** All fourteen gateway-facing paths exercised: `/dash` 200,
`/providers` 200, `/settings` 200, `/static/panel.js` 200,
`api/dash/{settings,routes,queues,health,usage,demos,messenger,groups,accounts,provider-key}` all
200, and `POST /api/dash/rigconf` -> `{"ok": true}`. All fifteen room-facing paths refused **501**
with `status: integration-absent` and both sentences - the nine GETs and the seven POSTs, with an
unauthenticated POST still hearing about the panel token first (403) as it should. In the browser,
`/dash` rendered `ROOMS_ON=false`, the `rooms` and `tasks` blocks hidden, `main`'s fetch list reduced
from `health,rooms,tasks,usage` to `health,usage` (so a dormant route is not merely hidden but not
requested), the topbar without the review page and without the canvas link, two cards instead of
seven, and no canvas row in the health block. Console: one 404 for `favicon.ico` and nothing else.

**A - the integration configured.** Byte-compared against the live unpatched panel captured minutes
earlier: `/providers`, `/settings` and `/` differed by exactly **25 bytes** each - the
`, "rooms": true` added to the `panel-defaults` meta - and by nothing else. `/dash` differed only in
that meta field and the four intended JS edits. Twenty JSON endpoints compared key-set for key-set,
including `/api/dash/{rooms,tasks,task,routes,providers,usage,catalogue,policy,health,...}`,
`/api/tasks`, `/api/files`, `/api/diff`, `/api/dirty`, `/api/comments` against the live room
`01638acd`: **zero endpoints with a key-set change**.

**Live, after installing and restarting.** `systemctl is-active` -> active, `NRestarts=0`,
`ExecMainStatus=0`, https listener back on 8100, mode still `-rwxr-xr-x`. The same twenty endpoints
re-captured and key-set-compared against the pre-install baseline: **zero changes**. In the browser on
`/dash`: `ROOMS_ON=true`, all six blocks on `main`, all seven cards, the canvas row back in health,
8 room rows and 9 task rows, and the room action buttons (`продовжити`, `спинити`, `видалити`,
`рев'ю`) present. On `/`: the live room `01638acd` listed, clicked through to its changed file
(`pie-editor.ts +44 -8`) and on to a rendered diff of 90 rows. No live room was disturbed - every
check against a room was a GET.

### What this deliberately is not

One gate, one subsystem, no second codebase, no module extraction, no per-feature flags. `ROOM_PATHS`
is the whole surface a later split has to expose, derived from working code - which is the argument
that chose a gate over a split. If a second gate ever starts to look necessary, that is the signal
`rig-split-69` is due, not that another flag is.
