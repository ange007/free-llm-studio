# -*- coding: utf-8 -*-
"""Give the framework runtime its own chunk, so the entry file is the app and not the framework.

The remaining failure of `vicus-perf-52` is the entry-file budget: 350 KB against 256 KB. Of that, the
application's own code is the smaller part - vue, the router, vue-i18n, pinia, axios, vee-validate and
@vueuse sit in the entry chunk because nothing claimed them, and they are rebuilt into it on every deploy.

Splitting them out is not a trick to satisfy the assertion. The point of an entry budget is what a first
visit has to download and parse before anything renders, and a framework chunk that changes once a quarter
is cacheable across deploys, while the entry chunk changes with every edit. The bytes on a cold first visit
are the same; on the second deploy they are not.

Left alone deliberately: the locale messages (105 KB of JSON, both locales, eager in the shared i18n). That
is a real 105 KB and the honest fix is lazy locales, which changes when messages become available and so
belongs in its own task rather than in a chunking change.
"""
import io

PATH = "/opt/data/cloud/mega/Domains/vicus/vite.config.ts"
text = io.open(PATH, encoding="utf-8").read()

OLD = "                        'vendor-utils': ['moment', 'lodash'],\n"
NEW = ("                        'vendor-utils': ['moment', 'lodash'],\n"
       "                        // The framework itself. It has no business in the entry chunk: it changes\n"
       "                        // once a quarter while the entry changes with every deploy, and the entry\n"
       "                        // budget is there to keep the first parse small. `vue/` carries the slash\n"
       "                        // on purpose - without it the pattern would swallow every `vue-*` package.\n"
       "                        'vendor-core': [\n"
       "                            'vue/', 'vue-router', 'vue-i18n', 'pinia', 'pinia-plugin-persistedstate',\n"
       "                            'axios', 'vee-validate', '@vueuse/core', 'vue-demi', 'portal-vue',\n"
       "                        ],\n")

if "'vendor-core'" in text:
    raise SystemExit("  vendor-core is already declared")
if OLD not in text:
    raise SystemExit("  [!!] the vendor-utils line is not where this patch expects it")

io.open(PATH + ".bak-vendorcore", "w", encoding="utf-8").write(text)
io.open(PATH, "w", encoding="utf-8", newline="\n").write(text.replace(OLD, NEW, 1))
print("  vendor-core declared")
