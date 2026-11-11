"""`rigcore.panel.packforms` - the panel's toolchain packs (toolchain packs design 2026-10-25, step s9; the owner's rule of 2026-10-25:
"form -> automatic check -> the owner's admit").

* `GET /api/packs` (`packs_answer`): every pack the app host runs or the rig repository holds, with its validation state, image size and the
  projects that use it; the templates a new pack is made from (their form fields, read from the app host: the templates that will build it).
* `POST /api/packs` `check`: a form (template + its values) checked against the template with the ONE renderer (rigcore.common.packtemplate),
  then handed to the app host, which renders, builds and validates the candidate in a sandbox (`sk-run pack-check`, packsandbox.py) and
  removes it after. Nothing a person types reaches a shell: the values are the template's own choices and patterns, and the app host checks
  them again with the same file.
* the owner's card (inbox kind `pack`, group decide): a candidate that came back green, with the generated files as a diff, the image size
  and every fixture run. `admit` commits the pack folder into the rig repository through the rig's commit path (`split.commit_files`: a
  commit built with a scratch index, the checkout advanced by fast-forward) - the operator ships it like any other change, and rig-ship's own
  validation then allows it on the app host. Nothing is installed on a host from here. `discard` forgets a candidate.

The candidates' records live in the panel's state folder (`packforms/<name>.json`); `pack_poll_loop` follows a check that runs while no page looks.
"""
import difflib
import json
import os
import shutil
import tempfile
import threading
import time
import tomllib
import urllib.parse
import urllib.request

import rigcore.actions.parsers as _parsers
import rigcore.actions.result as _result
import rigcore.common.config as _config
import rigcore.common.filestore as _fs
import rigcore.common.i18n as _i18n
import rigcore.common.packspec as _packspec
import rigcore.common.projectkind as _projectkind
import rigcore.common.packtemplate as _packtemplate
import rigcore.panel.inbox as _inbox
from rigcore import _legacy_panel
from rigcore import split as _split

PACKS_REL = "devtools-stacks/app-host-scripts/toolchains"
AUTHOR = ("owner", "owner@panel")
LIST_TTL, PROJECTS_TTL, POLL_S = 60, 300, 20
HOST_TIMEOUT = 200
DIFF_LIMIT = 60000
CHECKING, READY, FAILED, ADMITTED = "checking", "ready", "failed", "admitted"
STATUS = {"host": 502, "no_template": 404, "template_broken": 409, "values": 400, "taken": 409, "in_repo": 409, "busy": 409, "refused": 409,
          "no_candidate": 404, "not_ready": 409, "lint": 422, "commit": 409, "bad_action": 400}
_CACHE = {}
_LOCK = threading.Lock()


def _pack_say(code, **named):
    """`(refusal body, http status)`: `code` is the page's key for its words, `error` the same sentence in the language in effect."""
    return {"ok": False, "code": code, "values": {k: str(v) for k, v in named.items()},
            "error": _i18n.t("panel.packs." + code, **named)}, STATUS.get(code, 400)


# ---- where things are ----------------------------------------------------------------------------------------------------------------
def rig_repo_root():
    """The rig's own repository on this host (the projects root's KIT_DIR): where an admitted pack is committed."""
    return os.path.join(_legacy_panel.PROJECTS_ROOT, _config.kit_dir())


def rig_repo_packs():
    return os.path.join(rig_repo_root(), *PACKS_REL.split("/"))


def pack_store():
    return os.path.join(_legacy_panel.STATE_DIR, "packforms")


def pack_candidates():
    """{name: record} of every candidate this panel started."""
    out = {}
    for name in _fs.names(pack_store(), ".json"):
        record = _fs.read_json(os.path.join(pack_store(), name), None, dict)
        if record and _packspec.NAME.fullmatch(str(record.get("name") or "")):
            out[record["name"]] = record
    return out


def _pack_save(record):
    os.makedirs(pack_store(), exist_ok=True)
    _fs.write_json(os.path.join(pack_store(), record["name"] + ".json"), record, ensure_ascii=False, indent=1)
    return record


def _pack_drop(name):
    try:
        os.remove(os.path.join(pack_store(), name + ".json"))
    except OSError:
        pass


