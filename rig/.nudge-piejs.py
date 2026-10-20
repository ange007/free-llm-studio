# -*- coding: utf-8 -*-
"""Un-stick the pie-js room: the model keeps calling `file_editor` without `path`.

Measured in the room: eight rejected steps, four of them `file_editor` with `command` and `file_text` and no
`path`, four `think` with no `thought`. The stuck detector fired on the repetition, which is correct - the
room was looping on the same malformed call.

The fast lane (`plan`, minimax-m3) is fifteen to twenty-five times quicker per step than the alternatives and
it fixed five failing tests in a quarter of an hour, so the trade is worth making; this is the cost of it,
and the cheapest correction is to say the missing field out loud in the conversation.
"""
import json
import urllib.request

BASE = "http://localhost:8000/api"
CID = "6238edc1-ff36-41bd-ac78-c40bd5610606"

TEXT = """Stop and read this before your next call - eight of your steps were rejected, and always for the
same reason.

`file_editor` needs **`path`** in every call. You have been sending `{"command": "create", "file_text": ...}`
with the path written **inside** `file_text`. It must be its own field, and absolute:

```
file_editor(command="create", path="/workspace/components/pie-js/packages/core/src/__tests__/golden-image.test.ts", file_text="...")
```

`think` needs **`thought`**: `think(thought="...")`. An empty call is refused.

Where you are: the five failures are fixed and `run_npm_script(app="pie-js", script="test")` is green -
26 tests, 4 files, `EXIT:0`. Verified from outside the room, so you do not need to re-check it.

What is left in phase 1, in order:

1. coverage. `run_npm_script(app="pie-js", script="test:coverage")` prints **34.55%** of statements for
   `packages/core` right now; the acceptance is over 80%. The uncovered part is where the tests are missing,
   and the coverage table names the files - work from it rather than from guesses.
2. one golden-image test per operation (crop, rotate, flip, resize, finetune, filter): a small fixture in, an
   expected PNG out, compared with a tolerance.
3. the two decisions you were asked for and have not written down: `canvas@3` as a native dev dependency,
   and `.npmrc` with `legacy-peer-deps=true` which silences peer conflicts for the whole workspace - name the
   conflict it hides.

Write each measured line into `docs/TASKS/pie-js-02-refactor-to-modern-library.md` as you go, and keep
`PLAN-phase1.md` ticked. Do not commit."""

message = {"role": "user", "content": [{"type": "text", "text": TEXT}]}
request = urllib.request.Request(BASE + "/conversations/%s/events" % CID,
                                 data=json.dumps(message).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
with urllib.request.urlopen(request, timeout=120) as response:
    print("message posted:", response.status)

run = urllib.request.Request(BASE + "/conversations/%s/run" % CID, data=b"{}",
                             headers={"Content-Type": "application/json"}, method="POST")
with urllib.request.urlopen(run, timeout=180) as response:
    print("run:", response.status)
