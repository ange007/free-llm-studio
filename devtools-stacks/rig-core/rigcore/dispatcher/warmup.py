"""`rigcore.dispatcher.warmup` - the dispatcher's side of resources on demand (`common.ondemand`, owner 2026-11-25).

The rig is the ONE source of what is needed: the app host cannot see the tasks or the canvas. Every live pass, once the pool is judged,
`report_pass` takes the ACTIVE tasks - the eligible ones and the rooms holding a project - and

  1. PUBLISHES what they need in `.worktrees/.needed` (the trees root both hosts see, written whole, the way sk-worktree-rooms publishes
     `.live-rooms`): `asof`, `grace_days` (`packs.idle_evict_days`) and one line per pack this release knows, `toolchain <pack> last=<epoch>
     by=<who>` - `last` is now for a pack an active task needs or `packs.pinned` names (node22 and php83 by default: nearly every task needs
     them, their own layers are small, and five stacks name `rig-php-demo:8.3`), else the last pass that needed it (first seen, for one never
     needed: no pack is evicted the day this ships). rig-apphost-gc on the app host evicts by it, and by nothing else; a missing or stale file
     evicts nothing there.
  2. PREWARMS: `sk-run warm toolchain <pack,...|->` (over the serverkit key, as project-shapes and room-preview-gc reach the host) for the packs
     the active tasks need. The host space-checks a missing one first (a refusal comes back at once as `failed` with the reason), queues it for
     its warm job (one at a time, each build under the host's exclusive heavy lock) and answers each pack's state.

`warm_hold` then holds the start of a task whose project needs a pack that is not ready - beside the dispatcher's other pre-dispatch holds in
`eligibility.check_on_base` (the capability-gap hold among them): "waiting for toolchain <pack>: being prepared since ..." (hold code
`resource_warming`), and when the warm-up failed (a build error, the disk floor) or ran past `packs.warm_timeout_min`, "...: not ready - <why>"
(`resource_failed`), told to the owner once a day per pack (the notices the inbox reads). The next pass that reads `ready` lets it start.

What holds: a toolchain a library or a standalone project runs on. An application's suites run in its own compose stack, so its packs are
published and prewarmed (its lint and validate use them) but never hold its start. The next kind (an application's `stack`) would be a
resolver in RESOLVERS and a flag in HOLDS; nothing is built for it yet.

Every pass publishes `.needed`, an `off` or a dry one too (the app host's eviction reads it, and it must not age while rooms run); a dry run
prewarms nothing and holds nothing (it must not start a build). An app host that does not answer holds nothing this pass - and its holds' start
times are kept, so the escalation clock does not restart: a room meets the missing image in its own call, which queues the warm-up and tells
it to wait (app-host packdemand.cold_answer).
"""
import os
import subprocess
import sys
import time

import rigcore.common.filestore as _fs
import rigcore.common.ondemand as _ondemand
import rigcore.common.packspec as _packspec
import rigcore.common.projectkind as _projectkind
import rigcore.common.settings as _settings
import rigcore.dispatcher.explain as _explain
import rigcore.dispatcher.knobs as _knobs

SK_ENV = os.environ.get("SK_ENV_FILE", "/opt/stacks/serverkit-mcp/.env")
SK_KEY = os.environ.get("SK_KEY_FILE", "/opt/stacks/serverkit-mcp/id_sk")
NEED_TIMEOUT_S = 60                 # the bound of one prewarm's ssh call (sk-run's own `warm` stops at 60 s); decides no work
WAIT_KEY = "warm_wait"              # state: {"<kind>/<name>": epoch this pass first held a start on it}
NEEDED_AT = "needed_at"             # state: {"<kind>/<name>": epoch an active task last needed it (or first seen)}
_PASS = {"said": {}}


