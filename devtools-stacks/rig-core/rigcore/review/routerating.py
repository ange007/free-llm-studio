"""`rigcore.review.routerating` - first-round review verdicts per author route, and a shadow demotion guard.

rig-model-2026-10-13-rate-author-routes-by-first-round-review-verdicts. A task's FIRST landed review round says how its author's
work reads to an independent reviewer; the author route is the model that served the reviewed turns (`independence.author_served`),
keyed by `independence.canonical` so the spelling a lane, the spend log and the index give one model is one route.

Store: `route-verdicts.json` (default `/var/lib/review-server/`, `RIG_ROUTE_VERDICTS`), written by the `route-verdicts` host script,
carried to the gateway beside `model-outcomes.json`. It holds the rows (one per task: id, task, at, verdict, route, served, share,
check) and the summary built from them. A row is `ok` or `changes` only: a void round, a `diagnosis` and a rejection of a run the
BASE broke are not verdicts on the author.

Guard: a route is marked demoted in a stratum (`check` = the task declares a runnable check, `no-check` = it does not; difficulty
differs a lot between them) when, over the last `WINDOW_DAYS`, it has at least `MIN_ROUNDS` first rounds in at least `MIN_ROOMS`
rooms and the Wilson upper bound of its ok-rate is below `UPPER_MAX`. Nothing ranks routes: below the bar a route is not marked.

Read point for the planner (never edited here): `demoted_routes(stratum)` / `is_demoted(model, stratum)`. They return nothing
while the file's `mode` is `shadow` (the default); `RIG_ROUTE_DEMOTE=enforce` makes the file say `enforce`. A stale file
(`written` older than `FRESH_HOURS`) is no evidence, exactly as `model-outcomes.json` is none."""
import math
import os
import time

import rigcore.common.filestore as _fs
import rigcore.review.independence as _ind

STORE_PATH = os.environ.get("RIG_ROUTE_VERDICTS") or "/var/lib/review-server/route-verdicts.json"
CONTRACT_VERSION = 1
WINDOW_DAYS = 30
KEEP_DAYS = 120
MIN_ROUNDS = 10
MIN_ROOMS = 6
UPPER_MAX = 0.35
FRESH_HOURS = 48
Z = 1.96
STRATA = ("check", "no-check")
VERDICTS = ("ok", "changes")


def wilson_upper(ok, n, z=Z):
    """Upper end of the Wilson score interval of `ok` successes in `n` trials; 1.0 for no trials."""
    if n <= 0:
        return 1.0
    p = ok / float(n)
    centre = p + z * z / (2.0 * n)
    spread = z * math.sqrt(p * (1.0 - p) / n + z * z / (4.0 * n * n))
    return min(1.0, (centre + spread) / (1.0 + z * z / n))


def has_check(rec):
    """True when the task declares a runnable check, False when it declares none, None when the record never read the task file."""
    if rec.get("check_cmd"):
        return True
    return False if rec.get("check_read") else None


def stratum_of(check):
    """The stratum of a row, or None when it is not known whether the task had a check (such a row counts in `all` only)."""
    return None if check is None else STRATA[0] if check else STRATA[1]


def route_of(model, index=None):
    """The route key of a served model name: `independence.canonical` (index-aware when the quality index is given)."""
    return _ind.canonical(model, index or {}) if model else ""


def note_first_round(prow, entry, pick, index=None):
    """Remember on the goal record `prow` how the task's first landed review round read: `first_round_review`. Once only
    (an heir carries `review_rounds`, so it never records a second first round). `entry` is the round's history row, `pick` the
    reviewer choice with the author model. Returns True when recorded."""
    if prow.get("first_round_review") or entry.get("void") or entry.get("base_broken"):
        return False
    if int(prow.get("review_rounds") or 0) != 1 or entry.get("verdict") not in VERDICTS or not isinstance(pick, dict):
        return False
    served = str(pick.get("author_model") or "")
    if not served or str(pick.get("author_source") or "") in ("lane head", "unknown"):
        return False       # a lane name is not who authored it: no verdict is filed under a guess
    shares = pick.get("author_shares") or {}
    prow["first_round_review"] = {
        "verdict": entry["verdict"], "at": entry.get("at") or time.time(), "served": served,
        "route": route_of(served, index), "share": shares.get(served), "check": has_check(prow)}
    return True


