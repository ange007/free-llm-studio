"""projguard - pure scope and acknowledgment checks for the project sync guard (design 2026-11-27, "Pause only the affected project").

This module answers two questions and nothing else, and it does so without touching a host, a backend or a disk:

  * scope(reg, key, ...) - may this unit be paused in isolation for one project?
    It refuses a unit that is unknown, not configured, rig-owned, backed by an
    unknown backend, has no pair (or more than one pair under the projects-root
    spellings), or whose pair is shared with or nested under another unit or
    project. A backend that cannot isolate the project is "unsupported".

  * acknowledged(pair, ack) - did the backend explicitly confirm that *this* pair
    is paused? Only an explicit paused confirmation that names the same pair
    counts. Pending, loading, a missing pair, an unreadable status, or a
    confirmation that names another pair never do.

The functions take the registry (projectsource.registry() shape) and the pair
rows (rig-projects.mega_rows() shape) as data, so they run offline and are
trivially testable. They never mutate anything and never call a host.

Vocabulary (STATES, the design's own report words): "would_pause", "pause_requested",
"paused" (acknowledged per backend), "partial", "failed", "unsupported", "unknown",
plus "running"/"synced" for what a pair's own row says while it is not paused.

On top of the pure checks sits the host-side pause lifecycle for the exact dedicated
MEGA pair (the design's "Pause only the affected project"): request_pause / request_resume
/ abandon / monitor over an injected context. It persists the intent under the store's lock
BEFORE it runs the existing `mega-sync --pause` / `mega-sync --enable` command, re-observes the
pair after, and accepts a pause only on an explicit paused observation of the same pair that the
guard's own successful pause command produced: the backend's paused state is an observation, not
an ownership proof, because `mega-sync --pause` is a disable (measured 2026-11-27 from the app
host's live read-only `mega-sync --help`: `--pause` "pauses (disables)"), and a pair can be
disabled before the guard ever touched it. The guard issues a `--pause` only while the pair is NOT
observed paused; while the pair is observed paused and the guard's own pause is not recorded as
successful, the request is refused and the record is kept as it is: on an already-disabled pair
the command answers rc 0 idempotently, and an idempotent rc 0 is not proof of who disabled it -
re-issuing would launder a manual disable into guard ownership. Such an unproven record stands
(ambiguous, resume refused) until the owner abandons it, after which the pause stands as an
external one. A token outside the paused vocabulary stays unknown; a recreated pair is "changed";
an ambiguous or missing command result followed by a paused observation is "ambiguous", never
owned. Every owned claim - an owned pause, a guarded resume, the "paused"/"resumed"/"released"
states - also requires the authoritative pair id on both sides, the row and the record naming the
same id: a local path alone is not ownership, and a row that carries no id (or two conflicting
ids) fails closed. A pair that is paused without the guard's intent is an external pause:
reported, preserved, never touched; a resume is issued only by an explicit request_resume and only
for a pause the guard proved it owns with a recorded successful `--pause` of exactly the observed
pair id - nothing here auto-resumes, and the monitor path runs no command and writes no intent.
Nothing in this module is a public verb, and nothing schedules itself.

Known limitation (by design): the manual `rig-projects megacmd pause <id>` command shares neither
the guard's lock nor its intent store, so a manually disabled pair is indistinguishable from a
pre-existing one: the guard treats it as an external pause and never lifts it. Lifting a pause
the guard did not prove its own stays unwired until manual commands share ownership arbitration.

The lifecycle's I/O is filestore (the one door for the intent store: `update_json` the locked
read-modify-write, `try_lock` the no-wait whole-run lock that serializes pause, resume and job
start per backend scope) and an injected context - so the tests run it offline on fakes.

Vocabulary (LIFECYCLE_STATES): the design's words plus what a persisted intent makes visible -
"paused_external" (paused, not ours), "released" (ours, running again - lifted externally, never
auto-resumed), "resume_requested"/"resumed", "ambiguous" (a command whose result is unknown:
unknown stays unknown) and "changed" (the pair is no longer the one the intent named).
"""
import hashlib
import os
import re
import time

try:  # host module on the app host; absent when the module is imported bare in a test
    import filestore as fs
except Exception:  # noqa: BLE001 - the pure half works without it; the lifecycle half refuses to act
    fs = None

try:  # host module on the app host; absent when the module is imported bare in a test
    import rigconf
except Exception:  # noqa: BLE001 - optional dependency, resolved lazily below
    rigconf = None

try:
    import projectsource
except Exception:  # noqa: BLE001 - optional; callers may pass the registry in
    projectsource = None

_BACKENDS = ("megacmd", "rclone")
_PAUSED_RUN_STATES = {"paused", "stopped"}     # the backend's own paused vocabulary
_PENDING_TOKENS = {"", "pending", "loading", "unknown", "none"}
_RUNNING_RUN_STATES = {"running", "syncing", "synced", "idle", "queued"}


def _view_roots(view_roots):
    if view_roots is not None:
        out = []
        for root in view_roots:
            text = str(root or "").rstrip("/")
            if text:
                out.append(text)
        return tuple(out)
    if rigconf is not None:
        try:
            return tuple(str(r).rstrip("/") for r in rigconf.view_roots() if str(r).strip("/"))
        except Exception:  # noqa: BLE001 - host config may be missing in a test
            pass
    return ()


def _units(reg):
    if not isinstance(reg, dict):
        return {}
    units = reg.get("units")
    return units if isinstance(units, dict) else {}


def _projects(reg):
    if not isinstance(reg, dict):
        return {}
    projects = reg.get("projects")
    return projects if isinstance(projects, dict) else {}


def _projects_on_unit(reg, key):
    return [pid for pid, proj in _projects(reg).items()
            if isinstance(proj, dict) and (proj.get("unit") == key or pid == key or pid.startswith(key + "/"))]


def _megacmd_matches(rows, key, vroots):
    """Pair rows whose local path is the unit under one of the projects-root spellings."""
    out = []
    for row in (rows or ()):
        if not isinstance(row, dict):
            continue
        local = str(row.get("local", "")).rstrip("/")
        for root in vroots:
            if local == os.path.join(root, key).rstrip("/"):
                out.append(row)
                break
    return out


