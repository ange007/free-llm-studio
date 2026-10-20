# -*- coding: utf-8 -*-
"""The provider POST branch landed in `do_GET`, because the anchor I matched exists in both handlers.

`if parts.path == "/api/dash/settings":` appears twice - once for reading, once for writing - and
`text.replace(old, new, 1)` takes the **first** one, which is the reader. So the browser's POST fell past
every branch to `no such task`, and the section answered 400 while looking perfectly wired.

The lesson is the same as with the sentinel earlier tonight: an anchor has to be unique to the place it
means. Here the fix picks the occurrence **after** `def do_POST`.
"""
import ast
import io

SERVER = "/usr/local/bin/review-server"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused
text = lf(io.open(SERVER, encoding="utf-8").read())

BRANCH = lf('''        if parts.path == "/api/dash/provider":
            body, status = provider_request(data)
            note_action("provider", str(data.get("provider")), body)
            return self._json(body, status)

''')

# ---- out of the reader
if BRANCH in text.split("def do_POST")[0]:
    head, tail = text.split("def do_POST", 1)
    head = head.replace(BRANCH, "", 1)
    text = head + "def do_POST" + tail
    print("  removed from do_GET")

# ---- into the writer, at its own settings branch
marker = "def do_POST"
head, tail = text.split(marker, 1)
anchor = lf('        if parts.path == "/api/dash/settings":')
if BRANCH.strip() in tail:
    print("  already in do_POST")
else:
    assert anchor in tail, "the settings branch is not in do_POST"
    tail = tail.replace(anchor, BRANCH + anchor, 1)
    text = head + marker + tail
    print("  inserted into do_POST")

ast.parse(text)
io.open(SERVER, "w", encoding="utf-8", newline="\n").write(text)

# and prove where it is now
for number, line in enumerate(text.splitlines(), 1):
    if "def do_GET" in line or "def do_POST" in line or '"/api/dash/provider"' in line:
        print("  %5d %s" % (number, line.strip()[:70]))
