"""Deploy model-guard's fit_usable() and provider-audit's paid-boolean fix - for real this time.

The 2026-09-15 20:05 attempt reported success and installed nothing. Its backup is the tell:
`/usr/local/bin/model-guard.bak-fit-usable` is byte-identical to the file it was supposed to be the
backup *of*, and neither contains `fit_usable`. The staged `.new` file had been taken from `main`, which
did not carry the fix - the agent that wrote it had committed only to its own branch, and that branch was
not merged until now. Comparing the live md5 against the pre-change commit "passed" precisely because the
replacement was also the pre-change content.

So this script checks the thing that actually matters: that the content it is about to install contains
the change, and that it differs from what is already there. A deploy that installs an identical file is
not a successful deploy, it is a deploy of the wrong file, and it must say so rather than print "deployed".
"""
import ast
import hashlib
import io
import os
import shutil

FILES = [
    ("/usr/local/bin/model-guard", "/root/model-guard.new2", ".bak-fit-usable-real", "def fit_usable"),
    ("/usr/local/bin/provider-audit", "/root/provider-audit.new2", ".bak-paid-boolean-real",
     "items() if on"),
]

for path, new, bak_suffix, marker in FILES:
    text = io.open(new, encoding="utf-8").read()
    ast.parse(text)

    if marker not in text:
        raise SystemExit("REFUSING %s: the staged file does not contain %r - wrong source"
                         % (path, marker))

    current = io.open(path, "rb").read()
    fresh = text.encode("utf-8")
    if hashlib.sha256(current).digest() == hashlib.sha256(fresh).digest():
        raise SystemExit("REFUSING %s: the staged file is identical to what is installed - nothing to do,"
                         " and the change was expected" % path)

    mode = os.stat(path).st_mode
    bak = path + bak_suffix
    if not os.path.exists(bak):
        shutil.copyfile(path, bak)

    tmp = path + ".tmp-deploy2"
    with io.open(tmp, "wb") as fh:
        fh.write(fresh)
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    print("deployed %s (%d -> %d bytes), backup %s" % (path, len(current), len(fresh), bak))