def guarded_backend(reg, key):
    """Registry-level capability check: is this unit a pausable backend at all?

    Returns {"ok": True, "backend": <name>} or {"ok": False, "reason": <code>}.
    Reason codes: "unknown-unit", "not-configured", "unknown-backend", "rig-owned".
    """
    units = _units(reg)
    if key not in units or not isinstance(units.get(key), dict):
        return {"ok": False, "reason": "unknown-unit"}
    unit = units[key]
    kind = str(unit.get("kind") or "").strip().lower()
    if kind in ("", "none"):
        return {"ok": False, "reason": "not-configured"}
    if kind not in _BACKENDS:
        return {"ok": False, "reason": "unknown-backend"}
    if unit.get("rig_owned"):
        return {"ok": False, "reason": "rig-owned"}
    return {"ok": True, "backend": kind}


def _megacmd_scope(reg, key, rows, vroots):
    backend = guarded_backend(reg, key)
    if not backend.get("ok"):
        return {"ok": False, "reason": backend["reason"]}
    units = _units(reg)
    # a unit shared by more than one project cannot be paused for one of them
    owners = _projects_on_unit(reg, key)
    if len(owners) > 1:
        return {"ok": False, "reason": "shared-pair",
                "detail": "projects %s share unit %s" % (", ".join(sorted(owners)), key)}

    matches = _megacmd_matches(rows, key, vroots)
    if rows is None:
        return {"ok": False, "reason": "pairs-unavailable"}
    if not matches:
        return {"ok": False, "reason": "missing-pair"}
    if len(matches) > 1:
        return {"ok": False, "reason": "ambiguous-pair",
                "matches": [m.get("id") for m in matches]}

    pair = matches[0]

    # resolve every other unit's pair local, to detect shared or nested coverage
    other_locals = {}
    for other_key, other_unit in units.items():
        if other_key == key or not isinstance(other_unit, dict):
            continue
        if str(other_unit.get("kind") or "").strip().lower() != "megacmd":
            continue
        omatches = _megacmd_matches(rows, other_key, vroots)
        if len(omatches) == 1:
            other_locals[other_key] = str(omatches[0].get("local", "")).rstrip("/")

    pair_local = str(pair.get("local", "")).rstrip("/")
    shared = [ok for ok, ol in other_locals.items() if ol == pair_local]
    if shared:
        return {"ok": False, "reason": "shared-pair",
                "detail": "pair %s also covers %s" % (pair.get("id"), ", ".join(sorted(shared)))}
    nested = []
    for ok, ol in other_locals.items():
        if not ol or not pair_local:
            continue
        if ol != pair_local and (ol.startswith(pair_local + "/") or pair_local.startswith(ol + "/")):
            nested.append(ok)
    if nested:
        return {"ok": False, "reason": "nested-pair",
                "detail": "pair %s overlaps %s" % (pair.get("id"), ", ".join(sorted(nested)))}

    return {"ok": True, "backend": "megacmd", "unit": key, "pair": pair,
            "local": pair_local, "projects": owners}


def _far_path(far):
    """The folder of a `<remote>:<path>` far spec: the remote names the storage, the path is the tree in it."""
    return str(far or "").partition(":")[2]


def _far_nested(one, other):
    """Does one far folder contain the other? An empty folder is the remote's own and is not judged."""
    return bool(one and other) and (one.startswith(other + "/") or other.startswith(one + "/"))


def _rclone_scope(reg, key):
    backend = guarded_backend(reg, key)
    if not backend.get("ok"):
        return {"ok": False, "reason": backend["reason"]}
    units = _units(reg)
    unit = units[key]

    owners = _projects_on_unit(reg, key)
    if len(owners) > 1:
        return {"ok": False, "reason": "shared-pair",
                "detail": "projects %s share unit %s" % (", ".join(sorted(owners)), key)}

    far = None
    if projectsource is not None and hasattr(projectsource, "far_spec"):
        try:
            far = projectsource.far_spec(unit)
        except Exception:  # noqa: BLE001 - keep scope computation self-contained
            far = None
    if far is None:
        far = "%s:%s" % (unit.get("remote", ""), str(unit.get("path") or "").rstrip("/"))

    # nested / shared coverage among rclone units
    shared = []
    nested = []
    for other_key, other_unit in units.items():
        if other_key == key or not isinstance(other_unit, dict):
            continue
        if str(other_unit.get("kind") or "").strip().lower() != "rclone":
            continue
        # Unit keys are the local paths. Remote choice cannot make overlapping local trees independent.
        if other_key.startswith(key + "/") or key.startswith(other_key + "/"):
            nested.append(other_key)
            continue
        other_far = None
        if projectsource is not None and hasattr(projectsource, "far_spec"):
            try:
                other_far = projectsource.far_spec(other_unit)
            except Exception:  # noqa: BLE001
                other_far = None
        if other_far is None:
            other_far = "%s:%s" % (other_unit.get("remote", ""), str(other_unit.get("path") or "").rstrip("/"))
        # The far folder is the binding, not the remote's name: two remotes may address one storage, and
        # the pause of this unit cannot stop another unit's writes into the same remote tree.
        if _far_path(far) == _far_path(other_far):
            shared.append(other_key)
            continue
        if _far_nested(_far_path(far), _far_path(other_far)):
            nested.append(other_key)

    if shared:
        return {"ok": False, "reason": "shared-pair",
                "detail": "remote binding %s also used by %s" % (far, ", ".join(sorted(shared)))}
    if nested:
        return {"ok": False, "reason": "nested-pair",
                "detail": "unit %s overlaps %s" % (key, ", ".join(sorted(nested)))}

    return {"ok": True, "backend": "rclone", "unit": key, "pair": None,
            "local": key, "remote": unit.get("remote"), "far": far, "projects": owners}


def guarded_scope(reg, key, rows=None, view_roots=None):
    """Capability + isolation check for pausing a single unit.

    Returns {"ok": True, "backend", "unit", "pair", "local", "projects", ...} on
    success, or {"ok": False, "reason": <code>, ...} on refusal. Reason codes:
    "unknown-unit", "not-configured", "unknown-backend", "rig-owned",
    "pairs-unavailable", "missing-pair", "ambiguous-pair", "shared-pair",
    "nested-pair".
    """
    backend = guarded_backend(reg, key)
    if not backend.get("ok"):
        return {"ok": False, "reason": backend["reason"]}
    kind = backend["backend"]
    if kind == "megacmd":
        return _megacmd_scope(reg, key, rows, _view_roots(view_roots))
    return _rclone_scope(reg, key)


# ---- acknowledgment classification ---------------------------------------------

