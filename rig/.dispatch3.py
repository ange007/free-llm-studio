"""Re-dispatch the two vicus tasks (2026-09-06, second attempt).

The first attempt died on infrastructure, not on the tasks: tariff-53 hit `[Errno 5] Input/output error` on
/workspace when the NFS mount hiccuped and concluded the host was gone; perf-52 reached the 300-iteration
cap after 13.1M tokens with nothing written down. So this brief adds three things the first one lacked: what
the previous run already left in the tree, what an I/O error actually means here, and an instruction to write
findings into the task file as they are found rather than at the end.
"""
import json
import urllib.request

BASE = 'http://localhost:8000'
PROFILE_DEFAULT = '607ced88-ebae-48ff-b10b-6a09704d2ff6'

HOW = """How things are run here — concretely:

* tests:  `sk-run tests vicus`      (serverkit-mcp: the `run_tests` tool, `app="vicus"`)
* e2e:    `sk-run e2e vicus [spec]` (`run_e2e`; `spec` narrows by filename substring)
* build:  `sk-run npm vicus build`  (`run_npm_script`)

Those three take `app="vicus"`. The `serverkit_app_*` family (`app_status`, `wake_app`, …) is a different
thing: it takes a numeric `app_id` of the hosting panel and has nothing to do with our projects. The first
attempt burned steps calling `serverkit_app_status app="vicus"` and getting a validation error each time.

**After a build, restart the app**: `docker compose restart app web` on the host — otherwise the browser
keeps the old bundle and you measure yesterday's code.

**`[Errno 5] Input/output error` on a path under `/workspace` is not a dead host.** /workspace is an NFS
mount of the application host, and it blips. Wait a few seconds and repeat the same read or write once. If it
fails twice in a row, write that into the task file and stop — do not conclude the host is unreachable and do
not spend the rest of the run probing the network. The host was up the whole time during the first attempt.

**Write into the task file as you go, not at the end.** Both runs of this task died with everything they had
learnt only in their own history. A finding that is not in `docs/TASKS/<task>.md` does not exist.

**The task's boundary is hard.** Only what the task names may be changed. Anything else you notice is a
separate task file in `docs/TASKS/`, not a fix in passing.

**Do not commit.** Leave the changes in the tree and write down what you measured."""

TASKS = [
    {
        'task': 'vicus-perf-52-bundle-budget-exceeded',
        'why': """`tests/e2e/bundle-size.spec.ts` fails on both budgets: `/uk` pulls 3745 KB of JS against a
3482 KB limit, and the entry file is 349 KB against 256 KB.

**The previous run left changes**: `git diff vite.config.ts` shows +36/-16 lines of chunking work that was
never verified by a build. Read that diff first and decide deliberately: keep it, extend it, or revert it. Say
in the report which you chose and why.

**First answer one question, before touching `manualChunks` at all**: the task file measured `vendor-editors`
at 537 KB on a public landing page, where editors have no business being. Something in the public tree imports
them statically. Find that import (`grep` for the editor packages under `resources/js/src/views/site`,
`landing`, and whatever the public router pulls in) and name the file and line. A lazy import there may be the
whole fix, and it is cheaper than any chunk arrangement.

One hard rule from the closed `vicus-build-51`: `@foundation/app-kernel` must never be forced into a chunk, or
every panel route dies at boot. The task file lists the three chunking variants already tried with their
numbers — read it before inventing a fourth.""",
    },
    {
        'task': 'vicus-tariff-53-change-flow-red',
        'why': """Three scenarios in `tests/e2e/tariff-change.spec.ts` are red, and were red before today's
build fixes as well.

**What the previous run found before it died**: all three time out trying to click the tab
`Зміна тарифу|Change tariff`. It also modified three files — `resources/js/src/views/admin/tariff-orders/Index.vue`,
`views/admin/tariffs/Index.vue`, `views/panel/tariff-orders/Index.vue` — without verifying anything, and left
artefacts in `test-results/`. Read `git diff` on those three first and decide whether they help or should go.

A tab that cannot be clicked is either not rendered, rendered under another label, or covered by something.
So the first step is not reading controllers but opening the page: console errors as a count, whether the
requests happened at all, and the visible text. The `ws-sites` skill has the exact recipe and the sign-in
snippet.

One trap: the development database is shared and `tariff-change` creates orders, so check whether the
scenarios depend on data left by earlier runs before you change the product.""",
    },
]

PROMPT = """Take the task `{task}` in the project `vicus`. This is the second attempt: the first one died on
infrastructure with nothing recorded.

{why}

The acceptance criterion is in the file itself: `vicus/docs/TASKS/{task}.md`. Read all of it.

{how}

If the task turns out to be bigger than one run, write what you have into the task file and propose a split
rather than doing half of it silently."""


def start(entry):
    payload = {
        'workspace': {'kind': 'LocalWorkspace', 'working_dir': '/workspace/vicus'},
        'initial_message': {
            'role': 'user',
            'content': [{'type': 'text',
                         'text': PROMPT.format(task=entry['task'], why=entry['why'], how=HOW)}],
        },
        'agent_profile_id': PROFILE_DEFAULT,
        'max_iterations': 300,
        'stuck_detection': True,
        'autotitle': True,
        'tags': {'source': 'operator-dispatch', 'task': entry['task'], 'project': 'vicus',
                 'attempt': '2'},
    }

    request = urllib.request.Request(
        f'{BASE}/api/conversations',
        data=json.dumps(payload).encode(),
        headers={'Content-Type': 'application/json'},
        method='POST',
    )

    with urllib.request.urlopen(request, timeout=60) as response:
        created = json.load(response)

    print('%s: %s' % (entry['task'], created.get('id')))


for item in TASKS:
    start(item)
