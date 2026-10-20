# -*- coding: utf-8 -*-
"""One import of one helper was costing the landing page a megabyte.

`showToast` lives in `@base/vendor-components/toastification`, but twenty-six files in vicus import it from
the package **barrel** - and that barrel is not a list of re-exports, it is a boot script: it registers
BootstrapVue's whole icon set (626 KB), and it ends with `if (typeof window !== 'undefined')
import('./codemirror')`, which pulls the 537 KB editors chunk. So every public page that shows a toast
downloaded both.

Measured today on `/uk`: 3622 KB against a 3482 KB budget, with `vendor-editors` 537 KB in the list.

What changes here:

* the twenty-six imports point at the module that actually holds `showToast`;
* what the barrel used to register on the way past is now registered on purpose in `libs/index.ts`
  (`perfect-scrollbar`, `overlay-scrollbars`, `vue-select`) - vicus already lists the others one by one;
* codemirror is registered with the panel, in the guard that already loads the heavy form-input plugins.

kontrl is untouched: it imports the barrel deliberately, in `components/index.js`, and keeps every
registration it has today.

And the tool that caused this gets its mapping fixed: `tools/migrate-imports.cjs` rewrites
`@base/vendor-components/toastification` **into** the barrel, which is how a barrel import ended up in
twenty-six files in the first place.
"""
import io
import os
import re

VICUS = "/opt/data/cloud/mega/Domains/vicus/resources/js/src"
BARREL = "@base/vendor-components"
TARGET = "@base/vendor-components/toastification"

changed = []
for root, _dirs, files in os.walk(VICUS):
    for name in files:
        if not name.endswith((".vue", ".ts", ".js")) or ".bak" in name:
            continue
        path = os.path.join(root, name)
        text = io.open(path, encoding="utf-8").read()
        if BARREL not in text:
            continue
        fixed = re.sub(r"(from\s*)(['\"])%s\2" % re.escape(BARREL), r"\1\2%s\2" % TARGET, text)
        if fixed != text:
            io.open(path, "w", encoding="utf-8", newline="\n").write(fixed)
            changed.append(os.path.relpath(path, VICUS))

print("  imports pointed at the module instead of the barrel: %d files" % len(changed))
for name in changed[:5]:
    print("    %s" % name)
if len(changed) > 5:
    print("    ... and %d more" % (len(changed) - 5))

LIBS = os.path.join(VICUS, "libs/index.ts")
libs = io.open(LIBS, encoding="utf-8").read()
ANCHOR = "import '@base/vendor-components/app-sidebar';"
ADDED = ("import '@base/vendor-components/app-sidebar';\n"
         "// Registered here on purpose. They used to arrive as a side effect of importing the\n"
         "// `@base/vendor-components` barrel for `showToast`, which also dragged in the icon set and the\n"
         "// code editor - a megabyte the public pages never use (measured 2026-09-07).\n"
         "import '@base/vendor-components/overlay-scrollbars';\n"
         "import '@base/vendor-components/perfect-scrollbar';\n"
         "import '@base/vendor-components/vue-select';")
if "vendor-components/vue-select" not in libs:
    if ANCHOR not in libs:
        raise SystemExit("  [!!] libs/index.ts has no app-sidebar import to anchor on")
    io.open(LIBS, "w", encoding="utf-8", newline="\n").write(libs.replace(ANCHOR, ADDED, 1))
    print("  libs/index.ts: overlay-scrollbars, perfect-scrollbar and vue-select are registered explicitly")

MAIN = os.path.join(VICUS, "main.js")
main = io.open(MAIN, encoding="utf-8").read()
OLD = """            import('@base/components/vue-form-inputs-plugins').then(({ initializeFormInputPlugins }) => {
                initializeFormInputPlugins();
            });"""
NEW = """            import('@base/components/vue-form-inputs-plugins').then(({ initializeFormInputPlugins }) => {
                initializeFormInputPlugins();
            });

            // codemirror registers a global component and touches `document` at import; it belongs to the
            // panel's code fields, not to a marketing page. It used to be loaded by the vendor-components
            // barrel on any page that imported `showToast`.
            import('@base/vendor-components/codemirror');"""
if "vendor-components/codemirror" not in main:
    if OLD not in main:
        raise SystemExit("  [!!] main.js guard is not what this patch expects")
    io.open(MAIN, "w", encoding="utf-8", newline="\n").write(main.replace(OLD, NEW, 1))
    print("  main.js: codemirror is registered with the panel")

TOOL = "/opt/data/cloud/mega/Domains/libs/@foundation/tools/migrate-imports.cjs"
tool = io.open(TOOL, encoding="utf-8").read()
BAD = "    '@base/vendor-components/toastification': '@base/vendor-components',"
GOOD = ("    // Deliberately absent: rewriting the toastification module into the barrel is what put a\n"
        "    // barrel import - and with it the icon set and the code editor - into twenty-six files of a\n"
        "    // public site. The module path is the correct one; the barrel is a boot script, not an index.")
if BAD in tool:
    io.open(TOOL, "w", encoding="utf-8", newline="\n").write(tool.replace(BAD, GOOD, 1))
    print("  migrate-imports.cjs: the mapping that caused this is gone")
