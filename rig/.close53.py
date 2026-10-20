# -*- coding: utf-8 -*-
"""Close `vicus-tariff-53-change-flow-red`: the fix is in, and the run says so from this side too.

The dispatched room reported it was already fixed. That is a report; this is the measurement, taken by the
operator against the same spec, plus the move to done/ and the index entry - a task is not closed by the word
"done".
"""
import io
import json
import os

ROOT = "/opt/data/cloud/mega/Domains/vicus/docs/TASKS/"
NAME = "vicus-tariff-53-change-flow-red.md"

NOTE = """

## Verified by the operator, 2026-09-07

```
sk-run e2e vicus tariff-change
  4 passed (20.3s)
  ---EXIT:0---
```

Both readings agree: the four specs of the flow pass, and the room's own probe run reported 0 console errors
and 0 failed requests on the page. The select carries Free/Start/Growth/Pro, the button is enabled, and the
history reads as text rather than raw jsonb.

The bundle budget stays open in `vicus-perf-52-bundle-budget-exceeded`; it was measured again today and is
not affected by this flow.
"""

path = ROOT + NAME
text = io.open(path, encoding="utf-8").read()
if "Verified by the operator, 2026-09-07" not in text:
    io.open(path, "w", encoding="utf-8", newline="\n").write(text + NOTE)

done = os.path.join(ROOT, "done")
os.makedirs(done, exist_ok=True)
os.rename(path, os.path.join(done, NAME))
print("moved to done/: %s" % NAME)

index = ROOT + "index.json"
if os.path.exists(index):
    data = json.load(io.open(index, encoding="utf-8"))
    rows = data if isinstance(data, list) else data.get("tasks") or []
    hit = 0
    for row in rows:
        if isinstance(row, dict) and row.get("id", "").startswith("vicus-tariff-53"):
            row["status"] = "done"
            hit += 1
    io.open(index, "w", encoding="utf-8", newline="\n").write(json.dumps(data, ensure_ascii=False, indent=2))
    print("index.json: %d entry set to done" % hit)
else:
    print("index.json: none in this project")

print("still open here: %s" % ", ".join(sorted(f[:-3] for f in os.listdir(ROOT) if f.endswith(".md"))))