def row_from_record(cid, rec, author_fn=None, index=None):
    """The store row of one goal record, or None. A record that carries `first_round_review` gives it directly. An older one is
    rebuilt from its round-1 history row with `author_fn(cid, rec, until)` -> `{"model", "share"}` (the model that served the
    room's calls up to that round, None when the spend log cannot say); a record that cannot be attributed is skipped."""
    if not isinstance(rec, dict):
        return None
    first = rec.get("first_round_review")
    base = {"id": str(cid)[:8], "task": str(rec.get("task") or "")}
    if isinstance(first, dict) and first.get("verdict") in VERDICTS and first.get("route"):
        return dict(base, at=first.get("at"), verdict=first["verdict"], route=first["route"], served=first.get("served") or "",
                    share=first.get("share"), check=first.get("check"), src="record")
    for item in (rec.get("review_rounds_history") or []):
        if not isinstance(item, dict) or item.get("round") != 1 or item.get("void") or item.get("base_broken"):
            continue
        if item.get("verdict") not in VERDICTS or not item.get("at") or author_fn is None:
            return None
        who = author_fn(cid, rec, item["at"]) or {}
        if not who.get("model"):
            return None
        return dict(base, at=item["at"], verdict=item["verdict"], route=route_of(who["model"], index), served=who["model"],
                    share=who.get("share"), check=has_check(rec), src="spend")
    return None


def merge_rows(old, new, now=None):
    """`old` rows plus the `new` ones, one per (task, at) - an heir's copy of its parent's round is the same row - and none older
    than `KEEP_DAYS`; oldest first."""
    now = now if now is not None else time.time()
    seen, out = set(), []
    for row in list(old or []) + list(new or []):
        if not isinstance(row, dict) or row.get("verdict") not in VERDICTS or not row.get("route"):
            continue
        at = row.get("at")
        if not isinstance(at, (int, float)) or at < now - KEEP_DAYS * 86400:
            continue
        key = (row.get("task") or row.get("id"), round(float(at)))
        if key not in seen:
            seen.add(key)
            out.append(row)
    return sorted(out, key=lambda r: r["at"])


def _cell(rows):
    ok = sum(1 for r in rows if r["verdict"] == "ok")
    n = len(rows)
    return {"n": n, "ok": ok, "rooms": len({r.get("id") for r in rows}),
            "ok_rate": round(ok / float(n), 3) if n else None, "wilson_upper": round(wilson_upper(ok, n), 3)}


def is_low(cell):
    """Whether one cell is clearly low: enough rounds in enough rooms and a Wilson upper bound under `UPPER_MAX`."""
    return cell["n"] >= MIN_ROUNDS and cell["rooms"] >= MIN_ROOMS and cell["wilson_upper"] < UPPER_MAX


def summarize(rows, now=None, mode=None):
    """The document written to the store: thresholds, per-route cells (all / check / no-check) over the window, the routes marked
    demoted per stratum, and the rows themselves."""
    now = now if now is not None else time.time()
    live = [r for r in rows if r["at"] >= now - WINDOW_DAYS * 86400]
    routes = {}
    for route in sorted({r["route"] for r in live}):
        mine = [r for r in live if r["route"] == route]
        entry = {"names": sorted({r.get("served") for r in mine if r.get("served")}), "all": _cell(mine)}
        for stratum in STRATA:
            entry[stratum] = _cell([r for r in mine if stratum_of(r.get("check")) == stratum])
        routes[route] = entry
    demote = {s: sorted(r for r, e in routes.items() if is_low(e[s])) for s in STRATA}
    return {"version": CONTRACT_VERSION, "written": now, "mode": mode or ("enforce" if os.environ.get("RIG_ROUTE_DEMOTE") == "enforce" else "shadow"),
            "window_days": WINDOW_DAYS,
            "thresholds": {"min_rounds": MIN_ROUNDS, "min_rooms": MIN_ROOMS, "wilson_upper_below": UPPER_MAX},
            "routes": routes, "demote": demote, "rows": rows}


def load_verdict_store(path=None):
    """The store document, {} when missing or unreadable."""
    return _fs.read_json(path or STORE_PATH, {}, dict)


def save_verdict_store(doc, path=None):
    """Write the store by rename, so a reader never sees half a file."""
    _fs.write_json(path or STORE_PATH, doc, ensure_ascii=False, indent=1, sort_keys=True)


def demoted_routes(stratum, path=None, now=None):
    """Route keys marked demoted in `stratum` ("check" / "no-check"): [] in shadow mode, with a stale or missing file, or for an
    unknown stratum. The planner reads this and nothing else of the store."""
    doc = load_verdict_store(path)
    now = now if now is not None else time.time()
    if doc.get("mode") != "enforce" or stratum not in STRATA:
        return []
    if now - float(doc.get("written") or 0) > FRESH_HOURS * 3600:
        return []
    return list((doc.get("demote") or {}).get(stratum) or [])


def is_demoted(model, stratum, path=None, index=None, now=None):
    """Whether a served model or route name is demoted in `stratum` (matched by `route_of`, so the planner's provider-prefixed
    route and the spend log's name agree)."""
    key = route_of(model, index)
    return bool(key) and key in demoted_routes(stratum, path, now)


__all__ = ["wilson_upper", "route_of", "note_first_round", "row_from_record", "merge_rows", "summarize", "is_low", "load_verdict_store", "save_verdict_store",
           "demoted_routes", "is_demoted", "STORE_PATH", "WINDOW_DAYS", "MIN_ROUNDS", "MIN_ROOMS", "UPPER_MAX"]
