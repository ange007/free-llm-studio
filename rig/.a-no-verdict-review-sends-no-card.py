#!/usr/bin/env python3
r"""A reviewer that finished without a verdict sends no card while another reader is coming.

Measured 2026-09-23 21:24-21:29 on LXC 109, pilot room f148b92e (components/poster-gen): two verdict
cards in 75 s, messages 13631 and 13636. The bridge log shows both came from collect_reviewer_verdicts():
reviewer 5ca6f3b3 finished with no verdict (`ворота: ... рев'ю завершилось без вердикту (кіл: 1)`, card
13631 at 21:27:37 with the fix / allow-anyway buttons), the next pass put a second reader on the same
head (the no-verdict rule allows exactly one more), and reviewer ab369cb2 answered `changes` (card 13636 at
21:28:51). The first card offered the owner decisions about a review that had not happened, and was
superseded a minute later.

Now a no-verdict is recorded exactly as before (rounds, review_void, and review_stop on the second), but it
shows a card only once the rule has stopped new readers on that head (review_stop set); until then it is
a log line, and the next reader's verdict is the card.

Idempotent (the slug is the marker), exact anchors, exits non-zero on a miss, ast.parse before install,
temp + os.replace, mode preserved, `.bak-<slug>`, post-install assertions.

Usage:  python3 rig/.a-no-verdict-review-sends-no-card.py [--bridge P]
"""
import ast
import os
import pathlib
import shutil
import sys
import tempfile

SLUG = "a-no-verdict-review-sends-no-card"
MARK = SLUG
DEFAULT = pathlib.Path(__file__).resolve().parent.parent / "devtools-stacks" / "oh-telegram" / "bridge.py"

PAIRS = [(
    '''        try:
            say_verdict(parent, row.get("branch") or prow.get("branch") or "", verdict, spoken)
        except Exception as e:                                    # noqa: BLE001
            log("рев'ю:", "вердикт не показав: %s" % str(e)[:100])
''', '''        # a-no-verdict-review-sends-no-card: a reader that said nothing is followed by one more on the
        # same head; a card now would ask the owner about a review that has not happened (f148b92e got
        # two cards in 75 s). The card waits for that reader, or for the rule to stop new ones.
        if verdict == VERDICT_NONE and not prow.get("review_stop"):
            log("рев'ю:", "%s: рев'ювер %s скінчив без вердикту - картки не шлю, на цю голову піде "
                          "ще один читач" % (str(parent)[:8], str(rcid)[:8]))
        else:
            try:
                say_verdict(parent, row.get("branch") or prow.get("branch") or "", verdict, spoken)
            except Exception as e:                                # noqa: BLE001
                log("рев'ю:", "вердикт не показав: %s" % str(e)[:100])
''')]
MUST = ['if verdict == VERDICT_NONE and not prow.get("review_stop"):']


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
