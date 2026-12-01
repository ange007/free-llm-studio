"""`rigcore.panel.projectnew` - the panel's door to a new project: `POST /api/dash/new-project` `preview` (what would be made, nothing written) and
`create` (made only for the plan the owner was shown; an optional `branch` names the initial branch of the local repository, `main` when
omitted, and the confirm digest binds the create to the branch the preview showed); and to an EXISTING folder: `adopt-preview` and `adopt`
(the same two steps, for a folder that is there already - kontrl-mobile's hand work of 2026-10-24 is this action now).

Two sources (design 2026-10-25 project sources and sync, 5; owner's answers 12.1):
* "upload": `create` makes the empty project, records it in the sync registry (`source: upload`) and the app host exposes it over SFTP when files
  access is on - the owner fills it from there;
* "from git": `clone-preview` and `clone` - the URL (no user or password in it), an optional branch, and optionally a user and a token. The
  token goes only over the TLS listener, straight to the app host's credential store (`rig-projects secret-set`, stdin); the registry gets the
  URL, the branch and the credential's NAME, and the app host clones it (`rig-projects ensure`, the one owner of a canonical tree's git), with
  its /srv/git mirror line.
* "from a storage" (v2 s9): `copy-preview` and `copy` - a storage of the Storages page and a path in it. The preview asks the app host's
  preflight (the far path's size against its free space less the reserve); `copy` makes the project as `create` does, records it with an
  rclone unit in `pull` mode, manual, and starts the first pull (a job on the app host; the files land as uncommitted changes, as an upload's).

The name rule, the refusals and the work are `rigcore.common.newproject`, the module the Telegram door shares its name rule and its promise of
a minimal folder with. This wires it to the host: the projects root, the known projects, the sentence in the language in effect. A refusal is
`{ok: False, code, error}`, the code being the page's key for its own words."""
import hashlib
import json
import re

import rigcore.common.i18n as _i18n
import rigcore.common.newproject as _newproject
import rigcore.common.agentwork as _agentwork
import rigcore.common.config as _config
import rigcore.common.settings as _settings
import rigcore.common.projectsource as _ps
from rigcore import _legacy_panel

# What the rig still needs for the project and this does not do: each is the page's word and a step somebody takes next.
NOT_DONE = ("hooks", "suite", "stack", "automation")
BAD_SOURCE, TLS, HOST, NO_STORAGE, TOO_BIG = "bad_source", "tls", "host", "no_storage", "too_big"
STATUS = {_newproject.INVALID: 400, _newproject.RESERVED_NAME: 400, _newproject.EXISTS: 409, _newproject.NO_ROOT: 503,
          _newproject.STALE: 409, _newproject.FAILED: 500, _newproject.MISSING: 404, _newproject.BAD_BRANCH: 400, BAD_SOURCE: 400, TLS: 409,
          HOST: 502, NO_STORAGE: 400, TOO_BIG: 409}
ACTIONS = ("preview", "create", "adopt-preview", "adopt", "clone-preview", "clone", "copy-preview", "copy")


def _refused(code, name, **named):
    values = dict(named, name=name)
    return {"ok": False, "code": code, "values": values, "error": _i18n.t("panel.newproject." + code, **values)}, STATUS.get(code, 400)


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


def clone_plan(root, name, known, data):
    """What `clone` would do, written nowhere: {name, path, url, branch, user, mirror, refused, digest}."""
    url, branch, user = (str((data or {}).get(k) or "").strip() for k in ("url", "branch", "user"))
    why = _newproject.refusal(root, name, known)
    if not why and (not _ps.git_url_ok(url) or not _ps.branch_ok(branch) or (user and not _ps.CRED_USER.match(user))):
        why = BAD_SOURCE
    mirror = re.sub(r"[^a-z0-9._-]+", "-", name).strip("-")
    plan = {"name": name, "path": "%s/%s" % (root, name), "url": url, "branch": branch, "user": user, "mirror": mirror, "refused": why}
    plan["digest"] = hashlib.sha1(json.dumps([name, url, branch, user], sort_keys=True).encode("utf-8")).hexdigest()[:16]
    return plan


def _clone(action, root, known, name, data, secure, host):
    shown = clone_plan(root, name, known, data)
    if shown["refused"]:
        return _refused(shown["refused"], name)
    if action == "clone-preview":
        return {"ok": True, "plan": shown}, 200
    if str((data or {}).get("confirm") or "") != shown["digest"]:
        return _refused(_newproject.STALE, name)
    token = str((data or {}).get("token") or "")
    if token and not shown["user"]:                                 # a token is stored under its user's name: without one it would go nowhere
        return _refused(BAD_SOURCE, name)
    cred = _ps.cred_name(shown["url"], shown["user"]) if token else ""
    if token and not secure:
        return _refused(TLS, name)
    if cred:
        got, _code = host.host_call(["secret-set", cred], payload={"secret": token})
        if got is None or not got.get("ok"):
            return _refused(HOST, name, why="; ".join((got or {}).get("problems") or []) or "-")
    source = {"kind": "git", "url": shown["url"], "branch": shown["branch"]}
    if cred:
        source["cred"] = cred
    got, code = host.record_project(name, source, shown["mirror"])
    if got is None or not got.get("ok"):
        host.drop_project(name)
        lines = (got or {}).get("problems") or [code or "-"]
        return _refused(HOST, name, why="; ".join(lines)[:400])
    _legacy_panel._CACHE.pop("dash_tasks", None)
    return {"ok": True, "name": name, "path": shown["path"], "lines": got.get("lines") or [],
            "sentence": _i18n.t("panel.newproject.cloned", name=name, url=shown["url"])}, 200


