---
id: rig-core-2026-09-29-step-30-panel-pages-become-files
project: free-llm
source: measurement
severity: important
depends_on:
- rig-core-2026-09-29-step-00-a-package-the-bridge-and-the-host-can-both-import
evidence:
- 'measured 2026-09-29 on origin/main 8b0cc14 (archive «fix - automerge_conditions() asks whether the review read the whole…») with python ast (docs/research/2026-09-29-rig-core-module-design.md
  section 2, 8): seven string constants hold ~5,260 lines of HTML/CSS/JS in review-server (PAGE_DASH 2,110, PAGE
  1,267, PAGE_TASKS 757, PAGE_PROVIDERS 742, PAGE_SETTINGS 314, HANDOVER_PAGE 45, ROOMS_PAGE 25).'
- Of 48 review-server commits since 2026-09-22, 27 edited page strings and 6 edited only page strings, yet each
  needed a Python edit and a service restart.
- The pages started as *-page.html files spliced into strings by rig/install.py (b32c6fb (archive «The rig, as it stands - gateway tooling, canvas, bridge, panel and the…»), 2026-09-10); page_body()
  substitutes three markers at serve time; static files already come from PANEL_STATIC=/usr/local/share/review-panel.
acceptance: The seven pages are devtools-stacks/review-panel/pages/*.html served through pages.page(name) with an
  mtime reload and the same page_body() markers, gate_fields_missing() and test_review_server_i18n.py read the page
  files, rig/install.py is retired, a page-only edit installed on 109 shows up on the next request with no review-server
  restart, and `rig/run-tests` tiers 1-3 plus `rig/panel-smoke` are green with every page's served HTML byte-identical
  to the pre-move response for the same fixtures.
generated_by: measurement
proposed_on: 2026-09-29
---

# Step 30: Panel pages become files

Part of `rig-panel-2026-09-29-the-panel-server-carries-its-whole-front-end-as-python-strings`; design `docs/research/2026-09-29-rig-core-module-design.md`.

The byte-identical served HTML is the proof that nothing changed: capture every page from tier-2
fixtures before and after the move.

`PANEL_PAGES` defaults to `/usr/local/share/review-panel/pages`. The tier-2 loader points it at the repo.
Taking the inline scripts out into `review-panel/js/` is optional and later.

## Closed 2026-09-29

Commit `63cdd10` (archive: «refactor: rig-core step 30 - panel pages become files»). The seven `PAGE_*`/`HANDOVER_PAGE`/`ROOMS_PAGE` string constants moved to
`devtools-stacks/review-panel/pages/{review,dash,tasks,providers,settings,handover,rooms}.html`,
served by a new `page(name)` loader (`PANEL_PAGES`, mtime-cached). review-server: 15,363 -> 10,113
lines. `gate_fields_missing()` reads `page("dash")` instead of the old `PAGE_DASH` global.
`rig/install.py` (the old splicer) is retired - replaced with a "superseded, stops" stub, the same
pattern already used for `rig/dash-page-sync.py`.

Proof:
- Extraction verified char-for-char equal to each constant's own content before removal, by a
  throwaway script that diffed the extracted file text against text sliced out of the original
  source the same way `rig/install.py` used to find it.
- Local before/after harness (git HEAD's review-server vs. the working tree, same stub canvas): all
  seven page bodies (`/`, `/dash`, `/tasks`, `/providers`, `/settings`, `handover_body()`,
  `rooms_page()`) byte-identical once each instance's own random panel token is normalised out;
  status codes and byte counts matched exactly.
- `rig/run-tests` tier 1 (Windows): 1256 collected both before and after - identical to a `git
  archive HEAD` checkout of the pre-move tree. 10 pre-existing failures reproduce unchanged on that
  same untouched parent checkout (6 in `test_the_notice_feed_repeats_itself.py` +
  `test_a_closed_task_says_what_was_done.py`, unrelated to pages; 4 in
  `test_oh_provision_guards_agent_canvas_while_a_room_runs.py`, "no mirror at
  /mnt/mega/free-llm/devtools-stacks" on this machine) - none of the ten touch review-server's pages
  or PANEL_PAGES. node --test (panel.js) 28/28.
- `rig/run-tests` tier 2: 32/32 passed. Tier 3 (Playwright): 50 passed, 2 skipped - matches the
  baseline in step 03's own Outcome exactly.
- Live on 109 (`ssh root@192.168.1.152 "pct exec 109 -- ..."`, tree carried by `git archive | ssh
  ... tee/tar`, same as steps 02/03): live `review-server` md5 checked equal to the parent commit
  before installing; the seven page files installed to `/usr/local/share/review-panel/pages/` with
  md5s equal to the repo; `review-server` swapped by temp file + `os.replace` keeping mode;
  `systemctl restart review-server` - active, no Traceback, no `gate_fields_missing()` warning.
  Live md5 now matches `63cdd10` (archive: «refactor: rig-core step 30 - panel pages become files»)'s `review-server` exactly.
- **Live before/after page diff, against real production data**: the pre-move `review-server`
  (`git`-archived at the parent commit) run as a second, temporary process on 109 on a different
  port, using the exact same real env as the live systemd unit (`PROJECTS_ROOT=/mnt/mega`,
  `CANVAS_URL=http://localhost:8000`, the real `LITELLM_URL`/`LITELLM_MIRROR`) and reading the same
  real `/var/lib/review-server/panel-token` file (so no token to normalise) - `/`, `/dash`, `/tasks`,
  `/providers`, `/settings` fetched from both and `cmp`-ed: all five **byte-identical**. The temporary
  process was stopped and its staging directory removed immediately after.
- `rig/panel-smoke` against the real live panel (`http://192.168.1.232:8099`): 0 findings.

Deviation: `rig-hv-pull`'s own comment ("same mechanics as `rig/install.py`") and three stale
`rig/*-page.html` source files plus `rig/applied/INDEX.tsv`'s entries for them are now out of date
(they described the retired splicer, not the new file-based pages) - left as-is rather than edited
in this move-only step; worth a small follow-up cleanup, not filed as its own task given how minor
it is.
