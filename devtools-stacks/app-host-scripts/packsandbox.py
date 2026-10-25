#!/usr/bin/env python3
"""packsandbox - a CANDIDATE toolchain pack, made from a template with a form's values, built and validated in a scratch place on the app
host and then removed (toolchain packs design 2026-10-25, step s9; the owner's rule: form -> automatic check -> the owner's "admit").
Reached through rigpacks.py, which sk-run's `pack-check` verb calls (the panel asks through serverkit's plain /pack-check route):

    rigpacks.py sandbox list                  JSON: the templates (their form fields), the installed packs with their validation record,
                                              and the candidates this host holds a record of
    rigpacks.py sandbox start <name> <form>   check the form (base64url JSON {template, values}) against the template, refuse a name or a
                                              (family, version) this host already has, then start the job detached (systemd-run)
    rigpacks.py sandbox run <name>            the job: pins, render, lint, space, build, fixtures (packrun.validate) - then clean up
    rigpacks.py sandbox status <name>         JSON: the candidate's record (state, phase, the result, the rendered files) and its log's tail
    rigpacks.py sandbox clean <name>          forget a finished candidate's record

Nothing installed is reachable from a candidate: the job's packs folder (RIG_TOOLCHAINS) holds the candidate alone, its state
(RIG_PACKS_STATE: validation record, stamps, fixture copies) is the scratch folder, no project is mounted (only fixture copies), the disk GC
is never run from here (it would read the scratch packs folder as "what is installed"), and a failure is not a notice (the panel shows it).
When the job ends, the candidate's images (`rig-<name>:*`), its cache volumes (`rigcache_<name>_*`), the base images it pulled that no
installed pack keeps, and the scratch folder are removed - unless a pack of that name has been installed meanwhile. One job at a time.
Stdlib only.
"""
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rigpacks  # noqa: E402 - the packs' owner on this host
from rigpacks import packspec  # noqa: E402

import packtemplate  # noqa: E402 - beside packspec.py (rig-ship lays rigcore/common/packtemplate.py there; a checkout: rigpacks' path)

ROOT = os.environ.get("RIG_PACKS_SANDBOX", "/var/lib/rig-packs/sandbox")
RUN_LIMIT_S = 7200                     # a job older than this is dead (its unit's RuntimeMaxSec), whatever its record says
BUSY = ("queued", "running")
LOG_TAIL = 40


def _path(name, suffix=".json"):
    return os.path.join(ROOT, name + suffix)


