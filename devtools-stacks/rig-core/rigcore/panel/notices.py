"""`rigcore.panel.notices` - the panel's notice feed (rig-core-2026-09-29 step 32, design section 2/8):
folding rig-notify's raw `.jsonl` rows into groups, unread/read state, and the `/api/dash/notices`
page data. Moved out of `devtools-stacks/host-scripts/review-server` by `rig/rigcore-move`.

`NOTICE_FILES`, `NOTICE_DIR` and `NOTICE_READ` deliberately did NOT move with the functions that use
them: all three are eagerly evaluated at their *own* module-level assignment (`os.path.join(os.path.
dirname(BRIDGE_STATE), ...)`, `os.path.join(STATE_DIR, ...)`), and `BRIDGE_STATE`/`STATE_DIR` are
review-server globals defined *after* the shim's own re-export insertion point - moving them made
`import rigcore.panel.notices` (which now runs right after the shim, near review-server's own top)
raise `AttributeError` on a name review-server had not defined yet. Left as review-server's own
globals; every function here reads them lazily through `_legacy_panel.NOTICE_FILES` etc. instead,
which is safe because that read only happens at *call* time, by which point review-server has
finished its own top-to-bottom execution and the name exists."""
import io
import json
import os
import re
import time

import rigcore.common.settings as _settings
import rigcore.common.text as _text
import rigcore.topics as _topics
import rigcore.common.filestore as _fs
import rigcore.panel.stores as _stores
from rigcore import _legacy_panel
import rigcore.panel.dash_tables as _dash_tables


# The categories rig-notify gives every notice, on every host (its CATEGORIES); each has a switch.
NOTIFY_EVENTS = ("models", "holds", "rooms", "reviews", "worktrees", "overseer", "sites", "updates",
                 "routing", "infra", "security")
LITELLM_ENV_FILE = os.environ.get("LITELLM_ENV", "/etc/litellm/.env")
def rig_topic_sync():
    """Copy the rig topic the bridge made (`rig:topic` in its task-topics.json) into the settings, where rig-notify on
    every host reads `rig_topic` and the 15-minute carrier takes it to the hosts that do not see the bridge's files.
    The bridge cannot write the settings (they are mounted read-only into it), the panel can. Returns the value now in
    force. A rig topic that is gone is not cleared: the bridge makes a new one on its next send and this overwrites it."""
    got = _topics.topic_canonical(_topics.RIG_KEY, snap=_legacy_panel.SNAP_DIR)
    if got and _settings.get("rig_topic") != "%d:%d" % got:
        _settings.write({"rig_topic": "%d:%d" % got}, "bridge")
    return _settings.get("rig_topic")
def notice_default_chat():
    """Where rig-notify sends when the panel names nothing: the group in TG_ALLOWED_CHATS, else its first."""
    allowed = [part.strip() for part in (_legacy_panel.env_get(LITELLM_ENV_FILE, "TG_ALLOWED_CHATS") or "").split(",")
               if part.strip()]
    groups = [chat for chat in allowed if chat.startswith("-")]
    return (groups or allowed or [""])[0]
def notice_destinations():
    """The choices for `notify_chat`: the default, every paired chat, every topic the bridge knows."""
    out = [dict(value="", **_text.both_languages("panel.notices.destination.default"))]
    state = _stores.bridge_state()
    if not state:
        return out                                                  # then only the default
    for chat in [str(c) for c in (state.get("paired") or [])]:
        group = chat.startswith("-")
        tail = " (General)" if group else ""
        out.append(dict(value=chat, **_text.both_languages("panel.notices.destination.group" if group else "panel.notices.destination.private",
                                                         chat=chat, tail=tail)))
    for key, row in sorted((state.get("bindings") or {}).items()):
        name = str((row or {}).get("topic_name") or "").strip()[:60]
        if ":" in str(key):
            out.append(dict(value=str(key), **_text.both_languages("panel.notices.destination.topic", name=name or key,
                                                                 chat=str(key).split(":")[0])))
    return out