def pair_unreadable(pair):
    """True when a pair observation is missing, pending, loading or unreadable."""
    if not isinstance(pair, dict):
        return True
    ident = pair.get("id", pair.get("pair_id", pair.get("pair")))
    local = pair.get("local")
    if not ident and not local:
        return True
    run_state = str(pair.get("run_state", "")).strip().lower()
    status = str(pair.get("status", "")).strip().lower()
    error = str(pair.get("error", "")).strip()
    if error:
        return True
    if run_state in _PENDING_TOKENS or status in _PENDING_TOKENS:
        return True
    return False


def _pair_identifiers(pair):
    ids = set()
    locals_ = set()
    if not isinstance(pair, dict):
        return ids, locals_
    for key in ("id", "pair_id", "pair"):
        value = pair.get(key)
        if value is not None:
            ids.add(str(value).strip())
    local = pair.get("local")
    if local is not None:
        locals_.add(str(local).rstrip("/"))
    return ids, locals_


def _ack_identifiers(ack):
    ids = set()
    locals_ = set()
    if not isinstance(ack, dict):
        return ids, locals_
    for key in ("pair_id", "id", "pair"):
        value = ack.get(key)
        if isinstance(value, dict):
            if value.get("id") is not None:
                ids.add(str(value.get("id")).strip())
            if value.get("local") is not None:
                locals_.add(str(value.get("local")).rstrip("/"))
        elif value is not None:
            ids.add(str(value).strip())
    if ack.get("local") is not None:
        locals_.add(str(ack.get("local")).rstrip("/"))
    return ids, locals_


def ack_identifies_pair(pair, ack):
    """True when the ack names the same pair as the observation.

    Fails closed: an identifier kind both carry (the pair's id, the local path)
    must agree - a conflicting id is never overridden by a matching path, and an
    ack that shares no identifier with the observation does not name it.
    """
    if not isinstance(pair, dict) or not isinstance(ack, dict):
        return False
    p_ids, p_locals = _pair_identifiers(pair)
    a_ids, a_locals = _ack_identifiers(ack)
    if p_ids and a_ids and not (p_ids & a_ids):
        return False
    if p_locals and a_locals and not (p_locals & a_locals):
        return False
    return bool((p_ids & a_ids) or (p_locals & a_locals))


def ack_confirms_paused(ack):
    """True when the ack is an explicit observation of a paused state.

    A generic success flag (confirmed/acknowledged) is not a paused observation:
    the ack must say paused itself - `paused: true`, or a run state / status of
    the backend's own paused vocabulary.
    """
    if not isinstance(ack, dict):
        return False
    if ack.get("paused") is True:
        return True
    for key in ("status", "state", "run_state"):
        if str(ack.get(key, "")).strip().lower() in _PAUSED_RUN_STATES:
            return True
    return False


def acknowledged(pair, ack):
    """True only when ack is an explicit paused confirmation identifying the same pair."""
    if pair_unreadable(pair):
        return False
    if not isinstance(ack, (dict,)):
        return False
    if not ack_identifies_pair(pair, ack):
        return False
    if not ack_confirms_paused(ack):
        return False
    return True


def classify_pause(pair, ack=None, requested=False):
    """Classify the guard's pause status for one backend.

    Returns one of: "paused", "running", "pause_requested", "unknown", "unsupported".
    "paused" requires an explicit acknowledgment identifying the same pair, and
    never outranks a live observation that says the pair is running or syncing
    (the pair's own state is the primary truth; a stale ack cannot claim a pause
    through it).
    """
    if pair is None:
        return "unknown"
    if pair_unreadable(pair):
        return "unknown"
    run_state = str(pair.get("run_state", "")).strip().lower()
    if run_state in _RUNNING_RUN_STATES:
        return "running"
    if acknowledged(pair, ack):
        return "paused"
    if requested:
        return "pause_requested"
    return "unknown"


def pause_status(reg, key, rows=None, ack=None, requested=False, view_roots=None):
    """Combined scope + classification result for one unit.

    Returns {"ok", "reason", "state", "acked", "scope"}.
    """
    scope = guarded_scope(reg, key, rows=rows, view_roots=view_roots)
    if not scope.get("ok"):
        return {"ok": False, "reason": scope.get("reason"), "state": "unsupported",
                "acked": False, "scope": scope}
    pair = scope.get("pair")
    state = classify_pause(pair, ack=ack, requested=requested)
    return {"ok": True, "reason": None, "state": state, "acked": state == "paused",
            "scope": scope}


def is_paused(reg, key, rows=None, ack=None, requested=False, view_roots=None):
    """Convenience: True only when the guard owns a confirmed pause for this unit."""
    return pause_status(reg, key, rows=rows, ack=ack, requested=requested,
                        view_roots=view_roots).get("state") == "paused"


# ---------------------------------------------------------------- the lifecycle, pure boundary
#
# The decision logic of the pause lifecycle (design 2026-11-27, "Pause only the affected
# project"): pure functions over the persisted intent record and the live pair row - no host,
# no backend, no disk. The same intent and the same observation give the same decision.

PHASES = ("pause_requested", "paused", "resume_requested", "resumed", "abandoned")

# the lifecycle's own report words: the design's (would pause, pause requested, paused, failed,
# unsupported, unknown) plus what a persisted intent makes visible - a pause the guard did not
# make (paused_external: preserved, never lifted), a pause it held that is running again
# (released: lifted externally, never auto-resumed), a resume in flight (resume_requested /
# resumed), a command whose result is unknown (ambiguous: unknown stays unknown) and a pair that
# is no longer the one the intent named (changed: the old id's pause may still be in effect, the
# new one is not ours to move).
LIFECYCLE_STATES = ("would_pause", "pause_requested", "paused", "paused_external",
                    "resume_requested", "resumed", "released", "failed", "ambiguous",
                    "changed", "unsupported", "unknown")

# the refusal codes of the lifecycle half (the scope's own refusals stay in REASONS)
LIFECYCLE_REASONS = ("busy", "external-pause", "changed-pair", "no-ownership",
                     "unproven", "resume-in-progress", "no-pair-id", "state-unwritable",
                     "unsupported")

# the MEGA backend's own paused vocabulary (measured 2026-11-27 from the app host's live
# read-only `mega-sync --help`: `--pause` "pauses (disables)"): a pair the guard paused is
# observed as Disabled, and the generic paused words are kept where the backend prints them.
# This is an OBSERVATION vocabulary only: it says a pair is paused, never WHO paused it.
_MEGA_PAUSED_RUN_STATES = {"paused", "stopped", "disabled"}


