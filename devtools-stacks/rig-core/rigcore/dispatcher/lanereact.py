"""`rigcore.dispatcher.lanereact` - F5, the lane auto-react: the tick's step that notices a
sustained gateway hold and records the ask for a plan run between the scheduled ones.

The planner reorders lanes from measured evidence only when a plan runs (core: model-policy every
30 min may ask one, measured-rating hourly, model-autoroute weekly). A deployment held by the
gateway (a 429 its cooldown, a provider spent until its reset - `usage.json` `cooldowns.holds`,
one row per deployment of each alias) is visible in the carried snapshot in between, and nothing
before this acted on it. This is the act: RULES ONLY, no model call (the tick's budget is one
time and the step is a pure read of a file the carry already paid for).

The signal. A hold is a blip until it persists: the same (alias, model) signature must be seen
in N of the last M DISTINCT carried snapshots (defaults 4 of 8: the carry is every 15 min, so four
sightings inside two hours - the 30-min model-policy cadence twice over). Sightings are counted per
snapshot (keyed by its `written`; the tick re-reading one carried file adds nothing), so a hold that
is missing from one snapshot, or has seconds left in another, does not reset anything: a short 429
cooldown that keeps coming back is exactly what this counts. A signature that falls out of the
window leaves the step's memory. A signature already asked does not ask again within the re-ask
window (default 6 h): the ask is a pull-forward of the next scheduled run, not a per-tick hammer.

The studio's act is ONE file. The step returns the ask document; the tick writes
`plan-ask.json` (the panel state directory) when it fires, and in a dry run says what it would
ask and writes nothing. The document travels to the gateway on the reverse leg of
`litellm-usage-push` (the same loop that carries model-outcomes, room-window and route-verdicts,
with its JSON check and its `.new` + `mv`), where the gateway's own watcher
(`rig/lane-plan-ask-gateway.py`) turns a fresh, unseen ask into a `gateway_store.request_plan`
call - the one door for a plan run; the planner's own lock (/run/model-plan.lock, taken non-blocking,
a second `model-plan` exits 0 at once) is what makes the fire-and-forget safe. This module
writes no lane, no `providers.yaml` and no `config.yaml` (I5): what the planner re-reads to
react is its own fresh evidence, the spend-log replay of the run it is asked to do.
"""
import hashlib
import io
import json
import time

import rigcore.dispatcher.knobs as _knobs


def lane_react_mode():
    """`on`, `dry` or `off` of the step, from the knob (I10: `off` is the default; acceptance flips it)."""
    return _knobs.LANE_REACT_MODE


