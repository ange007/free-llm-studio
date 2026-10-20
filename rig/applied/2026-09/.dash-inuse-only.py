# -*- coding: utf-8 -*-
"""Finish the three panel changes: the dashboard lists only providers in use, settings drops the section,
and a save that has not been picked up yet shows as pending.

* the endpoint already separates `in_use` from the idle ones; the dashboard was still drawing all twenty,
  which was fourteen rows of zeros and most of a screen;
* the providers section is on its own page now, so the settings page keeps appearance and messenger only;
* the `pending` list did not apply in the previous patch (its anchor had already changed), and without it a
  save looks lost for the two minutes before the carrier runs.
"""
import ast
import io

SERVER = "/usr/local/bin/review-server"
DASH = "/tmp/dash-page.html"
SETTINGS = "/tmp/settings-page.html"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused

# ---------------------------------------------------------------- 1. pending, on the server
text = lf(io.open(SERVER, encoding="utf-8").read())
if '"pending"' in text:
    print("  pending is already reported")
else:
    anchor = lf('        out["results"] = results')
    assert anchor in text, "the results assignment is not there"
    addition = lf('''        out["results"] = results
        # A save that has not been carried to the gateway yet: without this it looks lost for the two
        # minutes before `provider-request-carry` runs.
        pending = []
        try:
            for name in sorted(os.listdir(REQUEST_DIR)):
                if name.endswith(".json") and not name.endswith(".result.json"):
                    pending.append(name)
        except OSError:
            pass
        out["pending"] = pending''')
    text = text.replace(anchor, addition, 1)
    ast.parse(text)
    io.open(SERVER, "w", encoding="utf-8", newline="\n").write(text)
    print("  pending requests are reported")

# ---------------------------------------------------------------- 2. the dashboard draws only what is in use
text = lf(io.open(DASH, encoding="utf-8").read())
OLD = lf('''  const rows = (data.rows || []).map(row => {''')
NEW = lf('''  // Only what is carrying traffic. The rest are on /providers, where they can be given a key - fourteen
  // rows of zeros here said nothing and took most of a screen.
  const rows = (data.in_use || data.rows || []).map(row => {''')
if "Only what is carrying traffic" in text:
    print("  the dashboard already filters")
else:
    assert OLD in text, "the providers renderer is not as expected"
    text = text.replace(OLD, NEW, 1)

OLD = lf('''    "<div class=sub>" + t("provWhere") + "</div>" +''')
NEW = lf('''    "<div class=sub>" + t("provWhere") +
      (data.idle_count ? " · " + t("provIdle", {n: data.idle_count}) : "") + "</div>" +''')
if 't("provIdle"' not in text:
    assert OLD in text, "the providers footer is not as expected"
    text = text.replace(OLD, NEW, 1)

text = text.replace('    provWhere: "ключі й ліміти — на сторінці налаштувань",',
                    '    provWhere: "ключі й ліміти — на сторінці провайдерів",\n'
                    '    provIdle: "ще {n} додано в реєстр, але без трафіку",', 1)
text = text.replace('    provWhere: "keys and limits live on the settings page",',
                    '    provWhere: "keys and limits live on the providers page",\n'
                    '    provIdle: "{n} more are in the registry with no traffic",', 1)

# the top bar gains the fourth tab
OLD = lf('''  <a href="/settings" id=tab-settings-left>налаштування</a>''')
NEW = lf('''  <a href="/providers" id=tab-providers>провайдери</a>
  <a href="/settings" id=tab-settings-left>налаштування</a>''')
if 'id=tab-providers' not in text:
    assert OLD in text, "the top bar is not as expected"
    text = text.replace(OLD, NEW, 1)
    print("  the dashboard's top bar has the providers tab")

io.open(DASH, "w", encoding="utf-8", newline="\n").write(text)
print("  dash page updated (%d bytes)" % len(text))

# ---------------------------------------------------------------- 3. settings drops the providers section
text = lf(io.open(SETTINGS, encoding="utf-8").read())
if 'id=h-providers' not in text:
    print("  the settings page already has no providers section")
else:
    # the section markup
    start = text.index("  <section>\n    <h2 id=h-providers></h2>")
    end = text.index("</section>", start) + len("</section>\n")
    text = text[:start] + text[end:]
    # its renderer
    start = text.index("// ---------------------------------------------------------------- providers, one card each")
    end = text.index("function drawMessenger()")
    text = text[:start] + text[end:]
    text = text.replace("  drawProviders().catch(error => { $(\"providers\").innerHTML = \"<div class=err>\" + esc(error) + \"</div>\"; });\n", "", 1)
    text = text.replace('"h-providers": ["providers", "providersSub"],\n               ', "", 1)
    # and a pointer to where they went
    text = text.replace('''  <section>
    <h2 id=h-messenger></h2>''',
                        '''  <section>
    <h2>Провайдери <span>переїхали на власну сторінку</span></h2>
    <div class=card><a href="/providers">/providers</a> — ключі, ліміти й платний режим. Даних там багато,
    і вони не належать до діалогу налаштувань.</div>
  </section>

  <section>
    <h2 id=h-messenger></h2>''', 1)
    io.open(SETTINGS, "w", encoding="utf-8", newline="\n").write(text)
    print("  the settings page points at /providers instead of holding it")