def pair_is_paused(pair):
    """True when the live row is an explicit observation that the pair is paused.

    The row must be readable (not pending, loading or in error) and say paused in the backend's
    own vocabulary: `paused: true`, or a run state / status of "paused", "stopped" or
    "disabled". A token outside the vocabulary is not paused: unknown stays unknown. This is an
    observation, not an ownership proof: see _clean_own_pause.
    """
    if not isinstance(pair, dict) or pair_unreadable(pair):
        return False
    if pair.get("paused") is True:
        return True
    for key in ("status", "state", "run_state"):
        if str(pair.get(key, "")).strip().lower() in _MEGA_PAUSED_RUN_STATES:
            return True
    return False


def _clean_own_pause(intent):
    """True when the guard's own pause of this record's pair is recorded as successful: the
    record's last command is a `--pause` of exactly the record's pair id, it went well (rc 0)
    and was not ambiguous.

    The backend's paused state (Disabled) is never proof of ownership on its own: a pair can be
    disabled before the guard ever touched it, and after a crash or a timeout the guard cannot
    tell which. The proof is only the clean result of a `--pause` the guard issued while the pair
    was NOT observed paused: a re-issue on an already-paused pair is refused, because on a
    disabled pair the command answers rc 0 idempotently and an idempotent rc 0 is not proof of who
    disabled it. An ambiguous or missing command result followed by a paused observation must not
    authorize a resume.
    """
    if not isinstance(intent, dict):
        return False
    if intent.get("phase") not in ("pause_requested", "paused"):
        return False
    last = intent.get("last")
    if not isinstance(last, dict) or last.get("ambiguous"):
        return False
    argv = last.get("argv")
    if not (isinstance(argv, (list, tuple)) and len(argv) >= 3):
        return False
    if argv[1] != "--pause" or str(argv[2]) != str(intent.get("pair_id") or ""):
        return False
    try:
        return int(last.get("rc") or 0) == 0
    except (TypeError, ValueError):
        return False


def _definite_failure(intent):
    """True when the record's last command result is a definite non-zero exit (not a timeout,
    not unparseable): the guard's command failed, so a pause in effect is not the guard's."""
    if not isinstance(intent, dict):
        return False
    last = intent.get("last")
    if not isinstance(last, dict) or last.get("ambiguous"):
        return False
    try:
        return int(last.get("rc") or 0) != 0
    except (TypeError, ValueError):
        return False


def pair_is_running(pair):
    """True when the live row is an explicit observation that the pair is not paused: its own run
    state is of the running vocabulary."""
    if not isinstance(pair, dict) or pair_unreadable(pair):
        return False
    return str(pair.get("run_state", "")).strip().lower() in _RUNNING_RUN_STATES


def same_pair(intent, pair):
    """True when the live row is the pair the intent named.

    Fails closed like ack_identifies_pair: an identifier kind both carry (the backend's id, the
    local path) must agree - a recreated pair, a new id at the same path, is not the same pair -
    and a record that names no identifier names no pair.
    """
    if not isinstance(intent, dict) or not isinstance(pair, dict):
        return False
    i_ids = {str(intent.get("pair_id")).strip()} if str(intent.get("pair_id") or "").strip() else set()
    i_locals = {str(intent.get("local")).rstrip("/")} if str(intent.get("local") or "").strip() else set()
    if not i_ids and not i_locals:
        return False
    p_ids = {ident for ident in _pair_identifiers(pair)[0] if ident}
    p_locals = {ident for ident in _pair_identifiers(pair)[1] if ident}
    if i_ids and p_ids and not (i_ids & p_ids):
        return False
    if i_locals and p_locals and not (i_locals & p_locals):
        return False
    return bool((i_ids & p_ids) or (i_locals & p_locals))


def _authoritative_id(intent, pair):
    """The pair id both sides name authoritatively, or None when they do not.

    The row's backend id and the record's pair_id must both be present and agree. A row that
    carries no id (the backend cannot say), or one that carries two conflicting ids, does not
    name the pair the record named, however well the local path matches: a path alone is not
    ownership. The owned claims (an owned pause, a guarded resume, the "paused"/"resumed"/
    "released" states) fail closed on this.
    """
    if not isinstance(intent, dict) or not isinstance(pair, dict):
        return None
    i_id = str(intent.get("pair_id") or "").strip()
    p_ids = {ident for ident in _pair_identifiers(pair)[0] if ident}
    if not i_id or p_ids != {i_id}:
        return None
    return i_id


def pause_ownership(intent, pair):
    """Who holds the pause of this live pair.

    "owned" - the guard's own intent, the same pair, explicitly paused, the authoritative pair
    id on both sides, and the guard's own pause of exactly that id recorded as successful (the
    paused state alone is not proof: a pair can be disabled before the guard touched it, and a
    path alone does not name the pair); "external" - explicitly paused, not ours (preserved,
    never lifted); "unproven" - the guard has a live intent for the same pair but its pause is
    not proven: the command's result is missing or unknown, or the row does not carry the
    authoritative id: ownership is not claimed and a resume is not authorized; "changed" - the
    intent names a different pair; "none" - not paused; "unreadable" - the row does not say.
    """
    if pair is None or pair_unreadable(pair):
        return "unreadable"
    if not pair_is_paused(pair):
        return "none"
    if not isinstance(intent, dict) or not intent.get("pair_id"):
        return "external"
    if not same_pair(intent, pair):
        return "changed"
    if intent.get("phase") in ("pause_requested", "paused"):
        if _authoritative_id(intent, pair) is not None and _clean_own_pause(intent):
            return "owned"
        return "unproven"
    return "external"


def resume_gate(intent, pair):
    """The proof a guarded resume may act: (eligible, why).

    Only a pause the guard owns is resumable: the persisted intent names the same pair, the row
    and the record name the same authoritative pair id (a path alone is not ownership: a row
    without its id fails closed, "no-pair-id"), and the guard's own pause of exactly that pair
    id is recorded as successful (a paused observation on its own is not proof - the disable may
    predate the guard). A resume already in flight waits on its own result; a pair explicitly
    running needs no command ("already_running"); an unreadable row is not proof of anything
    ("unknown"); everything else is refused, so an external or unproven pause is never lifted by
    this guard.
    """
    if not isinstance(intent, dict) or not intent.get("pair_id"):
        return False, "no-ownership"
    if not same_pair(intent, pair):
        return False, "changed-pair"
    phase = intent.get("phase")
    if phase not in ("pause_requested", "paused", "resume_requested"):
        return False, "no-ownership"
    if pair is None or pair_unreadable(pair):
        return False, "unknown"
    if _authoritative_id(intent, pair) is None:
        return False, "no-pair-id"
    if phase == "resume_requested":
        return True, "already_running" if pair_is_running(pair) else ""
    if pair_is_paused(pair):
        return (True, "") if _clean_own_pause(intent) else (False, "unproven")
    if pair_is_running(pair):
        return True, "already_running"
    return False, "unknown"


