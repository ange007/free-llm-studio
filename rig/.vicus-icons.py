# -*- coding: utf-8 -*-
"""Take BootstrapVue's icon set off the landing page.

Measured today, after giving the icons a chunk of their own: `vendor-ui` was 1269 KB because it held two
different things - 642 KB of components and **626 KB of icons** (138 KB gzipped). Both were in the entry's
static graph, so every visitor of `/uk` downloaded roughly thirteen hundred icon components to look at three.

The site needs six names, and they are enumerable: `house`, `journal-text` and `question-circle` come from
the site navigation, `three-dots` from the shared vertical-nav header, `x` and `chevron-down` from
`vue-select`'s indicators. Those are imported by name, so Rollup keeps only them. The full set is loaded with
the panel, in the same route guard that already loads the heavy form-input plugins - and awaited there, so a
panel page never paints an empty icon slot.

Everything else on the site that looks like an icon is `feather-icon`, a different library, and is untouched.
"""
import io

MAIN = "/opt/data/cloud/mega/Domains/vicus/resources/js/src/main.js"
VITE = "/opt/data/cloud/mega/Domains/vicus/vite.config.ts"

main = io.open(MAIN, encoding="utf-8").read()

OLD_IMPORT = "import { BootstrapVue, BootstrapVueIcons } from 'bootstrap-vue';"
NEW_IMPORT = ("import {\n"
              "    BootstrapVue,\n"
              "    // The six icon components the public site renders, by name. The other ~1300 arrive with\n"
              "    // the panel: see the route guard below. Measured 2026-09-07: the whole set is 626 KB of\n"
              "    // the 1269 KB `vendor-ui` chunk, and the landing was downloading all of it.\n"
              "    BIcon,\n"
              "    BIconChevronDown,\n"
              "    BIconHouse,\n"
              "    BIconJournalText,\n"
              "    BIconQuestionCircle,\n"
              "    BIconThreeDots,\n"
              "    BIconX,\n"
              "} from 'bootstrap-vue';")

OLD_USE = "Vue.use(BootstrapVue);\nVue.use(BootstrapVueIcons);"
NEW_USE = ("Vue.use(BootstrapVue);\n"
           "\n"
           "// `<b-icon icon=\"house\">` resolves `BIconHouse` from the global registry, so a name that is not\n"
           "// registered renders nothing at all - silently. That is why this list is explicit and why the\n"
           "// panel gets the complete set before its first paint rather than after it.\n"
           "Vue.component('BIcon', BIcon);\n"
           "Vue.component('BIconChevronDown', BIconChevronDown);\n"
           "Vue.component('BIconHouse', BIconHouse);\n"
           "Vue.component('BIconJournalText', BIconJournalText);\n"
           "Vue.component('BIconQuestionCircle', BIconQuestionCircle);\n"
           "Vue.component('BIconThreeDots', BIconThreeDots);\n"
           "Vue.component('BIconX', BIconX);")

OLD_GUARD = """    router.beforeEach((to, from, next) => {
        const needsPlugins = /^\\/(panel|admin)(\\/|$)/.test(to.path);

        if (needsPlugins && !pluginsLoaded) {
            pluginsLoaded = true;

            import('@base/components/vue-form-inputs-plugins').then(({ initializeFormInputPlugins }) => {
                initializeFormInputPlugins();
            });
        }

        next();
    });"""

NEW_GUARD = """    let iconsLoaded = false;

    router.beforeEach(async (to, from, next) => {
        const needsPlugins = /^\\/(panel|admin)(\\/|$)/.test(to.path);

        if (needsPlugins && !pluginsLoaded) {
            pluginsLoaded = true;

            import('@base/components/vue-form-inputs-plugins').then(({ initializeFormInputPlugins }) => {
                initializeFormInputPlugins();
            });
        }

        // The complete icon set, awaited: the panel names icons from data (navigation entries, table
        // actions), so the registry has to be full before the page paints. The deep path is deliberate -
        // `bootstrap-vue` itself is statically imported above, and a dynamic import of the same module
        // cannot be moved into a chunk of its own.
        if (needsPlugins && !iconsLoaded) {
            iconsLoaded = true;

            try {
                const { BootstrapVueIcons } = await import('bootstrap-vue/esm/icons');
                Vue.use(BootstrapVueIcons);
            } catch (error) {
                // A failed chunk must not cost the route: the six site icons stay registered either way.
                console.error('the icon set did not load', error);
            }
        }

        next();
    });"""

for old, new, what in ((OLD_IMPORT, NEW_IMPORT, "the import"),
                       (OLD_USE, NEW_USE, "the registration"),
                       (OLD_GUARD, NEW_GUARD, "the route guard")):
    if old not in main:
        raise SystemExit("  [!!] %s is not what this patch expects - nothing changed" % what)
    main = main.replace(old, new, 1)

io.open(MAIN + ".bak-icons", "w", encoding="utf-8").write(io.open(MAIN, encoding="utf-8").read())
io.open(MAIN, "w", encoding="utf-8", newline="\n").write(main)
print("  main.js: the site registers six icons, the panel loads the rest")

vite = io.open(VITE, encoding="utf-8").read()
OLD_GROUP = "'vendor-icons': ['bootstrap-vue/esm/icons', 'bootstrap-icons'],"
NEW_GROUP = ("// The icon set is no longer grouped by hand: it is reached only through the panel's\n"
             "                        // dynamic import, and Rollup gives it its own chunk. Grouping it made\n"
             "                        // `vendor-icons -> vendor-ui -> vendor-icons`, a circular pair of chunks.\n"
             "                        'vendor-icons': ['bootstrap-icons'],")
if OLD_GROUP in vite:
    io.open(VITE + ".bak-iconsgroup", "w", encoding="utf-8").write(vite)
    io.open(VITE, "w", encoding="utf-8", newline="\n").write(vite.replace(OLD_GROUP, NEW_GROUP, 1))
    print("  vite.config.ts: the hand-made icon group is gone")
else:
    print("  vite.config.ts: the icon group is already not what it was - left alone")
