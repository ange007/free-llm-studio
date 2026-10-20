#!/usr/bin/env python3
"""A preview that failed to build on this branch head offers no "raise it again" button.

Measurement (2026-09-24, owner report, room 902c23b8 pie-js-15, review-server md5 6db67d28): the card
offered "підняти прев'ю" while saying the build had failed. The owner pressed it; the bridge rebuilt the
same head 4f3528b9 at 22:47:31 and it failed again at 22:48:05 with the same TypeScript errors
(`Property 'pathPreview' does not exist`, `Cannot find name 'DrawMode'`). A build failure on unchanged code
is a finding about the branch, not a transient state - retrying it can only repeat it. The bridge already
rebuilds the preview when a card goes out for a new head, so the only way forward is a fix in the room.

Changes in review-server: `failed` leaves the list of states that offer the re-raise button (expired,
gone, lost, removed, refused keep it - those are transient), and the failure text says why there is no
button and what to do instead.

Run on devtools as root: python3 this.py [/usr/local/bin/review-server]
"""
import ast
import hashlib
import os
import sys
import tempfile

PATH = sys.argv[1] if len(sys.argv) > 1 else "/usr/local/bin/review-server"
BAK = PATH + ".bak-a-failed-preview-offers-no-retry-on-the-same-code"
MARK = "a-failed-preview-offers-no-retry"

EDITS = [
    (
        """  if(pv.stack && ["expired", "gone", "failed", "lost", "removed", "refused"].indexOf(pv.state) >= 0) acts.push("preview");""",
        """  // a-failed-preview-offers-no-retry: a build that failed on this head fails again on the same code; the
  // bridge rebuilds by itself when the branch gets a new head, so only transient states offer a retry.
  if(pv.stack && ["expired", "gone", "lost", "removed", "refused"].indexOf(pv.state) >= 0) acts.push("preview");""",
    ),
    (
        """cBuildFailed:"не зібралось - це знахідка про гілку:\"""",
        """cBuildFailed:"не зібралось на цій голові гілки - це помилки в її коді (нижче). Повтор на тому ж коді дасть те саме, тому кнопки немає: віддайте дефекти задачі, і після нового коміту прев'ю збереться само:\"""",
    ),
    (
        """cBuildFailed:"did not build - a finding about the branch:\"""",
        """cBuildFailed:"did not build on this branch head - errors in its code (below). Retrying the same code repeats them, so there is no button: send the defects to the task, and the preview rebuilds by itself after the next commit:\"""",
    ),
]


def main():
    text = open(PATH, encoding="utf-8").read()
    if MARK in text:
        print("already installed, nothing to do (md5 %s)" % hashlib.md5(text.encode()).hexdigest()[:8])
        return
    for old, new in EDITS:
        if text.count(old) != 1:
            sys.exit("anchor miss (%d matches): %r" % (text.count(old), old[:70]))
        text = text.replace(old, new, 1)
    ast.parse(text)
    if not os.path.exists(BAK):
        with open(PATH, encoding="utf-8") as src, open(BAK, "w", encoding="utf-8") as out:
            out.write(src.read())
    mode = os.stat(PATH).st_mode & 0o777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(PATH), prefix=".review-server.")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, PATH)
    check = open(PATH, encoding="utf-8").read()
    if check.count(MARK) != 1 or '"failed", "lost"' in check:
        sys.exit("post-install assertion failed")
    print("installed, md5 %s" % hashlib.md5(check.encode()).hexdigest()[:8])


if __name__ == "__main__":
    main()