def _result_state(intent, waiting_for):
    """What a recorded command result says while the pair is not (yet) explicitly paused: no
    result at all (the command may never have run - an interruption) and a zero both wait for the
    observation (`waiting_for`); an unknown result (a timeout, an unparseable exit) is
    "ambiguous" - unknown stays unknown; a definite non-zero is "failed"."""
    last = intent.get("last") if isinstance(intent, dict) else None
    if not isinstance(last, dict):
        return waiting_for
    if last.get("ambiguous"):
        return "ambiguous"
    try:
        rc = int(last.get("rc") or 0)
    except (TypeError, ValueError):
        return "ambiguous"
    return waiting_for if rc == 0 else "failed"


def classify_lifecycle(intent, pair):
    """The pure fold of the persisted intent record and the live row into the lifecycle's state.

    The live row's explicit observation always outranks a recorded command result: the same pair
    explicitly paused is the only thing that claims "paused", a pair that is no longer the one the
    intent named is "changed", and what is not explicitly observed stays "unknown".
    """
    if pair is None or pair_unreadable(pair):
        return "unknown"
    if not isinstance(intent, dict) or not intent.get("pair_id"):
        if pair_is_paused(pair):
            return "paused_external"
        if pair_is_running(pair):
            return "would_pause"
        return "unknown"
    if not same_pair(intent, pair):
        return "changed"
    phase = intent.get("phase")
    if pair_is_paused(pair):
        if phase in ("pause_requested", "paused"):
            if _clean_own_pause(intent) and _authoritative_id(intent, pair) is not None:
                return "paused"                        # the guard's own successful pause, observed on the same id
            if _definite_failure(intent):
                return "failed"                        # the command definitely failed: the pause in effect is not the guard's
            return "ambiguous"                         # missing or unknown result, or a row that carries
                                                       # no authoritative id: the paused state may
                                                       # predate the guard
        if phase == "resume_requested":
            return _result_state(intent, "resume_requested")
        return "paused_external"                      # the cycle is over: the pause is someone else's now
    if pair_is_running(pair):
        if phase in ("resume_requested", "resumed"):
            if _authoritative_id(intent, pair) is None:
                return "unknown"                       # the row does not name the pair authoritatively: no "resumed" claim
            return "resumed"                           # back to the running vocabulary: the resume is observed, the cycle is over
        if phase == "paused":
            if _authoritative_id(intent, pair) is None:
                return "unknown"                       # the row does not name the pair authoritatively: no "released" claim
            return "released"                          # we held the pause, it is running again: lifted externally, never auto-resumed
        if phase == "pause_requested":
            return _result_state(intent, "pause_requested")
        return "would_pause"                           # an abandoned record, or one with no live phase: a fresh cycle can start
    # the pair is in a state the guard does not accept: the recorded command result stands, and an
    # unexplained token says nothing (unknown stays unknown)
    if phase in ("pause_requested", "resume_requested"):
        return _result_state(intent, phase)
    return "unknown"


# ---------------------------------------------------------------- the lifecycle, internal boundary
#
# The only place the lifecycle touches a host: an injected context (the fresh pair observation,
# the command runner, the state folder), the intent store under its locks, and the existing
# MEGAcmd commands (`mega-sync --pause <pair id>` / `mega-sync --enable <pair id>`, the same
# argv rig-projects' `megacmd` verb runs). Nothing here is a public verb, nothing schedules
# itself: a resume is issued only by an explicit request_resume, and the monitor path runs no
# command and writes no intent.
#
# Every lifecycle call answers one dict:
#     ok      True when the requested outcome holds (a pause acknowledged, a resume observed,
#             or, for the monitor, nothing that needs the owner)
#     state   the lifecycle's state (LIFECYCLE_STATES)
#     reason  the refusal code (REASONS or LIFECYCLE_REASONS), else None
#     pair    the live row's view {id, local, run_state, status, error}, else None
#     intent  the persisted intent record, else None
#     command the argv this call ran, else None
#     rc      its exit code, else None
#     note    (optional) what the caller should know (a resume that needed no command, ...)

MEGA_SYNC = os.environ.get("RIG_MEGA_SYNC", "mega-sync")
GUARD_DIR = "guard"


def slug(key):
    """A unit key as a file name: the same convention as projjobs.slug (readable, unique by its
    hash), so a unit's pause record and its job record are named after the same rule."""
    return re.sub(r"[^A-Za-z0-9]+", "-", str(key)).strip("-")[:40] + "-" + hashlib.md5(str(key).encode("utf-8")).hexdigest()[:6]


class GuardCtx:
    """The host side the lifecycle talks to - injected, so the tests run it offline.

    read_pairs () -> [pair row] | None   a fresh observation (the rig-projects.mega_rows() shape:
                {id, local, remote, run_state, status, error} rows, or None when the backend
                cannot say);
    run (argv, timeout) -> (rc, out, err)   the command runner (projlib.run on the host: 127 a
                missing program, 124 a timeout, never an exception);
    state str   the state folder (projlib.STATE on the host); the intent lives under guard/;
    bin str   the mega-sync binary (RIG_MEGA_SYNC on the host).
    """

    def __init__(self, read_pairs, run, state, bin=None):
        self.read_pairs = read_pairs
        self.run = run
        self.state = state
        self.bin = bin or MEGA_SYNC

    def intent_path(self, key):
        return os.path.join(self.state, GUARD_DIR, slug(key) + ".json")

    def run_lock_path(self, key):
        return self.intent_path(key) + ".run"


def host_ctx(read_pairs, run=None, state=None, bin=None):
    """The host wiring: the defaults come from projlib (the state folder, the command runner) and
    RIG_MEGA_SYNC. `read_pairs` is the caller's fresh observation - the shape of
    rig-projects.mega_rows(): a list of rows, or None when MEGAcmd cannot say."""
    if run is None or state is None:
        import projlib
    return GuardCtx(read_pairs, run if run is not None else projlib.run,
                    state if state is not None else projlib.STATE, bin)