def lane_react_snapshot(now=None):
    """`(data, why)` of the carried usage snapshot for this step: the same version-2 and age checks
    `laneread.budget_ok` applies (docs/contract.md; the carry is every 15 min, so an hour old it is
    a guess), and a `cooldowns.holds` that has not said `known` is no snapshot for this step at all -
    "the gateway has not said" is not "nothing is held"."""
    now = float(now if now is not None else time.time())
    try:
        with io.open(_knobs.USAGE_MIRROR, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as error:
        return None, "the usage snapshot %s cannot be read (%s)" % (_knobs.USAGE_MIRROR, str(error)[:80])
    if not isinstance(data, dict):
        return None, "the usage snapshot is not a JSON object (%s)" % type(data).__name__
    try:
        version = int(data.get("version") or 0)
        written = float(data.get("written") or 0)
    except (TypeError, ValueError):
        return None, "the usage snapshot has a non-numeric version or written (%r, %r)" % (
            str(data.get("version"))[:20], str(data.get("written"))[:20])
    if version != 2:
        return None, ("the usage snapshot declares version %r, this reads version 2 (docs/contract.md)"
                      % data.get("version"))
    age_min = (now - written) / 60.0
    if age_min > _knobs.SNAPSHOT_MAX_MIN:
        return None, "the usage snapshot is %.0f min old (limit %.0f; litellm-usage-push runs every 15)" % (
            age_min, _knobs.SNAPSHOT_MAX_MIN)
    cooldowns = data.get("cooldowns")
    holds = cooldowns.get("holds") if isinstance(cooldowns, dict) else None
    if not isinstance(holds, dict):
        return None, "the usage snapshot carries no cooldowns.holds object"
    if not holds.get("known"):
        return None, "the gateway has not said which deployments it holds (%s)" % str(holds.get("why") or "")[:140]
    if holds.get("aliases") is not None and not isinstance(holds.get("aliases"), dict):
        return None, "the usage snapshot's cooldowns.holds.aliases is not an object"
    return data, ""


def _hold_signatures(data, written):
    """`{signature: row}` of the deployments the gateway held at the moment the snapshot was written
    (`until` after `written`), or None when its holds are not `known` (checked already - defensive).
    Short holds count too: the same short cooldown returning in snapshot after snapshot is the
    degradation this step exists to see."""
    holds = (data.get("cooldowns") or {}).get("holds") or {}
    if not holds.get("known"):
        return None
    out = {}
    for alias, rows in (holds.get("aliases") or {}).items():
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            try:
                until = float(row.get("until") or 0)
            except (TypeError, ValueError):
                continue
            if until <= written:
                continue
            signature = "%s|%s" % (alias, row.get("model") or "")
            current = out.get(signature)
            if current is None or until > current["until"]:
                out[signature] = {"alias": alias, "model": row.get("model"), "provider": row.get("provider"),
                                  "kind": row.get("kind"), "until": until, "why": row.get("why") or ""}
    return out


def lane_react_ask_id(signatures, written):
    """The stable id of one ask: the signature set and the moment the ask was written. The document is
    immutable, so the carry re-pushing the same file re-pushes the same id, and the gateway's watcher -
    which asks the planner once per id - cannot be hammered by it. The NEXT ask, a re-ask cooldown later,
    has a new moment and therefore a new id: a hold that is still there gets its re-plan (a bucket id
    would not - a re-ask that lands in the same 6 h bucket would hash to the id the gateway already
    answered)."""
    digest = hashlib.sha1(("|".join(sorted(signatures)) + ":" + str(int(float(written)))).encode("utf-8"))
    return digest.hexdigest()[:16]


def lane_react_step(snapshot, react, now=None, seen_n=None, window_m=None, reask_s=None):
    """One pass of the detector: pure, the tick persists what comes back.

    `snapshot` is the version-checked, age-checked `usage.json` data (`lane_react_snapshot`);
    `react` the step's state dict (the tick's `state["lane_react"]`, rewritten whole by the
    caller). State: `snaps` the `written` of the last M distinct snapshots seen, `seen` the
    sightings per signature (the `written` values it was held in, inside that window), `rows` its
    latest hold row, `first` (current holds only, for the dry line) and `fired`. Returns
    `(react, ask)`: the updated state and the ask document, or None when the rules do not fire.
    The ask is the recorded planner input (who asked, when, on which evidence); its channel and
    its consumer are outside this module.
    """
    now = float(now if now is not None else time.time())
    seen_n = int(seen_n if seen_n is not None else _knobs.LANE_REACT_SEEN_N)
    window_m = max(int(window_m if window_m is not None else _knobs.LANE_REACT_SEEN_M), seen_n)
    reask_s = float(reask_s if reask_s is not None else _knobs.LANE_REACT_REASK_H * 3600.0)
    react = dict(react or {})
    snaps = [float(w) for w in (react.get("snaps") or [])]
    sightings = {sig: [float(w) for w in ws] for sig, ws in (react.get("seen") or {}).items()}
    rows = {sig: dict(row) for sig, row in (react.get("rows") or {}).items()}
    react["fired"] = {sig: dict(row) for sig, row in (react.get("fired") or {}).items()}
    written = float(snapshot.get("written") or 0)
    current = _hold_signatures(snapshot, written)
    if current is None:
        return react, None
    if written not in snaps:
        snaps = sorted(snaps + [written])[-window_m:]
        for signature, row in current.items():
            sightings.setdefault(signature, []).append(written)
            rows[signature] = row
    sightings = {sig: [w for w in ws if w in snaps] for sig, ws in sightings.items()}
    sightings = {sig: ws for sig, ws in sightings.items() if ws}
    rows = {sig: row for sig, row in rows.items() if sig in sightings}
    react["snaps"], react["seen"], react["rows"] = snaps, sightings, rows
    react["first"] = {sig: min(sightings[sig]) for sig in current if sig in sightings}
    react["fired"] = {sig: row for sig, row in react["fired"].items()
                      if sig in sightings or now - float(row.get("at") or 0) < reask_s}
    due = []
    for signature in sorted(sightings):
        if len(sightings[signature]) < seen_n:
            continue                                       # not sustained yet: a few sightings are a blip
        fired_at = float((react["fired"].get(signature) or {}).get("at") or 0)
        if fired_at and now - fired_at < reask_s:
            continue                                       # already asked inside the window
        due.append((signature, rows[signature]))
    ask = None
    if due:
        signatures = [sig for sig, _row in due]
        ask = {"version": 1, "id": lane_react_ask_id(signatures, now), "written": now,
               "reason": "rig-autodispatch: %d deployment(s) held in at least %d of the last %d carried snapshots - "
                         "a plan run between the scheduled ones" % (len(due), seen_n, window_m),
               "evidence": {"snapshot_written": written,
                            "holds": [row for _sig, row in due]}}
        for signature, _row in due:
            react["fired"][signature] = {"at": now, "ask_id": ask["id"]}
    return react, ask


__all__ = ['lane_react_ask_id', 'lane_react_mode', 'lane_react_snapshot', 'lane_react_step']
