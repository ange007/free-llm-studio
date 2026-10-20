# -*- coding: utf-8 -*-
"""Register the icons the chrome draws before the full set arrives - all of them, not the six I guessed.

The first attempt registered six names and the visual snapshot of the landing caught what that missed: the
dark-mode toggle's moon vanished (22 pixels, and the only reason it was noticed at all is that the spec
exists). `<b-icon icon="moon">` resolves `BIconMoon` from the global registry and renders **nothing** when it
is absent - no error, no warning.

So the list is now taken from the code instead of from memory: every literal icon name in `@foundation`'s
theme-core (navbar, nav menus, customizer, vue-select indicators) and in vicus's own views and navigation.
Twenty-eight components against the ~1300 of the full set - the panel still loads the rest on entry.
"""
import io

MAIN = "/opt/data/cloud/mega/Domains/vicus/resources/js/src/main.js"

# Taken from a sweep of icon="..." and icon: '...' across theme-core and vicus's own sources.
NAMES = [
    "activity", "arrow-up", "book", "briefcase", "cash-stack", "check-circle", "chevron-down",
    "chevron-left", "chevron-right", "file-earmark-richtext", "gear", "house", "journal-text", "kanban",
    "list", "list-ul", "moon", "people", "person", "pin", "pin-angle", "power", "question-circle",
    "receipt", "sun", "three-dots", "tools", "x",
]


def component(name):
    return "BIcon" + "".join(part.capitalize() for part in name.split("-"))


text = io.open(MAIN, encoding="utf-8").read()

OLD_IMPORT_START = "import {\n    BootstrapVue,"
old_start = text.index(OLD_IMPORT_START)
old_end = text.index("} from 'bootstrap-vue';", old_start) + len("} from 'bootstrap-vue';")

new_import = ["import {", "    BootstrapVue,",
              "    // The icons the chrome draws before the full set arrives. The list is a sweep of every",
              "    // literal `icon=` name in theme-core and in this app's own views - guessing it cost a",
              "    // vanished moon in the dark-mode toggle and a failed visual snapshot (2026-09-07). The",
              "    // other ~1300 icons load with the panel; see the route guard below.",
              "    BIcon,"]
new_import += ["    %s," % component(name) for name in NAMES]
new_import.append("} from 'bootstrap-vue';")
text = text[:old_start] + "\n".join(new_import) + text[old_end:]

OLD_REG_START = "Vue.component('BIcon', BIcon);"
reg_start = text.index(OLD_REG_START)
reg_end = text.index("\n\n", reg_start)
new_reg = ["Vue.component('BIcon', BIcon);"]
new_reg += ["Vue.component('%s', %s);" % (component(name), component(name)) for name in NAMES]
text = text[:reg_start] + "\n".join(new_reg) + text[reg_end:]

io.open(MAIN + ".bak-chromeicons", "w", encoding="utf-8").write(io.open(MAIN, encoding="utf-8").read())
io.open(MAIN, "w", encoding="utf-8", newline="\n").write(text)
print("  registered %d chrome icons plus BIcon" % len(NAMES))