def notice_paths():
    paths = list(_legacy_panel.NOTICE_FILES)
    paths += [os.path.join(_legacy_panel.NOTICE_DIR, name) for name in _fs.names(_legacy_panel.NOTICE_DIR, ".jsonl")
              if not name.startswith(".")]
    return paths
def notice_rows():
    """Every notice in every file, with its Telegram outcome folded in, newest first.

    rig-panel-2026-09-24: the notices block folds and pages. Re-read only when a file changed (mtime and
    size), and never more than the last NOTICE_FILE_MAX bytes of one file: rig-notify trims its own file to
    its newest half past 512 KB, and this makes sure a file that was not trimmed cannot slow the page.
    """
    stamp = []
    for path in notice_paths():
        try:
            info = os.stat(path)
            stamp.append((path, info.st_mtime, info.st_size))
        except OSError:
            continue
    if _NOTICE_CACHE.get("stamp") == stamp:
        return _NOTICE_CACHE["rows"]
    rows, outcomes = {}, {}
    for path, _mtime, size in stamp:
        raw = _fs.read_tail(path, NOTICE_FILE_MAX)
        for line in raw.splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict) or not row.get("id"):
                continue
            if "text" in row:
                rows[str(row["id"])] = row
            elif row.get("telegram"):
                outcomes[str(row["id"])] = row                # file order: the last word wins
    for nid, said in outcomes.items():
        if nid in rows:
            rows[nid]["telegram"] = said.get("telegram")
            rows[nid]["telegram_detail"] = said.get("detail") or ""
            for where in ("chat", "thread", "message_id", "message_ids"):        # where it arrived, when the sender says
                if said.get(where) not in (None, "", []):
                    rows[nid][where] = said[where]
    ordered = sorted(rows.values(), key=lambda row: float(row.get("at") or 0), reverse=True)
    _NOTICE_CACHE.update({"stamp": stamp, "rows": ordered})
    return ordered
_NOTICE_CACHE = {}
NOTICE_FILE_MAX = 2 * 1024 * 1024
NOTICE_RANK = {"critical": 4, "urgent": 3, "warning": 2, "info": 1, "test": 0}
# rig-host-2026-09-29-the-notice-feed-repeats-itself, item 3: the panel's own coarser read of
# rig-notify's severity - action is worth the unread badge, warn is the ordinary case, info is not
# unread-worthy. rig-notify's own five-value severity stays as it is (quiet hours and the guards that
# set it are unrelated to this); this is only how the panel counts, not a rename of that vocabulary.
NOTICE_TIER = {"critical": "action", "urgent": "action", "warning": "warn", "info": "info", "test": "info"}
def notice_tier(severity):
    return NOTICE_TIER.get(severity, "warn")
def notices_read_state():
    """(everything up to this time is read, {row key: read up to this time})."""
    said = _fs.read_json(_legacy_panel.NOTICE_READ, None, dict)
    if said is None:
        return 0.0, {}                                              # never read: all unread
    keys = {}
    for key, when in (said.get("keys") or {}).items():
        try:
            keys[str(key)] = float(when)
        except (TypeError, ValueError):
            continue
    return float(said.get("read_until") or 0), keys
