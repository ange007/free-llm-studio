#!/usr/bin/env python3
"""The notices block starts folded to one line, and the list is paged by the server.

THE MEASUREMENT (2026-09-24, review-server 61c3c285 on devtools LXC 109, the notices block from
rig/.the-panel-shows-every-notice.py live since the 23:31 UTC restart)

  * The block was always open. `/api/dash/notices` returned every folded row up to 150 (17 notices, 15
    rows at the time), and the page drew the first 60 of them in one go, each with its full text. The
    owner's reading of it: collapsed by default, one summary line (unread count, the highest severity among
    the unread, when the newest came), expand on click, and remember the choice per browser.
  * No filter and no way through a long list: no host, category, severity or "unread only" filter, no
    paging, and one "mark read" that only covered everything.
  * Every request parsed every notices file again. Each file is bounded by rig-notify (trimmed to its
    newest half past 512 KB) and the carried copies are too, but the endpoint trusted that.

WHAT THIS CHANGES (only text rig/.the-panel-shows-every-notice.py put in; each anchor must occur once)

  * `notice_rows()` is re-read only when a file's mtime or size changed, and it reads at most the last
    2 MB of any one file, so an unbounded file can never reach it.
  * `dash_notices(query)`: `limit` (default 20, at most 100), `offset`, and the filters `host`, `category`,
    `severity` and `unread=1`, newest first. It also returns `matched`, `more`, the facets for the
    filters, and a `summary` (unread, unread rows, highest unread severity, newest, and up to five unread
    critical rows).
  * The read state is `{read_until, keys: {host|dedup: when}}`. `POST {action: read, keys: [...]}` marks
    rows ("this one", "all shown"), and `{action: read, all: true}` marks everything.
  * The block is folded by default into one summary line; `localStorage.noticesOpen` remembers the choice.
    An unread critical row still shows its one line while folded. Opened, the block has the filters, the
    rows with a per-row "read" button, "N more", and "mark shown read". A refresh keeps as many rows as are
    already shown. uk and en.

Idempotent (marker); ast.parse before install; mode kept; temp + os.replace; `.bak-<slug>`.
Run on 109:  python3 this.py [/usr/local/bin/review-server]
"""
import ast
import hashlib
import os
import shutil
import sys

SLUG = "the-notices-block-folds-and-pages"
MARK = "rig-panel-2026-09-24: the notices block folds and pages"
LIVE = sys.argv[1] if len(sys.argv) > 1 else "/usr/local/bin/review-server"

BACKEND = r'''def notice_rows():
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
        try:
            with io.open(path, "rb") as handle:
                if size > NOTICE_FILE_MAX:
                    handle.seek(size - NOTICE_FILE_MAX)
                    handle.readline()                            # the first line is cut; drop it
                raw = handle.read().decode("utf-8", "replace")
        except OSError:
            continue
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
    ordered = sorted(rows.values(), key=lambda row: float(row.get("at") or 0), reverse=True)
    _NOTICE_CACHE.update({"stamp": stamp, "rows": ordered})
    return ordered


_NOTICE_CACHE = {}
NOTICE_FILE_MAX = 2 * 1024 * 1024
NOTICE_RANK = {"critical": 4, "urgent": 3, "warning": 2, "info": 1, "test": 0}


def notices_read_state():
    """(everything up to this time is read, {row key: read up to this time})."""
    try:
        said = json.load(io.open(NOTICE_READ, encoding="utf-8"))
    except Exception:                                             # noqa: BLE001 - never read: all unread
        return 0.0, {}
    keys = {}
    for key, when in (said.get("keys") or {}).items():
        try:
            keys[str(key)] = float(when)
        except (TypeError, ValueError):
            continue
    return float(said.get("read_until") or 0), keys


def notice_groups():
    """The folded rows, newest first: one per host and text-shape, with how many and how many unread."""
    read_until, keys = notices_read_state()
    groups, order, total = {}, [], 0
    for row in notice_rows():
        total += 1
        at = float(row.get("at") or 0)
        host = str(row.get("host") or "")
        key = "%s|%s" % (host, row.get("dedup") or row.get("kind") or row.get("id"))
        group = groups.get(key)
        if group is None:
            group = groups[key] = {
                "key": key, "id": row.get("id"), "at": at, "iso": row.get("iso") or "", "host": host,
                "via": row.get("via") or "", "source": row.get("source") or "",
                "severity": row.get("severity") or "", "kind": row.get("kind") or "",
                "event": row.get("event") or "", "category": row.get("category") or "",
                "text": str(row.get("text") or "")[:1500], "telegram": row.get("telegram") or "pending",
                "telegram_detail": row.get("telegram_detail") or "", "count": 0, "unread": 0}
            order.append(key)
        group["count"] += 1
        group["first_iso"] = row.get("iso") or ""
        if at > max(read_until, keys.get(key, 0.0)):
            group["unread"] += 1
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
    summary = {"unread": sum(g["unread"] for g in groups), "unread_rows": len(unread),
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
        os.makedirs(STATE_DIR, exist_ok=True)
        with io.open(NOTICE_READ + ".tmp", "w", encoding="utf-8") as handle:
            json.dump({"read_until": read_until, "keys": keys,
                       "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))}, handle)
        os.replace(NOTICE_READ + ".tmp", NOTICE_READ)
    except OSError as error:
        return {"ok": False, "error": str(error)[:120]}, 500
    note_action("notices read", NOTICE_READ, {"ok": True, "all": bool(data.get("all")),
                                             "rows": len(data.get("keys") or [])}, caller=caller)
    return {"ok": True, "read_until": read_until, "rows_marked": len(keys)}, 200


def dash_health():'''

