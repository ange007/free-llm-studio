#!/usr/bin/env python3
"""The preview state words the panel was missing: failed, up, ready.

Measured 2026-09-27 (review-server e73aa09a): the attempts list on pie-js-15 showed the raw key "p_failed",
because t() returns the key itself when a label is missing, so `t("p_" + a.preview) || a.preview` never
falls back. `failed` is the 5 cards' state in run-snapshots/cards; `up`/`ready` had no label either.

Run on devtools as root: python3 this.py [/usr/local/bin/review-server]
"""
import ast, hashlib, os, sys, tempfile
PATH = sys.argv[1] if len(sys.argv) > 1 else "/usr/local/bin/review-server"
BAK = PATH + ".bak-preview-state-words"
MARK = 'p_failed:"'
EDITS = [('p_wanted:"збираю", ', 'p_wanted:"збираю", p_failed:"не зібралось", p_up:"піднято", p_ready:"готове", '),
         ('p_wanted:"building", ', 'p_wanted:"building", p_failed:"did not build", p_up:"up", p_ready:"ready", ')]
t = open(PATH, encoding="utf-8").read()
if MARK in t:
    print("already installed (md5 %s)" % hashlib.md5(t.encode()).hexdigest()[:8]); sys.exit(0)
for old, new in EDITS:
    if t.count(old) != 1: sys.exit("anchor miss (%d): %r" % (t.count(old), old))
    t = t.replace(old, new, 1)
ast.parse(t)
if not os.path.exists(BAK):
    open(BAK, "w", encoding="utf-8").write(open(PATH, encoding="utf-8").read())
mode = os.stat(PATH).st_mode & 0o777
fd, tmp = tempfile.mkstemp(dir=os.path.dirname(PATH), prefix=".review-server.")
with os.fdopen(fd, "w", encoding="utf-8") as f: f.write(t); f.flush(); os.fsync(f.fileno())
os.chmod(tmp, mode); os.replace(tmp, PATH)
c = open(PATH, encoding="utf-8").read()
if c.count(MARK) != 2: sys.exit("post-install assertion failed")
print("installed, md5 %s" % hashlib.md5(c.encode()).hexdigest()[:8])