# rig-panel-2026-09-27 follow-up: a notice's own text often already names a room or a task
# ("libs/@foundation: sk-run refused: ...", a cid in a "room X held" line) and drawNotices() used to
# print it as plain text anyway - the operator had to go find the room or task by hand. `NOTICE_CID`
# only matches a token shaped like the 8-hex-char room ids this panel uses everywhere else; it still
# has to match a real, currently-known room before it becomes a link, so a stray hex-looking word in a
# notice never turns into a link that 404s. `NOTICE_TASK_TOKEN` is deliberately narrow (three or more
# hyphen-separated parts) - a task id is never a bare word, and this must not turn an ordinary sentence
# into false positives.
NOTICE_CID = re.compile(r"\b[0-9a-f]{8}\b")
NOTICE_TASK_TOKEN = re.compile(r"\b[a-z][a-z0-9]*(?:-[a-z0-9]+){2,}\b")
def known_task_ids():
    """Every open task id, across every project - what `notice_links()` checks a text token against."""
    def produce():
        ids = set()
        for entry in _dash_tables.dash_tasks().values():
            for item in entry.get("open") or []:
                ids.add(item["id"])
        return ids
    return _legacy_panel.cached("known_task_ids", 120, produce)
def notice_links(text, room_cids):
    """(cid, task) - the first room id / open task id this notice's own text names, confirmed against
    what actually exists rather than guessed at; ("", "") when it names neither."""
    cid = ""
    match = NOTICE_CID.search(text or "")
    if match and any(existing.startswith(match.group(0)) for existing in room_cids):
        cid = match.group(0)
    task = ""
    ids = known_task_ids()
    for token in NOTICE_TASK_TOKEN.findall(text or ""):
        if token in ids:
            task = token
            break
    return cid, task
def notice_groups():
    """The folded rows, newest first: one per host and text-shape, with how many and how many unread."""
    read_until, keys = notices_read_state()
    # Computed once for the whole pass, not once per group: raw_rows() reads every goal.json off disk,
    # and a notice inbox can hold hundreds of groups.
    room_cids = [cid for cid, _row, _created, _updated in _legacy_panel.raw_rows()]
    groups, order, total = {}, [], 0
    for row in notice_rows():
        total += 1
        at = float(row.get("at") or 0)
        host = str(row.get("host") or "")
        key = "%s|%s" % (host, row.get("dedup") or row.get("kind") or row.get("id"))
        group = groups.get(key)
        if group is None:
            text = str(row.get("text") or "")[:1500]
            cid_link, task_link = notice_links(text, room_cids)
            group = groups[key] = {
                "key": key, "id": row.get("id"), "at": at, "iso": row.get("iso") or "", "host": host,
                "via": row.get("via") or "", "source": row.get("source") or "",
                "severity": row.get("severity") or "", "tier": notice_tier(row.get("severity") or ""),
                "kind": row.get("kind") or "",
                "event": row.get("event") or "", "category": row.get("category") or "",
                "text": text, "telegram": row.get("telegram") or "pending",
                "telegram_detail": row.get("telegram_detail") or "", "count": 0, "unread": 0,
                "cid": cid_link, "task": task_link}
            order.append(key)
        # `repeats`: rig-notify (rig-host-2026-09-29-the-notice-feed-repeats-itself) now folds a repeat of
        # the same subject into one row instead of a fresh one, so one line here can already speak for
        # several occurrences - `count`/`unread` add the row's own `repeats` rather than 1, so the total
        # this panel shows still matches how many times it actually happened.
        repeats = int(row.get("repeats") or 1)
        group["count"] += repeats
        group["first_iso"] = row.get("iso") or ""
        if at > max(read_until, keys.get(key, 0.0)):
            group["unread"] += repeats
    return [groups[key] for key in order], total
