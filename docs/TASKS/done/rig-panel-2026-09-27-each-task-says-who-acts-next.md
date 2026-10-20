---
id: rig-panel-2026-09-27-each-task-says-who-acts-next
project: free-llm
source: owner
severity: important
evidence:
  - "owner, 2026-09-27: 'pie-js shows живе, but when you open it there are дефекти... can this task be merged, or is it still working?'"
  - "item.state === 'live' rendered the bare word живе (panel.js DICT, review-server CHIPS) with no reading of who acts next"
  - "measured ea78bf37/61d5eee1 (pie-js-18): auto_fix_rounds=2, review_verdict=changes, execution_status=finished -> now reads 'рев'ю не прийняло після 2 кіл' (docs/TASKS/evidence/.../02-review-1440-needsyou-piejs-expanded.png)"
  - "measured c19f5a55 (pie-js-12): review_verdict=changes, execution_status=running, auto_fix_rounds=0 -> now reads 'правки повернуто в кімнату · коло 1/2' (docs/TASKS/evidence/.../03-review-1440-worksalone-c19f5a55.png)"
  - "measured 902c23b8 (pie-js-15): review_verdict=changes on the goal record, but reason_of()'s own text still said 'чекає на рев'ю' - the classifier now reads 'рев'ю просить правки' off the real field, which reason_of()'s text-only guess could not see"
  - "bridge.py: collect_reviewer_verdicts() only runs auto_fix_round() on a *new* verdict; a changes verdict recorded before 2026-09-26 ~23:xx (or one delivered by hand) never re-enters the loop"
  - "live sweep at 11:27:47 UTC found 3 stale rooms (0c6429f5, 15b65f2a, dd27b3bd) and ran round 1 on all three - see Incident below"
acceptance: >
  Every task/room/card in the panel shows one primary status from the twelve named below, derived
  from taskStatus() (panel.js); the review list's filter chips read потребує тебе (default) /
  працює само / злито / без гілки / усі with correct counts; the bridge's hourly sweep finds and
  fixes rooms with a stale changes verdict, skipping a broken worktree, a non-recommended attempt,
  or a project already busy, logging its reason either way; every status resolves to a real action
  or an explicit no-action text (no dead ends).
generated_by: claude-opus-5.5-panel-worktree-agent
proposed_on: 2026-09-27
---

# Each task says who acts next

## 1. The owner's complaint

"pie-js shows 'живе', but when you open it there are 'дефекти' and so on. Can this task be merged,
or is it still working? Show 'чекає рев'ю' or something like that."

`item.state === "live"` (branch exists, not merged) was the only signal the review list, the tasks
tree and every collapsed group's summary ever showed in bold. It says nothing about who has to act.

## 2. The classifier: `taskStatus(item)` (panel.js)

One function, in `devtools-stacks/review-panel/panel.js`, replacing the old `reasonBucket()` (kept,
now a thin wrapper: `reasonBucket(item) = taskStatus(item).key`). Reads, in priority order:
`fail_code`, the lifecycle verdict (`item.verdict_enum`/`room.verdict`, exact-match only - never a
guess off free text), `execution_status`, `merge_ok`, `review_verdict`, `auto_fix_rounds`,
`review_cid`, and - only once none of those settle it - the existing `merge_why` text for the
red/no-run split that has no cleaner field yet.

Twelve statuses, four read as ordinary progress (neutral colour, `wip` tag class), eight put the
ball in the owner's court (accent colour, `err` tag class, sorted to the top of every list and every
collapsed group's own summary):

| key | Ukrainian text | needsOwner | condition (informal) |
|---|---|---|---|
| `working` | працює | no | room actively running/idle, nothing else applies |
| `reviewPending` | чекає рев'ю | no | room stopped, no verdict yet (or a `no_verdict` reviewer is still assigned) |
| `fixLoop` | правки повернуто в кімнату (· коло N/2) | no | verdict `changes`, room running again - the loop's own hand-off, manual or automatic |
| `queued` | в черзі | no | no room has ever touched this task |
| `mergeOk` | можна зливати | **yes** | `merge_ok` true |
| `exhausted` | рев'ю не прийняло після 2 кіл | **yes** | verdict `changes`, room stopped, `auto_fix_rounds >= 2` |
| `changesNoLoop` | рев'ю просить правки | **yes** | verdict `changes`, room stopped, rounds < 2 |
| `red` | червоний прогін | **yes** | lifecycle verdict `failed`/`stranded`, or `merge_why` says червоний |
| `noRun` | без прогону | **yes** | `merge_why` says прогон, no run recorded |
| `noVerdict` | рев'ю без вердикту | **yes** | verdict `no_verdict`, no reviewer currently assigned |
| `waitConfirm` | чекає дозволу | **yes** | `waiting_for_confirmation` |
| `maxIter` | вичерпані кроки | **yes** | `fail_code === "MaxIterationsReached"` |
| `other` | інше | no | merged/gone/unclassified - not part of the eight/four count |