def needed_file():
    """`.needed` in the trees root (sk-worktree-rooms' `.live-rooms` beside it); RIG_NEEDED_FILE wins (the tests point it away)."""
    return os.environ.get("RIG_NEEDED_FILE") or os.path.join(os.environ.get("SK_TREES") or os.path.join(_knobs.PROJECTS_ROOT, ".worktrees"), ".needed")


def toolchain_names(project):
    """The packs a project resolves to (its `.freellm/toolchain` or its files: packspec, the one reader both hosts share)."""
    resolved, _refused = _packspec.resolve_project(os.path.join(_knobs.PROJECTS_ROOT, project))
    return [name for name, _folder in resolved]


def toolchain_holds(project):
    """True when a missing toolchain holds the project's start: a library or a standalone project runs its suites on its packs; an application
    runs them in its own compose stack."""
    return _projectkind.kind_of_project(project) != _projectkind.APPLICATION


RESOLVERS = {_ondemand.TOOLCHAIN: toolchain_names}
HOLDS = {_ondemand.TOOLCHAIN: toolchain_holds}


def pinned_packs():
    """`packs.pinned`: the packs always published as needed (comma or space separated)."""
    return sorted({w for w in str(_settings.get("packs.pinned") or "").replace(",", " ").split() if _packspec.NAME.fullmatch(w)})


def needed_text(needs, state, now, known=None):
    """The `.needed` file of this pass (and `state[NEEDED_AT]` brought up to date): every pack this release knows, with the last time an
    active task needed it - now when one does or the pack is pinned, else the last pass that did, else the first pass that saw it."""
    known = sorted(_packspec.installed()) if known is None else known
    seen = state.setdefault(NEEDED_AT, {})
    wanted = needs.get(_ondemand.TOOLCHAIN) or {}
    pinned = set(pinned_packs())
    lines = ["asof=%d" % now, "grace_days=%d" % int(_settings.get("packs.idle_evict_days") or 3)]
    for name in known:
        key = "%s/%s" % (_ondemand.TOOLCHAIN, name)
        if name in wanted or name in pinned:
            seen[key] = int(now)
        seen.setdefault(key, int(now))
        who = (wanted.get(name) or ["pinned" if name in pinned else "-"])[0]
        lines.append("%s %s last=%d by=%s" % (_ondemand.TOOLCHAIN, name, seen[key], "".join(who.split()) or "-"))
    return "\n".join(lines) + "\n"


def _app_host():
    """SK_SSH_HOST from the environment or the serverkit stack's `.env` (the host's one env-file reader). Never printed."""
    if os.environ.get("SK_SSH_HOST"):
        return os.environ["SK_SSH_HOST"].strip()
    try:
        if "/usr/local/lib" not in sys.path:
            sys.path.append("/usr/local/lib")
        import envfile                                                   # the host library (core/lib/envfile.py), as room-preview-gc reads it
        return envfile.get(SK_ENV, "SK_SSH_HOST").strip()
    except Exception:                                                    # noqa: BLE001 - no file, no library: no host
        return ""


