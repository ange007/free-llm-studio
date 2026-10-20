#!/usr/bin/env python3
"""provider_map: one reader of the provider registry for the gateway's gates, planner and tools (LXC 104).

rig-model-2026-10-04-provider-map-s01 / s02 / s03 (docs/research/2026-10-04-provider-specific-code-audit.md): the prefix, host
and basket tables copied into 14 places, and the `ollama` literals, become `provider_map.py`, which derives them from
`providers-registry.json` (prefix, route_prefix, hosts, allowance, env, access, adapter). Installs 23 files on the gateway:

  1. the NEW modules, first:  /etc/litellm/provider_map.py (one copy: the gateway's callbacks and every tool find it there)
                              and /etc/litellm/providers-registry.json (new optional keys; the same file the repo carries)
  2. then, last, the callers that switch to it: quota_gate, last_chance, latency_plan, local_window (/etc/litellm),
     budget_gate, prune_guard, tool_probe (/usr/local/lib/free-llm) and 14 tools in /usr/local/bin (model-plan among them).

The 'from' md5 of every file is the live file's, measured on LXC 104 on 2026-10-04, and equals origin/main at BASE - except the
registry: the live one lacks the `"discover": "copilot"` line origin/main has had since 2c7ad22, so both of its md5s are accepted
(installing it brings that line live, as it was meant to). A file that is at neither its 'from' nor its 'to' md5 stops the
install with nothing written. Nothing is restarted here: the steps are printed at the end.

Writes only with `--apply`, under the planner's /run/model-plan.lock (a model-plan run ends with a gateway reload, and a reload
between two writes would start a half-installed gateway). Idempotent: a second run prints "already installed" and writes
nothing; a run that stopped half way resumes. The FIRST backup of each file is kept as `<file>.bak-provider-map`; Python and JSON are
checked before anything is written; the new reader is asked three questions of the INSTALLED registry before any caller is switched.

Usage:  python3 provider-map-s01-s03.py [--source-dir DIR | --source-tar PATH|-] [--root DIR] [--apply]
        python3 provider-map-s01-s03.py --rollback [--root DIR] [--apply]
  --source-dir  a tree holding devtools-stacks/litellm/ at the commit to install (default: the checkout this script is in)
  --source-tar  the same as a tar, e.g. piped over ssh:  git archive <ref> devtools-stacks/litellm | ssh ... python3 - --source-tar -
  --root        prefix for every live path (a test's scratch tree)
"""
import argparse
import hashlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tarfile
import tempfile
import time

SLUG = "provider-map"
BASE = "46c95f2"
L = "devtools-stacks/litellm/"
PLAN_LOCK = "/run/model-plan.lock"
LOCK_WAIT = float(os.environ.get("PROVIDER_MAP_LOCK_WAIT", "1700"))      # a model-plan run takes up to 1500 s
REGISTRY_BASE = "bc8001f49ce8ebcd85ccd9e5263f80c8"                       # origin/main at BASE; the live one is 1b879a02...

# (repo file, live path, accepted 'from' md5s). `None`: the file is new.
NEW_MODULES = [
    (L + "provider_map.py", "/etc/litellm/provider_map.py", None),
    (L + "providers-registry.json", "/etc/litellm/providers-registry.json",
     ("1b879a027f766a73f5809451df945eb7", REGISTRY_BASE)),
]
CALLERS = [
    (L + "last_chance.py", "/etc/litellm/last_chance.py", ("e439fdc7c4b8a3e574314d32d29321ad",)),
    (L + "latency_plan.py", "/etc/litellm/latency_plan.py", ("4e508b55c92f9e8311b08090cd52dce3",)),
    (L + "local_window.py", "/etc/litellm/local_window.py", ("f3cd404fcc65052bfa6b0e1c27995dec",)),
    (L + "quota_gate.py", "/etc/litellm/quota_gate.py", ("19314bb7c0da3e167c47a04971ce4db2",)),
    (L + "budget_gate.py", "/usr/local/lib/free-llm/budget_gate.py", ("0d40ba39c32f701bd4378dcd13a46086",)),
    (L + "prune_guard.py", "/usr/local/lib/free-llm/prune_guard.py", ("ec4015a9fcd808a0791d31580ffd4a50",)),
    (L + "tool_probe.py", "/usr/local/lib/free-llm/tool_probe.py", ("184a08aa3408b0240f92730ebd61cc60",)),
    (L + "model-plan", "/usr/local/bin/model-plan", ("abab7de042a0f53d1f981c73add3d608",)),
    (L + "model-daily-cap", "/usr/local/bin/model-daily-cap", ("8e2f902e0b3e119675f91b21c955f088",)),
    (L + "model-usage-json", "/usr/local/bin/model-usage-json", ("765b01422a6004c1854cc3aa7f13f2c0",)),
    (L + "provider-state", "/usr/local/bin/provider-state", ("a8b8f112334c604c0568cc73cdd63cbc",)),
    (L + "last-chance-scrub", "/usr/local/bin/last-chance-scrub", ("4f88efc81bbe289d1fdcd2b722e74736",)),
    (L + "model-context-bench", "/usr/local/bin/model-context-bench", ("0f71a2610f0d5f46c24551a58c6c86c4",)),
    (L + "chain-audit", "/usr/local/bin/chain-audit", ("3a3411efa939041d073f0476c55e9d7d",)),
    (L + "policy-drift", "/usr/local/bin/policy-drift", ("280c561b1270829ab5f8ae2d4a47a256",)),
    (L + "model-watch", "/usr/local/bin/model-watch", ("6b497b067555836e7d79f084c54cf46c",)),
    (L + "model-guard", "/usr/local/bin/model-guard", ("c2846f593148048c40ec1aea4040acf0",)),
    (L + "model-refusals", "/usr/local/bin/model-refusals", ("ef696afbc3ace3d05d8d45b8a13c3531",)),
    (L + "model-autoroute", "/usr/local/bin/model-autoroute", ("9e08f878ebda6bf67ae6aa6b7fd79a78",)),
    (L + "model-widen", "/usr/local/bin/model-widen", ("ec25394559e6f9d54c45ffb737fcbc6d",)),
    (L + "model-repair", "/usr/local/bin/model-repair", ("012ca52ce5c31142ca797602ea62207b",)),
]
ORDER = NEW_MODULES + CALLERS

