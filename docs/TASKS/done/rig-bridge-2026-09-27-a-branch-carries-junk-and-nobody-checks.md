---
id: rig-bridge-2026-09-27-a-branch-carries-junk-and-nobody-checks
project: free-llm
source: owner
severity: important
evidence:
  - "Owner, 2026-09-27: branches often carry junk; the review should check for stray files and artefacts."
  - "Seen in this rig:
    - five 600 MB `core.*` files from node (vitest) in pie-js-12's tree and nine in libs/@foundation/app-kernel;
    - `screenshot.png`, `PLAN-phase1.md` and `CREDITS.md` at pie-js-12's tree root;
    - pie-js-18's branch deleting 17,315 lines of unrelated asset packs and examples, which only the LLM
      reviewer caught, after 4 rounds;
    - `PROJECT-MAP.md` regenerations;
    - untracked `node_modules`/`dist` next to the work;
    - the pilot's new `.freellm/obs/` directory."
  - "Today nothing deterministic looks at WHAT a branch adds or removes. goal-watch commits the room's
    tree, the gate runs tests, and the LLM reviewer reads the diff - the most expensive and least reliable
    place to notice junk."
acceptance: "every room ending runs a hygiene check on the branch's diff against its base, with no model
  call, and it:
  (1) never commits the junk patterns in the first place;
  (2) lists on the card anything that got in anyway, or that the base already ignores (`git check-ignore
  --no-index`), plus binaries over 1 MB and mass deletions outside the paths the task touches;
  (3) makes a non-empty list a merge condition (the owner can overrule);
  (4) sends the list back through the auto-fix loop as one finding.
  Proven on a replay of pie-js-12's tree (core files, screenshot.png) and on pie-js-18's branch (the pack
  deletion flagged without the LLM reviewer)."
generated_by: owner
proposed_on: 2026-09-27
---

# A branch carries junk and nobody checks

## Three layers, cheapest first
1. **Do not commit it.** goal-watch's commit step skips a fixed junk set, overridable per project in
   `.freellm/hygiene`:
   - `core.[0-9]*`, `*.log`, `*.tmp`, `*.bak*`, `*.orig`, `*.rej`, `.DS_Store`, `Thumbs.db`;
   - `__pycache__/`, `.pytest_cache/`, `coverage/`, `node_modules/`, `.freellm/obs/`;
   - build outputs that the base ignores;
   - the rig's own regenerated `PROJECT-MAP.md` unless the task names it.
2. **Check the diff at the ending.** Against the base, flag:
   - files matching the set above, or ignored by the base's `.gitignore`;
   - binaries over 1 MB;
   - new files at the project root that are not config the project already has a pattern for;
   - **mass deletions**, meaning more than 20 files, or more than 2,000 lines, removed under directories the
     task's evidence and diff otherwise do not touch.
3. **Act on it.**
   - The card gets a section "сміття в гілці".
   - The merge gate treats a non-empty list as a failed condition; the owner can overrule.
   - Auto-merge requires an empty list.
   - The auto-fix loop sends it as one finding: "remove these from the tree / restore these deletions
     from the base".

The LLM reviewer is still asked about scope, but it is no longer the only line of defence against a
deleted directory.

## Outcome (2026-09-27)

Implemented in `devtools-stacks/oh-telegram/bridge.py` (live md5 `ceec4d46` -> `c3022bb4` -> `60c894b3`
after a same-day follow-up fix and a rebase past two other agents' unrelated bridge.py changes) and
`devtools-stacks/oh-telegram/goal-watch.py` (live md5 `a48cb588` -> `8fc20c4e`), both installed on 109
and restarted; no traceback in ten minutes of live logs afterward, existing passes (the stale-verdict
sweep) still ran clean.

- **Layer 1** (`junk_pathspecs`/`hygiene_junk_lines`, extended `LEFT_WORK_JUNK`): the fixed set from
  this task's own list, plus `.freellm/hygiene` per-project additions (and, for the ending check only,
  gitignore-style `!` un-ignore lines - a pathspec has no negation, so a commit-time skip cannot honour
  one). `PROJECT-MAP.md` is skipped when the room's own title/objective names it.
- **Layer 2** (`hygiene_scan_project`, called by `hygiene_check` once per branch head): one shell
  round-trip per project - `diff --name-status`/`--numstat` against the base (two-dot, the same
  convention every other merge-safety check in this file already uses), a binary's real size via
  `cat-file -s`, and the added/modified paths through `git check-ignore --no-index` with a temporary
  `core.excludesFile` built from the same pattern list - one call catches both "matches the junk set"
  and "the base's own `.gitignore` already excludes it". Also added, beyond the acceptance's own
  condensed wording but present in this file's own numbered list: new root files not matching a
  recognised config name (`HYGIENE_ROOT_CONFIG_ALLOW`), which is what actually catches a
  `screenshot.png` or `PLAN-*.md` dropped at the tree root.
