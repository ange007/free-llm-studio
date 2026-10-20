#!/usr/bin/env python3
"""A collapsed group's own summary said only how many items were "живе" (live), and nothing about why
the rest waited.

Measurement (2026-09-27, owner report, panel.js 9494d49e, review-server 5b6130a8): the review list's
collapsed "components/pie-js" fold read "4 · 3 живе" - the one state every list already had a bucket
for (raw `state` on the review list, gate open/shut/not-started on /tasks, the `verdict` enum on /dash
rooms), three different vocabularies and none of them said *why* a card waited: ready to merge, the
review asked for changes, a red run, not measured at all, no verdict yet, or still running.

Adds `reasonBucket(item)`/`reasonSummary(items)` to panel.js, reading the same merge_allowed()/
room_verdict() taxonomy already behind every card's, task row's and room row's own reason line
(review-server's `reason_of()`/`taskReason()`/`verdict_why`), sorted into one fixed vocabulary of seven
buckets in both languages - mergeOk/changes/red/noRun/noVerdict/running/other - so "N живе" becomes
"4 · 2 правки · 1 червоний · 1 працює". review-server's own three call sites are switched to it by a
companion patch script (…-server.py); this script only adds the shared helper and its two dictionary
entries to panel.js.

Run on devtools as root: python3 this.py [/usr/local/share/review-panel/panel.js]
"""
import hashlib
import os
import subprocess
import sys
import tempfile

PATH = sys.argv[1] if len(sys.argv) > 1 else "/usr/local/share/review-panel/panel.js"
BAK = PATH + ".bak-a-collapsed-group-said-only-live"
MARK = "function reasonBucket(item){"

EDITS = [
    (
        """    parentOf: "частина {what}", waitsFor: "чекає на {what}",
    inferredHint: "визначено з імені задачі, не вказано у файлі",
  },""",
        """    parentOf: "частина {what}", waitsFor: "чекає на {what}",
    inferredHint: "визначено з імені задачі, не вказано у файлі",
    // rig-panel-2026-09-27 follow-up: the seven states `reasonBucket()` sorts every card, task row
    // and room row into - short on purpose, this is a collapsed group's own one-line summary.
    bkt_mergeOk: "до злиття", bkt_changes: "правки", bkt_red: "червоний", bkt_noRun: "без прогону",
    bkt_noVerdict: "без вердикту", bkt_running: "працює", bkt_other: "інше",
  },""",
    ),
    (
        """    parentOf: "part of {what}", waitsFor: "waits on {what}",
    inferredHint: "guessed from the task's name, not stated in the file",
  },""",
        """    parentOf: "part of {what}", waitsFor: "waits on {what}",
    inferredHint: "guessed from the task's name, not stated in the file",
    bkt_mergeOk: "to merge", bkt_changes: "changes", bkt_red: "red", bkt_noRun: "no run",
    bkt_noVerdict: "no verdict", bkt_running: "running", bkt_other: "other",
  },""",
    ),
    (
        """function summaryText(counts, order){
  return order.filter(name => counts[name]).map(name => counts[name] + " " + name).join(" · ");
}
// Wires every rendered `<details class=grp data-proj=...>` under `root` to remember its own open/""",
        """function summaryText(counts, order){
  return order.filter(name => counts[name]).map(name => counts[name] + " " + name).join(" · ");
}
// Owner feedback, 2026-09-27: a collapsed group's own summary said only how many of its items were
// "живе" (live) - "components/pie-js 4 · 3 живе" - the one state every list already had a bucket for,
// and nothing about *why* the other three waited. `reasonBucket(item)` reads the same
// merge_allowed()/room_verdict() taxonomy already behind every card's, task row's and room row's own
// reason line (`reason_of()`/`taskReason()`/`verdict_why` server-side) and sorts it into one of seven
// buckets both languages name the same short way everywhere - never a second, page-local vocabulary.
// Priority matters: a broken run outranks everything else a room might also be, the same way /dash's
// own BROKEN check does, and only once nothing is running or broken does a shut gate's own text decide
// changes/no-verdict/no-run.
const REASON_KEYS = ["mergeOk", "changes", "red", "noRun", "noVerdict", "running", "other"];
function reasonBucket(item){
  const room = item.room || {};
  const verdict = item.verdict_enum || room.verdict || item.verdict || "";
  if(verdict === "failed" || verdict === "stranded") return "red";
  const status = String(item.execution_status || room.status || "").toLowerCase();
  if(item.state === "working" || status === "running" || status === "idle" ||
     verdict === "alive" || verdict === "retrying") return "running";
  if(item.state === "merged" || item.state === "gone" || verdict === "merged") return "other";
  const started = item.state !== undefined || !!verdict || !!room.status || !!room.merge_ok ||
    !!room.merge_why || item.merge_ok !== undefined || !!item.execution_status;
  if(!started) return "noRun";
  const mergeOk = item.merge_ok !== undefined ? item.merge_ok : room.merge_ok;
  if(mergeOk) return "mergeOk";
  const why = String(item.reason || item.merge_why || room.merge_why || "");
  if(why.indexOf("правк") >= 0) return "changes";
  if(why.indexOf("вердикт") >= 0 || why.indexOf("чекає") >= 0 || why.indexOf("не проходило") >= 0)
    return "noVerdict";
  if(why.indexOf("червоний") >= 0) return "red";
  if(why.indexOf("прогон") >= 0) return "noRun";
  return "other";
}
function reasonSummary(items){
  return summaryText(bucketCounts(items, it => t("bkt_" + reasonBucket(it))),
    REASON_KEYS.map(k => t("bkt_" + k)));
}
// Wires every rendered `<details class=grp data-proj=...>` under `root` to remember its own open/""",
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
    # Best-effort only: this host carries no node, so the real syntax check for this file already
    # happened off-host (`node --check`) before this script was written - this is a second look, free
    # when a future host happens to have node, silent when it does not.
    try:
        fd, check_path = tempfile.mkstemp(suffix=".js")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
            node = subprocess.run(["node", "--check", check_path], capture_output=True, text=True)
            if node.returncode != 0:
                sys.exit("node --check failed:\n%s" % node.stderr)
        finally:
            os.remove(check_path)
    except FileNotFoundError:
        pass
    if not os.path.exists(BAK):
        with open(PATH, encoding="utf-8") as src, open(BAK, "w", encoding="utf-8") as out:
            out.write(src.read())
    mode = os.stat(PATH).st_mode & 0o777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(PATH), prefix=".panel.js.")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, PATH)
    check = open(PATH, encoding="utf-8").read()
    if check.count(MARK) != 1:
        sys.exit("post-install assertion failed")
    print("installed, md5 %s" % hashlib.md5(check.encode()).hexdigest()[:8])


if __name__ == "__main__":
    main()
