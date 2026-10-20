# -*- coding: utf-8 -*-
"""Owner's own report, 2026-09-14: "в панелі висить кнопка 'рев'ю' на задачі які ще в роботі - що не має
сенсу". Confirmed by reading `gateBits()` (the one place - by its own rig-panel-49 comment - both the task
row and the task-detail modal render this from): the offer condition is `r.room_id && r.branch &&
!r.merge_ok && !r.reviewed` - nothing in it asks whether the room has actually stopped working. A room
mid-step has a branch and no merge verdict yet, same as a finished one; the button cannot tell them apart.

The room object both call sites pass already carries the fact needed - `status` (server-side,
`conv.get("execution_status")`, the same field `statusPill(r.status)` renders next to it). The server's
own `ACTIVE_ROOM = ("running", "idle", "paused", "stuck")` already names "still an open task, not done" as
one group (used to decide the Stop button, the resumability of a room); reviewing a room in any of those
states means reviewing work that has not settled yet. Mirrored client-side rather than shared, because the
file's own convention already does this for the neighbouring case (`RESUMABLE` is a second, independent
list of the same server states, not an import) - `ACTIVE_ROOM` gets the same treatment here.

Run anywhere `devtools-stacks/host-scripts/review-server` (or its deployed copy) lives. Idempotent: running
it twice changes nothing the second time.
"""
import ast
import io
import os
import shutil
import sys

TARGET = os.environ.get("REVIEW_SERVER",
                        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                     "devtools-stacks", "host-scripts", "review-server"))

text = io.open(TARGET, encoding="utf-8").read()
before = text

OLD = '''function gateBits(room){
  const r = room || {};
  const gate = (r.merge_ok || r.merge_why)
    ? " <span class='pill' title='" + esc(r.merge_why || "") + "'>" +
      t(r.merge_ok ? "gateOpen" : "gateShut") + "</span>"
    : "";
  const askRev = (r.room_id && r.branch && !r.merge_ok && !r.reviewed)
    ? " <button class='pill btn' data-review='" + esc(r.room_id) + "'" +
      " title='" + esc(t("taskReviewHint")) + "'>" + t("taskReview") + "</button>"
    : "";
  return gate + askRev;
}'''
NEW = '''// Mirrors the server's own ACTIVE_ROOM (review-server.py) - "still an open task, not done". A second,
// independent list rather than a fetch, the same shape RESUMABLE below already uses for the same reason.
const ACTIVE_ROOM = ["running", "idle", "paused", "stuck"];

function gateBits(room){
  const r = room || {};
  const gate = (r.merge_ok || r.merge_why)
    ? " <span class='pill' title='" + esc(r.merge_why || "") + "'>" +
      t(r.merge_ok ? "gateOpen" : "gateShut") + "</span>"
    : "";
  // 2026-09-14: offering "review" while the room is still working reviews work that has not settled -
  // `status` unset (the modal's room object may not carry one yet) is treated as active, not finished,
  // so an incomplete fetch never opens the button by accident.
  const stillWorking = ACTIVE_ROOM.indexOf(r.status || "running") >= 0;
  const askRev = (r.room_id && r.branch && !r.merge_ok && !r.reviewed && !stillWorking)
    ? " <button class='pill btn' data-review='" + esc(r.room_id) + "'" +
      " title='" + esc(t("taskReviewHint")) + "'>" + t("taskReview") + "</button>"
    : "";
  return gate + askRev;
}'''
if "stillWorking" not in text:
    assert OLD in text, "gateBits() is not where this patch expects it"
    text = text.replace(OLD, NEW, 1)
    print("  review button now waits for the room to stop working")

if text == before:
    print("  already patched, nothing to do")
    sys.exit(0)

ast.parse(text)                                                    # never install something that will not run

backup = TARGET + ".bak-reviewwaits"
if not os.path.exists(backup):
    shutil.copy2(TARGET, backup)
mode = os.stat(TARGET).st_mode & 0o777
fresh = TARGET + ".new"
with io.open(fresh, "w", encoding="utf-8") as handle:
    handle.write(text)
os.chmod(fresh, mode)
os.replace(fresh, TARGET)
print("  installed: %s (backup %s)" % (TARGET, backup))
