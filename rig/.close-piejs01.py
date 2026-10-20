# -*- coding: utf-8 -*-
"""Close `pie-js-01-node-sass-eol`, and be explicit about the half of its acceptance that no longer applies.

The task existed because the package could not be installed: node-sass 4.14 builds a native binding through
node-gyp and fails on node 22. That is fixed and proven. Its acceptance also asked that "the styles still
build", and that clause cannot be met as written: phase 0 of the refactor deleted the gulp pipeline rather
than porting it, so there is no SCSS build to keep working. `src/scss/main.scss` is still in the tree and is
now dead code until the element gets its own styling, which is phase 2 of `pie-js-02`.

Closing it with that written down is more honest than leaving a solved blocker open, and more honest than
claiming an acceptance that was overtaken by the design.
"""
import io
import json
import os

ROOT = "/opt/data/cloud/mega/Domains/components/pie-js/docs/TASKS/"
NAME = "pie-js-01-node-sass-eol.md"

NOTE = """

## Closed 2026-09-07

node-sass and gulp are both gone from the package - `grep node-sass\\|gulp package.json packages/*/package.json`
returns nothing - and the install that used to fail is green:

```
sk-run install pie-js   ->  added 242 packages in 6s   ---EXIT:0---
sk-run npm pie-js build ->  built in 71ms              ---EXIT:0---
```

The second half of the acceptance, "and the styles still build", is **not** satisfied, and cannot be as
written: phase 0 removed the gulp + node-sass pipeline instead of porting it, so there is no SCSS build left
to preserve. What that leaves behind, written down so it is not discovered later as a surprise:

* `src/scss/main.scss` (the 2020 stylesheet) has no compiler pointed at it and is dead code in the tree;
* `build/pie-js.css` is the 2020 output, still served - it is what `http://pie-demo.now` shows;
* the new packages have no styles at all yet. `<pie-editor>` is meant to carry its own CSS behind shadow DOM
  with a token set (`--pie-accent`, `--pie-radius`, …), which is phase 2 of
  `pie-js-02-refactor-to-modern-library`.

So the blocker this task named is gone, and the styling question moved - it did not disappear.
"""

path = ROOT + NAME
text = io.open(path, encoding="utf-8").read()
if "Closed 2026-09-07" not in text:
    io.open(path, "w", encoding="utf-8", newline="\n").write(text + NOTE)

done = os.path.join(ROOT, "done")
os.makedirs(done, exist_ok=True)
os.rename(path, os.path.join(done, NAME))
print("moved to done/: %s" % NAME)

index = ROOT + "index.json"
if os.path.exists(index):
    data = json.load(io.open(index, encoding="utf-8"))
    rows = data if isinstance(data, list) else data.get("tasks") or []
    for row in rows:
        if isinstance(row, dict) and str(row.get("id", "")).startswith("pie-js-01"):
            row["status"] = "done"
    io.open(index, "w", encoding="utf-8", newline="\n").write(json.dumps(data, ensure_ascii=False, indent=2))
    print("index.json updated")

print("still open here: %s" % ", ".join(sorted(f[:-3] for f in os.listdir(ROOT) if f.endswith(".md"))))
