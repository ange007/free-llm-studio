"""Send a follow-up into a running canvas conversation, instead of starting a new one.

Cheaper than a fresh dispatch (the agent keeps what it already read and wrote) and honest: the first
attempt is not thrown away, it is corrected.

Written after the first dispatch of 04.09.2026, where both agents stopped short and one of them,
lost about how to run anything, edited **auth routes it had never been asked to touch**. So the
follow-ups below say two things the first prompt did not: exactly how a command is run here, and that
work outside the task's own files is not acceptable even when it looks like an improvement.

    python3 canvas-followup.py            # on LXC 109
"""
import json
import urllib.request

BASE = 'http://localhost:8000'

HOW_TO_RUN = """How things are run here — concretely, because both attempts tripped over this:

* tests:  `sk-run tests <project>` (the argument after the project is a filter, e.g. `tests kontrl Admin`)
* e2e:    `sk-run e2e <project>`
* build:  `sk-run npm <project> build`

Through serverkit-mcp these are the corresponding tools; there is no other way to run anything on the
application host, and there is no point looking for one. `sk-run` is an allow list, so an arbitrary
command will not go through, and that is deliberate."""

BOUNDARY = """**The task's boundary is hard.** Only what this task names may be changed. If something
nearby looks wrong, that is a **separate task** in `docs/TASKS/`, not a fix in passing. One attempt
already changed the authentication routes in a project where it was meant to edit two pages; changes like
that are rolled back whole, together with the useful part."""

FOLLOWUPS = [
    {
        'id': '57e9f695-f07b-4e80-aa12-f22efdc51ce0',
        'text': f"""You stopped at a `ModelNotFoundException` about a role — and the cause is not the test
but an assumption.

The development database is **already seeded**: the roles `admin`, `root` and `user` exist there.
`Role::create(['name' => 'admin'])` against such a database either fails on uniqueness or creates a
second role with the same name and a different `guard_name`. What is needed is `firstOrCreate` with the
same guard the application uses (`auth:api` → guard `api`), and do not mix
`Spatie\\Permission\\Models\\Role` with `App\\Models\\Role` — pick one and stay with it.

Three more things before closing:

1. **remove the debugging lines** — `\\Log::error('Role creation failed', ...)` in
   `UsersControllerTest::makeAdmin()` must not stay in the suite;
2. **a docblock in every test file**: one or two sentences on **what it protects**, not a retelling of
   the method's name. The model to follow is `tests/Feature/Middleware/SecurityHeadersTest.php`;
3. **every admin test checks both sides**: that the action works for whoever is allowed, **and** that it
   is refused for whoever is not. One side is a happy-path test, not an access test.

{HOW_TO_RUN}

{BOUNDARY}

When `sk-run tests kontrl Admin` is green, append a note to the end of the task file with the before/after
numbers (`route-coverage.cjs` over `api/admin`) and stop. Do not commit.""",
    },
    {
        'id': '00a54858-c7f9-4017-8cb5-40bcb478f6de',
        'text': f"""Stop and start again: the changes you made in `routes/api.php` and
`playwright.config.ts` have been **rolled back**. They had nothing to do with the task — that was about
two panel pages, not about authentication.

{BOUNDARY}

The task itself (`vicus/docs/TASKS/vicus-ux-48-dashboard-and-contacts.md`) is about the interface, and it
can be done without running anything except the build and e2e at the end:

1. **`/panel/dashboard`** — right now it has five counters and **no buttons at all**. The product exists
   for one first move: drafting a specification. Put that action on the first screen and, while the
   counters are at zero, a short list of steps. The model to follow is in the neighbouring product:
   `kontrl/resources/js/src/views/panel/dashboard/Index.vue`, the "Quick start guide" block;
2. **`/panel/contacts`** — it does not even have a heading (the only such page), and the empty state says
   "Select a contact to start chatting" without saying **where contacts come from**. Add a heading and an
   honest empty state. If a contact only appears after a shared task, say exactly that.

Strings go through i18n (`resources/js/src/libs/i18n/locales/{{uk,en}}.json`), both languages required.

{HOW_TO_RUN}

At the end: `sk-run npm vicus build`, then `sk-run e2e vicus` — with no new failures. Then the note at the
end of the task file, and stop. Do not commit.""",
    },
]


def send(entry):
    payload = {
        'role': 'user',
        'content': [{'type': 'text', 'text': entry['text']}],
    }

    request = urllib.request.Request(
        f'{BASE}/api/conversations/{entry["id"]}/events',
        data=json.dumps(payload).encode(),
        headers={'Content-Type': 'application/json'},
        method='POST',
    )

    with urllib.request.urlopen(request, timeout=60) as response:
        print(entry['id'][:8], 'message:', response.status)

    run = urllib.request.Request(f'{BASE}/api/conversations/{entry["id"]}/run', data=b'', method='POST')

    try:
        with urllib.request.urlopen(run, timeout=60) as response:
            print('  run:', response.status)
    except Exception as error:  # noqa: BLE001 - a 409 just means it is already running
        print('  run:', error)


for item in FOLLOWUPS:
    send(item)