def ask_app_host(command, timeout=NEED_TIMEOUT_S):
    """(ok, output) of one sk-run call over the serverkit key; not ok: no host or key, no answer, or no `---EXIT:0---`."""
    host = _app_host()
    if not host or not os.path.isfile(SK_KEY):
        return False, "no SK_SSH_HOST or no serverkit key"
    try:
        done = subprocess.run(["ssh", "-i", SK_KEY, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=8",
                               "root@" + host, command], capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
    except (subprocess.TimeoutExpired, OSError) as error:
        return False, str(error)[:160]
    out = (done.stdout or "") + (done.stderr or "")
    return "---EXIT:0---" in out, out


def publish(needs, state, now, known=None):
    """Write `.needed` (read-only on the rig: it only reads the tasks and the settings). Every pass publishes - an `off` or a dry one too: a
    file left to age would be the app host's last word for up to six hours while rooms still run."""
    try:
        _fs.atomic_write(needed_file(), needed_text(needs, state, now, known))
    except OSError as error:
        _explain.say_line("on demand: %s not written (%s) - the app host evicts nothing while it is stale" % (needed_file(), error))


def publish_idle(state, now=None, known=None):
    """The pass of a switch that is off: no task was read, so nothing is newly needed - `.needed` is brought up to date from what the state
    remembers (a pack's last need stays as it was; the pinned ones are current), so it does not age while the rig is off."""
    publish({}, state, int(time.time() if now is None else now), known)


def report_pass(active, state, live, ask=None, now=None, known=None):
    """Publish what `active` ([(project, task)]) needs and prewarm it; keep the app host's answer for this pass's holds. Returns
    {kind: {name: [who]}}. `live` False (a dry run): `.needed` is published all the same, but nothing is sent (a dry run must not start a
    build) and nothing will hold."""
    _PASS.update(said={})
    now = int(time.time() if now is None else now)
    needs = _ondemand.needed_resources(active, RESOLVERS)
    publish(needs, state, now, known)
    if not live:
        return needs
    answered = set()
    for kind in _ondemand.KINDS:
        names = sorted((needs.get(kind) or {}))
        ok, out = (ask or ask_app_host)("warm %s %s" % (kind, ",".join(names) or "-"))
        if not ok:
            _explain.say_line("on demand: the app host did not answer the %s prewarm (%s) - nothing is held for it this pass"
                              % (kind, " ".join(str(out).split())[:160]))
            continue
        answered.add(kind)
        _PASS["said"].update(_ondemand.parse_need_answer(out))
        waiting = ["%s %s" % (name, said["state"]) for (k, name), said in sorted(_PASS["said"].items()) if k == kind and said["state"] != _ondemand.READY]
        _explain.say_line("on demand: %s needed by the active tasks: %s%s" % (kind, ", ".join(names) or "none",
                                                                             " (not ready: %s)" % ", ".join(waiting) if waiting else ""))
    holding = {"%s/%s" % key for key, said in _PASS["said"].items() if said["state"] != _ondemand.READY}
    waits = state.setdefault(WAIT_KEY, {})
    for key in [k for k in waits if k.split("/", 1)[0] in answered and k not in holding]:
        waits.pop(key, None)                    # the host answered and it is ready again, or no longer needed: the next wait gets its own clock;
        #                                         a host that did not answer says nothing about it - its holds and their start times stay
    return needs


def warm_hold(project, task, state, live, now=None):
    """The sentence that holds this start while a resource its project needs is not ready (`common.ondemand.resource_hold`), "" when none does.
    The first sentence wins; a failure is told to the owner once a day per resource."""
    if not live or not _PASS["said"]:
        return ""
    now = time.time() if now is None else now
    timeout_s = int(_settings.get("packs.warm_timeout_min") or 45) * 60
    waits = state.setdefault(WAIT_KEY, {})
    for kind, resolve in RESOLVERS.items():
        if not HOLDS[kind](project):
            continue
        try:
            names = resolve(project)
        except Exception:                                                # noqa: BLE001 - a project that cannot be read holds nothing
            names = []
        for name in names:
            said = _PASS["said"].get((kind, name))
            key = "%s/%s" % (kind, name)
            if said and said["state"] != _ondemand.READY:
                waits.setdefault(key, now)
            sentence, failed = _ondemand.resource_hold(kind, name, said, now - float(waits.get(key, now)), timeout_s)
            if not sentence:
                continue
            if failed:
                _explain.tell("rig-autodispatch: %s/%s is %s" % (project, task, sentence), kind="warm-%s-%s" % (kind, name), state=state,
                              every_h=24, category="holds", task=task)
            return sentence
    return ""


__all__ = ["HOLDS", "NEEDED_AT", "NEED_TIMEOUT_S", "RESOLVERS", "SK_ENV", "SK_KEY", "WAIT_KEY", "ask_app_host", "needed_file", "needed_text",
           "pinned_packs", "publish", "publish_idle", "report_pass", "toolchain_holds", "toolchain_names", "warm_hold"]
