# -*- coding: utf-8 -*-
"""Continue pie-js phase 1 from the committed work in progress, with the five failures named.

One room at a time on purpose: with the subscription lane off at its purse ceiling, the agent tiers have two
usable free models and two concurrent rooms rate-limit each other - measured today, two rooms died with
`LLMRateLimitError` mid-run.
"""
import json
import urllib.request

BASE = 'http://localhost:8000'
PROFILE_DEFAULT = '607ced88-ebae-48ff-b10b-6a09704d2ff6'
TASK = 'pie-js-02-refactor-to-modern-library'

PROMPT = """Continue `pie-js-02-refactor-to-modern-library` in `components/pie-js`, phase 1. Your previous
run wrote the core and then hit its iteration limit; **the work is committed** as `927b6f7` on branch
`future`, so the tree is clean and you start from it. Read the end of
`components/pie-js/docs/TASKS/pie-js-02-refactor-to-modern-library.md` first - the state is written there,
measured, including what was fixed for you and what was not.

**Job one, before anything else: five failing tests.** `sk-run npm pie-js test` is `EXIT:1` with:

* `should be created empty` - `AssertionError: expected 100 to be 1`
* `should restore source metadata from JSON when no source image loaded` - `TypeError: Cannot read
  properties of null (reading 'set')`
* `loadFromJSON defaults orientation to 1` - the same TypeError
* `addObject adds and renders` - `TypeError: doc.canvas.createObject is not a function`
* `removeObject removes the object` - the same TypeError

These are disagreements between your tests and your own API, not environment problems: eleven other failures
**were** an environment problem (`FabricImage` imported with `import type` and used as a constructor) and
that one is already fixed. For each of the five, decide which side is right - the test or the
implementation - and say so in the task file in one line. `doc.canvas.createObject` in particular does not
exist in Fabric v6; if the document model needs a factory, it is yours to write, not Fabric's to provide.

**Then the acceptance, and nothing else closes the phase:**

* `run_npm_script(app="pie-js", script="test:coverage")` printing over **80%** coverage for `packages/core`,
  with the line quoted in the task file;
* one golden-image test per operation: a small fixture in, an expected PNG out, compared with a tolerance.
  Seven commands exist (crop, rotate, flip, resize, finetune, filter, base) - the base one needs no image.

**Two things you added need a decision written down, not silence:** `canvas@3` as a native dev dependency
(what breaks if it is not there, and is there a pure-JS path for the tests?), and `.npmrc` with
`legacy-peer-deps=true`, which silences peer conflicts for the whole workspace - name the conflict it hides
and whether it can be fixed instead.

`PLAN-phase1.md` is your own checklist with 1 of 12 items ticked. Keep it current: it is the only place a
reader can see how far the phase is.

Boundaries: no UI in this phase (that is phase 2), no v2 features, no new dependency without its cost in the
report, anything else you notice becomes its own task file. **Do not commit** - leave the work in the tree.

How things run here (measured, not advice):

* `install_deps(app)` fetches dependencies; `run_npm_script(app, script)` runs `test|build|lint|test:coverage`
  and friends; `run_e2e(app, spec)` runs Playwright **on the application host**. All take an optional
  `timeout` in seconds (60..1800).
* `file_editor` takes `command` (`view|create|str_replace|insert|undo_edit`), an absolute `path`, and
  `file_text` on create or `old_str`+`new_str` on a change. There is no `text` field, and no `read` tool -
  both cost you steps in the last run.
* `terminal` takes `command`; `think` takes `thought`. A call missing a required field ends the step.
* The sandbox has **no browsers**: `npx playwright test` dies at `browserType.launch`.
* `[Errno 5] Input/output error` under `/workspace` is the NFS mount blipping: repeat the read once, and if
  it fails twice write that in the task file and stop.
"""


def start():
    payload = {
        'workspace': {'kind': 'LocalWorkspace', 'working_dir': '/workspace/components/pie-js'},
        'initial_message': {'role': 'user', 'content': [{'type': 'text', 'text': PROMPT}]},
        'agent_profile_id': PROFILE_DEFAULT,
        # The last run needed 679 steps to get this far and was cut off at its limit; the remainder is
        # smaller and named, so 400 is generous rather than hopeful.
        'max_iterations': 400,
        'stuck_detection': True,
        'autotitle': True,
        'tags': {'source': 'operator-dispatch', 'task': TASK, 'project': 'components/pie-js',
                 'phase': '1-continued'},
    }
    request = urllib.request.Request(BASE + '/api/conversations', data=json.dumps(payload).encode(),
                                     headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            print('%s: %s' % (TASK, json.load(response).get('id')))
            return
    except Exception as error:                                            # noqa: BLE001
        print('create timed out (%s) - looking for the room' % error)

    listing = json.load(urllib.request.urlopen(BASE + '/api/conversations/search?limit=6', timeout=120))
    for conv in listing['items']:
        if (conv.get('tags') or {}).get('phase') == '1-continued':
            if conv.get('execution_status') == 'idle':
                run = urllib.request.Request(BASE + '/api/conversations/%s/run' % conv['id'], data=b'{}',
                                             headers={'Content-Type': 'application/json'}, method='POST')
                with urllib.request.urlopen(run, timeout=180) as response:
                    print('%s: %s (kicked: %s)' % (TASK, conv['id'], response.status))
            else:
                print('%s: %s (%s)' % (TASK, conv['id'], conv.get('execution_status')))
            return


start()