def _read_intent(ctx, key):
    """The unit's intent record (a read): None when there is none (a damaged one is kept aside by
    filestore and read as none, with its line on stderr)."""
    if fs is None:
        raise RuntimeError("the guard's intent store needs filestore, which is not on this host")
    value = fs.read_json(ctx.intent_path(key))
    return value if isinstance(value, dict) else None


def _write_intent(ctx, key, build):
    """The unit's intent record, read-modified-written under its lock: the one door of this
    store. A failure is raised - a caller that could not persist its intent must not run its
    command."""
    if fs is None:
        raise RuntimeError("the guard's intent store needs filestore, which is not on this host")
    return fs.update_json(ctx.intent_path(key), build, mode=0o644, indent=1, sort_keys=True)


def _mutate(ctx, key, work):
    """One whole operation of the scope, serialized: a no-wait run lock held from the intent read
    through the command to the result write (the design: serialize pause, resume and job start
    per backend scope). None when another operation of this scope is already running."""
    os.makedirs(os.path.dirname(ctx.run_lock_path(key)), exist_ok=True)
    lock = fs.try_lock(ctx.run_lock_path(key))
    if lock is None:
        return None
    try:
        return work()
    finally:
        lock.close()


def _scope_now(ctx, reg, key, view_roots):
    return guarded_scope(reg, key, rows=ctx.read_pairs(), view_roots=view_roots)


def _pair_view(row):
    if not isinstance(row, dict):
        return None
    return {name: row.get(name) for name in ("id", "local", "run_state", "status", "error")}


def _answer(ok, state, reason=None, pair=None, intent=None, command=None, rc=None, note=None):
    out = {"ok": ok, "state": state, "reason": reason, "pair": _pair_view(pair),
           "intent": intent, "command": command, "rc": rc}
    if note:
        out["note"] = note
    return out


def _issued_clean(intent):
    """A recorded command that went well and was not ambiguous: rc 0, said so."""
    last = intent.get("last") if isinstance(intent, dict) else None
    return (isinstance(last, dict) and not last.get("ambiguous")
            and str(last.get("rc") or "0").isdigit() and int(last.get("rc")) == 0)


def _record_result(ctx, key, argv, rc, err, stamp):
    last = {"argv": argv, "rc": rc, "ambiguous": rc is None or rc == 124, "at": stamp}
    if err:
        last["err"] = str(err)[:200]

    def build(rec):
        rec = rec if isinstance(rec, dict) else {}
        rec["last"] = last
        return rec

    return build


def _issue_pause(ctx, reg, key, pair_id, local, view_roots, revision, stamp, fresh):
    """Persist-then-command for a pause: the intent (phase pause_requested) is written under the
    lock BEFORE the existing command runs, the result is recorded, and the pair is re-observed -
    the live observation decides, so a command that cannot say so does not claim the pause."""
    argv = [ctx.bin, "--pause", pair_id]

    def build(rec):
        rec = rec if isinstance(rec, dict) else {}
        rec["unit"] = key
        rec["pair_id"] = pair_id
        rec["local"] = local
        rec["phase"] = "pause_requested"
        if revision is not None:
            rec["revision"] = revision
        if fresh:
            rec["requested_at"] = stamp
            rec.pop("last", None)
            rec.pop("acknowledged_at", None)
        return rec

    try:
        _write_intent(ctx, key, build)
    except (OSError, ValueError):
        return _answer(False, "unknown", "state-unwritable")
    rc, _out, err = ctx.run(argv, timeout=90)                  # the same command rig-projects' megacmd pause runs
    try:
        rc = int(rc)
    except (TypeError, ValueError):
        rc = None
    try:
        _write_intent(ctx, key, _record_result(ctx, key, argv, rc, err, int(time.time())))
    except (OSError, ValueError):
        pass                                                   # the command ran; its record is best-effort, the pair is re-observed anyway
    scope2 = _scope_now(ctx, reg, key, view_roots)
    pair2 = scope2.get("pair") if scope2.get("ok") else None
    intent2 = _read_intent(ctx, key)
    state = classify_lifecycle(intent2, pair2) if pair2 is not None else "unknown"
    if state == "paused" and intent2.get("phase") == "pause_requested":
        try:
            def closed(rec):
                rec = rec if isinstance(rec, dict) else {}
                rec["phase"] = "paused"
                rec["acknowledged_at"] = int(time.time())
                return rec

            _write_intent(ctx, key, closed)
            intent2 = _read_intent(ctx, key)
        except (OSError, ValueError):
            pass
    note = None
    if state == "pause_requested" and _issued_clean(intent2):
        note = "the command went well; the pair is not yet observed paused"
    return _answer(state == "paused", state, pair=pair2, intent=intent2,
                   command=argv, rc=rc, note=note)


def _issue_resume(ctx, reg, key, pair_id, view_roots):
    """Persist-then-command for the guarded resume: the intent (phase resume_requested) is
    written under the lock before `mega-sync --enable <pair id>` runs; the pair's coming back to
    the running vocabulary is the observation that claims "resumed"."""
    argv = [ctx.bin, "--enable", pair_id]

    def build(rec):
        rec = rec if isinstance(rec, dict) else {}
        rec["phase"] = "resume_requested"
        rec.pop("resumed_at", None)
        return rec

    try:
        _write_intent(ctx, key, build)
    except (OSError, ValueError):
        return _answer(False, "unknown", "state-unwritable")
    rc, _out, err = ctx.run(argv, timeout=90)
    try:
        rc = int(rc)
    except (TypeError, ValueError):
        rc = None
    try:
        _write_intent(ctx, key, _record_result(ctx, key, argv, rc, err, int(time.time())))
    except (OSError, ValueError):
        pass
    scope2 = _scope_now(ctx, reg, key, view_roots)
    pair2 = scope2.get("pair") if scope2.get("ok") else None
    intent2 = _read_intent(ctx, key)
    state = classify_lifecycle(intent2, pair2) if pair2 is not None else "unknown"
    if state == "resumed" and intent2.get("phase") == "resume_requested":
        try:
            def done(rec):
                rec = rec if isinstance(rec, dict) else {}
                rec["phase"] = "resumed"
                rec["resumed_at"] = int(time.time())
                return rec

            _write_intent(ctx, key, done)
            intent2 = _read_intent(ctx, key)
        except (OSError, ValueError):
            pass
    return _answer(state == "resumed", state, pair=pair2, intent=intent2,
                   command=argv, rc=rc)


