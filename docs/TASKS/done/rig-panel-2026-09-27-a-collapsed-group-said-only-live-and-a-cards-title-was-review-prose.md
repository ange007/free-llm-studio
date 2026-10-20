---
id: rig-panel-2026-09-27-a-collapsed-group-said-only-live-and-a-cards-title-was-review-prose
project: free-llm
source: owner
severity: moderate
evidence:
  - "Owner report, 2026-09-27: the collapsed group summary added by
    rig-panel-2026-09-27-the-review-list-says-where-a-task-stands-and-how-tasks-relate said only
    'N живе' - live: 'components/pie-js 4 · 3 живе' - the one state every list already had a bucket
    for, nothing about why the other three waited."
  - "The same owner report: a fix-round room's item took its title from a review comment - live:
    pie-js-18's room 61d5eee1 (task/components-pie-js-pie-js-18-switching-tool-aba-ea78bf37) showed
    '--- Рев'ю подивилось цю гілку й просить прав...'; pie-js-15's earlier rooms did the same."
  - "Root cause of the title, measured on the goal record itself
    (/opt/stacks/oh-telegram/data/run-snapshots/61d5eee1-*.goal.json on devtools): no `title` key and
    no `task` key at all - only `branch` and an `objective` a review round had just prefixed with its
    own boilerplate. `title_of()` (review-server:454) fell through to the objective's first sentence,
    which was that boilerplate."
  - "The review list's own reason line (`reason_of()`, review-server:756) already carries the exact
    taxonomy needed for the summary: 'рев'ю просило правки (кіл: N) і схвалення не давало' (changes
    requested), 'рев'ю завершилось без вердикту (кіл: N)' / 'чекає на рев'ю' (no verdict), 'останній
    прогін червоний: …' (red run), 'зеленого прогону не зафіксовано …' (not measured) - from
    bridge.py's merge_allowed() (10875) and room_verdict() (2493) - the review list, /tasks and /dash
    rooms each counted a different, page-local vocabulary instead (raw `state`, gate open/shut/not-
    started, the `verdict` enum)."
acceptance: "at 1440x900, proven with screenshots of the live panel: (1) a collapsed group's summary
  names the non-zero reason buckets in the fixed order mergeOk/changes/red/noRun/noVerdict/running/
  other, in every groupByProject() list (review list, /tasks, /dash rooms); (2) a card's title is the
  task id or the task file's title, resolved from the room's task tag or the branch name, never the
  first line of a commit or review comment; zero console errors."
generated_by: claude-opus-5.5
proposed_on: 2026-09-27
---

# A collapsed group said only "live", and a card's title was review prose

Two regressions found live in the review panel, both follow-ups to
`rig-panel-2026-09-27-the-review-list-says-where-a-task-stands-and-how-tasks-relate` (closed) and its
sibling `…-the-task-modal-and-notices-still-read-from-their-own-list-not-the-shared-tree` (closed).

## 1. The collapsed group summary named one state, not the reason

`bucketCounts()`/`summaryText()` (panel.js) are generic; each of the three `groupByProject()` call
sites in review-server fed them a different, page-local bucketing (raw `state` on the review list,
gate open/shut/not-started on `/tasks`, the `verdict` enum on `/dash` rooms) - none of which is "why a
card waits" in the vocabulary a person reading the fold actually wants.

Added `reasonBucket(item)`/`reasonSummary(items)` to panel.js: one shared classifier, reading whatever
of `state`/`verdict`/`merge_ok`/`merge_why`/`reason`/`room.*` an item happens to carry, sorted into
seven buckets - `mergeOk`/`changes`/`red`/`noRun`/`noVerdict`/`running`/`other` - printed in that fixed
order, short, in both languages. A broken run (`verdict` `failed`/`stranded`) outranks everything else,
matching /dash's own `BROKEN` check; only once nothing is running or broken does a shut gate's own
`merge_why` text (already the same taxonomy `reason_of()`/`merge_allowed()` write) decide
changes/no-verdict/no-run. All three review-server call sites now call `reasonSummary()` instead of
their own `bucketCounts()`/`summaryText()` pair.

Live example (`components/pie-js`, 4 items): was "4 · 3 живе", now "4 · 3 правки" (three of the four
had a review asking for changes; the fourth is a closed-out `gone` room folded into `other`).

## 2. A fix-round room's title was its own review comment

`title_of(row, cid)` (review-server:454) falls back, in order, to: the review boilerplate marker, then
the first sentence of `objective`. A continuation room's own goal record can carry **no `title` field
at all** - measured on pie-js-18's room `61d5eee1`, whose record has `branch` and `objective` but no
`title` and no `task` - so it fell all the way to `objective`'s first sentence, which a review round
had just prefixed with its own boilerplate ("--- Рев'ю подивилось цю гілку й просить правок.").

Fixed at the source: `title_of()` now takes a `project` argument and tries, before ever reading
`objective`: (a) the room's own `task` tag, checked against a real `docs/TASKS` file the same way
`attach_task_relations()`/`resolve_task_file()` already do; (b) failing that, the task id encoded in
this rig's own branch shape `task/<project-slug>-<task-id>-<cid8>` (`rig_branch_name()`), reversed by a
new `task_id_from_branch()` and checked by **prefix** (not equality) against the project's real task
ids, since both slugs are truncated when the branch is made. Live: `61d5eee1`'s title is now
`pie-js-18-switching-tool-abandons-unapplied-points`, not the review comment.

## Live parity and install

review-server 5b6130a8 -> patched via `rig/.a-collapsed-group-said-only-live-and-a-cards-title-was-
review-prose-server.py`, `systemctl restart review-server`, clean journal. panel.js 9494d49e -> patched
via the companion `…-panel.py` (static file, no restart needed) -> e8557ed0.

**Note:** between this session's initial parity check and its patch-apply, the live `review-server`
picked up an unrelated change from a concurrent session (a `rig-bridge-2026-09-27` hand-over-parent
display fix, `shown_parent`/`inheritof`, around line 2879) - it did not conflict with either patch here
(both anchor sets matched exactly once) and was left in place live. That session has since committed
its own work (`f7c8f46` (archive: «fix: a hand-over's continuation room lost its project, lineage and…»), already on `origin/main` by the time this task's commit was rebased), so the
final repo and live md5s agree in full: `9a2ba5ff`.

## Outcome (2026-09-27)

Both fixes verified live with Playwright at 1440x900, `grpOpen:` localStorage keys cleared before and
after: `after3-01-groups-collapsed-1440.png` shows every project's fold naming its actual reason mix
("components/pie-js 4 · 3 правки", "kontrl 2 · 1 правки · 1 без вердикту", "libs/@foundation 2 · 2
правки", "vicus 2 · 2 правки", "components/JQueryFormStyler-Modern 1 · 1 без вердикту");
`after3-02-pie-js-expanded-1440.png` shows pie-js-18's fix-round card titled
`pie-js-18-switching-tool-abandons-unapplied-points`. Zero console errors on either page state.
Screenshots: `docs/TASKS/evidence/rig-panel-2026-09-27-the-review-list-says-where-a-task-stands-and-
how-tasks-relate/after3-01-groups-collapsed-1440.png`,
`…/after3-02-pie-js-expanded-1440.png`.
