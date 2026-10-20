# -*- coding: utf-8 -*-
"""Two more dispatches, 2026-09-07: the two defects the owner saw with their own eyes.

`kontrl-tariff-34` — the benefits list on a tariff is editable in English only, so a translated site has an
untranslatable selling page. `vicus-admin-54` — the admin panel has essentially no application settings; two
fields stand where a settings section should be.

The tool description is the same block the other two rooms got: nine of the last fifteen rooms died on a tool
that does not exist or a field the schema refuses, and that is a cost we pay per room until every prompt
carries the truth.
"""
import json
import urllib.request

BASE = 'http://localhost:8000'
PROFILE_DEFAULT = '607ced88-ebae-48ff-b10b-6a09704d2ff6'

TOOLS = """
How things run here (measured, not advice):

* `install_deps(app)` fetches dependencies; `run_npm_script(app, script)` runs `test|build|lint|build:lib|
  build:types|test:vue2|test:coverage`; `run_e2e(app, spec)` runs Playwright **on the application host**;
  `run_tests(app, filter)` is the PHP suite. All of them take an optional `timeout` in seconds (60..1800)
  for a long run - that field is real now.
* The sandbox has **no browsers**: `npx playwright test` here dies at `browserType.launch`. `run_e2e` is the
  only way to run a browser suite.
* The browser tools you have are exactly: `browser_navigate`, `browser_get_state` (the page with its
  interactive elements numbered, screenshot on request), `browser_get_content` (text as markdown),
  `browser_click`, `browser_type`, `browser_scroll`, `browser_go_back`, `browser_get_storage`,
  `browser_set_storage`, `browser_list_tabs`, `browser_switch_tab`, `browser_close_tab`,
  `browser_start_recording`, `browser_stop_recording`. There is **no** console, network or evaluate tool -
  `browser_console_messages`, `browser_network_requests` and `browser_evaluate` return `Tool not found` and
  waste the step. For console errors or failed requests write a throwaway spec with listeners on console and
  requestfailed, run it with `run_e2e`, quote the counts it prints, then delete the spec.
* Open dev sites over **http**, never https: TLS is terminated in front and the app returns http asset
  addresses, so an https page blocks its own styles and scripts as mixed content.
* `[Errno 5] Input/output error` under `/workspace` is the NFS mount blipping, not a dead host: repeat the
  same read once, and if it fails twice write that in the task file and stop.
"""

KONTRL = """Take the task `kontrl-tariff-34-benefits-not-editable` in `kontrl`. Read
`kontrl/docs/TASKS/kontrl-tariff-34-benefits-not-editable.md` in full first - it carries the measurement that
opened it.

The defect, as the owner sees it: a tariff's list of benefits can only be edited in English. The rest of the
form now has one language switch for the whole form (that landed yesterday: a form whose text fields are
mostly translatable gets a single selector at the top, and each translatable field carries a small language
badge). The benefits list did not come along - so a translated site has a selling page nobody can translate.

What the task needs:

1. **What the field is.** Find how benefits are stored and rendered (model, migration, the form schema entry,
   the component that draws the list) and quote file:line for each. Whether the column is a plain text column
   or a translatable one decides everything that follows.
2. **What it takes to make it translatable.** If the storage is not translatable, the change includes the
   migration and the model cast, and the task file must say what happens to rows that already exist.
3. **The form.** The list editor has to honour the same form-level language switch as the other fields, and
   carry the badge, rather than growing its own selector. `libs/@foundation/app-widgets/composables/
   editFormMixin.ts` is where the form decides that (`isMultiLangForm`, `formSchema`), and
   `components/vue-edit-form-inputs` is what draws it.
4. **Proof, in this order:** `run_tests(app="kontrl")` green (the baseline is 430 passed), the component
   suite green, and one e2e run that opens the tariff form, switches the language and reads the benefits
   list back in the second language. Put the printed lines in the task file.

Boundaries: do not redesign the benefits editor, and do not touch other fields of the form. Anything else you
notice becomes its own task file. **Do not commit.**
""" + TOOLS

VICUS = """Take the task `vicus-admin-54-settings-are-two-fields` in `vicus`. Read
`vicus/docs/TASKS/vicus-admin-54-settings-are-two-fields.md` in full first - the measurement that opened it is
there.

The defect, as the owner put it: the admin panel has practically no settings for the application as a whole.
What exists is two fields, where there should be a settings section a person can actually run the product
from.

This one is design as much as code, so the first deliverable is not a patch:

1. **What exists today.** List every setting the application already reads from configuration or the
   database, with file:line - mail, payments, tariffs, locales, branding, the site's public texts, whatever
   is there. That list is the honest inventory the task is missing.
2. **What an operator cannot do without.** From that inventory, propose the sections and the fields, and say
   for each whether it exists in code already (so the panel only has to expose it) or would be new
   behaviour. Write the proposal into the task file and **stop there for your first report** - the shape of
   an admin section is the owner's call, not yours.
3. Do not start building the whole thing. If one section is obviously safe and already backed by existing
   configuration (the locale list, say), you may implement that single section as the proof of the pattern,
   with `run_tests(app="vicus")` green (the baseline is 304 passed) and the page read back in the browser.

Boundaries: no new tables without saying so in the proposal, no changes to the public site in this task, and
**do not commit**.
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
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            created = json.load(response)
        cid = created.get('id')
    except Exception as error:                                            # noqa: BLE001
        print('%-46s create timed out (%s) - looking for it' % (task, error))
        cid = None

    # A create that outlasts the timeout still creates the room; it just stays `idle`. Find it and run it.
    listing = json.load(urllib.request.urlopen(BASE + '/api/conversations/search?limit=6', timeout=120))
    for conv in listing['items']:
        if (conv.get('tags') or {}).get('task') == task:
            cid = cid or conv['id']
            if conv.get('execution_status') == 'idle':
                run = urllib.request.Request(BASE + '/api/conversations/%s/run' % conv['id'], data=b'{}',
                                             headers={'Content-Type': 'application/json'}, method='POST')
                with urllib.request.urlopen(run, timeout=180) as response:
                    print('%-46s %s (kicked: %s)' % (task, conv['id'], response.status))
                break
            print('%-46s %s (%s)' % (task, conv['id'], conv.get('execution_status')))
            break


start('kontrl-tariff-34-benefits-not-editable', 'kontrl', '/workspace/kontrl', KONTRL)
start('vicus-admin-54-settings-are-two-fields', 'vicus', '/workspace/vicus', VICUS)