def request_pause(ctx, reg, key, view_roots=None, revision=None, now=None, authorize=None):
    """Ask the pause of the unit's exact dedicated pair.

    The scope is rechecked at the mutation boundary (fresh rows, under the scope's run lock);
    the intent is persisted under the lock BEFORE the command, so a restart or an ambiguous
    response cannot silently lose the pause's ownership; the existing `mega-sync --pause
    <pair id>` runs; and only an explicit paused observation of the same pair claims "paused" -
    a row outside the backend's paused vocabulary stays "pause_requested"/"ambiguous"/"unknown",
    and a recreated pair is "changed".

    A pair that is already paused without our intent is an external pause: it is reported,
    preserved and never touched. A pair observed paused while our own pause is not proven
    (a crash or a timeout left no clean result) is refused and the record is kept as it is:
    re-issuing the `--pause` on an already-disabled pair is not ownership - the command answers
    rc 0 idempotently and an idempotent rc 0 is not proof of who disabled it - and the resume
    stays refused while the unproven record stands (the owner resolves it with abandon).
    Nothing here resumes anything. `revision` (the policy revision that asked the pause) is
    recorded on the intent as an opaque string for the audit; the caller compares it against
    the policy owner - this module only rechecks the scope.
    """
    stamp = int(now if now is not None else time.time())

    def work():
        scope = _scope_now(ctx, reg, key, view_roots)
        if not scope.get("ok"):
            return _answer(False, "unsupported", scope.get("reason"), intent=_read_intent(ctx, key))
        if authorize is not None:
            reason = authorize()
            if reason:
                return _answer(False, "refused", reason)
        pair = scope.get("pair")
        pair_id = str(pair.get("id") or "").strip()
        if not pair_id:
            return _answer(False, "unsupported", "no-pair-id", pair, intent=_read_intent(ctx, key))
        local = str(pair.get("local") or "").rstrip("/")
        intent = _read_intent(ctx, key)
        paused_now = pair_is_paused(pair)

        if intent and intent.get("pair_id") and same_pair(intent, pair):
            phase = intent.get("phase")
            if paused_now:
                if phase in ("pause_requested", "paused"):
                    if _clean_own_pause(intent) and _authoritative_id(intent, pair) is not None:
                        if phase != "paused":
                            def promote(rec):
                                rec = rec if isinstance(rec, dict) else {}
                                rec["phase"] = "paused"
                                rec["acknowledged_at"] = stamp
                                return rec

                            try:
                                _write_intent(ctx, key, promote)
                            except (OSError, ValueError):
                                pass                   # the observation already proves the pause; the phase is bookkeeping
                        return _answer(True, "paused", pair=pair, intent=_read_intent(ctx, key))
                    # the pair is observed paused but the guard's own pause is not proven: the
                    # result is missing or unknown (a crash before the command, a timeout), or
                    # the row does not carry the authoritative id - the disabled state may
                    # predate the guard (a manual --pause shares no lock or intent). Do NOT
                    # re-issue while the pair is already paused: on a disabled pair the command
                    # answers rc 0 idempotently, and an idempotent rc 0 is not proof of who
                    # disabled it - the re-issue would launder a manual disable into guard
                    # ownership and authorize a --enable for a pause the guard did not establish.
                    # The record is kept as it is (no write, no command): the state stands
                    # ambiguous/failed, the resume stays refused; the owner resolves it with
                    # abandon (the pause then stands as an external one, preserved) or by
                    # re-pausing once the pair is observed running again.
                    return _answer(False, classify_lifecycle(intent, pair), "unproven", pair,
                                   intent=intent,
                                   note="the pair is already paused and the guard's own pause is not "
                                        "proven; a re-issue on a disabled pair is not ownership (an "
                                        "idempotent rc 0 proves nothing) and the resume stays refused")
                if phase == "resume_requested":
                    return _answer(False, classify_lifecycle(intent, pair), "resume-in-progress", pair, intent=intent)
                return _answer(False, "paused_external", "external-pause", pair, intent=intent)
            if phase == "resume_requested":
                return _answer(False, "pause_requested", "resume-in-progress", pair, intent=intent)
            if phase == "pause_requested" and _issued_clean(intent):
                # the command went well and the observation has not caught up: wait for the ack, do not re-issue
                return _answer(False, "pause_requested", pair=pair, intent=intent,
                               note="the pause was requested; the pair is not yet observed paused")
            # an interruption (no result), a definite failure, an ambiguous result, or a completed
            # cycle (the pause was released): the pause is convergent, so the explicit request re-issues it
            return _issue_pause(ctx, reg, key, pair_id, local, view_roots, revision, stamp,
                                fresh=phase not in ("pause_requested", "paused"))

        if intent and intent.get("pair_id"):
            # the intent names a different pair
            if paused_now:
                return _answer(False, "paused_external", "external-pause", pair, intent=intent)
            if intent.get("phase") in ("pause_requested", "paused", "resume_requested"):
                # a live intent may still hold the old pair's pause: the new pair is not ours to move
                return _answer(False, "changed", "changed-pair", pair, intent=intent)
            # a finished record (resumed / abandoned): the new pair starts a fresh cycle

        if paused_now:
            # explicitly paused, and no live intent of our own for it: an external pause - preserved, never touched
            return _answer(False, "paused_external", "external-pause", pair, intent=intent)
        return _issue_pause(ctx, reg, key, pair_id, local, view_roots, revision, stamp, fresh=True)

    out = _mutate(ctx, key, work)
    if out is None:
        return _answer(False, "unknown", "busy")
    return out