# ---- the app host ----------------------------------------------------------------------------------------------------------------
def pack_host(action, name="", token="", timeout=HOST_TIMEOUT):
    """(answer, "") of `sk-run pack-check <action> [name] [form]` through serverkit's plain /pack-check route, or (None, why)."""
    base = _legacy_panel.SERVERKIT_MCP.rstrip("/")
    base = base[:-4] if base.endswith("/mcp") else base
    body = urllib.parse.urlencode({k: v for k, v in (("action", action), ("name", name), ("form", token)) if v}).encode("ascii")
    try:
        with urllib.request.urlopen(urllib.request.Request(base + "/pack-check", data=body, method="POST"), timeout=timeout) as answer:
            got = json.loads(answer.read().decode("utf-8", "replace"))
    except Exception as error:                                   # noqa: BLE001 - a host that does not answer is said, never raised
        return None, "the app host did not answer: %s" % str(error)[:160]
    output = str(got.get("output") or "")
    if got.get("error"):
        return None, str(got["error"])[:300]
    refusal = _result.denied_lines(output)                           # sk-run refused before it ran (its own marker, one owner)
    if refusal:
        return None, refusal[0][len(_result.DENIED):].strip()[:300]
    try:
        return json.loads(output[output.index("{"):]), ""
    except ValueError:
        return None, "the app host answered no JSON: %s" % output[-200:]


def pack_listing(fresh=False):
    """(the app host's `pack-check list`, why not): its templates, installed packs and their validation records. Kept a minute."""
    with _LOCK:
        hit = _CACHE.get("list")
        if hit and not fresh and time.time() - hit[0] < LIST_TTL:
            return hit[1], hit[2]
    got, why = pack_host("list", timeout=60)
    with _LOCK:
        _CACHE["list"] = (time.time(), got, why)
    return got, why


def _pack_spec(desc):
    """A template as `packtemplate.check_values` and `pack_name` read it, from the app host's description of it."""
    return {"name": desc["name"], "family": desc.get("family", ""), "name_pattern": desc.get("name_pattern", ""), "pins": {},
            "fields": {f["key"]: {"kind": f["kind"], "pattern": f.get("pattern", ""), "default": f.get("default"),
                                  "choices": list(f.get("choices") or []), "options": {}} for f in desc.get("fields") or []}}


# ---- what the page shows ---------------------------------------------------------------------------------------------------------
def _pack_project_dirs(root):
    out = []
    for parent, prefix in [(root, "")] + [(os.path.join(root, tree.rstrip("/")), tree) for tree in _projectkind.LIBRARY_ROOTS]:
        for name in _fs.names(parent, ""):
            path = os.path.join(parent, name)
            if os.path.isdir(os.path.join(path, ".git")) and name != _config.kit_dir() and not name.startswith("."):
                out.append((prefix + name, path))
    return out


def pack_projects(packs=None):
    """{pack: [project]}: what each project resolves to (its `.freellm/toolchain`, else the default packs its files detect), by the same
    reader the gate uses (packspec.resolve_project). Kept five minutes."""
    with _LOCK:
        hit = _CACHE.get("using")
        if hit and time.time() - hit[0] < PROJECTS_TTL:
            return hit[1]
    out = {}
    for project, path in _pack_project_dirs(_legacy_panel.PROJECTS_ROOT):
        try:
            resolved, _refused = _packspec.resolve_project(path, packs=packs)
        except ValueError:
            continue
        for name, _dir in resolved:
            out.setdefault(name, []).append(project)
    with _LOCK:
        _CACHE["using"] = (time.time(), out)
    return out


def _pack_public(record):
    return {k: v for k, v in record.items() if k not in ("files",)}


def packs_answer():
    """`GET /api/packs`: `{packs, templates, candidates, host_error}`. A pack is `installed` (the app host runs it; `validated`, `size_mb`,
    `why` are its record there) or `in_repo` (committed, not shipped yet). Candidates that are being checked are followed here too."""
    for name, record in pack_candidates().items():
        if record.get("state") == CHECKING:
            pack_refresh(name)
    got, why = pack_listing()
    got = got or {}
    repo = _packspec.installed(rig_repo_packs())
    host_packs = got.get("installed") or {}
    using = pack_projects()
    rows = []
    for name in sorted(set(repo) | set(host_packs)):
        here, pack = host_packs.get(name) or {}, repo.get(name) or {}
        rows.append({"name": name, "family": here.get("family") or pack.get("family", ""), "version": here.get("version") or pack.get("version", ""),
                     "runner": here.get("runner", pack.get("runner", "")), "summary": here.get("summary") or pack.get("summary", ""),
                     "default": bool(here.get("default", pack.get("default"))), "budget_mb": here.get("budget_mb") or pack.get("budget_mb"),
                     "where": "installed" if name in host_packs else "in_repo", "validated": here.get("validated"),
                     "size_mb": here.get("size_mb"), "why": here.get("why", ""), "at": here.get("at"), "projects": sorted(using.get(name, []))})
    templates = sorted((dict(desc, name=name) for name, desc in (got.get("templates") or {}).items()), key=lambda d: d["name"])
    cands = sorted((_pack_public(r) for r in pack_candidates().values()), key=lambda r: -float(r.get("at") or 0))
    return {"ok": True, "packs": rows, "templates": templates, "candidates": cands, "host_error": why}


