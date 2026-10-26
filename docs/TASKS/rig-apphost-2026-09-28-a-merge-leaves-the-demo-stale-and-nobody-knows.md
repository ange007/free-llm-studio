---
id: rig-apphost-2026-09-28-a-merge-leaves-the-demo-stale-and-nobody-knows
project: free-llm-studio
source: measurement
severity: major
evidence:
  - "Owner, 2026-09-28: 'what about compiling the demo on bring-up - can I see a current demo now?' No.
    pie-js-demo had no container at all. The stack /opt/stacks/pie-js-demo existed, but its include
    pointed at components/pie-js/compose.demo.yaml, which was gone."
  - "compose.demo.yaml (added by the rig in 22bd3ea, 2026-09-23) was deleted by room commits b65fa9b and
    f076e26 (pie-js-18) and reached `future` with today's pie-js-18 merge (39a0214). Neither the review
    nor the hygiene gate named it. Restored by hand as 851df09."
  - "After the restore, `sk-run up pie-js-demo` failed twice. (1) `npm ci`: 'Missing: @types/fabric@5.3.11
    from lock file'. pie-js-19 (c40956d) added the dependency, and package-lock.json is git-ignored in
    pie-js, so the demo builds from the owner tree's stale untracked lock. Refreshed by hand with
    `npm install --package-lock-only` (17 lines; the old one is /root/pie-js-package-lock.json.bak-20260928
    on 105). (2) `npm run build`: TS errors, filed as pie-js-23-future-does-not-build."
  - "The newest demo that could be served was the 2026-09-23 image (pie-js-demo-web 16fff2b3d58f),
    brought up with `docker compose up -d --no-build`. Five days of merges are not in it."
  - "The panel showed none of this."
acceptance: "(1) after a merge into a project that has compose.demo.yaml, the rig runs `sk-run up
  <project>-demo`, and the panel's demo row shows the built commit and its time, plus 'fresh', 'stale
  (N commits behind)' or 'build failed: <first error line>'; a failed build keeps the last good containers
  serving, as `up` already does; (2) the merge hygiene gate refuses a branch that deletes a file the rig
  itself reads (compose.demo.yaml, .freellm/*, PROJECT-MAP.md generator inputs), naming it; (3) proven on
  pie-js: one merge rebuilds the demo, and a deliberately red branch shows 'build failed' with the old
  demo still up."
generated_by: measurement
proposed_on: 2026-09-28
priority: P1
estimate_h: 5
triage: "Merge-triggered demo rebuild exists (3f89c836 (archive: «demo stacks follow their project's base branch…»), 267115c5 (archive: «fix: a project demo is built from the committed base head, and a…»); finish.py:999, sk-run-stacks.sh demo_follow_one; test_a_project_demo_follows_its_base_branch); no panel fresh/stale/build-failed row, no hygiene refusal of rig-read files, no live proof (2026-10-18)"
---

# A merge leaves the demo stale, and nobody knows

The demo is built only when someone runs `up`. Merges change the code, and nothing brings the demo
along. When the demo breaks (its file deleted, the lock out of step, the code red), the only way to find
out is to open it.

## What changes
- A demo rebuild after each merge. This is the measured need the watcher task
  (rig-apphost-2026-09-23-a-demo-rebuilds-on-change-only-if-measured) asked for, but tied to merges
  rather than file changes.
- A freshness and failure line on the panel.
- The hygiene gate protects files the rig reads.

## Related
- rig-bridge-2026-09-28-a-branch-that-breaks-the-build-passes-review: with the gate from that task, the
  red build would have stopped at the merge.
- rig-apphost-2026-09-23-owner-commits-the-demo-files-in-pie-js-and-poster-gen: pie-js is done
  (22bd3ea, 851df09); poster-gen is open.
- The npm hook for parallel rooms forbids `npm install` in a room, so a room that edits package.json
  cannot update the lock. The rig has to regenerate the lock at merge time (`npm install
  --package-lock-only` in the integration tree), or the demo build has to fall back from `npm ci` to
  `npm install` when the lock is ignored by git.

## Merged from rig-apphost-2026-09-23-a-demo-rebuilds-on-change-only-if-measured.md (2026-10-13)

Source closed to `docs/TASKS/rejected/rig-apphost-2026-09-23-a-demo-rebuilds-on-change-only-if-measured.md` (full text preserved there).

The open question of the source (is a demo rebuilt on change, and is that visible in the panel) is the measured need this task states. `sk-follow-demos.timer` (sk-run `follow-demos`) is the base-branch follower; the panel row fresh / stale / build failed is this task's remainder.

### Source text

> # A demo rebuilds when its files change - only if a need is measured
>
> ## What to do
>
> Before building anything: count, over two weeks, how often an owner or a room calls `up`/`serve_for`
> just to see a change (sk-run logs `heavy mode=-x` lines with `verb=up` for `-demo`/`-pv-` stacks). If
> that is frequent, add an opt-in poll watcher per stack (debounced for MEGA's write bursts, one build
> at a time, `up -d --build` so a failed build keeps the last good containers). Also consider snapshotting
> the last accepted project file into the stack directory so the edge above cannot happen.
>
> ## Acceptance
>
> - A measurement is recorded here first; the watcher exists only if it justifies it.

## Audit 2026-10-26 (PARTLY)

Met: merge-triggered demo rebuild (finish.py demo follow, sk-run-stacks.sh demo_follow_one, test_a_project_demo_follows_its_base_branch). Remains, unchanged since the 2026-10-18 audit and re-checked 2026-10-26: no panel demo row with fresh / stale (N commits behind) / build failed (dash.html has only the raise/lower demo list), and the merge hygiene gate does not refuse a branch that deletes compose.demo.yaml or another rig-read file (no compose.demo.yaml name in rigcore/gate). Re-cut acceptance: (1) the panel demo row shows built commit, time and fresh/stale/build-failed; (2) the hygiene gate refuses the deletion of rig-read files by name; (3) one red branch on pie-js shows build failed with the old demo still up.
