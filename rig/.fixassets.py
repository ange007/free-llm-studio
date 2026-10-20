"""`new URL('@/assets/...', import.meta.url)` does not survive the server build.

On a server-rendered page the browser was asked for
`file:///app/dist/server/@/assets/images/flags/ua.png` and refused it ("Not allowed to load local
resource") — five such requests on `/` and `/uk`, which is the language icon and the logo the owner
reported as "sometimes does not load". Two reasons, both fatal on their own:

  * `import.meta.url` in the SSR bundle is a path inside the container, not an address on the site;
  * `new URL()` takes a literal string, so Vite's `@/` alias is never resolved — the path stays as typed.

A static import is what Vite understands in both builds: it rewrites it to the emitted asset's public URL.
"""
import io

FIXES = [
    ("/opt/data/cloud/mega/Domains/kontrl/resources/js/src/libs/i18n/locales.ts",
     [("""const locales: Locale[] = [""",
       """import enFlag from '@/assets/images/flags/en.png';
import ukFlag from '@/assets/images/flags/ua.png';

const locales: Locale[] = ["""),
      ("""        img: new URL('@/assets/images/flags/en.png', import.meta.url).href,""",
       """        img: enFlag,"""),
      ("""        img: new URL('@/assets/images/flags/ua.png', import.meta.url).href,""",
       """        img: ukFlag,""")]),
    ("/opt/data/cloud/mega/Domains/kontrl/resources/js/src/app.js",
     [("""globalsOf(Vue).$appLogo = new URL('@/assets/images/logo/logo.svg', import.meta.url).href;""",
       """globalsOf(Vue).$appLogo = appLogo;""")]),
]

for path, pairs in FIXES:
    text = io.open(path, encoding="utf-8").read()
    for old, new in pairs:
        if old not in text:
            print("MISS in %s: %s" % (path.rsplit("/", 1)[-1], old[:60]))
            continue
        text = text.replace(old, new, 1)
    io.open(path, "w", encoding="utf-8", newline="\n").write(text)
    print("patched", path.rsplit("/", 1)[-1])

# The logo needs its import at the top of app.js, next to the other asset-free imports.
path = "/opt/data/cloud/mega/Domains/kontrl/resources/js/src/app.js"
text = io.open(path, encoding="utf-8").read()
if "import appLogo from" not in text:
    marker = "globalsOf(Vue).$appLogo = appLogo;"
    lines = text.splitlines(True)
    last_import = max(i for i, line in enumerate(lines) if line.startswith("import "))
    lines.insert(last_import + 1, "import appLogo from '@/assets/images/logo/logo.svg';\n")
    io.open(path, "w", encoding="utf-8", newline="\n").write("".join(lines))
    print("added the logo import to app.js")
