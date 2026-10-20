# -*- coding: utf-8 -*-
"""Two dispatches, 2026-09-07: pie-js phase 1 and the dead tariff-change flow in vicus.

Both prompts carry the browser and run tools as they actually are, because the measurement of the last
fifteen rooms says nine of them ended on a tool that does not exist or on a field the schema refuses.
"""
import json
import urllib.request

BASE = 'http://localhost:8000'
PROFILE_DEFAULT = '607ced88-ebae-48ff-b10b-6a09704d2ff6'

TOOLS = """
How things run here (measured, not advice):

* `install_deps(app)` fetches dependencies; `run_npm_script(app, script)` runs `test|build|lint|build:lib|
  build:types|test:vue2|test:coverage`; `run_e2e(app, spec)` runs Playwright **on the application host**.
  All of them take an optional `timeout` in seconds (60..1800) for a long run - that field is real now.
* The sandbox has **no browsers**: `npx playwright test` here dies at `browserType.launch`. `run_e2e` is the
  only way to run a browser suite.
* The browser tools you have are exactly: `browser_navigate`, `browser_get_state` (the page with its
  interactive elements numbered, screenshot on request), `browser_get_content` (text as markdown),
  `browser_click`, `browser_type`, `browser_scroll`, `browser_go_back`, `browser_get_storage`,
  `browser_set_storage`, `browser_list_tabs`, `browser_switch_tab`, `browser_close_tab`,
  `browser_start_recording`, `browser_stop_recording`. There is **no** console, network or evaluate tool -
  `browser_console_messages`, `browser_network_requests` and `browser_evaluate` return `Tool not found` and
  waste the step. For console errors or failed requests write a throwaway spec with page.on("console") and
  page.on("requestfailed"), run it with `run_e2e`, quote the counts it prints, then delete the spec.
* Open dev sites over **http**, never https: TLS is terminated in front and the app returns http asset
  addresses, so an https page blocks its own styles and scripts as mixed content.
* `[Errno 5] Input/output error` under `/workspace` is the NFS mount blipping, not a dead host: repeat the
  same read once, and if it fails twice write that in the task file and stop.
"""

PIEJS = """Continue the task `pie-js-02-refactor-to-modern-library` in `components/pie-js`, now at **phase 1**.

Phase 0 is closed and committed (`dd9c9dc` on branch `future`): gulp and node-sass are gone, the package
installs on node 22, and there is a vite library build with TypeScript and vitest over an npm workspace. The
gap you reported - `install` had no tool in front of it - is fixed: `install_deps(app="pie-js")` exists and
returns exit 0.

Read `components/pie-js/docs/TASKS/pie-js-02-refactor-to-modern-library.md` in full first; the plan, the four
settled decisions and the acceptance per phase are there.

**Phase 1 is the headless core, and only that.** `@pie-js/core` over Fabric.js v6, with no UI and no DOM
assumptions beyond a canvas:

* a document model that serialises to JSON and to SVG and loads back from either;
* history as a **command log** - undo/redo replay commands, not canvas snapshots, so memory does not grow
  with image size;
* tools as plugins: id, icon, panel schema, command handlers, registered the same way a third-party tool
  would be. If a built-in needs a private hook, the plugin API is wrong;
* the export pipeline: source -> operations -> target (`jpeg|png|webp|svg`, quality, max dimensions, size
  budget), usable **headless**, without the element;
* EXIF orientation honoured on load, and the large-image path (work on a downscaled preview, replay the
  operation log against the original at export) with the threshold you measured written down.

*Acceptance, and nothing else closes it:* `run_npm_script(app="pie-js", script="test:coverage")` printing
over 80% coverage for `packages/core`, plus one golden-image test per operation. Put the printed lines in the
task file as you go - a finding that is not in the file does not exist.

Boundaries: no UI in this phase (that is phase 2), no v2 features (redaction, templates, AI, video), no new
dependency without its bundle-size cost in your report, anything else you notice becomes its own task file.
**Do not commit** - leave the work in the tree on branch `future`.
""" + TOOLS

VICUS = """Take the task `vicus-tariff-53-change-flow-red` in `vicus`. Read
`vicus/docs/TASKS/vicus-tariff-53-change-flow-red.md` in full first: it already carries measurements from two
earlier runs, and repeating them is not progress.

What is known: the tariff-change tab does not render. A previous run reported "the sign-in page shows the
form but no tab content, 8 console errors including mixed content and a 404". Two of those are explained -
mixed content comes from opening https instead of http - so start by opening `http://vicus.now`, signing in
the way `tests/e2e/auth.setup.ts` does, and reading the panel page itself rather than the sign-in page.

What the task needs, in this order:

1. **The state of the page, measured.** Navigate, then `browser_get_state`: is the tariff list empty, is the
   button disabled, does the tab content exist in the DOM at all? Quote what you see.
2. **The requests, measured.** A throwaway spec run through `run_e2e` with listeners on console errors,
   failed requests and responses with status >= 400: how many console errors per load, and **was the
   tariffs request sent at all**. A request that never happens looks exactly like an empty state and reads
   to a person as "no data".
3. **The cause, in code, with file:line.** An earlier finding on the neighbouring flow was three lines
   taking the user's id from a storage path the application does not have; check that class of thing before
   assuming the API is at fault.
4. **The fix, narrow.** Only the files the cause names.
5. **Proof.** The e2e spec for this flow green through `run_e2e(app="vicus", spec=...)`, with the printed
   line in the task file, and the same page read again in the browser showing options in the list and the
   button enabled.

If the cause turns out to be outside this flow, write a separate task file for it rather than widening this
one. **Do not commit.**
""" + TOOLS


def start(task, project, workdir, prompt):
    payload = {
        'workspace': {'kind': 'LocalWorkspace', 'working_dir': workdir},
        'initial_message': {'role': 'user', 'content': [{'type': 'text', 'text': prompt}]},
        'agent_profile_id': PROFILE_DEFAULT,
        'max_iterations': 300,
        'stuck_detection': True,
        'autotitle': True,
        'tags': {'source': 'operator-dispatch', 'task': task, 'project': project},
    }
    request = urllib.request.Request(BASE + '/api/conversations', data=json.dumps(payload).encode(),
                                     headers={'Content-Type': 'application/json'}, method='POST')
    with urllib.request.urlopen(request, timeout=60) as response:
        created = json.load(response)
    print('%-42s %s' % (task, created.get('id')))


start('pie-js-02-refactor-to-modern-library', 'components/pie-js', '/workspace/components/pie-js', PIEJS)
start('vicus-tariff-53-change-flow-red', 'vicus', '/workspace/vicus', VICUS)
