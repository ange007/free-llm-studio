#!/usr/bin/env python3
"""rig-host-2026-09-29-the-notice-feed-repeats-itself, item 4: one-off cleanup of notices.jsonl.

The dedup fix (the paired `rig-notify`/`room-outcome-audit`/`rig-autodispatch` patches) only folds a NEW
notice into an EXISTING row - it cannot retroactively undo the rows already written before it was
installed. Measured live (109, 2026-09-29): 788 lines, the panel's badge reading 244 "unread", the large
majority repeats of a handful of subjects. This walks the file once and replays rig-notify's own
fold-and-merge rule (`merge_or_append()`'s logic: same subject - `(host, dedup-or-kind-or-id)`, same
`kind_of()`-folded content, inside the same 24 h window - kept in sync with rig-notify by hand, not
imported, so this one-off tool has no runtime dependency on which host's rig-notify happens to be on
disk) over the `text` rows already there, oldest first, so the result is the file the fix would have
produced had it been running the whole time: one row per subject per 24 h window, carrying `repeats` and
`last_at`. `telegram`-outcome lines (no `text` of their own) are left exactly as they are, including the
ones that now name a row this pass folded away - orphaned, not deleted; `notice_rows()` already tolerates
an outcome line matching nothing.

Idempotent: refuses to collapse a second time once its own backup exists - `.bak-dedup-20260929`, the
name the task itself specifies, distinct from the `.bak-rig-host-2026-09-29-the-notice-feed-repeats-
itself` the *code* patches use for themselves.

Run on 109 (or wherever NOTICES lives) as root: python3 this.py [/var/lib/rig-notify/notices.jsonl]
"""
import hashlib
import io
import json
import os
import re
import sys
import tempfile

PATH = sys.argv[1] if len(sys.argv) > 1 else "/var/lib/rig-notify/notices.jsonl"
BAK = PATH + ".bak-dedup-20260929"
REPEAT_MERGE_WINDOW = 24 * 3600     # kept in step with rig-notify's own constant of the same name


def kind_of(text):
    """rig-notify's own fold, copied verbatim (see that file for why): every run of digits becomes a
    single `#`, so a message differing only by a running number - "ran 754 min" vs "ran 1572 min" - folds
    to the same shape."""
    folded = re.sub(r"0x[0-9a-fA-F]+", "#", text or "")
    folded = re.sub(r"\d+", "#", folded)
    folded = re.sub(r"\s+", " ", folded).strip()[:400]
    return hashlib.sha256(folded.encode("utf-8")).hexdigest()[:16]


def collapse(rows):
    """`rows`, oldest first -> (collapsed rows in the same relative order, before-count, after-count).

    Mirrors `notice_groups()`'s own grouping key (`dedup` else `kind` else `id`) and `merge_or_append()`'s
    own window/fold test, replayed in time order rather than rig-notify's "is there already a recent
    match" single lookback, so a subject that fired, went quiet for days, then fired again still collapses
    into two rows (or more), never one that pretends the gap never happened.
    """
    open_by_key = {}     # group key -> the surviving row dict, still in `out`, still open to a merge
    out = []
    before = 0
    for row in rows:
        if not isinstance(row, dict) or "text" not in row:
            out.append(row)                                    # a telegram-outcome line: pass through
            continue
        before += 1
        key = row.get("dedup") or row.get("kind") or row.get("id")
        at = float(row.get("at") or 0)
        fold = row.get("fold") or kind_of(str(row.get("text") or ""))
        host = row.get("host") or ""
        existing = open_by_key.get((host, key))
        if existing is not None:
            last = float(existing.get("last_at") or existing.get("at") or 0)
            if at - last < REPEAT_MERGE_WINDOW and (existing.get("fold") or kind_of(
                    str(existing.get("text") or ""))) == fold:
                existing["repeats"] = int(existing.get("repeats") or 1) + 1
                existing["last_at"] = row.get("at")
                existing["last_iso"] = row.get("iso")
                continue                                        # folded - not appended as its own row
        row = dict(row)
        row.setdefault("fold", fold)
        row.setdefault("repeats", 1)
        row.setdefault("last_at", row.get("at"))
        open_by_key[(host, key)] = row
        out.append(row)
    after = sum(1 for row in out if isinstance(row, dict) and "text" in row)
    return out, before, after


def main():
    if os.path.exists(BAK):
        print("already collapsed (backup exists at %s) - nothing to do" % BAK)
        return 0
    try:
        raw = io.open(PATH, encoding="utf-8").read()
    except OSError as error:
        sys.exit("cannot read %s: %s" % (PATH, error))
    parsed, verbatim = [], []
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            parsed.append(json.loads(line))
        except ValueError:
            verbatim.append(line)          # kept as-is, appended at the end - never silently dropped
    lines_before = len(parsed) + len(verbatim)
    collapsed, before, after = collapse(parsed)
    # Unparsable lines (should not exist, but this must not silently drop a line it could not read) are
    # appended at the end, verbatim - never in the middle, where they could land between a subject's own
    # rows and quietly break a future collapse's ordering assumption.

    with io.open(PATH, encoding="utf-8") as fh:
        original = fh.read()
    with io.open(BAK, "w", encoding="utf-8") as out:
        out.write(original)

    mode = os.stat(PATH).st_mode & 0o777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(PATH) or ".", prefix=".notices.")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        for row in collapsed:
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        for line in verbatim:
            fh.write(line + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, PATH)
    print("collapsed %s: %d text row(s) -> %d (%d total line(s) before, backup at %s)"
          % (PATH, before, after, lines_before, BAK))
    return 0


if __name__ == "__main__":
    sys.exit(main())
