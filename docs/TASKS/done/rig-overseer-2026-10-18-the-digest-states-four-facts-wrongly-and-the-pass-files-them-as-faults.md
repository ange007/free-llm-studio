---
id: rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults
project: free-llm
source: measurement
severity: moderate
depends_on: []
evidence:
  - "Lane aliases listed as deployments. Gateway spend log, last 24 h, read on 2026-10-18 (psql on 104, read-only): rows whose `model` column is a lane alias exist only as failures - `model=review model_group=review failure 4`, `model=reasoning model_group='' failure 1`, no success row at all - because a call that never routed is filed under the alias while a success carries the deployment. So Block B (rig-overseer:467-500) shows `reasoning 811 req 811 failed`, `reasoning 37/37`, `code 26/26` by construction. Drafts built on it: rig-overseer-2026-09-24-investigate-the-reasoning-..., 2026-10-06-fix-routing-metadata-..., 2026-10-08-reconcile-code-lane-health-... Same mechanism as the open rig-model-2026-09-22-the-spend-log-has-four-answers-for-who-served-this-call."
  - "Fault counters with the wrong labels. model-health writes `client_faults.day` over SLOW_HOURS=24 (rolling) and `.window` over the widest FAST_STEPS step (360 min) (devtools-stacks/litellm/model-health:100-102,563-581,593); the digest prints them as 'today' and 'in the window' (rig-overseer:456). '2 today, 0 in the window' at 20:40 UTC is consistent (2 in 24 h, none in the last 6 h) but reads as a contradiction. Drafts: 2026-09-19 (open) and 2026-10-15-fix-proxy-fault-counter-discrepancy-..."
  - "'Task files touched' is blind and reads mtime. task_movement (rig-overseer:324-351) lists only the rig repo's own docs/TASKS and docs/TASKS/done by mtime. Rooms mostly work tasks of other projects whose files live in those projects' trees (vicus/docs/TASKS/done/vicus-e2e-60-twenty-eight-red-after-yesterdays-work.md exists; the digest of 10-01 reported it as having no task file), and a checkout, merge or MEGA sync rewrites mtime for every file it touches, so ten files all show '4h 56m ago'. Drafts: 2026-10-01-create-task-files-..., 10-12-reconcile-task-file-inactivity-..., 10-15-investigate-identical-timestamps-..., 10-16-investigate-why-no-task-files-..."
  - "A deliberate shortcut reads as a missing probe. model-guard gives lanes with an identical head and litellm_params one probe and files the others with `answered_by` (devtools-stacks/litellm/model-guard:215-232,595-596,786-787); the LANES line prints 'same head+params as code - not re-probed' and the pass reads it as a gap. Drafts: 2026-09-25-make-plan-lane-probe-..., 2026-10-01-add-independent-probe-for-review-lane-... (filed 8 passes running)."
  - "Cost: 10 of the 20 untracked drafts triaged on 2026-10-18 come from these four lines, and each took a person a verification."
acceptance: "The digest built from the live files has: (1) no Block B row whose key is a lane alias (those failures are one line, 'failed before a deployment answered: N'); (2) the fault counts labelled with their real windows (`last 24 h` and `last <window_minutes> min`, read from health.json); (3) either no 'task files touched' line or one that counts commits to docs/TASKS across the rig repo and the project repos from git, not mtime; (4) the lane line for a shared probe reading 'probed once for <lanes> (same request)'. Proven by feeding the pass the digests of 2026-10-01, 10-08, 10-15 and 10-16: it files no finding of these four kinds."
generated_by: claude
proposed_on: 2026-10-18
priority: P2
estimate_h: 2
triage: "2026-10-19: items 1, 3 and 4 built and installed (merge ff0bc1c8 (archive: «Merge branch 'fix/overseer-drafts' into ship/ov»); host-scripts/overseer_facts.py, tests/test_overseer_digest_facts.py): lane aliases leave Block B as one line, task-file commits are read from git, a shared probe reads probed once for <lanes>. Item 2 is partly open: the fault counts name the 24 h window but the width of the fast window is not in health.json until the core writes client_faults.window_minutes (rig-model-2026-10-19-client-faults-name-the-window-they-count, a free-llm-core change). Awaiting live proof: the next two nightly passes (first 20:40 on 2026-10-19) must file none of the four kinds; the 10-01, 10-08, 10-15 and 10-16 digests are not kept"
---

# The digest states four facts wrongly and the pass files them as faults

The ASK prompt already tells the model that blocks have different windows and that `usd 0` is normal. That
rule is written for the reader, but the digest itself still prints four things in a way that looks like a
contradiction. Each one produced a draft every few nights (`Seen again` lines up to pass 8). The fix is to
state the fact correctly in the digest, not to add more warnings to the prompt.

## What to do

1. Block B: split the rows whose key is a lane alias (`reasoning`, `code`, `plan`, `review`, `bulk`, ...)
   out of the by-deployment list and print their failures as one line.
2. Print the client-fault counts with their windows from `health.json` (`windows.slow_hours`, the
   `window_minutes` used), not 'today' / 'in the window'.
3. Replace 'task files touched' with `git log --since` over docs/TASKS of the rig repo and the project repos
   (the panel already knows the project roots), or drop it; add to the ASK rules that a room's task file
   lives in its own project's tree.
4. Print a shared lane probe as one probe answering several lanes.

## Implementation (2026-10-19, branch fix/overseer-drafts - not installed yet)

`host-scripts/overseer_facts.py`, wired into `build_digest`; tests in `tests/test_overseer_digest_facts.py` (a digest built from
fixture files, one test per fact).

1. Block B: a row whose key is a name in guard.json's `lanes`, `floors`, `usable_lanes` or `recommended_lane` leaves the ranked list;
   one line states `failed before a deployment answered: N (R req filed under a lane alias: reasoning 811, ...)`, and the
   "attributed to NO deployment" residual no longer double-counts them.
2. Fault counts print `N in the last <windows.slow_hours> h, M in the last <client_faults.window_minutes> min`. **Partly open:**
   model-health (core) does not write `client_faults.window_minutes`, and `windows.fast_minutes` is the widest window any ROUTE needed,
   not the one the client count covers, so until the core writes it the line says "in the fast window (its width is not in this
   health.json)". Filed as rig-model-2026-10-19-client-faults-name-the-window-they-count (a core change: fix in free-llm-core, then re-pin).
3. "Task files touched" is gone. `TASK FILE COMMITS IN THE LAST 24 h` is `git log` over `docs/TASKS` at the HEAD of the rig repo and
   every project repo under `PROJECTS_ROOT` that has one (one level, or two for a grouping directory): drafted / queued / closed /
   rejected per repo. The ASK rules say a room's task file lives in its own project's tree.
4. LANES: a lane with `answered_by` prints `answered by <lane>'s probe (same request, asked once)`; the probing lane prints `probed once
   for <lanes> (same request)`; the guard's "not re-probed" wording never reaches the digest.

Not proven here: the acceptance's "feed the pass the digests of 2026-10-01, 10-08, 10-15, 10-16" - those digests are not kept, so the
four lines are proven on fixtures shaped like them. Proof after install: the next two nightly passes file none of the four kinds.