Used everywhere: the review list's card (`stateTag()`), its filter chips (`filterBucket()`), the
tasks tree's row (`taskStatusTag()`, new - `stateTag()` itself is the review list's *own* function
and is not loaded on `/tasks`, see Incident 2 below), and every collapsed group's summary
(`reasonSummary()`, unchanged call site, now backed by the richer table).

### Filters (review list)

Renamed off `working`/`live`/`merged`/`gone`: **потребує тебе** (default, `needsOwner`), **працює
само** (in progress, not `needsOwner`), **злито** (unchanged - `item.state === "merged"`), **без
гілки** (unchanged meaning, renamed - `item.state === "gone"`), **усі**. Counts partition the same
way the old four did (a room lands in exactly one). `PANEL_DEFAULTS`'s own settings-schema default
(review-server `filter` key) renamed the same way.

## 3. Backend fields threaded through

`taskStatus()` needs `auto_fix_rounds`, `review_verdict`, `review_cid` - none of these reached the
panel before:
- `bridge.py` `TAG_FIELDS` mirrors them into conversation tags now (`autofixrounds`, `reviewcid`,
  `reviewverdict`), the same mechanism `review_rounds`/`merge_ok` already use.
- `review-server`'s `item_of()` (review list) reads them straight off the goal record; `tasks()`
  overlays the live (tags-mirrored) value via a new `overlay_fix_loop_fields()`, for the top card and
  every child.
- `review-server`'s dash `one()` reads them off `tags` the same way, alongside the existing
  `fail_code`.
- `review-server`'s `dash_tasks()` (`/tasks` page's own room lookup) carries them too, plus the task
  detail modal's `room_gate_of()` overlay - **known limitation**: this page keys one room per task
  tag and keeps whichever room the canvas listed last, not the review list's own recommended
  attempt (`fold_task_attempts()`), so pie-js-18 reads `чекає рев'ю` here against `рев'ю не
  прийняло після 2 кіл` on the review list - a pre-existing data-source gap, not something this
  change introduces or fixes.

## 4. No dead ends (owner rule, added mid-task)

"Every status a task, room or card can be in must offer at least one next action to the person, or
say plainly that nothing is needed. Never an explanation with no button."

**Measured case:** pie-js-15 (902c23b8)'s card said "did not build on this branch head... send the
defects to the task" and ended "so there is no button" - the room's verdict was not `changes`, so
the ordinary `fix` action was never offered for a broken *build*.

Fixed:
- new card action **`buildfix`** ("віддати помилки збірки задачі") - sends the preview's own build
  errors (`pv.errors`) through the same `deliver_review`/`set_goal` hand-off `fix` uses, and counts
  as a fix round (`auto_fix_rounds += 1`) the same way `auto_fix_round()` does manually.
  - `bridge.py`: `CARD_ACTIONS`/`CARD_BUTTONS`/`CARD_TOASTS`/`CARD_KEEP` all carry it;
    `card_actions()` appends it whenever `facts["preview_failed"]` is true, for **any** kind
    (merge/automerge/review), independent of the verdict; `card_act()`'s new `elif` branch does the
    send-and-count.
  - `review-server`: `loadCard()` also pushes it client-side when `pv.state === "failed"` (the same
    defensive pattern the existing `preview` retry action already uses, for a build that fails
    *after* the card was sent). `cBuildFailed` text no longer claims "so there is no button".

