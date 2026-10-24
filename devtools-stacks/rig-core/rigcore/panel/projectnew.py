"""`rigcore.panel.projectnew` - the panel's door to a new project: `POST /api/dash/new-project` `preview` (what would be made, nothing written) and
`create` (made only for the plan the owner was shown); and to an EXISTING folder: `adopt-preview` and `adopt` (the same two steps, for a folder
that is there already - kontrl-mobile's hand work of 2026-10-24 is this action now).

The name rule, the refusals and the work are `rigcore.common.newproject`, the module the Telegram door shares its name rule and its promise of
a minimal folder with. This wires it to the host: the projects root, the known projects, the sentence in the language in effect. A refusal is
`{ok: False, code, error}`, the code being the page's key for its own words."""
import rigcore.common.i18n as _i18n
import rigcore.common.newproject as _newproject
from rigcore import _legacy_panel

# What the rig still needs for the project and this does not do: each is the page's word and a step somebody takes next.
NOT_DONE = ("hooks", "suite", "stack", "automation")
STATUS = {_newproject.INVALID: 400, _newproject.RESERVED_NAME: 400, _newproject.EXISTS: 409, _newproject.NO_ROOT: 503,
          _newproject.STALE: 409, _newproject.FAILED: 500, _newproject.MISSING: 404}
ACTIONS = ("preview", "create", "adopt-preview", "adopt")


def _refused(code, name):
    return {"ok": False, "code": code, "values": {"name": name}, "error": _i18n.t("panel.newproject." + code, name=name)}, STATUS.get(code, 400)


def _adopt(action, root, known, name, data):
    """The two steps of adopt: the plan (nothing written), then the work for the plan the owner saw."""
    shown = _newproject.adopt_plan(root, name, known)
    if shown["refused"]:
        return _refused(shown["refused"], name)
    if action == "adopt-preview":
        return {"ok": True, "plan": shown}, 200
    made, why = _newproject.adopt(root, name, (data or {}).get("confirm"), known)
    if not made:
        return _refused(why, name)
    _legacy_panel._CACHE.pop("dash_tasks", None)
    key = "panel.newproject.adopted" if made["commit"] else "panel.newproject.adopt_nothing"
    return dict(made, ok=True, sentence=_i18n.t(key, name=made["name"], path=made["path"], commit=made["commit"])), 200


def new_project(data):
    """`(answer, http status)` for a `preview` or a `create` of the project `name`, or an `adopt-preview` / `adopt` of the existing folder `name`.
    `create` and `adopt` need the `confirm` digest their preview returned."""
    action = str((data or {}).get("action") or "")
    if action not in ACTIONS:
        return {"ok": False, "code": "bad_action", "error": _i18n.t("panel.newproject.bad_action")}, 400
    root, known = _legacy_panel.PROJECTS_ROOT, _legacy_panel.known_projects()
    name = _newproject.normalize((data or {}).get("name"))
    if action.startswith("adopt"):
        return _adopt(action, root, known, name, data)
    shown = _newproject.plan(root, name, known)
    if shown["refused"]:
        return _refused(shown["refused"], name)
    if action == "preview":
        return {"ok": True, "plan": shown, "not_done": list(NOT_DONE), "automation": "off"}, 200
    made, why = _newproject.create(root, name, (data or {}).get("confirm"), known)
    if not made:
        return _refused(why, name)
    _legacy_panel._CACHE.pop("dash_tasks", None)
    return dict(made, ok=True, not_done=list(NOT_DONE), sentence=_i18n.t("panel.newproject.created", name=made["name"], path=made["path"], commit=made["commit"])), 200


__all__ = ["ACTIONS", "NOT_DONE", "STATUS", "new_project"]
