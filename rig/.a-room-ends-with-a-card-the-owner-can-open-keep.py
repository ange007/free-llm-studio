#!/usr/bin/env python3
r"""A later answer to a card decides its preview, not the first one.

Measured 2026-09-23 21:29-21:33 on the pilot room f148b92e (components/poster-gen, preview
poster-ge-pv-f148b92e): "дозволити злиття все одно" (rvskip) marked the verdict card answered and the
preview `keep: true` - the same head usually comes back on the merge card. It did not (the merge question's
key is head + gate, and the gate stayed shut: the run cannot be measured), and a later answer that should
take the preview down could not: card_resolved() only ever set `keep`, never cleared it, and drive_cards()
skips a kept preview until its four hours are up.

Now every answer sets `keep` to its own value, so the last answer is the one that counts.

Idempotent (the slug is the marker), exact anchors, exits non-zero on a miss, ast.parse before install,
temp + os.replace, mode preserved, `.bak-<slug>`, post-install assertions.

Usage:  python3 rig/.a-room-ends-with-a-card-the-owner-can-open-keep.py [--bridge P]
"""
import ast
import os
import pathlib
import shutil
import sys
import tempfile

SLUG = "a-room-ends-with-a-card-the-owner-can-open-keep"
MARK = SLUG
DEFAULT = pathlib.Path(__file__).resolve().parent.parent / "devtools-stacks" / "oh-telegram" / "bridge.py"

PAIRS = [(
    '''        pv = st.get("preview") or {}
        if pv:
            if keep_preview:
                pv["keep"] = True
            elif pv.get("state") == "wanted":
                pv["state"] = "dropped"
            st["preview"] = pv
''', '''        pv = st.get("preview") or {}
        if pv:
            # a-room-ends-with-a-card-the-owner-can-open-keep: the last answer decides - an earlier
            # "keep" (an overruled verdict) must not outlive a later "park".
            pv["keep"] = bool(keep_preview)
            if not keep_preview and pv.get("state") == "wanted":
                pv["state"] = "dropped"
            st["preview"] = pv
''')]
MUST = ['pv["keep"] = bool(keep_preview)']


def main(argv):
    path = pathlib.Path(argv[1]) if len(argv) == 2 and argv[0] == "--bridge" else DEFAULT
    text = path.read_text(encoding="utf-8")
    if MARK in text:
        print("%s: already patched - nothing changed" % path.name)
    else:
        for old, _new in PAIRS:
            if text.count(old) != 1:
                print("%s: anchor found %d times (want 1):\n%s" % (path.name, text.count(old), old[:240]))
                sys.exit(2)
        for old, new in PAIRS:
            text = text.replace(old, new, 1)
        ast.parse(text, filename=str(path))
        mode = os.stat(path).st_mode & 0o7777
        bak = path.with_name(path.name + ".bak-" + SLUG)
        if not bak.exists():
            shutil.copy2(path, bak)
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix="." + path.name + ".")
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
        print("%s: patched (%d anchors), backup %s" % (path.name, len(PAIRS), bak.name))
    text = path.read_text(encoding="utf-8")
    ast.parse(text, filename=str(path))
    for needle in MUST:
        if needle not in text:
            print("post-install check failed: %s lacks %r" % (path.name, needle))
            sys.exit(3)
    print("ok")


main(sys.argv[1:])
