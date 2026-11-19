---
id: rig-apphost-2026-11-08-a-red-runs-screenshots-are-kept-with-the-run
severity: critical
priority: P0
project: free-llm-studio
status: proposed
source: owner-report
estimate_h: 4
files: devtools-stacks/app-host-scripts/sk-run, devtools-stacks/app-host-scripts/proj-test, devtools-stacks/app-host-scripts/rig-apphost-gc, tests/test_run_screenshots_are_kept_2026_11_08.py
check: rig/slot-test <slot> tests/test_run_screenshots_are_kept_2026_11_08.py
evidence:
  - "2026-11-08 on VM 105: 314 Playwright failure shots (test-failed-*.png) under /var/lib/rig-slots (142 in pie-js__cln2, 69 in pie-js__uimerge2, 67 in pie-js__uimerge), each in the run's dist/playwright-element/<test dir>/; a slot is deleted after SLOT_IDLE_HOURS=24, and the shots with it."
  - "The panel shows no screenshot anywhere: rigcore/panel has no reader of them; a red run reaches the card only as text (test_fail_excerpt, rigcore/gate/tests.py)."
  - "Agents' before/after shots sit in ad-hoc directories (2026-11-08: /opt/data/projects/.agent-trees/pie-ui-shots-1108/{after,after2,more}), known only from the agent's report."
acceptance: "tests/test_run_screenshots_are_kept_2026_11_08.py (new) fails before the change and passes after it: a red e2e run (sk-run's e2e verb in a room tree, and proj-test in a slot) copies its test-failed-*.png into /var/lib/rig-artifacts/<project>/<room or slot key>/<run stamp>/ with an index.json mapping each file to its test title, at most 30 files a run; a tree's .freellm/shots/*.png are collected the same way; the gc removes runs older than ARTIFACT_KEEP_DAYS (7) and the oldest beyond ARTIFACT_MAX_GB (2); the rest of the sk-run and gc tests stay green."
---

# A red run's screenshots are kept with the run

Playwright writes a screenshot for every failing e2e test, but it lands in the run's tree or test slot and goes when that is removed; nothing
ties it to the room, the task or the run, and the panel shows none (evidence 1, 2). Agents' own before/after shots have no place at all (3).

## What changes

1. One store on the app host: `/var/lib/rig-artifacts/<project leaf>/<key>/<UTC stamp>/` (key = the room's tree id, or the slot name for
   proj-test), with `index.json`: `[{file, test, spec, kind: "failure" | "agent"}]`. A small shared helper (bash, beside sk-run's helpers)
   does the copy so sk-run and proj-test do not each write their own.
2. After an e2e run that failed: copy `dist/playwright-element/*/test-failed-*.png` (the test title from the directory's error-context.md
   heading, else the directory name), at most 30 a run.
3. A tree's `.freellm/shots/*.png` (git-ignored; the convention agents are told to use for before/after shots) are copied with
   `kind: "agent"` on the same pass.
4. `rig-apphost-gc`: remove runs older than `ARTIFACT_KEEP_DAYS` (7), then the oldest until the store is under `ARTIFACT_MAX_GB` (2).
5. Tell agents: the always-on rooms' skill `00-defaults.md` (and its canvas twin, byte-identical) gets one line: "screenshots you take to
   show a change go to `.freellm/shots/`".

## How to verify

`rig/slot-test <slot> tests/test_run_screenshots_are_kept_2026_11_08.py`: a fake tree with two failure dirs and one agent shot is
collected with the right index; a third run past the cap is trimmed by the gc.

## Out of scope

Showing them (the panel task that depends on this one), traces and videos, Telegram.
