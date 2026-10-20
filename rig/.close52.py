# -*- coding: utf-8 -*-
"""Close `vicus-perf-52`: the budget is met, and the whole suite is green for the first time.

The task is closed by run lines, not by the word done - and the run that closes it is the full e2e, because
the changes reach into the shared layer and into what loads at boot, which is exactly where a bundle fix
usually breaks something quietly.
"""
import io
import json
import os

ROOT = "/opt/data/cloud/mega/Domains/vicus/docs/TASKS/"
NAME = "vicus-perf-52-bundle-budget-exceeded.md"

NOTE = """

## Closed 2026-09-07 — what was actually loading, and why

The measurement that opened this task was right; the reason was not chunking. Four things loaded on **every**
page, including the marketing landing:

| what | how it got there | size |
|---|---|---|
| BootstrapVue's whole icon set (~1300 components) | `@base/vendor-components` barrel, imported in 26 files **for `showToast`** | 626 KB |
| codemirror + quill | the same barrel ends with `if (typeof window !== 'undefined') import('./codemirror')` | 539 KB |
| leaflet + vue2-leaflet | `@foundation/app-widgets/universal-table/components/Details.vue`, static import at module scope | 182 KB |
| laravel-echo + pusher-js | `libs/index.ts` imported `./websockets`, which opened the socket at boot; `$echo` is used in two panel views | 91 KB |
| sweetalert2 | registered in `libs/index.ts`; `$swal` has exactly one caller, a panel widget | 51 KB |

The barrel is the root of it: it is not a list of re-exports, it is a boot script. One helper function was
being paid for with a megabyte.

### What changed

* the 26 imports point at `@base/vendor-components/toastification`, and what the barrel used to register on
  the way past (`overlay-scrollbars`, `perfect-scrollbar`, `vue-select`) is now registered on purpose;
* codemirror, sweetalert2, the realtime client and the full icon set load in the route guard that already
  loaded the form-input plugins - i.e. on entry to `/panel` or `/admin`;
* `$echo` is installed from boot as a forwarding proxy, so a component that captured it early gets the live
  socket once it arrives and the silent stub until then;
* the map in `Details.vue` became five async components, and its marker icons stopped being assigned as
  **Promises** (`iconUrl: import('…png')`) - a default marker never had an image;
* the six icons the site draws are imported by name; the list came from a sweep of every literal `icon=` in
  theme-core and in this app (28 names). Guessing it cost a vanished moon in the dark-mode toggle, which
  `visual-landing.spec.ts` caught as 22 pixels;
* `vendor-core` holds the framework (vue, router, i18n, pinia, axios, vee-validate, @vueuse): it changes once
  a quarter while the entry chunk changes every deploy, and the entry budget exists to keep the first parse
  small;
* the `vendor-icons` group by hand is gone (it made `vendor-icons -> vendor-ui -> vendor-icons`, a circular
  pair of chunks), and 53 lines of unreachable chunk-splitting written by an earlier run were removed - every
  branch after the first `codemirror` match was dead by construction, and splitting a chunk the page loads
  anyway changes the number of files, not the number of bytes.

Also fixed on the way, in `@foundation/tools/migrate-imports.cjs`: it rewrote
`@base/vendor-components/toastification` **into** the barrel. That mapping is how a barrel import ended up in
26 files of a public site in the first place.

### The numbers

```
before:  /uk 3622 KB (budget 3482) · entry 350 KB (budget 256)
after:   sk-run e2e vicus bundle-size  ->  3 passed (8.9s)  ---EXIT:0---

chunks:  app 215.49 KB · vendor-core 290.23 KB · foundation 907.44 KB · vendor-ui 1205.42 KB
         (was: app 358.83 · foundation 1080.30 · vendor-ui 1323.97, with the icons and editors inside)
         echo 16.10 KB and pusher 75.04 KB now load with the panel, not with the landing
```

Nothing else moved, and this is the run that says so:

```
sk-run e2e vicus            ->  61 passed, 18 skipped   ---EXIT:0---   (the whole suite, first time green)
sk-run e2e vicus visual-landing ->  1 passed            ---EXIT:0---
sk-run npm kontrl build     ->  ---EXIT:0---   (the shared-layer changes reach kontrl too)
sk-run tests kontrl         ->  430 passed     ---EXIT:0---
sk-run tests vicus          ->  304 passed     ---EXIT:0---
```

### Left open on purpose

The locale messages (105 KB of JSON, both locales) are still eager in the shared i18n
(`base-state/i18n/utils.ts`, `import.meta.glob(..., { eager: true })`). Making them lazy changes **when**
messages become available, and kontrl renders its meta tags with `i18n.t(...)` at app creation - so it is a
boot-sequence change for two apps and belongs in its own task, not in this one.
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
    hits = 0
    for row in rows:
        if isinstance(row, dict) and str(row.get("id", "")).startswith("vicus-perf-52"):
            row["status"] = "done"
            hits += 1
    io.open(index, "w", encoding="utf-8", newline="\n").write(json.dumps(data, ensure_ascii=False, indent=2))
    print("index.json: %d entry set to done" % hits)

print("still open in vicus: %s" % ", ".join(sorted(f[:-3] for f in os.listdir(ROOT) if f.endswith(".md"))))