JS = r'''// rig-panel-2026-09-24: the notices inbox. One row per host and text-shape, newest first; the badge on
// the tab is the unread count. rig-panel-2026-09-24: the notices block folds and pages - folded by default
// to one summary line (remembered per browser), paged by the server, filtered by host, category, severity
// and "unread only"; "read" per row, "mark shown read", and "mark all read".
let NOTICE_UNREAD = 0;
const NOTICE_VIEW = {rows: [], host: "", category: "", severity: "", unread: false};
const noticesOpen = () => localStorage.getItem("noticesOpen") === "1";

function noticeBadge(){
  const badge = $("nbadge");
  if(!badge) return;
  badge.textContent = NOTICE_UNREAD ? String(NOTICE_UNREAD) : "";
  badge.style.display = NOTICE_UNREAD ? "" : "none";
}

const noticeSev = r => (r.severity === "urgent" || r.severity === "critical") ? "bad"
                                                                              : (r.severity === "test" ? "ok" : "old");

function noticeTg(r){
  const key = "tg_" + String(r.telegram || "pending").replace(/[^a-z]/g, "");
  const said = t(key);
  return (said === key ? String(r.telegram || "") : said) + (r.telegram_detail ? " (" + r.telegram_detail + ")" : "");
}

function noticeHead(r){
  return "<b>" + esc(r.host) + "</b> · " + esc(r.source) + (r.category ? " · " + esc(r.category) : "") +
    (r.severity === "critical" ? " · <b>critical</b>" : "") + " · " + esc(ago(r.iso)) +
    (r.count > 1 ? " · " + esc(t("noticesTimes", {n: r.count})) : "");
}

function noticeRow(r){
  return "<div class='item " + noticeSev(r) + "' style='display:block;margin:0 0 6px;" +
    (r.unread ? "border-left:3px solid var(--bad,#c33);padding-left:8px" : "opacity:.85") + "'>" +
    noticeHead(r) + " · <span class=sub>" + esc(noticeTg(r)) + "</span>" +
    (r.unread ? " <button type=button data-nread='" + esc(r.key) + "'>" + esc(t("noticesMarkOne")) + "</button>" : "") +
    "<div style='white-space:pre-wrap;word-break:break-word;margin-top:3px'>" + esc(r.text) + "</div></div>";
}

function noticeQuery(offset, limit){
  const view = NOTICE_VIEW;
  const params = new URLSearchParams({limit: String(limit), offset: String(offset)});
  if(view.host) params.set("host", view.host);
  if(view.category) params.set("category", view.category);
  if(view.severity) params.set("severity", view.severity);
  if(view.unread) params.set("unread", "1");
  return "/api/dash/notices?" + params.toString();
}

function noticeSelect(name, values, anyKey){
  return "<select data-nfilter='" + name + "'><option value=''>" + esc(t(anyKey)) + "</option>" +
    (values || []).map(v => "<option" + (NOTICE_VIEW[name] === v ? " selected" : "") + ">" + esc(v) + "</option>").join("") +
    "</select>";
}

async function drawNotices(more){
  const open = noticesOpen();
  const offset = more ? NOTICE_VIEW.rows.length : 0;
  // A refresh keeps as many rows as are already on screen; "more" asks for the next page.
  const limit = more ? 20 : Math.min(100, Math.max(20, NOTICE_VIEW.rows.length));
  const data = await get(noticeQuery(offset, limit));
  NOTICE_UNREAD = data.unread || 0;
  noticeBadge();
  NOTICE_VIEW.rows = more ? NOTICE_VIEW.rows.concat(data.notices || []) : (data.notices || []);
  const s = data.summary || {};
  const line = "<div class=sub id=noticesToggle role=button tabindex=0 aria-expanded=" + open +
    " style='cursor:pointer;margin-bottom:6px'>" + (open ? "▾ " : "▸ ") +
    (s.unread ? "<b>" + esc(t("noticesUnread", {n: s.unread})) + "</b>" : esc(t("noticesAllRead"))) +
    (s.highest ? " · " + esc(t("noticesHighest")) + " <b>" + esc(s.highest) + "</b>" : "") +
    (s.newest_iso ? " · " + esc(t("noticesNewest")) + " " + esc(ago(s.newest_iso)) : "") +
    " · " + esc(t("noticesCount", {n: data.total || 0})) +
    (s.unread ? " <button type=button id=noticesMark>" + esc(t("noticesMark")) + "</button>" : "") + "</div>";
  let body = "";
  if(!open){
    // Folded: an unread critical notice still shows its one line.
    body = (s.critical_unread || []).map(r => "<div class='item bad' style='display:block;margin:0 0 4px'>" +
      noticeHead(r) + " · " + esc(String(r.text || "").split("\n")[0].slice(0, 160)) + "</div>").join("");
  } else {
    const f = data.facets || {};
    const filters = "<div class=sub style='margin:0 0 8px;display:flex;gap:6px;flex-wrap:wrap;align-items:center'>" +
      noticeSelect("host", f.host, "noticesAnyHost") + noticeSelect("category", f.category, "noticesAnyCategory") +
      noticeSelect("severity", f.severity, "noticesAnySeverity") +
      "<label><input type=checkbox id=noticesUnreadOnly" + (NOTICE_VIEW.unread ? " checked" : "") + "> " +
      esc(t("noticesUnreadOnly")) + "</label></div>";
    const rows = NOTICE_VIEW.rows;
    const left = Math.max(0, (data.matched || 0) - rows.length);
    const shownUnread = rows.filter(r => r.unread).length;
    const foot = "<div class=sub style='margin-top:6px;display:flex;gap:6px;flex-wrap:wrap'>" +
      (left ? "<button type=button id=noticesMore>" + esc(t("noticesMore", {n: left})) + "</button>" : "") +
      (shownUnread ? "<button type=button id=noticesMarkShown>" + esc(t("noticesMarkShown")) + "</button>" : "") +
      "</div>";
    const files = (data.sources || []).map(src =>
      esc(String(src.file).split("/").pop()) + " " + esc(Math.round(src.minutes)) + t("uMin")).join(", ");
    body = filters + (rows.length ? rows.map(noticeRow).join("") : "<div class=sub>" + esc(t("noticesNone")) + "</div>") +
      foot + (files ? "<div class=sub style='margin-top:6px'>" + esc(t("noticesSources")) + ": " + files + "</div>" : "");
  }
  $("notices").innerHTML = line + body;
  const toggle = $("noticesToggle");
  const flip = event => {
    if(event && event.target && event.target.tagName === "BUTTON") return;
    localStorage.setItem("noticesOpen", noticesOpen() ? "0" : "1");
    drawNotices();
  };
  toggle.onclick = flip;
  toggle.onkeydown = event => { if(event.key === "Enter" || event.key === " ") { event.preventDefault(); flip(); } };
  const markRead = async body => { await post("/api/dash/notices", Object.assign({action: "read"}, body)); await drawNotices(); };
  const all = $("noticesMark");
  if(all) all.onclick = () => { all.disabled = true; markRead({all: true}); };
  const shown = $("noticesMarkShown");
  if(shown) shown.onclick = () => { shown.disabled = true;
    markRead({keys: NOTICE_VIEW.rows.filter(r => r.unread).map(r => r.key)}); };
  const moreButton = $("noticesMore");
  if(moreButton) moreButton.onclick = () => { moreButton.disabled = true; drawNotices(true); };
  $("notices").querySelectorAll("[data-nread]").forEach(button => {
    button.onclick = () => { button.disabled = true; markRead({keys: [button.dataset.nread]}); };
  });
  $("notices").querySelectorAll("[data-nfilter]").forEach(select => {
    select.onchange = () => { NOTICE_VIEW[select.dataset.nfilter] = select.value; NOTICE_VIEW.rows = []; drawNotices(); };
  });
  const onlyUnread = $("noticesUnreadOnly");
  if(onlyUnread) onlyUnread.onchange = () => { NOTICE_VIEW.unread = onlyUnread.checked; NOTICE_VIEW.rows = []; drawNotices(); };
  return data;
}

async function drawHealth(){'''

