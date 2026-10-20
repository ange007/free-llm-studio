# -*- coding: utf-8 -*-
"""Never announce the library. One identity for every outbound request, in every tool.

`provider-discover` got `403` from Cerebras with a key that works, because `urllib` announces itself as
`Python-urllib/3.13` and the CDN in front of that API refuses it. The same header is sent by every other
tool here that talks to a provider - so the same 403 was waiting for the audit, the catalogue, the probes and
the watchers.

Fixed once, per tool, with two lines after the imports: a default opener whose `User-Agent` is ours. Every
`urlopen` in the process picks it up, including the ones inside helper functions nobody remembers.

**On what to send.** Our own name, not another product's. Sending `OpenCode` or `OpenHands` would be a claim
that is not true, and a provider that gates on those strings will eventually check something else and refuse
us anyway - with an error nobody can interpret. If a provider ever genuinely requires a particular client
string, the registry can carry a per-provider `user_agent` override, which is a documented exception rather
than a lie told everywhere.

    python3 rig/user-agent-everywhere.py            patch every tool that opens a URL
    python3 rig/user-agent-everywhere.py --check    only report which tools still announce the library
"""
import ast
import io
import os
import re
import sys

BIN = "/usr/local/bin"
UA = "free-llm/1.0 (+https://github.com/free-llm; model routing gateway)"

SETUP = '''
# One identity for every outbound request in this process. `urllib` otherwise announces
# `Python-urllib/3.x`, which a CDN in front of a provider's API answers with 403 - Cerebras did, with a key
# that works. Installed as the default opener so helper functions get it too.
def _install_user_agent():
    opener = urllib.request.build_opener()
    opener.addheaders = [("User-Agent", "%s")]
    urllib.request.install_opener(opener)


_install_user_agent()
''' % UA


def tools():
    for name in sorted(os.listdir(BIN)):
        path = os.path.join(BIN, name)
        if not os.path.isfile(path) or name.endswith((".bak", ".pyc")) or ".bak-" in name:
            continue
        try:
            head = io.open(path, encoding="utf-8", errors="replace").read(4000)
        except OSError:
            continue
        if not head.startswith("#!") or "python" not in head.splitlines()[0]:
            continue
        yield path


def main():
    check = "--check" in sys.argv
    patched, already, skipped = [], [], []
    for path in tools():
        text = io.open(path, encoding="utf-8").read()
        if "import urllib.request" not in text and "urllib.request" not in text:
            continue
        if "_install_user_agent" in text:
            already.append(os.path.basename(path))
            continue
        if check:
            patched.append(os.path.basename(path))
            continue
        # After the last import line, so `urllib` is bound and nothing runs before it.
        lines = text.splitlines(True)
        last = None
        for index, line in enumerate(lines):
            if line.startswith(("import ", "from ")) and not line.strip().startswith("#"):
                last = index
        if last is None:
            skipped.append(os.path.basename(path) + " (no import block)")
            continue
        fresh = "".join(lines[:last + 1]) + SETUP + "".join(lines[last + 1:])
        try:
            ast.parse(fresh)
        except SyntaxError as error:
            skipped.append("%s (%s)" % (os.path.basename(path), str(error)[:40]))
            continue
        io.open(path + ".bak-ua", "w", encoding="utf-8").write(text)
        io.open(path, "w", encoding="utf-8", newline="\n").write(fresh)
        patched.append(os.path.basename(path))

    if check:
        print("  still announcing the library: %d" % len(patched))
        for name in patched:
            print("    %s" % name)
    else:
        print("  patched %d tool(s):" % len(patched))
        for name in patched:
            print("    %s" % name)
    print("  already identified: %d" % len(already))
    if skipped:
        print("  left alone: %s" % ", ".join(skipped))
    print("  User-Agent: %s" % UA)


if __name__ == "__main__":
    main()