STEPS = """
Installed (under /run/model-plan.lock). Nothing is restarted yet. As root on the gateway:
  1. litellm-reload --why "provider_map: one reader of the registry"             # quota_gate and local_window are gateway callbacks
  2. journalctl -u litellm --since "-3min" --no-pager | grep -E "quota_gate|local_window|provider_map|Traceback|ERROR" | tail
       want: no traceback and no RegistryError; the proxy is up
  3. curl -s -o /dev/null -w "%{http_code}\\n" http://127.0.0.1:4000/health/liveliness      # 200
  4. model-plan --check          # exit 0: the planner reads the registry through provider_map and every tier still has a head
     model-plan --apply          # writes only /etc/litellm/config.yaml.proposed; `diff /etc/litellm/config.yaml /etc/litellm/config.yaml.proposed`
                                 # shows what the next planner run would change - the install itself changes none of it
     provider-state --print | head -5 ; policy-drift ; chain-audit | tail -3      # run, and answer as before
  5. md5sum parity: compare each file with `git show <ref>:devtools-stacks/litellm/<file>` (the table above lists the live md5s)
  6. a second `python3 provider-map-s01-s03.py --apply` prints "already installed" for every file.
Also on 109 (the dispatch host; not this script): install provider_map.py to /usr/local/lib/free-llm/ and devtools-stacks/host-scripts/rig-autodispatch
to /usr/local/bin/ (its budget gate reads the registry the mirror carries).
Rollback:  python3 provider-map-s01-s03.py --rollback --apply   then the same litellm-reload.
"""
ROLLBACK_STEPS = """
Rolled back (callers first, then the registry, then provider_map.py). Next, as root on the gateway:
  litellm-reload --why "rollback provider_map"
"""


def md5_bytes(data):
    return hashlib.md5(data).hexdigest()


def md5_of(path):
    with io.open(path, "rb") as handle:
        return md5_bytes(handle.read())


def check_source(repo, data):
    """Refuse a source that does not parse: nothing is written from a broken file."""
    if repo.endswith(".json"):
        json.loads(data.decode("utf-8"))
    else:
        compile(data.decode("utf-8"), repo, "exec")


def write(real, data, mode):
    """Write `data` at `real` in one step, after keeping the FIRST backup of what was there."""
    os.makedirs(os.path.dirname(real), exist_ok=True)
    if os.path.exists(real):
        backup = real + ".bak-" + SLUG
        if not os.path.exists(backup):
            shutil.copy2(real, backup)
        mode = os.stat(real).st_mode & 0o7777
    tmp = real + ".tmp-" + SLUG
    with io.open(tmp, "wb") as handle:
        handle.write(data)
    os.chmod(tmp, mode)
    os.replace(tmp, real)


def hold_the_plan_lock(root):
    """The planner's own lock, held until this process ends. Exits with nothing written after LOCK_WAIT."""
    import fcntl
    path = root + PLAN_LOCK
    os.makedirs(os.path.dirname(path), exist_ok=True)
    handle = io.open(path, "w")
    waited = 0.0
    while True:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return handle
        except OSError:
            if waited >= LOCK_WAIT:
                sys.exit("%s is held by a running model-plan (it takes up to 25 minutes): nothing was written; try again" % path)
            if not waited:
                print("waiting for %s (a model-plan run holds it) ..." % path)
            time.sleep(1.0)
            waited += 1.0