UK_ADD = '''    noticesAllRead: "усе прочитано", noticesHighest: "найвища", noticesNewest: "найновіше",
    noticesMore: "ще {n}", noticesMarkShown: "позначити показані прочитаними", noticesMarkOne: "прочитано",
    noticesAnyHost: "усі хости", noticesAnyCategory: "усі категорії", noticesAnySeverity: "будь-яка важливість",
    noticesUnreadOnly: "лише непрочитані",
'''
EN_ADD = '''    noticesAllRead: "all read", noticesHighest: "highest", noticesNewest: "newest",
    noticesMore: "{n} more", noticesMarkShown: "mark shown read", noticesMarkOne: "read",
    noticesAnyHost: "all hosts", noticesAnyCategory: "all categories", noticesAnySeverity: "any severity",
    noticesUnreadOnly: "unread only",
'''
UK_ANCHOR = '''    noticesNone: "сповіщень ще немає", noticesUnread: "непрочитаних: {n}", noticesMark: "позначити прочитаним",
'''
EN_ANCHOR = '''    noticesNone: "no notices yet", noticesUnread: "unread: {n}", noticesMark: "mark read",
'''

HUNKS = [
    ("backend", ("def notice_rows():\n", "def dash_health():"), BACKEND),
    ("js", ("// rig-panel-2026-09-24: the notices inbox. One row per host", "async function drawHealth(){"), JS),
    ("GET", '''            return self._json(dash_notices())''', '''            return self._json(dash_notices(query))'''),
    ("POST", '''            body, status = notices_mark_read(caller=caller)''',
     '''            body, status = notices_mark_read(data, caller=caller)'''),
    ("uk", UK_ANCHOR, UK_ANCHOR + UK_ADD),
    ("en", EN_ANCHOR, EN_ANCHOR + EN_ADD),
    ("uk mark", '''noticesMark: "позначити прочитаним",''', '''noticesMark: "позначити все прочитаним",'''),
    ("en mark", '''noticesMark: "mark read",''', '''noticesMark: "mark all read",'''),
]


