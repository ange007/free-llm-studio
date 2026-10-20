---
id: rig-panel-52-an-unauthenticated-read-reaches-any-md-file-on-the-host
project: free-llm
source: measurement
severity: major
evidence:
  - "Found by an independent review agent auditing `review-server`, verified live 2026-09-13 from the
    hypervisor with no token: `GET /api/dash/task?project=free-llm&task=../../../../../root/keys`
    against `http://192.168.1.232:8099` returned `200` with the title and up to ~1400 characters of
    `/root/keys.md` on LXC 109. `write_refused()` gates the POST routes by design; GET routes are
    intentionally open, so nothing else stood between an arbitrary path and the response."
  - "`task_detail(project, task)` joined both query values into a path with plain `os.path.join`, no
    confinement to `PROJECTS_ROOT`. Read-only, `*.md`-only by the code's own shape - not arbitrary file
    read of any type - but not confined to the panel's own data either."
acceptance: "GET /api/dash/task cannot read a file outside <PROJECTS_ROOT>/<project>/docs/TASKS/,
  proven by re-running the exact traversal string above against the live host and getting 404, while a
  real task file under a real project still opens normally."
generated_by: measurement
---

# A read route with no token trusted its query verbatim

`review-server`'s GET routes are open by design - the panel's own data is meant to be readable without
the `X-Panel-Token` that guards writes. `task_detail()` took that design at face value and forgot the
other half: "open" was meant to mean *this rig's task files*, not every `.md` file the host process can
see. Fixed by confining both `project` and `task` to a bare filename with `os.path.basename()` before
either reaches `os.path.join` - discards any `/` or `..` the query carries, so the result can only ever
sit inside `PROJECTS_ROOT/<project>/docs/TASKS/`.

## Deployed and verified live, 2026-09-13

`rig/.panel-path-confine.py` (idempotent, `ast.parse`-checked, mode preserved, `.bak-panel52` kept)
applied to `/usr/local/bin/review-server` on LXC 109, service restarted. Confirmed:
- the traversal string above now returns `404`
- a real task (`rig-host-32-nothing-reboots-the-hypervisor`) still opens with full content

Same edit applied to the mirror, `devtools-stacks/host-scripts/review-server`, so a future redeploy from
this repo does not reinstate the hole.

## Found alongside, not yet acted on

The same review pass (scope: `review-server` + `panel.js`, commits `c7449d9~1..HEAD` (archive: «Wire ask_merge to a closed plan, guarded by real branch state…») plus the working
tree) surfaced three more things worth a separate look:

1. **The committed mirror does not boot as a page on its own.** `review-server:952` (committed) reads
   `PANEL_DEFAULTS.filter`, a name defined only in the *uncommitted* working-tree hunk of
   `devtools-stacks/review-panel/panel.js`. A deploy made strictly from `git show HEAD` would throw
   `ReferenceError: PANEL_DEFAULTS is not defined` at the top of the review page's script and render
   nothing. Live is fine only because the working-tree `panel.js` (not yet committed) is what is
   actually installed. Needs: commit the `panel.js` hunk, or nothing else in this repo may be safely
   redeployed from a clean checkout.
2. **`rig-host-29`'s `APP_HOST` fix landed in the mirror but not on 109.** The live file still hardcodes
   `192.168.1.247` at the site that commit made configurable; harmless on this rig (`/etc/rig.conf`
   agrees), real on a fresh one.
3. A sibling attribute (`taskGoHint`, `drawTasks()`) is escaped the same brittle way `taskReviewHint` was
   before `0956b1f` (archive) - not broken today (neither string holds a quote), one translation edit away from
   being the same bug again.

None of the three is a live security hole the way the path traversal was, so none were acted on in this
pass - they need their own task file if the deploy-drift problem (see also `rig-host-32/29` open work) is
picked up next.
