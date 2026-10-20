# Spliced into review-server by install.py, verbatim. Its own file for the reason messenger.py is.
#
# The question this answers is "why is this model where it is in the queue", and the contract says which
# number decides that: `yield` (answers/attempts) is what orders it, `blame` (only failures the model or
# its endpoint caused) is what may rest it, and `factor` = 0.5 + 0.5 * yield is what `model-plan`
# multiplies a score by. Measured on the file as carried: 59 routes over 8 baskets, one resting, one
# with a ceiling, and `client_faults` at 417 for the day - failures that never left the proxy, which are
# ours and must not be laid at any provider's door.
HEALTH_FILE = os.path.join(MIRROR, "health.json")
# The contract is explicit: a consumer checks the version and refuses rather than guessing. Version 1
# existed and was wrong in two ways, so reading it as if it were this one would print confident nonsense.
HEALTH_VERSION = 2


def dash_routes():
    """Per-route health, ordered the way a reader wants it: what is resting, then what answers least."""
    try:
        raw = json.load(io.open(HEALTH_FILE, encoding="utf-8"))
    except OSError:
        return {"error": "no health.json on this host yet - `model-health` writes it on the gateway "
                         "and the carrier brings it over", "rows": [], "missing": True}
    except Exception as error:                                     # noqa: BLE001 - a half-synced file
        return {"error": "health.json could not be read: %s" % str(error)[:120], "rows": []}

    version = raw.get("version")
    if version != HEALTH_VERSION:
        return {"error": "health.json is version %s and this panel reads version %d - it refuses to "
                         "guess" % (version, HEALTH_VERSION), "rows": [], "version": version}

    written = int(raw.get("written") or 0)
    rows = []
    for key, row in (raw.get("routes") or {}).items():
        kinds = {name: int(count) for name, count in (row.get("kinds_24h") or {}).items() if count}
        rows.append({
            "key": key,
            "basket": row.get("basket") or key.split("|")[0],
            "model": row.get("model") or key.split("|")[-1],
            "ok_24h": int(row.get("ok_24h") or 0),
            "attempts_24h": int(row.get("attempts_24h") or 0),
            "yield": row.get("yield"),
            "blame": row.get("blame"),
            "blame_lower": row.get("blame_lower"),
            "factor": row.get("factor"),
            "ceiling": row.get("ceiling"),
            "kinds": kinds,
            "failures": sum(kinds.values()),
            # Present only while a route is out, which is why every one of these is a `.get`.
            "rest_until": row.get("rest_until"),
            "rest_reason": row.get("rest_reason") or "",
            "rests_today": row.get("rests_today"),
            "answer_note": row.get("answer_note") or "",
            "mean_completion": row.get("mean_completion"),
            "tiny_answers": row.get("tiny_answers"),
        })
    now = time.time()
    # Resting first - a route that is out is the thing to read - then the ones that answer least, which
    # is the order the queue itself cares about.
    rows.sort(key=lambda row: (0 if (row["rest_until"] or 0) > now else 1,
                               float(row["yield"] or 0), row["key"]))
    faults = raw.get("client_faults") or {}
    return {
        "version": version,
        "written": written,
        "age_minutes": round((now - written) / 60.0, 1) if written else None,
        "windows": raw.get("windows") or {},
        # Ours. The contract names them "failures that never left the proxy - a malformed header, a
        # missing key", and the page says so rather than adding them to somebody's provider.
        "client_faults": {"day": int(faults.get("day") or 0),
                          "window": int(faults.get("window") or 0),
                          "reasons": faults.get("reasons") or {},
                          "note": faults.get("note") or ""},
        "resting": len([1 for row in rows if (row["rest_until"] or 0) > now]),
        "answering_all": len([1 for row in rows if float(row["yield"] or 0) >= 1.0]),
        "rows": rows,
    }