# ---- the form, and following its check ----------------------------------------------------------------------------------------------
def pack_check(data, by=""):
    """`POST /api/packs` action=check: `(body, status)`. The form is checked here against the template the app host has (the same file
    checks it there again), the name it makes must be free, then the app host starts the sandbox."""
    got, why = pack_listing(fresh=True)
    if not got:
        return _pack_say("host", why=why)
    template = str(data.get("template") or "")
    desc = (got.get("templates") or {}).get(template)
    if not desc:
        return _pack_say("no_template", template=template[:40])
    if desc.get("problems"):
        return _pack_say("template_broken", template=template, why="; ".join(desc["problems"])[:300])
    spec = _pack_spec(dict(desc, name=template))
    raw = data.get("values") if isinstance(data.get("values"), dict) else {}
    values, problems = _packtemplate.check_values(spec, raw)
    if problems:
        return _pack_say("values", why="; ".join(problems)[:300])
    try:
        name = _packtemplate.pack_name(spec, values)
    except _packtemplate.Refused as error:
        return _pack_say("values", why=str(error))
    allowed = set(got.get("allowlist") or [])
    if name in (got.get("installed") or {}) or "%s %s" % (spec["family"], values.get("version")) in allowed:
        return _pack_say("taken", name=name, family=spec["family"], version=values.get("version", ""))
    if os.path.exists(os.path.join(rig_repo_packs(), name)):
        return _pack_say("in_repo", name=name)
    old = pack_candidates().get(name)
    if old and old.get("state") == CHECKING:
        return _pack_say("busy", name=name)
    started, why = pack_host("start", name, _packtemplate.encode_form(template, values))
    if not started or not started.get("ok"):
        return _pack_say("refused", why=(why or (started or {}).get("error") or "?")[:300])
    record = _pack_save({"name": name, "template": template, "family": spec["family"], "values": values, "by": str(by or "")[:80],
                    "at": int(time.time()), "state": CHECKING, "phase": started.get("phase", "queued")})
    return {"ok": True, "name": name, "state": CHECKING, "candidate": _pack_public(record)}, 200


def pack_refresh(name):
    """Follow one candidate's check on the app host. When it is done, keep its result (ok, why, size, runs, the rendered files) here and let
    the app host forget it. Returns the record."""
    record = pack_candidates().get(name)
    if not record or record.get("state") != CHECKING:
        return record
    got, why = pack_host("status", name, timeout=60)
    if not got:
        return dict(record, host_error=why)
    if got.get("state") == "none":
        record.update(state=FAILED, ok=False, why="the app host has no record of this check (it was cleaned or the host was reinstalled)")
        return _pack_save(record)
    record.update(phase=got.get("phase", ""), log=list(got.get("log") or [])[-12:])
    if got.get("state") != "done":
        return _pack_save(record)
    record.update(state=READY if got.get("ok") else FAILED, ok=bool(got.get("ok")), why=str(got.get("why") or ""),
                  size_mb=got.get("size_mb"), runs=list(got.get("runs") or []), files=dict(got.get("files") or {}),
                  pins=dict(got.get("pins") or {}), tag=got.get("tag", ""), done_at=int(got.get("done_at") or time.time()))
    _pack_save(record)
    pack_host("clean", name, timeout=60)
    return record


def pack_poll_once():
    for name, record in pack_candidates().items():
        if record.get("state") == CHECKING:
            try:
                pack_refresh(name)
            except Exception as error:                           # noqa: BLE001 - one candidate never stops the others
                _legacy_panel.note_action("pack check NOT followed", name, str(error)[:160])


def pack_poll_loop():
    """review-server's thread: a check that runs while no page looks still reaches the owner's card."""
    while True:
        time.sleep(POLL_S)
        pack_poll_once()


# ---- the owner's card, admit, discard --------------------------------------------------------------------------------------------
def _pack_budget(files):
    try:
        return tomllib.loads(files.get("pack.toml", "")).get("pack", {}).get("budget_mb")
    except tomllib.TOMLDecodeError:
        return None


def pack_diff(name, files):
    """The commit an admit makes, as a diff: every file new under toolchains/<name>/. Cut at DIFF_LIMIT characters."""
    out = []
    for rel, text in sorted(files.items()):
        out += difflib.unified_diff([], text.splitlines(True), "/dev/null", "b/%s/%s/%s" % (PACKS_REL, name, rel))
        if not text.endswith("\n"):
            out.append("\n")
    text = "".join(out)
    return text if len(text) <= DIFF_LIMIT else text[:DIFF_LIMIT] + "\n... (%d more characters)\n" % (len(text) - DIFF_LIMIT)