def copy_plan(root, name, known, data, host):
    """What `copy` would do (v2 s9, "from a storage"), written nowhere: the new project's plan, the storage and path, and the app host's
    preflight (the far path's size against its free space less the reserve). {name, path, spec, bytes, count, free, refused, why, digest}."""
    remote, path = str((data or {}).get("remote") or "").strip(), str((data or {}).get("path") or "").strip().rstrip("/")
    made = _newproject.plan(root, name, known)
    plan = {"name": name, "path": made["path"], "spec": "%s:%s" % (remote, path), "refused": made["refused"], "why": ""}
    if not plan["refused"] and (not _ps.REMOTE_NAME.match(remote) or not _ps.FAR_PATH.match(path) or ".." in path.split("/")):
        plan["refused"] = NO_STORAGE
    if not plan["refused"]:
        got, code = host.host_call(["preflight"], payload={"spec": plan["spec"]})
        plan.update({k: (got or {}).get(k) for k in ("bytes", "count", "free", "reserve")})
        if got is None or ((got.get("problems") or []) and got.get("bytes") is None):
            plan.update(refused=HOST, why="; ".join((got or {}).get("problems") or [code or "-"])[:300])
        elif not got.get("ok"):
            plan.update(refused=TOO_BIG, why="; ".join(got.get("problems") or [])[:300])
    plan["digest"] = hashlib.sha1(json.dumps([made["digest"], plan["spec"]]).encode("utf-8")).hexdigest()[:16]
    plan["create_digest"] = made["digest"]
    return plan


def _copy(action, root, known, name, data, host):
    shown = copy_plan(root, name, known, data, host)
    if shown["refused"]:
        return _refused(shown["refused"], name, why=shown["why"])
    if action == "copy-preview":
        return {"ok": True, "plan": {k: v for k, v in shown.items() if k != "create_digest"}}, 200
    if str((data or {}).get("confirm") or "") != shown["digest"]:
        return _refused(_newproject.STALE, name)
    made, why = _newproject.create(root, name, shown["create_digest"], known)
    if not made:
        return _refused(why, name)
    _legacy_panel._CACHE.pop("dash_tasks", None)
    remote, path = shown["spec"].split(":", 1)
    got, code = host.record_storage_project(made["name"], remote, path)
    if got is None or not got.get("ok"):
        return _refused(HOST, name, why="; ".join((got or {}).get("problems") or [code or "-"])[:400])
    return {"ok": True, "name": made["name"], "path": made["path"], "sentence": _i18n.t("panel.newproject.copying", name=made["name"], spec=shown["spec"])}, 200


def new_project(data, secure=False, host=None):
    """`(answer, http status)` for a `preview` or a `create` of the project `name`, an `adopt-preview` / `adopt` of the existing folder `name`,
    or a `clone-preview` / `clone` from a git URL. `create`, `adopt` and `clone` need the `confirm` digest their preview returned. For the local
    (`preview` / `create`) source, `data` may name `branch`, the initial branch of the repository (`main` when omitted; a name git may not start
    with is refused `bad_branch`). `secure`: the request came over the TLS listener (a token is accepted only then). `host`: the app host's door
    (`rigcore.panel.projsync`)."""
    action = str((data or {}).get("action") or "")
    if action not in ACTIONS:
        return {"ok": False, "code": "bad_action", "error": _i18n.t("panel.newproject.bad_action")}, 400
    if host is None:
        import rigcore.panel.projsync as host                      # noqa: PLC0415 - the panel's door to the app host
    root, known = _legacy_panel.PROJECTS_ROOT, _legacy_panel.known_projects()
    name = _newproject.normalize((data or {}).get("name"))
    if data.get("temporary") is True and not _agentwork.PROJECT.fullmatch(name):
        return {"ok": False, "error": "temporary projects must use agent-* names"}, 400
    if action.startswith("adopt"):
        return _adopt(action, root, known, name, data)
    if action.startswith("clone"):
        return _clone(action, root, known, name, data, secure, host)
    if action.startswith("copy"):
        return _copy(action, root, known, name, data, host)
    branch = (data or {}).get("branch")
    shown = _newproject.plan(root, name, known, branch, store=True)
    if shown["refused"]:
        return _refused(shown["refused"], name)
    if action == "preview":
        return {"ok": True, "plan": shown, "not_done": list(NOT_DONE), "automation": "off"}, 200
    made, why = _newproject.create(root, name, (data or {}).get("confirm"), known, branch, store=True)
    if not made:
        return _refused(why, name)
    _legacy_panel._CACHE.pop("dash_tasks", None)
    if data.get("temporary") is True:
        import os
        _agentwork.register(_config.rig_setting("AGENT_WORK_DIR", os.path.join(_legacy_panel.SNAP_DIR, "agent-work")), name, made["path"])
        made.update(temporary=True, cleanup_minutes=_settings.get("rooms.agent_project_cleanup_minutes"))
    else:
        host.record_project(made["name"], {"kind": "upload"})        # temporary work has no external sync registration to remove
    return dict(made, ok=True, not_done=list(NOT_DONE), sentence=_i18n.t("panel.newproject.created", name=made["name"], path=made["path"], commit=made["commit"])), 200


__all__ = ["ACTIONS", "NOT_DONE", "STATUS", "clone_plan", "new_project"]