def read(name):
    try:
        with open(_path(name), encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def write(record):
    os.makedirs(ROOT, exist_ok=True)
    tmp = _path(record["name"], ".json.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=1, sort_keys=True)
    os.replace(tmp, _path(record["name"]))
    return record


def records():
    try:
        names = sorted(n[:-5] for n in os.listdir(ROOT) if n.endswith(".json"))
    except OSError:
        return {}
    return {name: rec for name, rec in ((n, read(n)) for n in names) if rec}


def alive(record, now=None):
    return bool(record) and record.get("state") in BUSY and (now or time.time()) - float(record.get("at") or 0) < RUN_LIMIT_S


def checked(name, form, packs=None, tpls=None):
    """(template spec, values) of a form for the candidate `name`, or ValueError saying why it is refused: an unknown template, a value the
    template does not allow, a name that is not the one the values make, a name or a (family, version) this host already runs."""
    tpls = packtemplate.templates() if tpls is None else tpls
    spec = tpls.get(str(form.get("template") or ""))
    if spec is None or spec.get("broken"):
        raise ValueError("no template %r here (%s)" % (str(form.get("template"))[:40], ", ".join(sorted(tpls)) or "none"))
    values, problems = packtemplate.check_values(spec, form.get("values"))
    if problems:
        raise ValueError("; ".join(problems))
    made = packtemplate.pack_name(spec, values)
    if made != name:
        raise ValueError("these values make the pack %s, not %s" % (made, name))
    packs = packspec.installed() if packs is None else packs
    if name in packs:
        raise ValueError("%s is already installed here" % name)
    taken = packspec.allowlist(packs).get((spec["family"], values.get("version", "")))
    if taken:
        raise ValueError("%s %s is already allowed here as %s" % (spec["family"], values.get("version"), taken))
    return spec, values


def start(name, token, spawn=None, now=None):
    """(rc, answer): the candidate's record started, or why not. `spawn(name)` starts the job (tests hand in their own)."""
    if not packspec.NAME.fullmatch(name or ""):
        return 2, {"ok": False, "error": "bad pack name"}
    try:
        spec, values = checked(name, packtemplate.decode_form(token))
    except ValueError as error:                    # packtemplate.Refused is one
        return 2, {"ok": False, "error": str(error)}
    busy = [n for n, rec in records().items() if alive(rec, now)]
    if busy:
        return 2, {"ok": False, "error": "a candidate is being checked already (%s): one at a time" % ", ".join(busy)}
    record = write({"name": name, "template": spec["name"], "family": spec["family"], "values": values, "state": "queued",
                    "phase": "queued", "at": int(now or time.time()), "ok": None, "why": ""})
    try:
        open(_path(name, ".log"), "w").close()
        (spawn or _spawn)(name)
    except (OSError, subprocess.SubprocessError) as error:
        record.update(state="done", ok=False, why="the job did not start: %s" % str(error)[:200])
        write(record)
        return 1, dict(record, error=record["why"])
    return 0, dict(record, ok=True)


def _spawn(name):
    """The job, detached from the caller (sk-run's ssh call returns at once): its own transient unit, bounded in time."""
    subprocess.run(["systemd-run", "--no-block", "--collect", "--unit", "rigpack-sandbox-%s" % name,
                    "--property", "RuntimeMaxSec=%d" % RUN_LIMIT_S, "/usr/bin/python3", os.path.join(HERE, "rigpacks.py"), "sandbox", "run", name],
                   check=True, capture_output=True, timeout=60)


def _docker(*args, timeout=600):
    try:
        return subprocess.run(["docker"] + list(args), capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as error:
        return subprocess.CompletedProcess(args, 1, "", str(error))


def cleanup(name, pinned_images=(), real_packs=None, docker=None):
    """Remove what the job left: the candidate's images and cache volumes, the base images it pulled that no installed pack keeps, the scratch
    folder. Nothing at all of the docker side when a pack of this name is installed by now (an admitted candidate shipped meanwhile)."""
    docker = docker or _docker
    shutil.rmtree(os.path.join(ROOT, name), ignore_errors=True)
    installed = packspec.installed(real_packs)
    if name in installed:
        return []
    removed = []
    for ref in docker("images", "--format", "{{.Repository}}:{{.Tag}}", "rig-%s" % name).stdout.split():
        if docker("rmi", "-f", ref).returncode == 0:
            removed.append(ref)
    for volume in docker("volume", "ls", "-q", "--filter", "name=^rigcache_%s_" % name).stdout.split():
        if docker("volume", "rm", volume).returncode == 0:
            removed.append(volume)
    keep = packspec.keep_refs(installed)
    for ref in pinned_images:
        if ref not in keep and ref.split("@", 1)[0] not in keep and docker("rmi", ref).returncode == 0:     # never -f: an image another uses stays
            removed.append(ref)
    return removed


def run(name, validate=None, docker=None, fetcher=None):
    """The job. Every phase is written into the record as it starts (the panel's progress); the end is `done` with ok, why, size and the
    rendered files, and the cleanup is done whatever happened."""
    record = read(name)
    if not record or record.get("state") != "queued":
        print("packsandbox: no queued candidate %s" % name)
        return 2
    real = packspec.packs_dir()
    scratch = os.path.join(ROOT, name)
    log = open(_path(name, ".log"), "a", buffering=1, encoding="utf-8")
    streams = sys.stdout, sys.stderr
    sys.stdout = sys.stderr = log

    def phase(word):
        record.update(state="running", phase=word, phase_at=int(time.time()))
        write(record)
        print("== %s" % word)
    pinned, saved = [], {key: os.environ.get(key) for key in ("RIG_TOOLCHAINS", "RIG_PACKS_STATE")}
    try:
        spec = packtemplate.templates(real).get(record["template"])
        if spec is None:
            raise packtemplate.Refused("the template %s is gone" % record["template"])
        phase("pins")
        pins, problems = packtemplate.resolve_pins(spec, record["values"], fetcher=fetcher)
        if problems:
            raise packtemplate.Refused("; ".join(problems))
        pinned = [p["value"] for key, p in pins.items() if "image" in spec["pins"][key]]
        phase("render")
        files = packtemplate.render_pack(spec, record["values"], pins)
        packs = os.path.join(scratch, "packs")
        packtemplate.write_pack(files, os.path.join(packs, name))
        record.update(files=files, pins={k: p["pin"] for k, p in pins.items()})
        phase("build")
        os.environ["RIG_TOOLCHAINS"], os.environ["RIG_PACKS_STATE"] = packs, os.path.join(scratch, "state")
        if validate is None:
            import packrun
            packrun.STATE = os.environ["RIG_PACKS_STATE"]
            runs = packrun.fixture_runs

            def fixtures(*args, **kwargs):           # the image is built and within budget: the fixtures are the last phase
                phase("fixtures")
                return runs(*args, **kwargs)
            packrun.fixture_runs = fixtures
            validate = packrun.validate
        ok, why = validate(name, notify_fail=False, gc=False)
        result = _validation_record(scratch, name)
        record.update(ok=bool(ok), why=why or "", size_mb=result.get("size_mb"), runs=result.get("runs") or [], tag=result.get("tag", ""),
                      md5=result.get("md5", ""))
    except Exception as error:                     # noqa: BLE001 - any failure is the candidate's result, said; the cleanup still runs
        record.update(ok=False, why=str(error)[:400])
    finally:
        for key, value in saved.items():           # the caller's own view of the packs again, before anything looks at "installed"
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        record.update(phase="cleanup")
        write(record)
        record["removed"] = cleanup(name, pinned, real, docker)
        record.update(state="done", phase="done", done_at=int(time.time()))
        write(record)
        print("== done: %s" % ("ok" if record.get("ok") else "refused: %s" % record.get("why")))
        sys.stdout, sys.stderr = streams
        log.close()
    return 0 if record.get("ok") else 1


def _validation_record(scratch, name):
    try:
        with open(os.path.join(scratch, "state", "validated", name + ".json"), encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


def tail(name, lines=LOG_TAIL):
    try:
        with open(_path(name, ".log"), encoding="utf-8", errors="replace") as handle:
            return handle.read().splitlines()[-lines:]
    except OSError:
        return []


def status(name):
    record = read(name)
    if not record:
        return 1, {"name": name, "state": "none"}
    if record.get("state") in BUSY and not alive(record):
        record.update(state="done", ok=False, why="the job stopped without a result (over %d s, or the host restarted)" % RUN_LIMIT_S)
        write(record)
    return 0, dict(record, log=tail(name))


def listing():
    """What the panel's page shows of this host: the templates (form fields), the installed packs with their validation records, and the
    candidates (without their files)."""
    import packrun
    packs = packspec.installed()
    installed = {}
    for name, pack in packs.items():
        if pack.get("broken"):
            installed[name] = {"broken": pack["broken"]}
            continue
        record = packrun.validated(pack)
        try:
            with open(packrun.record_path(name), encoding="utf-8") as handle:
                last = json.load(handle)
        except (OSError, ValueError):
            last = None
        installed[name] = {"family": pack["family"], "version": pack["version"], "runner": pack["runner"], "summary": pack["summary"],
                           "default": pack["default"], "budget_mb": pack["budget_mb"], "md5": pack["md5"], "tag": packspec.tag(pack),
                           "validated": bool(record), "size_mb": (record or last or {}).get("size_mb"),
                           "why": "" if record else (last or {}).get("why") or ("not validated for this manifest" if last else "never validated"),
                           "at": (record or last or {}).get("at")}
    tpls = {name: dict(packtemplate.describe(spec), problems=packtemplate.lint_template(spec)) for name, spec in packtemplate.templates().items()}
    cands = {name: {k: v for k, v in rec.items() if k not in ("files",)} for name, rec in records().items()}
    return {"templates": tpls, "installed": installed, "candidates": cands, "allowlist": sorted("%s %s" % k for k in packspec.allowlist(packs))}


def main(argv):
    """`sandbox <list|start|run|status|clean> ...`: one JSON answer on stdout (run writes its log)."""
    verb, rest = (argv[0] if argv else ""), argv[1:]
    name = rest[0] if rest else ""
    if verb != "list" and not packspec.NAME.fullmatch(name):
        print(json.dumps({"ok": False, "error": "sandbox list | start <name> <form> | run <name> | status <name> | clean <name>"}))
        return 2
    if verb == "run":
        return run(name)
    if verb == "list":
        rc, answer = 0, listing()
    elif verb == "start":
        rc, answer = start(name, rest[1] if len(rest) > 1 else "")
    elif verb == "status":
        rc, answer = status(name)
    elif verb == "clean":
        record = read(name)
        if alive(record):
            rc, answer = 2, {"ok": False, "error": "%s is being checked now" % name}
        else:
            for suffix in (".json", ".log"):
                try:
                    os.remove(_path(name, suffix))
                except OSError:
                    pass
            rc, answer = 0, {"ok": True, "name": name}
    else:
        rc, answer = 2, {"ok": False, "error": "unknown sandbox verb %r" % verb[:20]}
    print(json.dumps(answer, sort_keys=True))
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