def pack_inbox_cards(now=None):
    """The inbox cards of candidates that came back green and are not in the repository yet: kind `pack`, group decide."""
    now = time.time() if now is None else now
    out = []
    for name, record in sorted(pack_candidates().items()):
        if record.get("state") != READY or os.path.exists(os.path.join(rig_repo_packs(), name)):
            continue
        files = record.get("files") or {}
        card = {"id": "pack:%s" % name, "kind": "pack", "group": "decide", "state": "needs", "project": _config.kit_dir(), "task": name,
                "room": "", "room_status": "", "why": "", "blocked_on": "", "task_open": False, "working": False, "writing": False,
                "merge_missing": "", "href": "/toolchains#pack-%s" % name,
                "waiting_min": max(0, int((now - float(record.get("done_at") or record.get("at") or now)) / 60)),
                "reason": {"code": "pack_ready", "vars": {"name": name, "template": record.get("template", ""),
                                                          "version": str((record.get("values") or {}).get("version", "")),
                                                          "size": record.get("size_mb"), "budget": _pack_budget(files)}},
                "pack": {"name": name, "template": record.get("template", ""), "values": record.get("values") or {},
                         "size_mb": record.get("size_mb"), "budget_mb": _pack_budget(files), "runs": record.get("runs") or [],
                         "pins": record.get("pins") or {}, "files": len(files), "diff": pack_diff(name, files), "by": record.get("by", "")}}
        card["actions"] = _inbox.actions_of_card("pack", card)
        out.append(card)
    return out


def _pack_lint(name, files):
    """The rendered pack's lint with the rig side's parser registry (the app host's had none): [problem]."""
    work = tempfile.mkdtemp(prefix="packform-")
    try:
        target = _packtemplate.write_pack(files, os.path.join(work, name))
        return _packspec.lint(_packspec.read_pack(target), _parsers.names())
    finally:
        shutil.rmtree(work, ignore_errors=True)


def pack_admit(name, by=""):
    """`POST /api/packs` action=admit: commit the candidate's folder into the rig repository (one commit, the rig's commit path). The pack
    is installed by the next ship, never from here."""
    record = pack_candidates().get(name)
    if not record:
        return _pack_say("no_candidate", name=name)
    files = record.get("files") or {}
    if record.get("state") != READY or not record.get("ok") or not files:
        return _pack_say("not_ready", name=name, state=record.get("state", ""))
    if os.path.exists(os.path.join(rig_repo_packs(), name)):
        return _pack_say("in_repo", name=name)
    problems = _pack_lint(name, files)
    if problems:
        return _pack_say("lint", why="; ".join(problems)[:300])
    rel = {"%s/%s/%s" % (PACKS_REL, name, path): text for path, text in files.items()}
    message = "toolchains: %s from the %s template, admitted in the panel" % (name, record.get("template", ""))
    sha, why = _split.commit_files(rig_repo_root(), _legacy_panel.PROJECTS_ROOT, "pack-%s" % name, rel, message, author=AUTHOR)
    if not sha:
        return _pack_say("commit", why=why[:200])
    record.update(state=ADMITTED, commit=sha, admitted_by=str(by or "")[:80], admitted_at=int(time.time()))
    _pack_save(record)
    _legacy_panel.note_action("pack admitted", name, "commit %s (%d files)" % (sha[:12], len(files)))
    return {"ok": True, "name": name, "commit": sha[:12], "path": "%s/%s" % (PACKS_REL, name)}, 200


def pack_discard(name, by=""):
    """`POST /api/packs` action=discard: forget a candidate that is not being checked (the app host forgets it too)."""
    record = pack_candidates().get(name)
    if not record:
        return _pack_say("no_candidate", name=name)
    if record.get("state") == CHECKING:
        return _pack_say("busy", name=name)
    _pack_drop(name)
    pack_host("clean", name, timeout=60)
    _legacy_panel.note_action("pack discarded", name, "by %s, it was %s" % (str(by or "-")[:40], record.get("state")))
    return {"ok": True, "name": name}, 200


def packs_post(data, by=""):
    """`POST /api/packs`: action check | refresh | admit | discard."""
    action, name = str(data.get("action") or ""), str(data.get("name") or "")
    if action == "check":
        return pack_check(data, by)
    if action not in ("refresh", "admit", "discard") or not _packspec.NAME.fullmatch(name):
        return _pack_say("bad_action")
    if action == "refresh":
        record = pack_refresh(name)
        return ({"ok": True, "candidate": _pack_public(record)}, 200) if record else _pack_say("no_candidate", name=name)
    return pack_admit(name, by) if action == "admit" else pack_discard(name, by)


__all__ = ["pack_admit", "pack_candidates", "pack_check", "pack_diff", "pack_discard", "pack_host", "pack_inbox_cards", "pack_listing",
           "pack_poll_loop", "pack_poll_once", "pack_projects", "pack_refresh", "packs_answer", "packs_post", "rig_repo_packs", "rig_repo_root"]