def dash_notices(query=None):
    """One page of folded rows, the summary line, and what the filters can choose from."""
    query = query or {}

    def asked(name):
        return str((query.get(name) or [""])[0]).strip()

    def number(name, default, low, high):
        try:
            return max(low, min(high, int(asked(name) or default)))
        except ValueError:
            return default

    rank = lambda severity: NOTICE_RANK.get(severity, 1)
    groups, total = notice_groups()
    unread = [g for g in groups if g["unread"]]
    # rig-host-2026-09-29-the-notice-feed-repeats-itself, item 3: the headline counter (the badge the
    # owner reads first) counts distinct unread *subjects* of warn/action tier, not summed occurrences -
    # an info-tier subject (a `committed_no_writeup` the rig itself already closed with an Outcome) is
    # still visible in the list, just not what inflates this number. Measured before this fix: 788 lines
    # in the file, one panel badge reading 244 "unread" - almost all of it repeats of a few subjects.
    countable_unread = [g for g in unread if g["tier"] in ("warn", "action")]
    summary = {"unread": len(countable_unread), "unread_rows": len(countable_unread),
               "highest": max((g["severity"] for g in unread), key=rank, default=""),
               "newest_iso": groups[0]["iso"] if groups else "",
               "critical_unread": [g for g in unread if g["severity"] == "critical"][:5]}
    facets = {"host": sorted({g["host"] for g in groups if g["host"]}),
              "category": sorted({g["category"] for g in groups if g["category"]}),
              "severity": sorted({g["severity"] for g in groups if g["severity"]}, key=rank, reverse=True)}
    host, category, severity = asked("host"), asked("category"), asked("severity")
    only_unread = asked("unread") in ("1", "true", "yes")
    shown = [g for g in groups
             if (not host or g["host"] == host) and (not category or g["category"] == category)
             and (not severity or g["severity"] == severity) and (not only_unread or g["unread"])]
    limit, offset = number("limit", 20, 1, 100), number("offset", 0, 0, 10 ** 6)
    sources = []
    for path in notice_paths():
        try:
            sources.append({"file": path, "minutes": round((time.time() - os.path.getmtime(path)) / 60, 1),
                            "bytes": os.path.getsize(path)})
        except OSError:
            continue
    return {"notices": shown[offset:offset + limit], "matched": len(shown), "offset": offset, "limit": limit,
            "more": offset + limit < len(shown), "rows": len(groups), "total": total,
            "unread": summary["unread"], "summary": summary, "facets": facets, "sources": sources}
def notices_mark_read(data=None, caller=None):
    """Mark rows read (`keys`), or everything up to now (`all`). The mark lives beside the drafts."""
    data = data or {}
    read_until, keys = notices_read_state()
    now = time.time()
    if data.get("all"):
        read_until, keys = now, {}
    else:
        asked = [str(key) for key in (data.get("keys") or []) if str(key).strip()][:500]
        if not asked:
            return {"ok": False, "error": "say which rows (keys), or all"}, 400
        for key in asked:
            keys[key] = now
    keys = dict(sorted(((k, v) for k, v in keys.items() if v > read_until), key=lambda kv: -kv[1])[:5000])
    try:
        os.makedirs(_legacy_panel.STATE_DIR, exist_ok=True)
        with io.open(_legacy_panel.NOTICE_READ + ".tmp", "w", encoding="utf-8") as handle:
            json.dump({"read_until": read_until, "keys": keys,
                       "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))}, handle)
        os.replace(_legacy_panel.NOTICE_READ + ".tmp", _legacy_panel.NOTICE_READ)
    except OSError as error:
        return {"ok": False, "error": str(error)[:120]}, 500
    _legacy_panel.note_action("notices read", _legacy_panel.NOTICE_READ, {"ok": True, "all": bool(data.get("all")),
                                             "rows": len(data.get("keys") or [])}, caller=caller)
    return {"ok": True, "read_until": read_until, "rows_marked": len(keys)}, 200

__all__ = ['LITELLM_ENV_FILE', 'rig_topic_sync', 'NOTICE_CID', 'NOTICE_FILE_MAX', 'NOTICE_RANK', 'NOTICE_TASK_TOKEN', 'NOTICE_TIER', 'NOTIFY_EVENTS', '_NOTICE_CACHE', 'dash_notices', 'known_task_ids', 'notice_default_chat', 'notice_destinations', 'notice_groups', 'notice_links', 'notice_paths', 'notice_rows', 'notice_tier', 'notices_mark_read', 'notices_read_state']
