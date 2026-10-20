# -*- coding: utf-8 -*-
"""One decisive experiment: is the icon set retained by my own dynamic import, or by something else?

Comment out the panel's `import('bootstrap-vue/esm/icons')` and build. If `vendor-ui` falls to ~642 KB, the
set is kept only by that import and the fix is about how it is split. If it stays at 1324 KB, something else
in the static graph pulls all 1300 icons and that is what has to be found first.

`--restore` puts the import back.
"""
import io
import sys

PATH = "/opt/data/cloud/mega/Domains/vicus/resources/js/src/main.js"
text = io.open(PATH, encoding="utf-8").read()

LIVE = """            try {
                const { BootstrapVueIcons } = await import('bootstrap-vue/esm/icons');
                Vue.use(BootstrapVueIcons);
            } catch (error)"""

PROBE = """            try {
                // PROBE 2026-09-07: temporarily disabled to see who keeps the icon set in the graph
                // const { BootstrapVueIcons } = await import('bootstrap-vue/esm/icons');
                // Vue.use(BootstrapVueIcons);
            } catch (error)"""

if "--restore" in sys.argv:
    if PROBE not in text:
        raise SystemExit("  the probe is not in place")
    io.open(PATH, "w", encoding="utf-8", newline="\n").write(text.replace(PROBE, LIVE, 1))
    print("  restored the dynamic icon import")
else:
    if LIVE not in text:
        raise SystemExit("  the dynamic import is not what this probe expects")
    io.open(PATH, "w", encoding="utf-8", newline="\n").write(text.replace(LIVE, PROBE, 1))
    print("  probe in place: no full icon set anywhere in the app")