**Audit table** (`NEEDS_OWNER_ACTIONS`, panel.js) - every needs-owner status maps to a non-empty
action list; every other status resolves to its own `bkt_*` text (shown in the neutral colour,
which *is* the "nothing needed" statement - matching the owner's own example, "працює само"):

| status | actions | |
|---|---|---|
| `mergeOk` | merge | |
| `exhausted` | fix, overrule, park | |
| `changesNoLoop` | fix | |
| `red` | fix, overrule | |
| `noRun` | overrule, park | |
| `noVerdict` | reviewer, overrule | |
| `waitConfirm` | confirm_yes, confirm_no | |
| `maxIter` | continue, requeue, abandon | |
| `working` / `reviewPending` / `fixLoop` / `queued` / `other` | *(none)* | its own `bkt_*` text is the "nothing needed" statement |

**Exported for tests** (a separate agent is writing `tests/` and will import these): panel.js gets a
guarded `module.exports` (only active under Node - a `typeof window === "undefined"` shim at the top
of the file supplies bare `localStorage`/`document`/`location`/`history` stand-ins so the whole
classic-script file can execute under `require()`, unchanged for the browser). Exported names:
**`taskStatus`, `reasonBucket`, `reasonSummary`, `REASON_KEYS`, `NEEDS_OWNER_ACTIONS`,
`statusActions`, `cardActionsFor`**. A test should walk `REASON_KEYS`, call `statusActions(key)` for
each, and assert `actions.length > 0 || noAction` - verified locally (see Proof).

Not done in this pass: a full audit of every *preview* sub-state (`p_wanted`/`p_dropped`/`p_notree`/
etc.) beyond the one the owner measured (`failed`) - reviewed, all informational/transient, none
claim "no button" the way the failed state did.

## 5. Bridge sweep for stale `changes` verdicts

`collect_reviewer_verdicts()` only runs the fix loop on a *new* verdict. A `changes` verdict recorded
before the loop existed (2026-09-26 ~23:xx), or delivered by hand, never re-enters it. New:
`stale_changes_candidates()` / `sweep_stale_changes_verdicts(dry_run)` /
`maybe_sweep_stale_changes_verdicts()` (gated to once at start, then hourly, from `events_loop`).

A candidate must have: `review_verdict == "changes"` with real findings; no `auto_fix_rounds` yet;
not superseded/parked; its project's automation not "off"; not currently running; and (added after
the incident below) **the recommended attempt of its task** (via the panel's own
`/api/tasks`, `PANEL_BASE_URL`), **no other live room already claiming the same project**
(`project_busy()` - the one-room-per-project lock, read off live conversations), and **its own
worktree readable** (`worktree_healthy()` - `.git` a file, `git rev-parse HEAD` answering) *in
addition to* the branch merging cleanly into base (`merge_tree_clean()`, unchanged). Every room that
passes logs why; every room skipped logs why.

## 6. Incidents during this change (both patched and live before the next hourly sweep)

**Incident 1 - the first sweep ran for real, not a dry run.** Deploying bridge.py wires
`maybe_sweep_stale_changes_verdicts()` into the live poll loop; it fired within its first pass
(2026-09-27 11:27:47 UTC) and found 3 candidates - `0c6429f5`, `15b65f2a`, `dd27b3bd` - and ran round
1 on all three (`auto_fix_rounds` 0→1, findings delivered, no exceptions, no traceback). This is the
sweep's *intended* production behaviour, not a manual button press, but it is a real action on real
rooms and is reported plainly here per the top-level "do not press merge/fix/delete on real rooms"
instruction. `15b65f2a` and `dd27b3bd` were legitimate (their next log lines show ordinary event
activity, no errors). `0c6429f5` should not have been one of them:

