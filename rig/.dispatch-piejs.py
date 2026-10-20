"""Hand the pie-js refactor to a canvas agent (2026-09-07).

One conversation, not several: the phases build on each other, and phase 0 gates everything (until node-sass
is gone the package cannot even be installed). The brief says what the rig can run and what a report has to
contain, because the last three dispatches showed that a run which reports in prose reports nothing.
"""
import json
import urllib.request

BASE = 'http://localhost:8000'
PROFILE_DEFAULT = '607ced88-ebae-48ff-b10b-6a09704d2ff6'
TASK = 'pie-js-02-refactor-to-modern-library'

PROMPT = """Take the task `{task}` in `components/pie-js`. The whole plan is in
`components/pie-js/docs/TASKS/{task}.md` — read all of it before touching anything; it carries the
measurements, the four decisions already made, the phases and the acceptance for each.

The short version of what it is: pie-js becomes a maintained, MIT, framework-agnostic image editor with a
complete UI — the thing the open-source landscape is missing (Filerobot is React/vanilla only and on a beta
line, tui.image-editor has not been released in about five years, Pintura is commercial). Fabric.js v6 as the
engine, a headless core plus a `<pie-editor>` web component with shadow DOM and CSS tokens, thin adapters for
Vue/React/Svelte/Angular, and two layouts — mobile and desktop — that are the same component.

**Start with phase 0 and stop there for your first report.** The package does not install today: node-sass
4.14 cannot compile on node 22, so `sk-run install pie-js` fails. Until gulp and node-sass are replaced by a
vite library build, nothing else in this task can be measured, and a phase without a run line is not closed.

How things are run here:

* dependencies:  `sk-run install pie-js`
* build/test:    `sk-run npm pie-js build` · `sk-run npm pie-js test` · `sk-run npm pie-js lint`
* the toolchain is already declared: `.rig/toolchain` says `node22` (the allowlist also has node20, node24)

Those go through the serverkit MCP tools (`run_npm_script`, and the same wrapper for `install`). There is no
other way to run node on the application host, and no point looking for one.

`[Errno 5] Input/output error` on a path under `/workspace` is not a dead host — it is the NFS mount
blipping. Wait a few seconds and repeat the same read or write once; if it fails twice, write that in the
task file and stop.

**Write into the task file as you go**, not at the end: what you changed, the command you ran and the line it
printed. A finding that is not in `docs/TASKS/{task}.md` does not exist. **Do not commit** — leave the work
in the tree.

The plan's boundaries are hard: no v2 features (redaction, templates, AI, video), no new dependency without
its bundle-size cost in the report, and anything else you notice becomes a separate task file rather than a
fix in passing.

If phase 0 turns out to be bigger than one run, say so and propose the split rather than doing half of it
silently."""


def start():
    payload = {
        'workspace': {'kind': 'LocalWorkspace', 'working_dir': '/workspace/components/pie-js'},
        'initial_message': {
            'role': 'user',
            'content': [{'type': 'text', 'text': PROMPT.format(task=TASK)}],
        },
        'agent_profile_id': PROFILE_DEFAULT,
        'max_iterations': 300,
        'stuck_detection': True,
        'autotitle': True,
        'tags': {'source': 'operator-dispatch', 'task': TASK, 'project': 'components/pie-js'},
    }

    request = urllib.request.Request(
        f'{BASE}/api/conversations',
        data=json.dumps(payload).encode(),
        headers={'Content-Type': 'application/json'},
        method='POST',
    )

    with urllib.request.urlopen(request, timeout=60) as response:
        created = json.load(response)

    print('%s: %s' % (TASK, created.get('id')))


start()
