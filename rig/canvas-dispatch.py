"""Hand two queued tasks to the canvas agent.

Why by API and not through the Telegram bridge: the bridge binds one topic to one conversation and is
built for a person typing. This is a dispatch of work that already exists as a task file with a
measurable acceptance — the agent needs the file, not a conversation.

Two at once, not more: that is the concurrency the stack is tuned for (see `OH_MAX_CONCURRENT_RUNS`
in the rig notes), and the two chosen tasks live in **different projects**, so their `sk-run` verifies
do not queue behind each other.

No worktree, deliberately: the operator and I both work the canonical tree, and a third place to
merge from would cost more than it saves today. The instruction below therefore says explicitly what
the agent must not do — commit — because verifying and committing is the operator's half of this
arrangement.


Three things about the canvas API, established by experiment on 2026-09-04 (each one cost a 422/409):

* `initial_message.content` is a **list of content parts** (`[{"type": "text", "text": ...}]`), not a
  string;
* `agent_profile_id` is **required**: without it, 422 "One of agent, agent_settings, or agent_profile_id
  must be provided". List the profiles with `curl localhost:8000/api/agent-profiles`. Note that
  `frontend` has **no serverkit** — a task under it cannot run the tests;
* `POST /run` after creation gives a **409**: a conversation with an initial message starts itself.

To run: copy to LXC 109 and run `python3 canvas-dispatch.py` (it talks to localhost:8000).
"""
import json
import urllib.request

BASE = 'http://localhost:8000'

TASKS = [
    {
        'project': 'kontrl',
        # backend: reasoning + serverkit — this task needs test runs
        'profile': 'da2e0ab1-934e-40fc-8514-1e09da813209',
        'task': 'kontrl-test-19c-admin-api',
        'why': (
            'The admin area is 9% covered (4 of 47 routes), and that is exactly where the '
            'irreversible actions are: deleting a user, changing a role, editing a tariff, '
            'platform settings.'
        ),
    },
    {
        'project': 'vicus',
        # default: reasoning + serverkit + context7 — a UI task, but e2e still goes through sk-run;
        # the `frontend` profile is wrong here precisely because it has no serverkit
        'profile': '607ced88-ebae-48ff-b10b-6a09704d2ff6',
        'task': 'vicus-ux-48-dashboard-and-contacts',
        'why': (
            'The first screen after sign-in offers no action at all (five counters, zero buttons), '
            'and the contacts page does not even have a heading.'
        ),
    },
]

PROMPT = """Take the task `{task}` in the project `{project}`.

{why}

The acceptance criterion is in the file itself: `{project}/docs/TASKS/{task}.md`. Read all of it,
including the "Rules" and "What to measure" sections: they record why it is this way and a few lessons
already paid for.

How work is done here:

* **runs go through `sk-run`** (`tests {project}`, `e2e {project}`, `npm {project} build`). Without a
  green run the task is not closed; the word "done" does not count;
* **do not commit.** Leave the changes in the tree and write down what you measured — verifying and
  committing is mine. This is not distrust but a split: I hold the runs of both projects and the queue,
  so the merge is mine too;
* **the note is mandatory.** Append to the end of the task file what was done, with the numbers before
  and after. If something did not work out, write what exactly and where you got stuck: that is worth
  more than the finished part;
* **a test must be able to fail.** Before leaving a test in place, break the behaviour it checks and make
  sure it goes red. Then restore it. A test that cannot fail is worse than no test;
* found an unrelated defect — that is a **separate task** in `docs/TASKS/`, not a fix inside this one.

If the task turns out to be bigger than one run, say so and propose a split rather than doing half."""


def start(entry):
    payload = {
        'workspace': {'kind': 'LocalWorkspace', 'working_dir': f'/workspace/{entry["project"]}'},
                #  is a list of content parts, not a string - the API says so with a 422.
        'initial_message': {
            'role': 'user',
            'content': [{'type': 'text', 'text': PROMPT.format(project=entry["project"], task=entry["task"], why=entry["why"])}],
        },
        'agent_profile_id': entry['profile'],
        'max_iterations': 300,
        'stuck_detection': True,
        'autotitle': True,
        'tags': {'source': 'operator-dispatch', 'task': entry['task'], 'project': entry['project']},
    }

    request = urllib.request.Request(
        f'{BASE}/api/conversations',
        data=json.dumps(payload).encode(),
        headers={'Content-Type': 'application/json'},
        method='POST',
    )

    with urllib.request.urlopen(request, timeout=60) as response:
        created = json.load(response)

    conversation = created.get('id')
    print(f'{entry["task"]}: {conversation}')

    run = urllib.request.Request(f'{BASE}/api/conversations/{conversation}/run', data=b'', method='POST')

    try:
        with urllib.request.urlopen(run, timeout=60) as response:
            print('  run:', response.status)
    except Exception as error:  # noqa: BLE001 - the id is what matters; a failed start is reported
        print('  run failed:', error)


for item in TASKS:
    start(item)
