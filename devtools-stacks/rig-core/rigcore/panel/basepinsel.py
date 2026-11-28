"""`rigcore.panel.basepinsel` - the owner's base-branch selection over HTTP (design 2026-11-27, project base branch
and sync health).

Two answers for `POST /api/base-pin`:

    preview(project, ref)        -> (body, status)   # read-only decision support, nothing written
    apply(project, ref, digest)  -> (body, status)   # the one write: the pin, through `rigcore.common.branchapply`

The heads are read by the app host (`rig-projects branches NAME`, through the one door
`rigcore.panel.projsync.host_call`); this module never touches the tree, the mirror, the remote or a canvas, and
never checks out. The room census is `rigcore.panel.basecensus` (a seam below, so a test hands in its own). The pin
is written only through `rigcore.common.branchapply.apply_selection`, only under the project's policy lock, only
after the census, and only when `rigcore.common.config.base_pin_enforce` is on: with the gate off the legacy base
resolution is what dispatch uses, so a pin nothing reads cannot be set from here.

Every dependency is a module-level seam resolved at call time, so a test hands in its own host door, census, gate
and pin store - the same seams `rigcore.common.branchapply` keeps for itself.
"""
import rigcore.common.basepinstore as _basepinstore
import rigcore.common.branchapply as _branchapply
import rigcore.common.branchpreview as _branchpreview
import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
import rigcore.panel.basecensus as _basecensus

# The refusal codes the two guards (the preview's, the apply's) or the app host's door can name, as statuses. A
# code this door does not name is a held request (409): an unknown refusal never reads as "accepted".
STATUS = {
    "no_project": 404,
    "bad_ref": 400,
    "not_a_head": 400,
    "ambiguous": 400,
    "no_chosen": 400,
    "no_door": 503,
    "no_repo": 503,
    "unattested": 503,
    "unreadable": 503,
    "no_census": 503,
    "rooms_open": 409,
    "stale": 409,
    "cas_refused": 409,
    "lock_busy": 409,
    "gate_off": 409,
    "host_refused": 409,
}


def _status(code):
    return STATUS.get(code, 409)


def _word(code, **named):
    """The panel's own sentence for a code: `rigcore/i18n`'s one reader, the catalogue's own fallbacks."""
    return _i18n.t("panel.basepin." + code, **{name: str(value) for name, value in named.items()})


def _joined(got, key, limit=300):
    """The reader's own problems joined to one sentence, capped: shown only where this door has no word of its own."""
    rows = got.get(key) if isinstance(got, dict) else None
    if rows is None:
        return ""
    if not isinstance(rows, list):
        rows = [rows]
    return "; ".join(str(x) for x in rows)[:limit]


def host_answer(project):
    """The app host's attested answer for `project`, or None when the door does not answer at all (no key, no host
    set, a dead route). A refusal the app host makes on its own (a project it does not know, a tree it could not
    read, a source it will not attest) comes back as its own dict, so its code and its sentence can be passed
    through."""
    try:
        import rigcore.panel.projsync as _projsync
    except Exception:                                          # noqa: BLE001 - a missing door is one refusal, not a crash
        return None
    try:
        got, _why = _projsync.host_call(["branches", str(project)])
    except Exception:                                          # noqa: BLE001 - a dead ssh route is one refusal
        return None
    return got if isinstance(got, dict) else None


def census():
    """The room census an apply reads: the panel's own build, whose read may raise - an unreadable census is a
    refusal, never an empty one."""
    return _basecensus.census_rows()


def _host_refusal(answer):
    """`(code, sentence)` of a refusal the app host made on its own: its code, kept where this door names it,
    its own sentence - the words the host wrote for this tree."""
    code = str(answer.get("refused") or "host_refused")
    if code not in STATUS:
        code = "host_refused"
    sentence = _joined(answer, "problems")
    if not sentence:
        sentence = _word(code, why=str(answer.get("refused") or ""), project=str(answer.get("project") or ""))
    return code, sentence