- **Layer 3**: `merge_allowed()` gates on `hygiene_gate()` (a non-empty list blocks, `hygiene_overruled`
  lets the owner through it - wired onto the existing "overrule" button, no second button asked for);
  `automerge_conditions()` names it as its own check, so auto-merge inherits the same floor;
  `hygiene_auto_fix()` hands the whole list back through the fix loop as one `deliver_review` note,
  bounded by the same `AUTO_FIX_ROUNDS_MAX` a reviewer's own findings use. The card record
  (`hygiene_card_publish`) carries a `hygiene` key (`{ok, line, items}`) that `/api/card` already
  forwards as-is; Telegram's own card footer shows the same line. The browser panel does not render it
  yet - see "what the panel needs" below.

**Tests**: `tests/test_hygiene.py`, six cases (the five asked for, plus the root-file rule the pie-js-12
proof needed) - a junk-pattern hit, a base-ignored file, a >1 MB binary, a mass deletion outside the
touched paths, a new unrecognised root file, and a clean branch. Each builds a small real git repo (no
mocked git) and monkeypatches only `oh_post`, this file's one I/O seam, to run the same shell command
locally instead of through the canvas API. `rig/run-tests` does not exist on `origin/main`; ran directly
(`python3 tests/test_hygiene.py -v`) on 109, real git, real bash: 6/6 pass.

**Proof, pie-js-12 replay** (task rule: scratch repo, never the live tree): cloned
`/mnt/mega/components/pie-js` (read-only) into `/tmp/hygproof-pie-js-12`, branched from the real
`task/components-pie-js-pie-js-12-a-template-is-not--af4b7d15`, added two synthetic 2 MB `core.NNNNN`
files and a new root `screenshot-debug.png` (the tar's own `CREDITS.md`/`PLAN-phase1.md`/`screenshot.png`
turned out to already be identical in `future` itself - real project files, correctly not flagged), then
ran `hygiene_scan_project` against `future`. Found: `core.48213`/`core.51190` as both `junk` (pattern)
and `binary` (2.0 MB > 1 MB cap), `screenshot-debug.png` as `root_file`, plus - already present on that
real branch, not something this replay added - `PROJECT-MAP.md` as `junk` and a `packages` `mass_delete`
(42 files, 1367 lines). No model call anywhere in this pass; the live tree and the real repo were never
written to (verified clean before and after).

**Proof, pie-js-18 real branch** (read-only, no commit/reset/clean - a guarded `oh_post` refused any
command containing one): ran the diff check against the real
`task/components-pie-js-pie-js-18-switching-tool-aba-ea78bf37` against its base `future` in
`/mnt/mega/components/pie-js`. Found `mass_delete` on `packages` (42 files, 1,367 lines - the
`packages/core` type-declaration tree the branch drops, still present on the branch's current head;
smaller than the evidence's original 17,315 lines, most of which later fix rounds already restored),
`junk` on `PROJECT-MAP.md`, and `root_file` on a new `PLAN-tool-switching-fix.md` - all three with zero
LLM calls. A three-dot (merge-base) diff, tried first, missed the deletion entirely once `future` had
moved on past the branch's fork point; switching to two-dot (`"$BASE"..branch`, the convention every
other merge-safety check in this file already uses) is what surfaced it, and is now what
`hygiene_scan_project` uses.

**What the panel needs** (not touched here - another agent was editing `review-server`/`panel.js` at the
same time): the card JSON at `/api/card?cid=<id>` now carries a `hygiene` key -
`{"ok": bool, "line": "<summary>", "items": [{"project", "path", "kind", "what"}, ...]}` - the same shape
`preview`/`checks` already sit beside. A "сміття в гілці" section can read this directly: `ok=false`
(non-empty `items`) should render like a failed merge condition, listing each item's `project/path` and
`what`; a merge/automerge action already reads it through `merge_allowed()`/`automerge_conditions()`, so
the panel only needs to display it, not gate anything itself.

Not done: `.freellm/hygiene` overrides are additive-only for the commit-time skip (no negation there,
git pathspec magic cannot express one) - documented as a known limitation, not fixed, given the ending
check already honours negation lines through `check-ignore`.
