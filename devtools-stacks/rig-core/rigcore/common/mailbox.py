"""`rigcore.common.mailbox` - the one writer of the review mailbox: the files the panel (and the bridge itself) leave in
`reviews/` for the bridge's `take_reviews` to pick up (`<cid>.json` comments and note, `<cid>.decision.json`,
`<cid>.confirm.json`, `<cid>.ask.json`, `<cid>.reviewer.json`). Reading them back is `rigcore.panel.decisions`.

Every file is written whole or not at all (`filestore.atomic_write`): `take_reviews` reads the directory on its own clock,
and a half-written file is one it fails to parse. A note nobody has collected yet is merged with the next one for the
same room rather than overwritten, so two writers (the panel's send, the bridge's review defects) lose nothing.
"""
import os

import rigcore.common.filestore as _fs


def post(review_dir, name, body):
    """Leave `reviews/<name>` for the bridge."""
    _fs.write_json(os.path.join(review_dir, name), body, ensure_ascii=False)




def _combine(older, newer):
    """Two notes for one room as one: the comments of both, the notes one after the other (a repeat is not repeated)."""
    comments = list(older.get("comments") or [])
    comments += [c for c in newer.get("comments") or [] if c not in comments]
    before, now = str(older.get("note") or "").strip(), str(newer.get("note") or "").strip()
    note = before if (not now or now in before) else (before + "\n\n" + now if before else now)
    merged = dict(newer, comments=comments, note=note)
    if older.get("owner") or newer.get("owner"):
        merged["owner"] = True                     # the owner's fix (`decide.card_fix`) keeps its authority when another note joins it
    return merged


def post_note(review_dir, cid, payload):
    """Leave `reviews/<cid>.json` (`{cid, branch, title, comments, note}`), merged with one the bridge has not taken."""
    _fs.update_json(os.path.join(review_dir, "%s.json" % cid), lambda old: _combine(old, payload), default={},
                    ensure_ascii=False, indent=1)


# ------------------------------------------------------------------------------------------------ the bridge's side
# The bridge claims a file by renaming it (`filestore.claim`), works on it for as long as it takes, then settles it. A
# note the panel posts meanwhile goes into a NEW `<cid>.json`, so it is waiting for the next pass, not lost to the
# removal at the end of this one. A file that is still being carried out is still there under its claimed name
# (`CLAIMED`), which `rigcore.panel.decisions` reads as "pending" and "taken".
CLAIMED = _fs.CLAIMED


def _is_note(name):
    return name.endswith(".json") and "." not in name[:-len(".json")]


def waiting(review_dir):
    """The names of the files waiting for the bridge, in name order. A claimed file is not waiting: a lane of `rigcore.presses` is
    carrying it out (files run side by side now, so a scan never takes a claim for a dead one; `recover` does, once at start)."""
    try:
        return sorted(name for name in os.listdir(review_dir) if name.endswith(".json"))
    except OSError:
        return []


def recover(review_dir):
    """Put back every claimed file: called once when the bridge starts, so a claim is a process that died. The names put back."""
    try:
        names = sorted(os.listdir(review_dir))
    except OSError:
        return []
    back = [name[:-len(CLAIMED)] for name in names if name.endswith(CLAIMED)]
    for name in back:
        put_back(review_dir, name)
    return back


def take(review_dir, name):
    """Claim `reviews/<name>` and read it: `(body, "")`; `(None, "")` when it is gone; `(None, why)` when it cannot be
    read (it is put back, so the next pass tries again)."""
    held = _fs.claim(os.path.join(review_dir, name))
    if held is None:
        return None, ""
    body, status = _fs.read_status(held, None, dict)
    if status != "ok":
        put_back(review_dir, name)
        return None, status
    return body, ""


def put_back(review_dir, name):
    """The file could not be dealt with yet: leave it for the next pass (merged with what was posted since)."""
    _fs.unclaim(os.path.join(review_dir, name), merge=_combine if _is_note(name) else None)


def drop_review_requests(review_dir, cid):
    """Remove the reviewer request the panel left for room `cid` (`<cid>.reviewer.json`, claimed or not), so no reviewer is
    started for it later. The names removed, [] when none waited."""
    dropped = []
    for name in ("%s.reviewer.json" % cid, "%s.reviewer.json%s" % (cid, CLAIMED)):
        try:
            os.remove(os.path.join(review_dir, name))
            dropped.append(name)
        except OSError:
            pass
    return dropped


def finish(review_dir, name, into=None):
    """The file is dealt with: remove it, or move it into `into` (a folder) to keep a failed one out of the way."""
    _fs.settle_claim(os.path.join(review_dir, name), into=into)