def request_resume(ctx, reg, key, view_roots=None, now=None):
    """The explicit guarded resume of the unit's pair.

    Only a pause this guard proved it owns is lifted: the persisted intent names the same pair,
    the live row names the same authoritative pair id (a path alone is not ownership: a row
    without its id fails closed), and the guard's own pause of exactly that pair id is recorded
    as successful (a paused observation on its own is not proof - the disable may predate the
    guard), and the live row says the pair is explicitly paused (a pair already observed running
    needs no command). A
    pair paused without our intent is an external pause and is never lifted, and a pause that
    appeared after a completed resume is not ours any more. Because the manual `rig-projects
    megacmd pause <id>` shares neither the guard's lock nor its intent store, a manually paused
    pair is external: lifting a pause the guard did not prove its own stays unwired until manual
    commands share ownership arbitration. Nothing here auto-resumes and the monitor never calls
    this - it runs only on the owner's explicit confirmation (the design: recheck the base, show
    the unresolved sync issues, then confirm).
    """
    stamp = int(now if now is not None else time.time())

    def work():
        scope = _scope_now(ctx, reg, key, view_roots)
        if not scope.get("ok"):
            return _answer(False, "unsupported", scope.get("reason"), intent=_read_intent(ctx, key))
        pair = scope.get("pair")
        pair_id = str(pair.get("id") or "").strip()
        intent = _read_intent(ctx, key)
        eligible, why = resume_gate(intent, pair)
        if not eligible:
            reason = why
            if reason == "no-ownership" and pair_is_paused(pair):
                reason = "external-pause"                # a pause without our intent is never lifted
            if reason == "unproven":
                # the guard's own pause is not recorded as successful: the paused state may
                # predate it (a manual --pause or a pre-existing disable shares no ownership
                # with the guard) - a resume is not authorized
                return _answer(False, classify_lifecycle(intent, pair), "unproven", pair,
                               intent=intent,
                               note="the guard's own pause is not proven successful; the paused state may predate it")
            state = {"changed-pair": "changed", "unknown": "unknown", "no-pair-id": "unknown"}.get(
                why, "paused_external" if pair_is_paused(pair) else "would_pause")
            return _answer(False, state, reason, pair, intent=intent)
        if why == "already_running":
            def done(rec):
                rec = rec if isinstance(rec, dict) else {}
                rec["phase"] = "resumed"
                rec["resumed_at"] = stamp
                return rec

            try:
                _write_intent(ctx, key, done)
            except (OSError, ValueError):
                pass                                   # the observation already proves it running; the phase is bookkeeping
            return _answer(True, "resumed", pair=pair, intent=_read_intent(ctx, key),
                           note="the pair is already running; no command")
        if intent.get("phase") == "resume_requested" and _issued_clean(intent):
            return _answer(False, "resume_requested", pair=pair, intent=intent,
                           note="the resume was requested; the pair is not yet observed running")
        if not pair_id:
            return _answer(False, "unknown", "no-pair-id", pair, intent=intent)
        return _issue_resume(ctx, reg, key, pair_id, view_roots)

    out = _mutate(ctx, key, work)
    if out is None:
        return _answer(False, "unknown", "busy")
    return out


def abandon(ctx, reg, key, note="", view_roots=None, now=None):
    """Drop the guard's record of its own pause for this unit, on the owner's explicit call.

    The backend is not touched: the record is what is dropped, and a pause that is still in
    effect stays in effect until the owner lifts it by hand. It resolves the dead ends the guard
    must not step over on its own - a pair that was recreated under the unit ("changed"), a
    pause whose result could never be verified. The record stays, inert (phase abandoned).
    """
    stamp = int(now if now is not None else time.time())

    def work():
        scope = _scope_now(ctx, reg, key, view_roots)
        if not scope.get("ok"):
            return _answer(False, "unsupported", scope.get("reason"), intent=_read_intent(ctx, key))
        pair = scope.get("pair")
        intent = _read_intent(ctx, key)
        if not intent or not intent.get("pair_id"):
            return _answer(True, classify_lifecycle(None, pair), pair=pair, intent=None,
                           note="no guard record to drop")

        def inert(rec):
            rec = rec if isinstance(rec, dict) else {}
            rec["phase"] = "abandoned"
            rec["abandoned_at"] = stamp
            if note:
                rec["abandon_note"] = str(note)[:200]
            return rec

        try:
            _write_intent(ctx, key, inert)
        except (OSError, ValueError):
            return _answer(False, "unknown", "state-unwritable", pair=pair, intent=intent)
        return _answer(True, "would_pause", pair=pair, intent=_read_intent(ctx, key),
                       note="the guard's record is dropped; the backend was not touched")

    out = _mutate(ctx, key, work)
    if out is None:
        return _answer(False, "unknown", "busy")
    return out


def monitor(ctx, reg, key, view_roots=None):
    """The read-only half: report the pair's own state and the guard's intent as separate fields
    (the design: Studio reads the probe and the pause's acknowledgment as separate fields).

    No backend command beyond the fresh observation itself (the read-only listing), no intent
    write, no lock beyond the store's own read: the monitor never re-issues a command, never
    resumes, and never touches a pause that is not the guard's own.
    """
    scope = _scope_now(ctx, reg, key, view_roots)
    if not scope.get("ok"):
        return _answer(False, "unsupported", scope.get("reason"), intent=_read_intent(ctx, key))
    pair = scope.get("pair")
    intent = _read_intent(ctx, key)
    state = classify_lifecycle(intent, pair)
    calm = state in ("would_pause", "paused", "paused_external", "resumed", "released")
    return _answer(calm, state, pair=pair, intent=intent)


# ---- aliases: a shorter name for each entry point -----------------------------

scope = guarded_scope
capability = guarded_backend
backend = guarded_backend
ack = acknowledged
is_ack = acknowledged
is_acknowledged = acknowledged
classify = classify_pause
status = pause_status
guard = pause_status
paused = is_paused


__all__ = [
    "guarded_scope", "guarded_backend", "capability", "backend", "scope",
    "pair_unreadable", "ack_identifies_pair", "ack_confirms_paused", "acknowledged",
    "ack", "is_ack", "is_acknowledged", "classify_pause", "classify", "pause_status",
    "status", "guard", "is_paused", "paused",
    "REASONS", "STATES",
    # the pause lifecycle (exact dedicated MEGA pair): pure boundary, then internal boundary
    "pair_is_paused", "pair_is_running", "same_pair", "pause_ownership", "resume_gate",
    "classify_lifecycle", "PHASES", "LIFECYCLE_STATES", "LIFECYCLE_REASONS",
    "GuardCtx", "host_ctx", "monitor", "request_pause", "request_resume", "abandon", "slug",
]

REASONS = ("unknown-unit", "not-configured", "unknown-backend", "rig-owned",
           "pairs-unavailable", "missing-pair", "ambiguous-pair", "shared-pair",
           "nested-pair")

# the design's report vocabulary ("show health in Studio" / "pause only the affected project": would pause, pause
# requested, paused (acknowledged per backend), partial or failed, unsupported, and unknown), plus the two
# observations of a pair that are not yet either: running, and synced (not paused). "running" and "synced"
# carry the pair's own state; the guard's own status is one of the report words.
STATES = ("would_pause", "pause_requested", "paused", "partial", "failed", "unsupported",
          "unknown", "running", "synced")
