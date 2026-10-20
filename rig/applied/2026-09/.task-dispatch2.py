# -*- coding: utf-8 -*-
"""Our task files are not checkbox lists, so "still has todo" has to mean what it means here.

The first version counted `- [ ]` and got zero for every file - because a task in `docs/TASKS` carries front
matter (`severity`, `evidence`, `acceptance`) and prose, and it is closed by being **moved to `done/`**, not
by ticking anything. So the condition for offering a room is:

* the file is still in `docs/TASKS` (that is what "open" already means), and
* no conversation carries its tag, and
* if the file *does* use boxes, at least one is unchecked - some do, and then the count is worth honouring.

The brief only mentions boxes when there are boxes.
"""
import io

SERVER = "/usr/local/bin/review-server"
text = io.open(SERVER, encoding="utf-8").read()

OLD = '''                                      "todo": body.count("- [ ]"),
                                      "done_boxes": body.count("- [x]") + body.count("- [X]")})'''
NEW = '''                                      # `boxes` distinguishes "a checklist with nothing left" from
                                      # "a file that never had a checklist" - only the first is finished.
                                      "todo": body.count("- [ ]"),
                                      "boxes": body.count("- ["),
                                      "words": len(body.split())})'''
if '"boxes": body.count' not in text:
    assert OLD in text, "the task row patch is not as expected"
    text = text.replace(OLD, NEW, 1)
    print("  task rows distinguish a spent checklist from no checklist")

OLD = '''    if not row.get("todo"):
        return {"ok": False, "error": "nothing is unchecked in that file - it wants a verdict, not a room"}, 409'''
NEW = '''    if row.get("boxes") and not row.get("todo"):
        return {"ok": False, "error": "every box in that file is ticked - it wants a verdict, not a room"}, 409'''
if "every box in that file is ticked" not in text:
    assert OLD in text, "the dispatch guard is not as expected"
    text = text.replace(OLD, NEW, 1)
    print("  the guard refuses only a checklist that is actually spent")

OLD = '''There are %(todo)d unchecked boxes in that file. Work them in the order the file sets out, and after each one
write the printed line - the command and its output - back into the file. If you find that the task's own
framing is wrong, say so with a new measurement instead of working around it.'''
NEW = '''Work it in the order the file sets out%(boxes)s, and after each step write the printed line - the command and
its output - back into the file. The `acceptance:` line in the front matter is what closes this task: quote
the run that meets it. If you find that the task's own framing is wrong, say so with a new measurement
instead of working around it.'''
if "%(boxes)s" not in text:
    assert OLD in text, "the brief is not as expected"
    text = text.replace(OLD, NEW, 1)
    print("  the brief no longer claims boxes that are not there")

OLD = '    brief = DISPATCH_BRIEF % {"task": task, "project": project, "todo": row["todo"]}'
NEW = ('    boxes = (" - %d of its %d boxes are still unchecked"\n'
       '             % (row["todo"], row["boxes"])) if row.get("todo") else ""\n'
       '    brief = DISPATCH_BRIEF % {"task": task, "project": project, "boxes": boxes}')
if 'boxes = (" - %d of its' not in text:
    assert OLD in text, "the brief call is not as expected"
    text = text.replace(OLD, NEW, 1)
    print("  the brief is filled from the file's real shape")

import ast                                                          # noqa: E402 - after the edit on purpose
ast.parse(text)
io.open(SERVER, "w", encoding="utf-8", newline="\n").write(text)
print("  review-server parses")