def _guard_refusal(got, ref, project):
    """`(code, sentence)` of a refusal `rigcore.common.branchpreview` or `branchapply` returned: the code mapped
    onto this door's statuses, this door's own sentence where it has one (a panel sentence is the catalogue's,
    in the panel's language - never the guard's working text)."""
    code = str(got.get("refused") or "no_door") if isinstance(got, dict) else "no_door"
    if code not in STATUS:
        code = "no_door"
    if code in ("bad_ref", "not_a_head", "ambiguous", "no_chosen"):
        sentence = _word(code, ref=str(ref or ""))
    elif code in ("rooms_open",):
        sentence = _word(code, project=str(project or "")[:60])
    elif code in ("no_project", "unreadable", "no_door", "no_census", "stale", "cas_refused", "lock_busy"):
        sentence = _word(code)
    else:
        sentence = _joined(got, "problems") or _word(code)
    return code, sentence


def _base_selection_refusal(code, sentence):
    return {"ok": False, "code": code, "error": sentence}


def preview_base_selection(project, ref):
    """The read leg: the app host's attested heads, the pin's current receipt and the ref the owner is
    considering, bound into one object with a digest. An empty ref previews the project as it stands (the heads,
    the pin), no branch chosen - that is how the page reads the branch list. Nothing is written."""
    project = str(project or "").strip()
    if not project:
        return _base_selection_refusal("no_project", _word("no_project")), _status("no_project")
    answer = host_answer(project)
    if not isinstance(answer, dict):
        return _base_selection_refusal("no_door", _word("no_door")), _status("no_door")
    if answer.get("ok") is not True:
        code, sentence = _host_refusal(answer)
        return _base_selection_refusal(code, sentence), _status(code)
    got = _branchpreview.preview(project, ref, answer, read_pin=_basepinstore.read_pin)
    if not (isinstance(got, dict) and got.get("ok") is True and isinstance(got.get("preview"), dict)):
        code, sentence = _guard_refusal(got, ref, project)
        return _base_selection_refusal(code, sentence), _status(code)
    return {"ok": True, "project": project, "preview": got["preview"],
            "enforced": _config.base_pin_enforce()}, 200


def apply_base_selection(project, ref, digest):
    """The write leg: the pin, through `rigcore.common.branchapply.apply_selection` - the preview rebuilt from a
    fresh read of the store and a fresh read of the app host, the digest compared to the one carried, the room
    census read, and only then the compare-and-set. The app host's answer is fetched here for the refusal, and
    the guard fetches its own fresh one inside the lock, so a tree that moves between the two reads as moved."""
    project = str(project or "").strip()
    if not project:
        return _base_selection_refusal("no_project", _word("no_project")), _status("no_project")
    if not _config.base_pin_enforce():
        return _base_selection_refusal("gate_off", _word("gate_off")), _status("gate_off")
    answer = host_answer(project)
    if not isinstance(answer, dict):
        return _base_selection_refusal("no_door", _word("no_door")), _status("no_door")
    if answer.get("ok") is not True:
        code, sentence = _host_refusal(answer)
        return _base_selection_refusal(code, sentence), _status(code)
    got = _branchapply.apply_selection(
        project, ref, answer, str(digest or ""),
        census=census if callable(census) else None,
        host_answer=lambda p: host_answer(p),
        read_pin=_basepinstore.read_pin, pin=_basepinstore.pin,
    )
    if not (isinstance(got, dict) and got.get("ok") is True):
        code, sentence = _guard_refusal(got, ref, project)
        return _base_selection_refusal(code, sentence), _status(code)
    return {"ok": True, "project": got["project"], "branch": got["branch"],
            "revision": got["revision"], "digest": got["digest"]}, 200


__all__ = ["STATUS", "host_answer", "census", "preview", "apply"]
