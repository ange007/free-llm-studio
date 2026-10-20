#!/usr/bin/env python3
"""A restart that repairs a broken proxy is never deferred, and reviewer rooms count as rooms.

Two defects in the deferral I added to `litellm-reload` earlier on 2026-09-21, both measured the same
evening by tracing why two reviewer rooms died:

**1. The deferral held a repair for 63 minutes.** `model-repair` wrote a repaired `config.yaml` at
19:34:31 and 19:37:25 EEST; every `litellm-reload` after it answered `a room is working - deferring the
restart 600s`, and the restart finally landed at 20:38:37 - exactly the `DEFER_MAX_SECONDS = 3600` ceiling
I set. The `review` lane had no deployment in the *running* router that whole time (putting the rows back
in the file does not put them back in the router; that needs the restart), so every call to it answered
`ProxyModelNotFoundError`. The four dead `review` calls in `LiteLLM_SpendLogs`, 16:55:05-17:25:38 UTC, sit
inside that window.

    Deferring a restart that fixes something currently broken is backwards: the wait is spent *in* the
    broken state. The deferral was written for routine churn - a daily cap pruning one model - and it
    cannot tell that from a repair.

**2. The predicate missed the rooms that were dying.** `a_room_is_working()` matched
`user_api_key_alias LIKE 'room-%'`. Panel-dispatched rooms carry exactly that; the bridge's own rooms -
reviewers among them - carry `oh-telegram-*`. So the deferral protected the panel's rooms and was blind to
the reviewers, while it was the reviewers that the withheld restart was killing.

The fix, both self-contained in `litellm-reload` (no caller has to pass anything new):

  * before deferring, ask the *running* proxy whether every lane the config file names is actually served.
    A lane in the file and missing from `/v1/models` means the router is stale or broken - restart now and
    say so. This is the condition that matters, and it is checked directly rather than inferred from the
    reason text a caller happened to pass.
  * count `oh-telegram%` aliases as a working room alongside `room-%`.

Idempotent: a no-op once the marker is present.
"""
import ast
import os
import subprocess
import sys

HOST = "root@192.168.1.162"
IDENTITY = os.path.expanduser("~/.ssh/id_ed25519")
LOCAL = "/home/ange007/Domains/free-llm/devtools-stacks/litellm/litellm-reload"
REMOTE = "/usr/local/bin/litellm-reload"
BAK = REMOTE + ".bak-deferring-a-repair-is-backwards"
MARKER = "def lanes_missing_from_router("

OLD_PREDICATE = '''           "AND coalesce(nullif(metadata->>'user_api_key_alias',''),'') LIKE 'room-%%'"'''
NEW_PREDICATE = '''           # `room-%` is a panel-dispatched room; `oh-telegram%` is one the bridge opened, reviewers
           # among them. Measured 2026-09-21: matching only the first deferred restarts *for* panel rooms
           # while the reviewers a withheld restart was killing went uncounted.
           "AND (coalesce(nullif(metadata->>'user_api_key_alias',''),'') LIKE 'room-%%' "
           "  OR coalesce(nullif(metadata->>'user_api_key_alias',''),'') LIKE 'oh-telegram%%')"'''

HELPER = '''
# The lanes a room can be dispatched onto. A config that names one and a router that does not serve it is
# the state this whole check exists to catch.
LANES = tuple(w for w in os.environ.get(
    "RELOAD_LANES", "code:review:reasoning:plan:fast:bulk").split(":") if w)


def lanes_missing_from_router():
    """Lanes the config file names but the *running* proxy does not serve. Empty when all is well.

    Measured 2026-09-21: `model-repair` wrote a config that restored `review` at 19:34, and the running
    router went on answering `ProxyModelNotFoundError: model=review` until the restart an hour later -
    writing the rows back into the file does not put them back into the router. So "is the proxy currently
    broken" cannot be read off the file; it has to be asked of the proxy.

    Unknown counts as *not* missing: if the proxy cannot be reached or the file cannot be read, this must
    not be the thing that forces a restart - `ready()` and the ordinary path already handle a proxy that
    is down.
    """
    try:
        with io.open(CONFIG, encoding="utf-8") as fh:
            named = {str(row.get("model_name") or "")
                     for row in ((yaml.safe_load(fh) or {}).get("model_list") or [])}
    except Exception:                                              # noqa: BLE001
        return []
    wanted = [lane for lane in LANES if lane in named]
    if not wanted:
        return []
    try:
        request = urllib.request.Request("http://127.0.0.1:4000/v1/models")
        with urllib.request.urlopen(request, timeout=10) as answer:
            served = {str(m.get("id") or "") for m in (json.load(answer).get("data") or [])}
    except Exception:                                              # noqa: BLE001
        return []
    if not served:
        return []
    return [lane for lane in wanted if lane not in served]

'''

