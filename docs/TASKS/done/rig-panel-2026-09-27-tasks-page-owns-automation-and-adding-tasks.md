---
id: rig-panel-2026-09-27-tasks-page-owns-automation-and-adding-tasks
project: free-llm
source: owner
severity: important
status: done
resolved_on: 2026-09-27
evidence:
  - "Owner decision 2026-09-27: the settings page's per-project off/auto-review/auto-merge sheet
    (`project_policy_schema()`, review-server) listed every directory under Domains, most never
    touched. Moved to /tasks, one compact selector per project group header, shown only for a
    project that already has a group there (i.e. a docs/TASKS dir with something in it)."
  - "Live md5 parity checked before patching: `/usr/local/bin/review-server` on devtools 109 was
    3671b1366c0474506baac82f433a86f9, equal to origin/main's `devtools-stacks/host-scripts/review-server`
    and to this repo's copy before any edit. The five static files in `devtools-stacks/review-panel/`
    also matched byte for byte (panel.js 553d2385…, panel.css ba813087…, dash.css 9f616776…,
    review.css 1770a66b…, uplot.min.{css,js} 135f6d46…/02519943…) - untouched by this change, so not
    redeployed."
  - "After the edit, deployed with the rig-change discipline: backup
    `review-server.bak-rig-panel-2026-09-27-tasks-page-owns-automation-and-adding-tasks`, `ast.parse`
    before install, `systemctl restart review-server`, then `md5sum` on both sides. Final live md5
    a91d8a41b9cb51a3ce4b98ff53d3cdc7, equal to this repo's `devtools-stacks/host-scripts/review-server`
    after the button-styling follow-up. journalctl showed a clean restart and no errors across the
    whole test pass."
  - "Clause 1 proved live (Playwright, http://192.168.1.232:8099/, 1440x900 and 390x844,
    `evidence/settings-1440.png`, `evidence/settings-390.png`, `evidence/tasks-1440.png`,
    `evidence/tasks-390.png`): /settings no longer has a Projects section at all - the accessibility
    snapshot's last node is `paragraph: link \"автоматизація налаштовується на вкладці «задачі»\" ->
    /tasks`, the exact sentence asked for. /tasks now renders one `<select class=policy>` per project
    group header (вимк / авто-рев'ю / авто-мерж), reading and writing through the same
    `/api/dash/settings` a `where: project` schema item always used - no new storage, no new mirror,
    `project-policy.json` and `mirror_project_policy_to_bridge()` untouched. Confirmed empty
    `project-policy.json` (`{}`) after the whole pass - no selector was actually changed during
    testing, only rendered."
  - "Clause 2 proved live end to end, twice, on a scratch project (`components/_scratch-panel-test`,
    a throwaway `git init` repo with a README, never a real project): through the real
    'додати задачу' form (`evidence/add-task-form-empty-1440.png`,
    `evidence/add-task-form-filled-1440.png`, `evidence/add-task-created-toast-1440.png`,
    `evidence/add-task-form-390.png`). Unchecked 'одразу в чергу' produced
    `docs/TASKS/proposed/_scratch-panel-test-1-panel-maie-formu-dodavannia-zadachi.md`, commit
    7fb88d6 `task: _scratch-panel-test-1-panel-maie-formu-dodavannia-zadachi`, frontmatter exactly
    `id/project/source: owner/severity/evidence/acceptance/generated_by: owner/proposed_on`. Checked
    'одразу в чергу' (a second scratch task, needed live for the clause-3 proof below) produced
    `docs/TASKS/_scratch-panel-test-2-nulova-sproba-dlia-perevirky-knopky.md` (open, not proposed/),
    commit 088ac36 `task: _scratch-panel-test-2-nulova-sproba-dlia-perevirky-knopky`, and the project
    then appeared on /tasks with its own policy selector, as specified. Both commits used the same
    git path `git()`/`git_ok()` (review-server) already use on the project's own checkout - never the
    canvas, never a push; the scratch repo had no remote at all."
  - "Slugging matches the stated id pattern `<project-prefix>-<n>-<slug>`: `project_task_prefix_and_next()`
    reads every id already under a project's docs/TASKS (open, done, proposed), regexes
    `^(.+?)-(\\d+)[a-z]*-` (verified against real ids: pie-js-15-…, kontrl-tariff-34-…,
    kontrl-e2e-61-…, kontrl-ts-16e-… - the trailing letter on a number is real, kontrl-ts-16e-vue-
    components-lang-ts is a live id) and picks the most-used prefix and next number; a project with
    no task yet (both scratch cases) fell back to its own last path segment at n=1, then n=2 once one
    id existed."
  - "The dirty-tree refusal is a mirror of bridge.py's own `crlf_only_dirt()` (copied, not imported -
    review-server and bridge.py are two processes) fed by `git status --porcelain` plus
    `git diff --ignore-cr-at-eol --quiet` / `--cached` on the project's own root, exactly the three
    answers `git_finish_branch()` gathers before a merge. Only a scoped `git add -- <the new file>`
    is staged, never `-A`, so CR-only drift elsewhere in a real project's tree is never touched by
    an add-task commit."
  - "Clause 3 proved live on the scratch project, never on a real task. `reset_task_branch()`/
    `from_scratch` (commit 9847040 (archive: «feat: one review item per task, and re-dispatch continues the task's…»)) had a button added in the review list's own 'Спроби' section
    (`attemptsHtml()`), which used to render only for a task already holding 2+ folded attempts;
    it now always renders once the task has a branch at all, since a first-and-only branch still has
    a head worth resetting. Built a synthetic attempt for the second scratch task (a branch
    `task/scratch-panel-test-2-nulova-sproba-aaaaaaaa` with one commit, plus one goal record dropped
    straight into `run-snapshots/` - `raw_rows()` reads that file directly, no live room needed to
    make a card exist) and confirmed live: the card showed a 'Спроби' section with a 'з нуля' button
    (`evidence/from-scratch-button-1440.png`); clicking it opened a confirm naming the tag and the
    reset and saying nothing is lost, verbatim 'Старий head гілки задачі …
    буде позначено тегом attempt/…/N (перший вільний номер) і гілку скинуто на її базову. Нічого не
    втрачається - старий head лишається на тегу.' (`evidence/from-scratch-confirm-1440.png`);
    confirming it produced, measured directly in git: tag
    `attempt/_scratch-panel-test-2-nulova-sproba-dlia-perevirky-knopky/1` at the old head (c3efcda)
    and the branch reset to `master` (088ac36, the project's own base) - `git rev-parse` on both
    sides equal."
  - "Side effect measured and handled: `dispatch_task(from_scratch=True)` does not stop at the reset -
    it is the same function a normal dispatch uses, so it continued into starting a real room
    (`c4ab4f6b-60bb-4d4d-a3a6-3437168d5244`, a real key minted, real gateway spend $0.0099 across 12
    calls before it was caught). Stopped and deleted through the panel's own room actions
    (`/api/dash/room` stop then delete, key revoked), its worktree removed, its card and the synthetic
    goal record deleted. This is pre-existing dispatch_task behavior from 9847040 (archive: «feat: one review item per task, and re-dispatch continues the task's…»), not something this
    change added or is scoped to alter - noted here rather than filed as a defect, since the button
    only ever reaches it after an explicit two-step confirm, same as an ordinary dispatch would."
  - "Cleanup verified: `components/_scratch-panel-test` deleted entirely from `/mnt/mega`; its
    leftover worktree at `.worktrees/c4ab4f6b-…` removed; `/api/dash/tasks` and `/api/tasks` both
    confirmed to carry no trace of it afterward. `grpOpen:` localStorage keys cleared on both origins
    the panel redirects through (http :8099 and https :8100 - they are separate origins) before and
    after the whole pass; final check found none left. Viewport reset to 1280x900 and the browser
    page closed."
  - "Not chased: three Telegram forum topics named 'room c4ab4f6b' that the bridge created for the
    accidentally-dispatched room before it was deleted (`state.json` bindings) - stale metadata, no
    message content, out of scope for this change and not worth an unreviewed Telegram write."
acceptance: >
  Met. /settings carries no per-project list, only the one line and link asked for; /tasks carries a
  compact off/auto-review/auto-merge selector per project group, reading/writing the existing storage
  and mirror; 'додати задачу' writes and commits a task file in the project's own frontmatter shape,
  refusing on a dirty non-CRLF tree, never pushing, proven live on a scratch project both queued and
  proposed; the task's 'Спроби' section carries a 'з нуля' button, gated on no room of the task
  running, confirmed and proved on a scratch repo replay (never a real task) to tag the old head and
  reset the branch with nothing lost.
generated_by: owner
proposed_on: 2026-09-27
resolved_by: Claude Opus 5.5 (1M context)
---

# The tasks page owns per-project automation, adding a task, and starting over

## Why
The owner's settings page listed every directory under Domains with an off/auto-review/auto-merge
selector, most of which will never see a room. The panel had no way to add a task by hand - only the
overseer, an agent, or a person editing `docs/TASKS/` directly could create one. And `reset_task_branch()`/
`from_scratch` (clause 3, commit 9847040 (archive: «feat: one review item per task, and re-dispatch continues the task's…»)) had no button at all - reachable only by naming
`from_scratch` explicitly in a raw request.

## What changed
`devtools-stacks/host-scripts/review-server`:

- **Settings page** (`PAGE_SETTINGS`): the "Проекти" section and its `SECTIONS` entry removed; one
  line + link to `/tasks` in its place (`projectsMoved`). `project_policy_schema()`,
  `PROJECT_POLICY_FILE`, `mirror_project_policy_to_bridge()` - untouched; still served through
  `/api/dash/settings`.
- **Tasks page** (`PAGE_TASKS`): fetches `/api/dash/settings` alongside `/api/dash/tasks`; every
  project group's `<summary>` gets a `<select class=policy>` (вимк/авто-рев'ю/авто-мерж), wired to the
  same POST, with a confirm (`ask()`) when the new value is auto-merge. A "додати задачу" button opens
  a modal form (project - a `<input list=…>` over every project the existing discovery already finds,
  including `components/*`/`libs/*`; title; goal; acceptance, required; severity; optional `parent`/
  `depends_on`, populated from that project's own open tasks; a queue checkbox) that posts to a new
  endpoint.
- **New backend**: `add_task_write()` (+ `project_task_prefix_and_next()`, `existing_task_ids()`,
  `task_slug_of()`/`latinize()`/`CYR` mirrored from bridge.py's `branch_name()`, `crlf_only_dirt()`
  mirrored from bridge.py, `project_dirty_check()`) - writes `docs/TASKS/<id>.md` or
  `docs/TASKS/proposed/<id>.md`, `git add` + `git commit -m "task: <id>"` on the project's own
  checkout, refusing on a dirty tree unless the dirt is CR-only. New route `POST /api/dash/add-task`.
- **Review list** (`attemptsHtml()`): now renders the 'Спроби' section whenever a task has a branch at
  all (not only once 2+ attempts exist), with a 'з нуля' button - `taskRoomRunning()` disables it
  while the lead, any of its review children, or any attempt (and its children) is `state: "working"`.
  Wired to `POST /api/dash/task {action: dispatch, from_scratch: true}`, the same endpoint clause 3
  already had; the confirm text names the tag and says nothing is lost.

## Out of scope
- Porting anything to `free-llm-core` - this is a panel-only change, no gateway file touched.
- Changing `reset_task_branch()`/`dispatch_task()` themselves (commit 9847040 (archive: «feat: one review item per task, and re-dispatch continues the task's…»)) - only a front-end
  entry point was added. The observed side effect (a real room starts once the reset succeeds) is
  that function's existing behavior.
- The stray Telegram topics left by the cleanup (see evidence) - bridge/Telegram-side, not this
  change's tree to fix.
