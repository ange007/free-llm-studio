"""App-host guarded pause. SSH enforcement and guarded resume are unwired.

The producer must write the exact authorization to the shared lease mount while
holding the project's policy lock, after reading the pin and observing the
mismatch. The authorization survives transport loss. Only the host clears an
exact match, under its execution lock and after persisting a terminal receipt.
Any future cancellation must use the same lock and fence late delivery.

Managed pin and base-ref writers honor that fence. Arbitrary Git commands and
backend changes outside the managed paths do not. A duplicate probe is useful
for detection, but cannot serialize with those writers. Do not expose this
endpoint until the producer and cancellation protocol are in place.
"""
import math
import os
import re
import time

import filestore as fs
import projbranch
import projguard
import projjobs
import projlib
import projectsource
import rigconf

HOLDER_PREFIX = "guard-"
MISMATCH = "mismatch"
ID_SHAPE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{7,119}")
LEDGER = "autopause-receipts.json"
LOCK = "autopause-receipts.lock"


def _num(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            if math.isfinite(value):
                return float(value)
        except OverflowError:
            pass
    return None


def _backends_of(reg, project):
    units, projects = reg.get("units"), reg.get("projects")
    if not isinstance(units, dict) or not isinstance(projects, dict):
        return []
    row = projects.get(project)
    if not isinstance(row, dict):
        return []
    own = row.get("unit")
    candidates = [own] if isinstance(own, str) else []
    # A registry can have a container and a dedicated unit below it. Scope must
    # attest actual coverage for both; listing a container confers no authority.
    parts = project.split("/")
    candidates.extend("/".join(parts[:i]) for i in range(len(parts) - 1, 0, -1))
    return list(dict.fromkeys(key for key in candidates if key in units))


def _view_roots():
    try:
        return rigconf.view_roots()
    except (OSError, ValueError):
        return ()


def plan(reg, project, rows=None, view_roots=None):
    """Report the existing guard's isolation verdict without writing anything."""
    if not isinstance(reg, dict):
        return []
    roots = _view_roots() if view_roots is None else view_roots
    out = []
    for key in _backends_of(reg, project):
        hint = projguard.guarded_backend(reg, key)
        scope = projguard.guarded_scope(reg, key, rows=rows, view_roots=roots)
        if scope.get("ok") and key == project and scope["projects"] == [project]:
            out.append({"unit": key, "backend": scope["backend"], "state": "pausable", "reason": None,
                        "pair": scope.get("pair"), "projects": scope["projects"]})
        else:
            out.append({"unit": key, "backend": hint.get("backend"), "state": "unsupported",
                        "reason": scope.get("reason") or "project-coverage", "detail": scope.get("detail")})
    return out


def _holder(project):
    # Include the guard's stable hash so distinct long keys cannot share a hold.
    return HOLDER_PREFIX + projguard.slug(project)


def _guard_call(view, reg, backend, read_pairs, runner, roots, authorize):
    unit = view["unit"]
    if backend == "megacmd":
        ctx = projguard.host_ctx(read_pairs, run=runner, state=projlib.STATE,
                                 bin=os.environ.get("RIG_MEGA_SYNC", "mega-sync"))
        guard = projguard.request_pause(ctx, reg, unit, view_roots=roots,
                                        revision=view["ref"]["revision"], authorize=authorize)
        return guard, guard.get("ok") is True and guard.get("state") == "paused", bool(guard.get("command"))
    guard = projjobs.pause(unit, _holder(view["project"]), runner=runner, reg=reg)
    return guard, guard.get("ok") is True and guard.get("confirmed") is True, guard.get("ok") is True


def _request_view(request):
    if not isinstance(request, dict):
        return ["the request must be a JSON object"], None
    problems = []
    rid = request.get("id")
    if not isinstance(rid, str) or not ID_SHAPE.fullmatch(rid):
        problems.append("id must be 8-120 characters, starting with a letter or a digit")
    for field in ("project", "unit"):
        key = request.get(field)
        if not isinstance(key, str) or not projbranch.KEY.fullmatch(key) or ".." in key.split("/"):
            problems.append("%s must be a registry key this host opens" % field)
    ref = request.get("ref")
    if not isinstance(ref, dict) or set(ref) != {"project", "branch", "revision"}:
        problems.append("ref must carry exactly project, branch and revision")
    else:
        if ref["project"] != request.get("project"):
            problems.append("ref.project must name the request's own project")
        if not _branch(ref["branch"]):
            problems.append("ref.branch must be a branch this host will put on a ref")
        if type(ref["revision"]) is not int or ref["revision"] < 1:
            problems.append("ref.revision must be an integer of 1 or more")
    observed = request.get("observed")
    if not _branch(observed) or (isinstance(ref, dict) and observed == ref.get("branch")):
        problems.append("observed must name the mismatch branch at issuance")
    issued = _num(request.get("issued"))
    if issued is None:
        problems.append("issued must be a number: the panel's wall clock at issue")
    if set(request) - {"id", "project", "unit", "ref", "observed", "issued"}:
        problems.append("unexpected authorization field")
    if problems:
        return problems, None
    return [], dict(request, issued=issued)


def _branch(value):
    return isinstance(value, str) and bool(value) and "\n" not in value and projectsource.branch_ok(value)


def _answer(view, state, reason=None, **extra):
    view = view or {}
    return {"project": view.get("project"), "unit": view.get("unit"), "id": view.get("id"),
            "ok": state == "paused", "state": state, "reason": reason, "refused": state == "refused",
            "mutated": False, "terminal": False, "problems": [reason] if reason else [], **extra}


def _read_ledger():
    path = projlib.state_path(LEDGER)
    if not os.path.lexists(path):
        return {}
    ledger = projlib.read_json(path)
    if not ledger:
        return None
    for rid, row in ledger.items():
        if not isinstance(row, dict):
            return None
        _, auth = _request_view(row.get("authorization"))
        if auth is None or auth["id"] != rid:
            return None
        terminal = row.get("terminal")
        if terminal is not None and (not isinstance(terminal, dict) or terminal.get("terminal") is not True
                                     or terminal.get("id") != rid):
            return None
    return ledger


def _legacy_state(view):
    """Old single-slot records are incomplete protocol evidence, never re-armed as fresh."""
    project_prefix = "autopause-enf-%s--" % projguard.slug(view["project"])
    for name in os.listdir(projlib.STATE):
        if not (name.startswith("autopause-enf-") and name.endswith(".json")):
            continue
        row = projlib.read_state(name)
        if row.get("id") == view["id"] or (
                name.startswith(project_prefix) and
                (not isinstance(row.get("answer"), dict) or row["answer"].get("state") == "deferred")):
            return True
    return False


def _checkout(view, tree, base, probe, runner):
    ref = view["ref"]
    pin = {"branch": ref["branch"], "revision": ref["revision"]}
    try:
        facts = probe(tree, base, pin, runner=runner) if runner is not None else probe(tree, base, pin)
    except Exception:  # Failure to attest the checkout never authorizes a pause.
        facts = None
    if not isinstance(facts, dict) or not _branch(facts.get("head_branch")):
        return "checkout-unverified"
    if facts.get("reason") != MISMATCH:
        return "no-longer-mismatch"
    if facts["head_branch"] != view["observed"]:
        return "branch-moved"
    return None


def enforce(request, now=None, reg=None, read_pairs=None, runner=None, probe=None, view_roots=None,
            wall=None, budget=180.0, ref_max_age=600.0, ref_skew=300.0):
    """Validate authorization and replay state before any adapter may mutate."""
    wall = wall or time.time
    started = wall()
    now = started if now is None else now
    deadline = started + budget
    problems, view = _request_view(request)
    if view is None:
        return _answer(None, "refused", "shape-malformed", problems=problems)
    issued = view["issued"]
    if issued - now > ref_skew:
        return _answer(view, "refused", "unplaceable-issued")
    if now - issued - ref_skew > ref_max_age:
        return _answer(view, "refused", "stale-issued")

    project, unit = view["project"], view["unit"]
    if reg is None:
        try:
            reg = projectsource.registry()
        except (OSError, ValueError):
            return _answer(view, "refused", "registry-unavailable")
    projects = reg.get("projects") if isinstance(reg, dict) else None
    if not isinstance(projects, dict) or not isinstance(projects.get(project), dict):
        return _answer(view, "refused", "unknown-project")
    if unit not in _backends_of(reg, project):
        return _answer(view, "refused", "unit-not-of-project")

    lock = fs.try_lock(projlib.state_path(LOCK))
    if lock is None:
        return _answer(view, "deferred", "in-flight", retry_after=int(deadline))
    try:
        return _enforce_locked(view, reg, read_pairs, runner, probe or projbranch.probe,
                               view_roots, wall, deadline)
    finally:
        lock.close()


def _enforce_locked(view, reg, read_pairs, runner, probe, roots, wall, deadline):
    project, unit, rid = view["project"], view["unit"], view["id"]
    base = rigconf.app_host_projects_root()
    ledger = _read_ledger()
    if _legacy_state(view):
        return _answer(view, "refused", "legacy-receipt")
    if ledger is None:
        return _answer(view, "refused", "ledger-unavailable")
    row = ledger.get(rid)
    if row is not None:
        if row.get("authorization") != view:
            return _answer(view, "refused", "id-reuse")
        if row.get("terminal"):
            _release_fence(base, view)
            return dict(row["terminal"], replayed=True)
    else:
        for other in ledger.values():
            auth = other["authorization"]
            if auth["project"] != project:
                continue
            if auth["ref"]["revision"] > view["ref"]["revision"]:
                return _answer(view, "refused", "stale-revision")
            if other.get("attempted") and not other.get("terminal"):
                return _answer(view, "deferred", "pending-authorization", retry_after=int(deadline))
        row = ledger[rid] = {"authorization": view}

    tree = os.path.normpath(os.path.join(base, project))

    def fenced():
        try:
            return projectsource.autopause_fence(base, project) == view
        except (OSError, ValueError):
            return False

    if not fenced():
        return _answer(view, "deferred", "authorization-unfenced", retry_after=int(deadline))

    def persist(**fields):
        row.update(fields)
        projlib.write_state(LEDGER, ledger)

    def finish(result):
        persist(terminal=result)
        _release_fence(base, view)
        return result

    def refuse(reason):
        # After an unverified adapter call, a stale checkout is not evidence
        # that its stop and lease cleanup completed.
        terminal = not row.get("attempted")
        result = _answer(view, "refused", reason, terminal=terminal)
        return finish(result) if terminal else result

    def defer(reason, **extra):
        persist()
        return _answer(view, "deferred", reason, retry_after=int(deadline), **extra)

    if wall() >= deadline - 55:
        return defer("budget-spent")
    reason = _checkout(view, tree, base, probe, runner)
    if reason:
        return refuse(reason)

    kind = projguard.guarded_backend(reg, unit).get("backend")
    rows = None
    if kind == "megacmd" and read_pairs is not None:
        try:
            rows = read_pairs()
        except Exception:  # Scope remains unavailable.
            pass
    roots = roots if roots is not None else _view_roots()
    scope = projguard.guarded_scope(reg, unit, rows=rows, view_roots=roots)
    if not scope.get("ok"):
        return refuse("scope-" + scope["reason"])
    if unit != project or scope["projects"] != [project]:
        return refuse("scope-project-coverage")
    if wall() >= deadline - 5:
        return defer("budget-spent")

    # The shared marker is the coordination boundary with managed writers.
    # Neither a cached registry projection nor a fresh Git probe substitutes for it.
    def authorize():
        if not fenced():
            return "authorization-unfenced"
        if wall() >= deadline - 5:
            return "budget-spent"
        return _checkout(view, tree, base, probe, runner)

    reason = authorize()
    if reason in ("authorization-unfenced", "budget-spent"):
        return defer(reason)
    if reason:
        return refuse(reason)

    was_attempted = row.get("attempted", False)
    persist(attempted=True)
    try:
        guard, confirmed, mutated = _guard_call(view, reg, kind, read_pairs, runner or projlib.run, roots, authorize)
    except Exception:  # A dropped or interrupted adapter is still pending.
        return defer("adapter-unverified")
    if guard.get("state") == "refused":
        persist(attempted=was_attempted)
        reason = guard["reason"]
        if reason in ("authorization-unfenced", "budget-spent"):
            return defer(reason)
        return refuse(reason)
    if not confirmed:
        if not was_attempted and guard.get("state") == "paused_external":
            result = _answer(view, "paused_external", guard.get("reason"), guard=guard, terminal=True)
            return finish(result)
        return defer("adapter-unverified", guard=guard, mutated=mutated)
    return finish(_answer(view, "paused", guard=guard, mutated=mutated, terminal=True))


def _release_fence(base, view):
    """Only under the host lock; an issuer may arm a new fence only after this one is gone."""
    project = view["project"]
    try:
        if projectsource.autopause_fence(base, project) == view:
            os.unlink(projectsource.autopause_fence_path(base, project))
    except (OSError, ValueError):
        # The receipt is durable. A valid replay can retry clearing; the
        # managed policy still refuses while an unreadable/uncleared fence exists.
        pass


__all__ = ["MISMATCH", "ID_SHAPE", "plan", "enforce"]
