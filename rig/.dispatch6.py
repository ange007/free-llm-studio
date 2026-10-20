# -*- coding: utf-8 -*-
"""Continue pie-js phase 1: the golden images are written and three of them disagree with the core.

Naming the failures is what worked last time - the previous run closed five named tests in about fifteen
minutes on the `plan` lane. So this brief names three and nothing else.
"""
import json
import urllib.request

BASE = 'http://localhost:8000'
PROFILE_DEFAULT = '607ced88-ebae-48ff-b10b-6a09704d2ff6'
TASK = 'pie-js-02-refactor-to-modern-library'

PROMPT = """Continue `pie-js-02-refactor-to-modern-library` in `components/pie-js`, phase 1. Your last run
fixed the five failing document tests (they are green: 22 tests in `document.test.ts`) and started the
golden-image suite. Three of those are red, and they are the whole job now:

```
packages/core/src/__tests__/golden-image.test.ts
  × should test crop operation        AssertionError: expected 100 to be 50
  × should test resize operation      AssertionError: expected 100 to be 50
  × should test base operation (no-op) AssertionError: expected 1 to be 100
```

Measured from outside the room: `run_npm_script(app="pie-js", script="test")` gives **30 passed, 3 failed,
EXIT:1**.

Two of them expect a dimension to become 50 and it stays 100, and one expects 100 and gets 1 - so the
question in each case is whether the **operation** does not apply to the document, or the **test** measures
the wrong thing (a canvas that was never re-rendered, a preview instead of the original, a scale factor read
as a size). Decide per test, fix the side that is wrong, and write one line per test in the task file saying
which side it was. Do not weaken an assertion to make it pass: a golden image whose expectation was lowered
to match the code tests nothing.

Then finish the phase:

* every operation with a golden image: crop, rotate, flip, resize, finetune, filter (base needs no image);
* `run_npm_script(app="pie-js", script="test:coverage")` over **80%** for `packages/core` - it was 34.55%
  when the core had no tests around it; quote the printed line in the task file;
* the two decisions still unwritten: `canvas@3` as a native dev dependency, and `.npmrc` with
  `legacy-peer-deps=true` which silences peer conflicts for the whole workspace - name the conflict it hides.

Keep `PLAN-phase1.md` ticked as you go. **Do not commit.**

Tools, briefly: `file_editor` needs `command`, an absolute `path`, and `file_text` on create or
`old_str`+`new_str` on a change - there is no `text` field and no `read` tool. `think` needs `thought`.
`run_npm_script`/`install_deps`/`run_e2e` take an optional `timeout` in seconds. The sandbox has no
browsers, so `npx playwright test` cannot run here.
"""


def start():
    payload = {
        'workspace': {'kind': 'LocalWorkspace', 'working_dir': '/workspace/components/pie-js'},
        'initial_message': {'role': 'user', 'content': [{'type': 'text', 'text': PROMPT}]},
        'agent_profile_id': PROFILE_DEFAULT,
        'max_iterations': 400,
        'stuck_detection': True,
        'autotitle': True,
        'tags': {'source': 'operator-dispatch', 'task': TASK, 'project': 'components/pie-js',
                 'phase': '1-golden'},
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
        if (conv.get('tags') or {}).get('phase') == '1-golden':
            if conv.get('execution_status') == 'idle':
                run = urllib.request.Request(BASE + '/api/conversations/%s/run' % conv['id'], data=b'{}',
                                             headers={'Content-Type': 'application/json'}, method='POST')
                with urllib.request.urlopen(run, timeout=180) as response:
                    print('%s: %s (kicked: %s)' % (TASK, conv['id'], response.status))
            else:
                print('%s: %s (%s)' % (TASK, conv['id'], conv.get('execution_status')))
            return


start()