OLD_DEFER = '''    waited = time.time() - float(state.get("deferred_since") or 0)
    if a_room_is_working() and (not state.get("deferred_since") or waited < DEFER_MAX_SECONDS):'''
NEW_DEFER = '''    waited = time.time() - float(state.get("deferred_since") or 0)
    # A repair is never deferred: the wait would be spent inside the fault it is fixing. Measured
    # 2026-09-21 - a repaired config sat unapplied for 63 minutes while every call to the `review` lane
    # died, because the deferral could not tell a repair from routine churn.
    broken = lanes_missing_from_router()
    if broken:
        print("not deferring: the running proxy serves no %s - restarting now to apply the repair"
              % ", ".join(broken))
    if not broken and a_room_is_working() and (not state.get("deferred_since") or waited < DEFER_MAX_SECONDS):'''


def main():
    src = open(LOCAL, encoding="utf-8").read()
    if MARKER in src:
        print("local source already patched")
    else:
        for name, chunk in (("predicate", OLD_PREDICATE), ("defer gate", OLD_DEFER)):
            if src.count(chunk) != 1:
                print("the %s is not where it was expected (%d matches) - aborting"
                      % (name, src.count(chunk)), file=sys.stderr)
                return 1
        anchor = "\ndef a_room_is_working():"
        if anchor not in src:
            print("a_room_is_working anchor missing - aborting", file=sys.stderr)
            return 1
        src = src.replace(anchor, "\n" + HELPER + "\ndef a_room_is_working():", 1)
        src = src.replace(OLD_PREDICATE, NEW_PREDICATE, 1)
        src = src.replace(OLD_DEFER, NEW_DEFER, 1)
        if "import yaml" not in src:
            src = src.replace("import urllib.request", "import urllib.request\nimport yaml", 1)
        ast.parse(src)
        open(LOCAL, "w", encoding="utf-8").write(src)
        print("local source patched")

    ast.parse(open(LOCAL, encoding="utf-8").read())

    def ssh(cmd):
        return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                               "-i", IDENTITY, HOST, cmd], capture_output=True, text=True, timeout=120)

    live = ssh("grep -c '%s' %s || true" % (MARKER, REMOTE)).stdout.strip()
    if live.isdigit() and int(live) > 0:
        print("already installed live, nothing to do")
        return 0

    mode = ssh("stat -c %a " + REMOTE)
    if mode.returncode != 0:
        print("could not read the live file: " + mode.stderr, file=sys.stderr)
        return 1
    mode = mode.stdout.strip()

    if ssh("cp -p %s %s" % (REMOTE, BAK)).returncode != 0:
        print("backup failed", file=sys.stderr)
        return 1

    tmp = "/tmp/litellm-reload.deferring-a-repair-is-backwards"
    up = subprocess.run(["scp", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-i", IDENTITY,
                         LOCAL, "%s:%s" % (HOST, tmp)], capture_output=True, text=True, timeout=120)
    if up.returncode != 0:
        print("scp failed: " + up.stderr, file=sys.stderr)
        return 1

    check = "python3 -c " + repr("import ast; ast.parse(open('%s').read())" % tmp)
    install = ssh("%s && chmod %s %s && mv %s %s" % (check, mode, tmp, tmp, REMOTE))
    if install.returncode != 0:
        print("install failed: " + install.stderr, file=sys.stderr)
        return 1

    after = ssh("grep -c '%s' %s || true" % (MARKER, REMOTE)).stdout.strip()
    if not after.isdigit() or int(after) < 1:
        print("post-install verify failed", file=sys.stderr)
        return 1
    in_bak = ssh("grep -c '%s' %s || true" % (MARKER, BAK)).stdout.strip()
    if not in_bak.isdigit() or int(in_bak) != 0:
        print("the backup already carries the change - refusing", file=sys.stderr)
        return 1

    status = ssh("/usr/local/bin/litellm-reload --status")
    print("live --status after install:\\n" + (status.stdout or status.stderr).strip()[:400])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
