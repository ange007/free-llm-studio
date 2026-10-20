# -*- coding: utf-8 -*-
"""Separate the two screens: the dashboard reports, `/settings` changes things.

A screen you read and a screen you act on want different rules - what refreshes, what a stale copy is
allowed to do, how loud a mistake is - and tonight the dashboard had grown a gear, a settings modal and a
provider form inside a page whose whole job is to tell you what is happening. Split:

* `/dash` keeps the Providers **table** - it is information, and good information: what each provider did
  today, how much of its daily allowance is gone, how many calls failed. No buttons.
* `/settings` is a page of its own, with the appearance section, a card per provider (key, three limits,
  check and apply) and the messenger section that comes next.

The gear stays in the top bar, but as a link rather than a modal, and both pages carry the same three tabs.
"""
import ast
import io

SERVER = "/usr/local/bin/review-server"
PAGE = "/tmp/settings-page.html"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused

page = lf(io.open(PAGE, encoding="utf-8").read())
if '"""' in page:
    raise SystemExit("  [!!] the page contains a triple quote and cannot go into an r\"\"\" literal")

text = lf(io.open(SERVER, encoding="utf-8").read())

# ---- 1. the page constant
if "PAGE_SETTINGS = r" in text:
    start = text.index('PAGE_SETTINGS = r"""') + len('PAGE_SETTINGS = r"""')
    end = text.index('"""', start)
    text = text[:start] + page + text[end:]
    print("  PAGE_SETTINGS refreshed (%d bytes)" % len(page))
else:
    anchor = 'PAGE_DASH = r"""'
    assert anchor in text, "PAGE_DASH is not where expected"
    text = text.replace(anchor, 'PAGE_SETTINGS = r"""' + page + '"""\n\n' + anchor, 1)
    print("  PAGE_SETTINGS added (%d bytes)" % len(page))

# ---- 2. the route
OLD = lf('''        if parts.path == "/dash":''')
NEW = lf('''        if parts.path == "/settings":
            # A separate page on purpose: reading and changing are different jobs.
            body = PAGE_SETTINGS.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if parts.path == "/dash":''')
if '"/settings"' not in text.split("def do_GET")[1][:3000]:
    assert OLD in text, "the /dash route moved"
    text = text.replace(OLD, NEW, 1)
    print("  GET /settings added")

ast.parse(text)
io.open(SERVER, "w", encoding="utf-8", newline="\n").write(text)
print("  review-server parses")
