"""`rigcore.common.ondemand` - resources that are present only while active work needs them (owner, 2026-11-25): which ones the active tasks
need, what the app host says of each, and the one hold sentence of a room's start that waits for one.

A RESOURCE is `(kind, name)`. One kind today: `toolchain` - a toolchain pack's image and cache volumes on the app host, built on demand
(prewarmed as soon as an active task needs it) and evicted there after `packs.idle_evict_days` without one (app-host-scripts/packdemand.py).
The rig is the one source of what is needed (it publishes `.worktrees/.needed`, `dispatcher.warmup`); the app host only enforces it.
A second kind plugs in without changing this file: a resolver `project -> [names]` in the caller's `resolvers` (the dispatcher's
`warmup.RESOLVERS`), whether its absence holds a start (`warmup.HOLDS`), its lines in `.needed`, and on the app host one more case of
`sk-run warm <kind> ...` that answers the same lines. The application stacks (the applications' compose stacks and the demo sites) are that next kind, `stack`.

ACTIVE work: a task queued for dispatch (eligible on this pass), dispatched, or with a room working on it (a running, paused or waiting room
still holding its project). A proposal is never active.

The app host's answer, one line per resource: `<kind> <name> state=<ready|warming|failed|unknown|missing> started=<epoch> typical_s=<n>
why=<text to the end of the line>`. Pure rules, no I/O (HOST_SAFE).
"""
import time

TOOLCHAIN = "toolchain"
KINDS = (TOOLCHAIN,)                     # the next kind (`stack`) is added here with its resolver and its host handler
READY, WARMING, FAILED, MISSING, UNKNOWN = "ready", "warming", "failed", "missing", "unknown"
PREPARING = ": being prepared since"     # the hold sentence while a resource warms (`explain.HOLD_CODES` reads these two needles)
NOT_READY = ": not ready -"              # ... and when it failed, or did not become ready in `packs.warm_timeout_min`


def needed_resources(active, resolvers):
    """{kind: {name: [`project/task`, ...]}} of what the active work needs. `active`: [(project, task)] (task may be ""); `resolvers`:
    {kind: fn(project) -> [names]}, each asked once per project. A resolver that fails names nothing for that project."""
    out = {kind: {} for kind in resolvers}
    asked = {}
    for project, task in active:
        if not project:
            continue
        for kind, resolve in resolvers.items():
            key = (kind, project)
            if key not in asked:
                try:
                    asked[key] = list(resolve(project) or [])
                except Exception:                                            # noqa: BLE001 - a project that cannot be read needs nothing it can name
                    asked[key] = []
            for name in asked[key]:
                who = "%s/%s" % (project, task) if task else project
                rows = out[kind].setdefault(name, [])
                if who not in rows:
                    rows.append(who)
    return out


def parse_need_answer(text):
    """{(kind, name): {"state", "started", "typical_s", "why"}} from the app host's answer; a line that is not one is skipped."""
    out = {}
    for raw in str(text or "").splitlines():
        head, _sep, why = raw.partition(" why=")
        words = head.split()
        if len(words) < 3 or not words[2].startswith("state="):
            continue
        fields = dict(w.split("=", 1) for w in words[2:] if "=" in w)
        try:
            started, typical = int(fields.get("started") or 0), int(fields.get("typical_s") or 0)
        except ValueError:
            started, typical = 0, 0
        out[(words[0], words[1])] = {"state": fields.get("state", ""), "started": started, "typical_s": typical,
                                     "why": "" if why.strip() in ("", "-") else why.strip()}
    return out


def _clock(epoch):
    return time.strftime("%H:%M UTC", time.gmtime(epoch)) if epoch else "now"


def resource_hold(kind, name, said, waited_s, timeout_s):
    """(sentence, failed) that holds a start on the resource, ("", False) when it does not: ready, or not known to the app host (a ship
    mismatch the host's own call refuses; holding for ever on it would be worse). `said`: its parsed answer; `waited_s`: how long this start has
    waited for it; past `timeout_s` a warm-up still running is a failure too."""
    state = (said or {}).get("state")
    if state in (None, "", READY, UNKNOWN):
        return "", False
    if state == FAILED:
        return "waiting for %s %s%s %s; the app host retries it" % (kind, name, NOT_READY, said.get("why") or "its warm-up failed"), True
    if waited_s >= timeout_s:
        return ("waiting for %s %s%s its warm-up has not finished in %d min (since %s)%s"
                % (kind, name, NOT_READY, int(waited_s // 60), _clock(said.get("started")),
                   "; " + said["why"] if said.get("why") else "")), True
    return ("waiting for %s %s%s %s (typical %d min)"
            % (kind, name, PREPARING, _clock(said.get("started")), max(1, round(int(said.get("typical_s") or 600) / 60.0)))), False


__all__ = ["FAILED", "KINDS", "MISSING", "NOT_READY", "PREPARING", "READY", "TOOLCHAIN", "UNKNOWN", "WARMING", "needed_resources",
           "parse_need_answer", "resource_hold"]
