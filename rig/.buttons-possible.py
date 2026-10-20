# -*- coding: utf-8 -*-
"""Show an action only when it is actually possible, and say what it will do before doing it.

The owner's two points about the room buttons:

* **confirmation** - both already ask (`confirm()` before the POST), and the text now names what happens:
  continuing says which room and that it resumes from where it stopped; deleting says the record goes from
  the server and that the branch and the task file stay.
* **only when possible** - `continue` was offered for every room that was not running, including ones that
  had finished cleanly and ones the server would refuse. It is now offered for `error`, `stuck`, `idle` and
  `paused` - the states where resuming is what one actually wants - and `delete` is hidden while a room is
  running, because deleting a room mid-step throws away the step that is in flight.

The server refuses the same way, so a stale page cannot act on a state that has moved: the states are checked
again in the handler.
"""
import io
import sys

PATH = sys.argv[1] if len(sys.argv) > 1 else "devtools-stacks/host-scripts/review-server"
PAGE = sys.argv[2] if len(sys.argv) > 2 else "rig/dash-page.html"

# ---- page: the buttons appear by state, and the questions say what will happen
page = io.open(PAGE, encoding="utf-8").read()

OLD_CELL = """        (r.status === "running" ? "" :
          " · <button class='pill btn' data-run='" + r.cid + "'>" + t("roomRun") + "</button>") +
        " · <button class='pill btn' data-del='" + r.cid + "'>" + t("roomDelete") + "</button></td>","""
NEW_CELL = """        (RESUMABLE.indexOf(r.status) >= 0
          ? " · <button class='pill btn' data-run='" + r.cid + "'>" + t("roomRun") + "</button>" : "") +
        (r.status === "running"
          ? "" : " · <button class='pill btn' data-del='" + r.cid + "'>" + t("roomDelete") +
                 "</button>") + "</td>","""
if OLD_CELL not in page:
    raise SystemExit("  [!!] the room action cell is not what this patch expects")
page = page.replace(OLD_CELL, NEW_CELL, 1)

page = page.replace("const statusPill = s => {",
                    "// Resuming makes sense where the run stopped short. A finished room is not resumed - it is\n"
                    "// re-dispatched with a new brief, which is a different decision and belongs elsewhere.\n"
                    "const RESUMABLE = ['error', 'stuck', 'idle', 'paused'];\n"
                    "\n"
                    "const statusPill = s => {", 1)

page = page.replace('    roomAskRun: "Продовжити кімнату {cid}?", roomAskDelete: "Видалити кімнату {cid} з сервера?",',
                    '    roomAskRun: "Продовжити кімнату {cid}? Вона піде далі з того місця, де стала.",\n'
                    '    roomAskDelete: "Видалити кімнату {cid}? Зникне запис на сервері; гілка, файли задачі '
                    'й теми в ТГ лишаються.",', 1)
page = page.replace('    roomAskRun: "Continue room {cid}?", roomAskDelete: "Delete room {cid} from the server?",',
                    '    roomAskRun: "Continue room {cid}? It resumes from where it stopped.",\n'
                    '    roomAskDelete: "Delete room {cid}? The record goes from the server; the branch, the '
                    'task file and the Telegram topic stay.",', 1)
io.open(PAGE, "w", encoding="utf-8", newline="\n").write(page)
print("  page: buttons by state, questions say what happens")

# ---- server: refuse an action the state does not allow, so a stale page cannot force it
text = io.open(PATH, encoding="utf-8").read()
OLD = '''            if action == "run":
                try:
                    request = urllib.request.Request(CANVAS + "/api/conversations/%s/run" % cid,'''
NEW = '''            # The page hides an impossible action; a stale page must not be able to send it anyway.
            try:
                status = canvas("/api/conversations/%s" % cid, timeout=30).get("execution_status") or ""
            except Exception:                                      # noqa: BLE001
                status = ""
            if action == "run" and status not in ("error", "stuck", "idle", "paused", ""):
                return self._json({"ok": False, "error": "a room in state '%s' is not resumed" % status}, 409)
            if action == "delete" and status == "running":
                return self._json({"ok": False, "error": "it is running - the step in flight would be lost"},
                                  409)
            if action == "run":
                try:
                    request = urllib.request.Request(CANVAS + "/api/conversations/%s/run" % cid,'''
if OLD not in text:
    raise SystemExit("  [!!] the room action handler is not what this patch expects")
io.open(PATH, "w", encoding="utf-8", newline="\n").write(text.replace(OLD, NEW, 1))
print("  server: the same states are checked in the handler")
