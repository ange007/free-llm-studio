---
id: rig-repo-2026-09-29-patch-scripts-carry-whole-copies-of-the-files-they-patch
project: free-llm
source: measurement
severity: moderate
evidence:
  - "rig/ at origin/main: 891 files, 11.2 MB of a 35 MB tree. 8 patch scripts are over 200 KB (4.4 MB together) because they embed a whole copy of their target, e.g. rig/.validate-refused-is-not-a-fail.py (509 KB) and rig/.changed-files-gate-bridge.py (508 KB). The rig-change rule is exact anchors."
  - "Dead copies: rig/review-server (4,863 lines, from the first commit b32c6fb (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…»), unused), attic/model06/model-plan, rig/dash-page.html (a 71 KB snapshot)."
  - "Applied patch scripts outlive their use. The change already lives in git history; the script only adds noise for grep and for agents reading rig/."
acceptance: "(1) the rig-change skill says a patch script carries anchors plus replacement hunks or a unified diff, never a whole-file copy, and a test fails any new rig/.*.py over 100 KB; (2) scripts whose change is on origin/main and installed move to rig/applied/<yyyy-mm>/, and the 8 whole-copy ones become a one-line README naming their commit; (3) the dead copies are removed, and the commit says where their content lives; repo and rig/ sizes before and after go in the commit body."
generated_by: measurement
proposed_on: 2026-09-29
---

# Patch scripts carry whole copies of the files they patch

Owner, 2026-09-29: which other files should be optimised and split. Found while sizing bridge.py (rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app). Start once that one is under way, and move one piece per commit.

## Outcome (rig, 2026-09-29)

Commit `02fa17d` (archive: «chore: rig/ keeps live tools; applied patch scripts move to…») on `main` (push confirmed: `12dfde1..02fa17d main -> main` (archive: «file: a task too big for one room is split before code, not after…»)).

Remeasured at fix time (the evidence above was written at proposal time, same day, and had drifted by
one commit): `rig/` held 893 files / 11.16 MB (not 891 / 11.2 MB), and only 3 patch scripts were over
200 KB, not 8 - `.validate-refused-is-not-a-fail.py` (509 KB), `.changed-files-gate-bridge.py`
(508 KB), `.changed-files-gate-review-server.py` (392 KB), 1.4 MB together. A 4th,
`.rig-autodispatch-2026-09-27-breaker-replaces-cap-and-gap.py` (118 KB), was under the 200 KB bar the
evidence used but is the same whole-file-copy pattern and would have failed the new 100 KB test, so it
got the same treatment. Acceptance (2) is satisfied for these 4, not a literal 8.