def main():
    text = open(LIVE, encoding="utf-8").read()
    if MARK in text:
        print("already in place in %s (%s)" % (LIVE, hashlib.md5(text.encode()).hexdigest()))
        return
    if "rig-panel-2026-09-24: the notices inbox" not in text:
        sys.exit("MISS: rig/.the-panel-shows-every-notice.py is not installed here - this refines it")
    for name, old, new in HUNKS:
        if isinstance(old, tuple):
            start, end = old
            i = text.find(start)
            j = text.find(end, i + 1) if i >= 0 else -1
            if text.count(start) != 1 or j < 0:
                sys.exit("MISS %s: region %r .. %r (start occurs %d times)" % (name, start[:50], end[:30],
                                                                             text.count(start)))
            text = text[:i] + new + text[j + len(end):]
        else:
            if text.count(old) != 1:
                sys.exit("MISS %s: %r occurs %d times" % (name, old[:70], text.count(old)))
            text = text.replace(old, new, 1)
    ast.parse(text, LIVE)
    for needle in (MARK, "def notice_groups():", "NOTICE_FILE_MAX", "noticesOpen", "data-nread",
                   "dash_notices(query)", "notices_mark_read(data, caller=caller)"):
        if needle not in text:
            sys.exit("POST: %r missing after the patch" % needle)
    mode = os.stat(LIVE).st_mode & 0o7777
    shutil.copy2(LIVE, LIVE + ".bak-" + SLUG)
    tmp = LIVE + ".tmp-" + SLUG
    with open(tmp, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, LIVE)
    print("patched %s: %d hunks, mode %o, md5 %s" % (LIVE, len(HUNKS), mode,
                                                    hashlib.md5(open(LIVE, "rb").read()).hexdigest()))


if __name__ == "__main__":
    main()