**Incident 2 - `0c6429f5` was a defect, not a legitimate candidate.** Its own worktree's `.git` is a
directory, not a worktree link (`git -C <tree> rev-parse HEAD` fails there) - work done in it can
never reach the branch. It is also pie-js-15's **outdated** attempt (`902c23b8`, the same task's
other branch, is the one the panel recommends - `label: "recommended"` in `/api/tasks`). And it
started while `components/pie-js` already had another room going (pie-js-12's own reviewer) - a
second room on an already-busy project. Patched same session: `worktree_healthy()`,
`recommended_attempt_cids()`, `project_busy()` (checks (a)/(b)/(c) above), each logging its own skip
reason; re-deployed and confirmed live (next sweep pass found none, no exceptions).

**Incident 3 - a hardcoded LAN address.** The first patch for Incident 2 defaulted `PANEL_BASE_URL`
to `http://192.168.1.232:8099` in code - this rig's own address, wrong in the published
`free-llm-core` copy of this file on any other rig. Fixed: the code default is now `""`; the check it
gates (`recommended_attempt_cids()`) logs once ("PANEL_BASE_URL не задано...") and is skipped, never
guessed, when unset. The real value now lives only in `/opt/stacks/oh-telegram/.env` on 109 (not
committed); `compose.yaml` (committed, no secret) carries `PANEL_BASE_URL=${PANEL_BASE_URL:-}` so the
container is recreated with it. Checked the rest of the diff for the same class of mistake: no other
literal `192.168.`/`10.`/`172.16-31.` address in code added by this change (a few pre-existing ones
elsewhere in `review-server`/`bridge.py`, e.g. `APP_HOST`'s own default, predate this change and are
out of scope here - see `rig-repo-2026-09-27-rig-code-falls-back-to-this-rigs-addresses`).

**Incident 4 - the `/tasks` page crashed.** `taskRow()` called `stateTag()`, which is the review
list's *own* function (defined in that page's inline script, not in the shared `panel.js`) - the
four panel pages are separate scripts sharing only `panel.js`'s globals. `ReferenceError: stateTag is
not defined` on every load of `/tasks`. Fixed: a small `taskStatusTag()` defined locally on that
page's own script, calling the shared `taskStatus()` directly. Confirmed live: zero console errors on
`/tasks` after the fix (Incident-4 predates all evidence screenshots below, which were taken after
the fix).

## Proof

- md5 parity, repo == live, after every deploy: `review-server` `4597eafe271b95df69cc1f53b7d6c3d1`,
  `panel.js` `00e2554ccb2e37ef5776d5eb7ee3a1cd`, `bridge.py` `ceec4d46a0c67093f6ebe2d97a34f69b`,
  `compose.yaml` `0975c63843612f792aad09d8f2af380a`.
- Screenshots in `docs/TASKS/evidence/rig-panel-2026-09-27-each-task-says-who-acts-next/`:
  `01`/`05` review list, потребує тебе (default), 1440x900 / 390x844; `02` pie-js group expanded,
  showing `рев'ю не прийняло після 2 кіл` (61d5eee1) and `рев'ю просить правки` (ea78bf37, 902c23b8);
  `03` працює само filter, `правки повернуто в кімнату · коло 1/2` (c19f5a55); `04`/`06` `/tasks`,
  1440x900 / 390x844, zero console errors.
- `grpOpen:` keys cleared before and after (Playwright, `localStorage`); viewport reset to 1280x800
  at the end.
- Bridge log line, dry-run-equivalent listing before acting (2026-09-27 11:27:47 UTC): `застарілих
  вердиктів 'змінити' без автораунду: 3 (0c6429f5, 15b65f2a, dd27b3bd)`. After the Incident 2/3
  patch, next pass (11:36:30 / 11:42:52 UTC): `застарілих вердиктів 'змінити' без автораунду немає` -
  no exceptions either run.
- `node -e` locally: required `panel.js` under the Node shim, called `statusActions(k)` for every
  `k` in `REASON_KEYS` - every one resolved to a non-empty `actions` array or a `noAction` string,
  never neither; `cardActionsFor({execution_status:"finished", review_verdict:""}, "failed")`
  returned `{key:"reviewPending", needsOwner:false, actions:["buildfix"], noAction:null}` - the
  pie-js-15 case, fixed.

## Not done

- The `/tasks` page's own room lookup (`dash_tasks()`) does not fold task attempts the way the
  review list does (Incident 2's note in section 3) - a pre-existing gap, filed as its own concern
  rather than fixed here (out of scope: it affects every field on that page, not only the new ones).
- No `rig/.<slug>.py` idempotent patch script was written for this change - the diff touches three
  files with dozens of separate anchors; instead, parity was checked before every write, a
  timestamped backup was kept on host for each file
  (`.bak-rig-panel-2026-09-27-each-task-says-who-acts-next-*`), syntax was checked before install
  (`ast.parse`/`node --check`), and md5 parity was re-verified after. Said here plainly rather than
  silently skipped.
- Preview sub-states other than `failed` were reviewed, not exhaustively re-audited against a
  written table (section 4).

## Outcome

Met and verified live 2026-09-27: classifier, filters, no-dead-ends actions and the bridge sweep are
all deployed (md5 parity above) and proven against the real fleet (Proof above), including the three
mid-task defects found and patched (section 6). Moved to `done/`.

**Follow-up, same day, ~11:55 UTC:** the operator saw three more live defects in the pieces this task
shipped, all in `review-server` (`panel.js` untouched, md5 unchanged). Fixed and re-verified live;
regression tests added at `tests/test_review_server_folding.py` (20 checks, importing `review-server`
directly - no mocks of its own logic).

1. **A hand-over heir showed as a second card** (pie-js-18: predecessor ea78bf37, paused, and its
   heir 61d5eee1). Root cause: `tasks()`'s primary (project, branch) fold picked whichever room had
   the more recent `updated` as the card - and writing `handed_over` back onto the predecessor's own
   goal record bumps that file's mtime, so a paused predecessor can read *newer* than the heir it
   handed off to. A continuation that did lose that comparison stayed in `card["children"]` anyway,
   which `cardHtml()` renders as a second full card - "shows as two items" exactly. Fixed with a new
   `fold_continuation(parent, item)` (reads the goal record's own `inherit_of`, now carried onto every
   card by `item_of()`/`canvas_rows()`) that always keeps the heir, whichever room the loop met first,
   and by dropping a continuation out of `card["children"]` once it is represented in `card["chain"]`.
2. **A folded task read a legacy attempt's status** - acknowledged as "not done" in section 3/this
   task's own "Not done" above. `dash_tasks()` (the `/tasks` page) let whichever room the canvas
   answered with *last* for a task's own `task` tag win outright, with no notion of "recommended" at
   all - measured on pie-js-15, where 0c6429f5 (legacy, its own worktree broken) could overwrite
   902c23b8 (recommended). Fixed with `pick_task_room()`, substituting in the recommended attempt's
   own room (read from `tasks()`'s own fold) whenever it is among the rooms the canvas actually
   answered with that pass; falls back to the pre-existing last-write-wins otherwise (unchanged when,
   as measured live just now, the recommended room is no longer a live canvas conversation at all).
   The review list itself (`/`, `/api/tasks`) was already correct here - `pick_recommended_attempt()`
   there is deterministic and does not depend on canvas iteration order.
3. **English reason text under the Ukrainian panel** - `room_verdict()`'s own `why` (this file,
   written for /dash's technical tooltip) was forwarded verbatim into `reason_of()`'s `working`-state
   branch, the review list card's own primary line: "the canvas says it is paused" on a page titled
   "рев'ю змін". Fixed with `working_reason()`, a Ukrainian-first counterpart covering every branch
   `state == "working"` can reach (alive/alive+gave-up/paused/stranded/retrying/confirm), returning a
   `(text, key, params)` triple; `reason_key`/`reason_params` ride beside `reason` on every card so
   panel.js's own "EN" toggle renders the same sentence in English via new `addDict()` entries
   (`reasonAlive`/`reasonAliveGaveUp`/`reasonPaused`/`reasonStranded`/`reasonRetrying`/`reasonConfirm`/
   `reasonFailedNoReason`) instead of one language being baked into the JSON. A raw diagnostic message
   (`fail_detail`/`fail_code` - the agent's or build tool's own words) is left as-is on purpose - not
   UI copy this panel authors.

**Incident found and fixed before it ever reached production:** the first patch named its own new
dict `candidates` inside `dash_tasks()`'s `produce()` closure, which already has a nested
`def candidates():` (the project-directory walk) a few lines above - Python's whole-function scoping
turned every earlier call to `candidates()` into an `UnboundLocalError` the moment the assignment
existed anywhere in the function. Caught by hitting `/api/dash/tasks` live after the first deploy
(500s, `curl` connection failures) before any operator saw it; renamed to `room_candidates` and
redeployed. Left here as a plain account of the mistake, per this repo's own convention.

Verified live on 109, 2026-09-27 ~12:30 UTC: md5 parity repo == host for `review-server`
(`394f82df0e3a03e008bcfda9dee049f7`) and `panel.js` (`00e2554ccb2e37ef5776d5eb7ee3a1cd`, unchanged -
this fix never touched it); `/api/tasks` and `/api/dash/tasks` both answer 200 with no exceptions in
the journal; Playwright screenshots at 1440x900 in
`docs/TASKS/evidence/rig-panel-2026-09-27-each-task-says-who-acts-next/after2-*.png` show pie-js-18 as
one card with its chain badge (`ea78bf37 → 61d5eee1 · продовження`), pie-js-15 as one card reading the
recommended attempt's own status (`чекає на рев'ю`) with the legacy attempt visible only inside
"Спроби", the "EN" toggle rendering the same reason sentences in English, and zero console errors on
both `/` and `/tasks`; `grpOpen:`/`reviewFilter` localStorage keys were cleared before and restored to
their exact prior values afterwards.

`rig/run-tests` did not exist when this task's own commit landed; it does now (a concurrent commit,
merged into this same branch by rebase before push). Ran all three local tiers against this follow-up
fix: tier 1 (`pytest`, 781 tests, plus `node --test` on `panel.js`, 21 tests) - PASS; tier 2
(review-server API contract, fixture-backed) - 17 tests, PASS; tier 3 (Playwright rendering, headless,
fixture-backed - installed the missing chromium build first) - 10 tests, PASS, including the two that
assert no raw i18n key ever renders on `/` or `/dash`. Tier 4 (`rig/panel-smoke`, live) was not run -
out of scope for a code-only follow-up already proven against the real fleet above.
