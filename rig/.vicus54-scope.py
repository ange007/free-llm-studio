# -*- coding: utf-8 -*-
"""Start the vicus room and narrow it before it starts inventing.

`vicus-admin-54` says the admin has two settings and the product needs more. Left as it is, that invites a
room to design a settings page out of imagination. The measurable version of the same task is an inventory:
**what does the code already read that the admin cannot set** - every `setting(...)`, `config(...)` fallback
and hardcoded constant that a person would reasonably want to change. That list is a finding either way, and
whatever is on it is defensible; anything not on it is a product decision and belongs to a person.
"""
import json
import urllib.request

BASE = "http://localhost:8000/api/conversations/df8f6633-38c9-40ae-988f-3ac9f94f0349"
TEXT = """Before you add anything, make the list. The task's own measurement is that
`Api/Admin/Settings/SettingsController::getInputs` declares one tab with two inputs - so the question is not
"what settings would be nice", it is **what does vicus already read that nobody can set**.

Work it in this order and write each step into the task file as you go:

1. Find what the code consumes: every `setting(`, `config(` with a fallback, and the constants in
   `app/` and `resources/` that a person would reasonably change (titles, contacts, limits, feature flags,
   integration endpoints). Quote file:line for each.
2. Find what the admin can set today: read `getInputs` in full and list the tabs and inputs it declares.
3. The difference between the two lists **is** the task. Anything read by the code and missing from the admin
   is in scope. Anything on neither list is a product decision - write it in the task file as a suggestion
   and do not build it.
4. Add the missing ones through the shared settings store the two existing inputs already use, with the same
   validation shape, and say in the file what each one controls.

Proof: `sk-run tests vicus` stays green (the baseline is in the task file), plus one `run_e2e` that opens the
settings page, changes one new field, reloads and reads it back.

Nobody is going to answer questions - if something is ambiguous, decide it, write the decision and its reason
into the task file, and carry on. Do not commit."""


def post(path, body):
    request = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=240) as response:
        return response.status


print("message:", post("/events", {"role": "user", "content": [{"type": "text", "text": TEXT}]}))
print("run:", post("/run", {}))