1. **Inventory**: `rig/applied/INDEX.tsv`, 893 rows (path, kind, target, marker found y/n, add
   commit, current path). Classification method: for each `rig/.<slug>.py`, extract its `TARGET`
   default path and its idempotency-guard string (the literal it checks for before printing "already
   installed"), map the target's basename to the real repo file under `devtools-stacks/`, and check
   the guard string is actually present there on `origin/main` - not just that the slug appears
   somewhere (a task-file mention proves a task exists, not that the code shipped). Generic guards
   (`[Service]`, bare dates, common English phrases) were excluded even when the target file matched,
   to avoid false positives.
   Counts: 130 applied-patch (moved), 16 applied-kept-referenced (confirmed applied, kept in place -
   see below), 4 whole-copy-stubbed, 2 dead-copy-removed (a 3rd, `attic/model06/model-plan`, is outside
   `rig/` so outside this inventory's scope), 614 unapplied-or-unknown (left in place - a script this
   pass could not confirm shipped was not moved on a guess), 92 unclassified-not-moved (non-dot-named
   one-off scripts and assets - `.sql`, `.cjs`, `.ts`, `.txt`, no-leading-dot `.py`/`.patch` - this pass
   did not attempt to classify these; a follow-up task can), 28 live-tool, 7 other (notes/, applied/
   itself).
2. **130 applied patch scripts** moved (`git mv`, history preserved) to `rig/applied/2026-09/` (all
   were added in commit-month 2026-09, so one subfolder).
   **16 confirmed-applied scripts stay in `rig/`**: 5 because `tests/test_patch_scripts.py`'s
   `IDEMPOTENCY_CASES` opens them by their exact `rig/` path (untouched, per instructions); the rest
   because a file this task must not edit or was told not to touch cites them by path in a comment -
   `devtools-stacks/app-host-scripts/sk-worktree` (`.worktree-gc-can-finish.py`),
   `devtools-stacks/host-scripts/rig-hv-pull` (`.core-manifest-v2.py`,
   `.nothing-reboots-the-hypervisor-watchdog.py`, `.nothing-reboots-the-hypervisor-pvestatd-probe.py`),
   `devtools-stacks/host-scripts/rig-update` (`.rig-update.py`), `devtools-stacks/litellm/local_window.py`
   (`.the-local-model-has-one-window.py`, `.an-alias-route-has-a-window-the-lookup-can-read.py`),
   `devtools-stacks/litellm/providers.yaml` (`.github-copilot-quota-is-monthly-not-daily.py`),
   `devtools-stacks/oh-subagents/implementer.md` and its `openhands/` twin (`.snippet-lane-config.py`),
   and `devtools-stacks/oh-telegram/bridge.py` itself (`.a-budget-warning-that-could-never-fire.py`) -
   this last one is a comment in a file this task was told not to touch, so the reference was left as
   is rather than edited.
3. **4 whole-copy scripts** replaced with a one-line-ish README in `rig/applied/2026-09/` naming the
   fix commit (`4332c83` (archive: «feat: the gate checks changed files before review, and lints them…») for the first three, `e270a55` (archive: «fix: rig-autodispatch's daily cap and dispatch gap throttled real…») for the fourth) and the target each patched;
   the original content is recoverable via `git log --follow -- rig/.<name>.py`.
4. **3 dead copies removed** after grep found nothing else referencing them by path: `rig/review-server`
   (untouched since the first commit `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…»), superseded by `devtools-stacks/host-scripts/review-server`),
   `rig/dash-page.html` (its own would-be consumer, `rig/.a-held-room-is-not-a-plain-error.py`, already
   documented "`grep -rl dash-page.html devtools-stacks` finds nothing that serves it"), and
   `attic/model06/model-plan`. Content lives in git history (`b32c6fb` for the two `rig/` files).
5. `.claude/skills/rig-change/SKILL.md`: Patch discipline now states the anchors-not-whole-file rule
   and the `rig/applied/<yyyy-mm>/` move-once-shipped rule. `tests/test_patch_scripts_stay_small.py`
   fails any new `rig/.*.py` over 100 KB, no allow-list; largest one left live is 79 KB.

Sizes (`git ls-tree -r -l`): `rig/` 893 files / 11,704,674 bytes (11.16 MB) -> 892 files / 9,961,476
bytes (9.50 MB); whole repo 36,979,750 bytes (35.28 MB) -> 35,114,036 bytes (33.49 MB).

Tests: `python -m pytest tests -q --ignore=tests/tier2 --ignore=tests/tier3` - 1185 passed, 4 skipped,
6 failed both before and after this change (confirmed via a clean `git worktree add` at the pre-change
commit `12dfde1` (archive: «file: a task too big for one room is split before code, not after…»)) - `tests/test_the_notice_feed_repeats_itself.py` (5) and
`tests/test_a_closed_task_says_what_was_done.py` (1), pre-existing, unrelated to this task, not fixed
here.

Left for a follow-up, named rather than silently dropped: the 614 unapplied-or-unknown dot-patch
scripts and the 92 unclassified non-dot-named scripts/assets were not individually verified against a
live host or moved - this pass's automated marker check is a necessary conservative filter, not a
claim that everything left in `rig/` is still pending.