def ask_the_reader(module_path, registry_path):
    """The new reader, asked three questions of the INSTALLED registry before any caller is switched to it."""
    old = os.environ.get("LITELLM_REGISTRY")
    os.environ["LITELLM_REGISTRY"] = registry_path
    try:
        spec = importlib.util.spec_from_file_location("provider_map_installed", module_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.load()
        answers = (module.basket_of("nvidia_nim/x"), module.is_local("ollama_chat/x"), module.prefix_of("openrouter-free"))
    finally:
        if old is None:
            os.environ.pop("LITELLM_REGISTRY", None)
        else:
            os.environ["LITELLM_REGISTRY"] = old
    if answers != ("nim", True, "openrouter"):
        sys.exit("provider_map answers %r from the installed registry, not ('nim', True, 'openrouter'): callers were NOT switched; "
                 "--rollback --apply undoes the two new files" % (answers,))
    print("provider_map answers from the installed registry: %s" % (answers,))


def source_tree(args):
    if args.source_tar:
        scratch = tempfile.mkdtemp(prefix="provider-map-src-")
        raw = sys.stdin.buffer if args.source_tar == "-" else io.open(args.source_tar, "rb")
        with tarfile.open(fileobj=raw, mode="r|*") as archive:
            try:
                archive.extractall(scratch, filter="data")           # Python 3.12+: no absolute paths, no links out
            except TypeError:
                archive.extractall(scratch)
        return scratch
    return args.source_dir or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def rollback(root, apply):
    for repo, live, _from in reversed(ORDER):
        real = root + live
        backup = real + ".bak-" + SLUG
        if os.path.exists(backup):
            what = "restore the backup"
        elif _from is None:
            what = "remove the new file"
        else:
            what = "no backup: nothing to undo"
        print("%s: %s" % (real, what if apply else "would " + what))
        if apply:
            if os.path.exists(backup):
                shutil.copy2(backup, real)
            elif _from is None and os.path.exists(real):
                os.remove(real)
    print(ROLLBACK_STEPS if apply else "\n(nothing was changed: add --apply)")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="")
    ap.add_argument("--source-dir", default="")
    ap.add_argument("--source-tar", default="")
    ap.add_argument("--apply", action="store_true", help="write (without it: only say what would happen)")
    ap.add_argument("--rollback", action="store_true", help="undo this install (with --apply)")
    args = ap.parse_args(argv)
    root = args.root
    lock = hold_the_plan_lock(root) if args.apply else None          # noqa: F841 - held until this process ends
    if args.rollback:
        return rollback(root, args.apply)
    source = source_tree(args)
    plan, refused = [], []
    for repo, live, accepted in ORDER:
        real = root + live
        src_path = os.path.join(source, *repo.split("/"))
        if not os.path.exists(src_path):
            sys.exit("%s is not in the source tree %s" % (repo, source))
        data = io.open(src_path, "rb").read()
        check_source(repo, data)
        want = md5_bytes(data)
        if not os.path.exists(real):
            if accepted is not None:
                sys.exit("%s does not exist - this is not the gateway this change was written for" % real)
            have = None
        else:
            have = md5_of(real)
        if have == want:
            state = "done"
        elif have is None or accepted is None or have in accepted:
            state = "todo"
        else:
            state = "drifted"
            refused.append("%s (md5 %s: neither %s nor the one to install)" % (real, have, "/".join(a[:8] for a in (accepted or ()))))
        print("%s: md5 %s -> %s  %s" % (real, have or "(new)", want, {"done": "already installed", "todo": "to install",
                                                                      "drifted": "DRIFTED"}[state]))
        plan.append((repo, real, data, state))
    if refused:
        sys.exit("refusing to install, nothing written - the live file is not what this change was written against "
                 "(origin/main at %s):\n  %s" % (BASE, "\n  ".join(refused)))
    if all(state == "done" for _r, _p, _d, state in plan):
        print("\nalready installed")
        return 0
    if not args.apply:
        print("\n(nothing was written: add --apply)")
        return 0
    asked = False
    for repo, real, data, state in plan:
        if repo in [r for r, _l, _a in CALLERS] and not asked:      # the new modules are in: ask the reader before any caller
            ask_the_reader(root + "/etc/litellm/provider_map.py", root + "/etc/litellm/providers-registry.json")
            asked = True
        if state == "done":
            continue
        write(real, data, 0o644)
        print("%s: written (first backup %s.bak-%s)" % (real, real, SLUG))
    print(STEPS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
