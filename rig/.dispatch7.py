# -*- coding: utf-8 -*-
"""Restart project work: two rooms on the lane that answers, with the state each one starts from.

`kontrl-tariff-34` is re-dispatched rather than resumed: its room ran nine hours on `reasoning`, which by
then pointed at a model answering with non-text tokens, and a conversation keeps the lane it was created
with - so the room could not be rescued, only replaced. The profiles now point at `plan` (minimax-m3, 1.1 s
per call with a tool call), so a new room gets the working lane.

`foundation-test-11` is the second: it is measurable, it is not blocked on anybody's decision, and it is the
kind of work a room does well when the acceptance is a number.
"""
import json
import urllib.request

BASE = 'http://localhost:8000'
PROFILE_DEFAULT = '607ced88-ebae-48ff-b10b-6a09704d2ff6'

TOOLS = """
How things run here (measured, not advice):

* `install_deps(app)`, `run_npm_script(app, script)`, `run_tests(app, filter)`, `run_e2e(app, spec)` - all
  through the serverkit tools, all with an optional `timeout` in seconds (60..1800).
* `file_editor` needs `command` (`view|create|str_replace|insert|undo_edit`), an absolute `path`, and
  `file_text` on create or `old_str`+`new_str` on a change. There is no `text` field and no `read` tool.
* `terminal` needs `command`; `think` needs `thought`. A call missing a required field ends the step, and
  that is a whole step paid for and lost.
* The sandbox has no browsers: `npx playwright test` dies at `browserType.launch`. Use `run_e2e`.
* Open dev sites over http, never https.
* `[Errno 5] Input/output error` under `/workspace` is the NFS mount blipping: repeat the read once, and if
  it fails twice write that in the task file and stop.

Write every measured line into the task file **as you go**. A finding that is not in the file does not exist,
and four rooms in a row have finished leaving nothing behind. **Do not commit.**
"""

KONTRL = """Take `kontrl-tariff-34-benefits-not-editable` in `kontrl`. Read
`kontrl/docs/TASKS/kontrl-tariff-34-benefits-not-editable.md` in full first.

A previous room worked on this for ninety-seven steps and had to be discarded: it was running on a model that
started answering with non-text tokens, so nothing it produced can be trusted. Check `git status` in
`kontrl` before you start and say in the task file what you found there - if that room left edits, judge
them on their merits rather than assuming they are good or bad.

The defect: a tariff's list of benefits can be edited in English only, so a translated site has a selling
page nobody can translate. The rest of the form already has one language switch for the whole form (that
landed on 2026-09-06: a form whose text fields are mostly translatable gets a single selector at the top and
each translatable field carries a small language badge). The benefits list did not come along.

What the task needs:

1. **What the field is**, with file:line - the model, the migration, the form schema entry, the component
   that draws the list. Whether the column is translatable decides everything after it.
2. **What making it translatable costs**: if the storage is not translatable, the change includes a
   migration, and the task file must say what happens to the rows that already exist.
3. **The form** honours the form-level switch and carries the badge instead of growing its own selector.
   `libs/@foundation/app-widgets/composables/editFormMixin.ts` is where a form decides that
   (`isMultiLangForm`, `formSchema`); `components/vue-edit-form-inputs` draws it.
4. **Proof**: `run_tests(app="kontrl")` green - the baseline is 430 passed - the component suite green, and
   one `run_e2e` that opens the tariff form, switches the language and reads the benefits back in the second
   language. Quote the printed lines.

Boundaries: do not redesign the benefits editor, do not touch other fields of the form, and anything else you
notice becomes its own task file.
""" + TOOLS

FOUNDATION = """Take `foundation-test-11-inverted-coverage` in `libs/@foundation`. Read
`libs/@foundation/docs/TASKS/foundation-test-11-inverted-coverage.md` in full first - it carries the
measurement that opened it, and the numbers in it are what you are moving.

This is a shared layer: both kontrl and vicus import it, so every change has to be proven against **both**.
The suites as they stand: `run_tests(app="kontrl")` 430 passed, `run_tests(app="vicus")` 304 passed, and
`run_npm_script(app=..., script="test")` for the component packages.

Work in the order the task file sets out, and for each step write the printed line into the file. If you find
that the task's own framing is wrong - that the coverage is not where it says, or the numbers have moved -
say so with the new measurement instead of working around it.

Boundaries: no new dependency without its cost in the report; no refactor beyond what the task names;
anything else you notice becomes its own task file.
""" + TOOLS


def start(task, project, workdir, prompt, phase):
    payload = {
        'workspace': {'kind': 'LocalWorkspace', 'working_dir': workdir},
        'initial_message': {'role': 'user', 'content': [{'type': 'text', 'text': prompt}]},
        'agent_profile_id': PROFILE_DEFAULT,
        'max_iterations': 300,
        'stuck_detection': True,
        'autotitle': True,
        'tags': {'source': 'operator-dispatch', 'task': task, 'project': project, 'phase': phase},
    }
    request = urllib.request.Request(BASE + '/api/conversations', data=json.dumps(payload).encode(),
                                     headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            print('%-46s %s' % (task, json.load(response).get('id')))
            return
    except Exception as error:                                            # noqa: BLE001
        print('%-46s create timed out (%s)' % (task, str(error)[:40]))
    listing = json.load(urllib.request.urlopen(BASE + '/api/conversations/search?limit=8', timeout=120))
    for conv in listing['items']:
        if (conv.get('tags') or {}).get('phase') == phase:
            if conv.get('execution_status') == 'idle':
                run = urllib.request.Request(BASE + '/api/conversations/%s/run' % conv['id'], data=b'{}',
                                             headers={'Content-Type': 'application/json'}, method='POST')
                with urllib.request.urlopen(run, timeout=180) as response:
                    print('%-46s %s (kicked: %s)' % (task, conv['id'], response.status))
            else:
                print('%-46s %s (%s)' % (task, conv['id'], conv.get('execution_status')))
            return


start('kontrl-tariff-34-benefits-not-editable', 'kontrl', '/workspace/kontrl', KONTRL, 'tariff34-redo')
start('foundation-test-11-inverted-coverage', 'libs/@foundation', '/workspace/libs/@foundation',
      FOUNDATION, 'test11')
