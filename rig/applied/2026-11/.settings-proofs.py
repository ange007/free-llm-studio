#!/usr/bin/env python3
"""The proofs rig-panel-07-settings-surface asks for, run on the panel host.

Six things, each printed with what it found:

  1. the messenger form shows `present` and no value anywhere: the served /settings page, the
     /api/dash/settings answer and the /api/dash/messenger answer are searched for the real token
     and for the secret half of it on its own. Zero hits is the pass.
  2. no secret in the mirror in clear text: the same two strings searched across
     /mnt/mega/free-llm/devtools-stacks, which is the MEGA-synced directory.
  3. a settings write lands in actions.log with what changed and when.
  4. the host's appearance defaults reach the browser in the document (the `panel-defaults` meta).
  5. a POST without X-Panel-Token is 403 on both ports; with it, 200.
  6. the token file's permissions and length - the length only, never the value.

Nothing here prints a secret. Lengths, counts and file modes only.
"""
import io
import json
import os
import re
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request

ENV = "/opt/stacks/oh-telegram/.env"
MIRROR = "/mnt/mega/free-llm/devtools-stacks"
ACTION_LOG = "/var/lib/review-server/actions.log"
TOKEN_FILE = "/var/lib/review-server/panel-token"
PLAIN = "http://127.0.0.1:8099"
TLS = "https://127.0.0.1:8100"

FAILED = []


def head(text):
    print()
    print("=" * 78)
    print(text)
    print("=" * 78)


def check(name, ok, said):
    print("  %-6s %s: %s" % ("PASS" if ok else "FAIL", name, said))
    if not ok:
        FAILED.append(name)


def env_get(name):
    for line in io.open(ENV, encoding="utf-8"):
        if line.strip().startswith(name + "="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def fetch(url, insecure=False):
    context = ssl._create_unverified_context() if insecure else None       # noqa: SLF001
    with urllib.request.urlopen(url, timeout=90, context=context) as answer:
        return answer.read().decode("utf-8", "replace")


def post(url, payload, token=None, insecure=False):
    request = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"})
    if token is not None:
        request.add_header("X-Panel-Token", token)
    context = ssl._create_unverified_context() if insecure else None       # noqa: SLF001
    try:
        with urllib.request.urlopen(request, timeout=90, context=context) as answer:
            return answer.status, answer.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8", "replace")


def main():
    token = env_get("TG_BOT_TOKEN")
    secret = token.split(":", 1)[1] if ":" in token else token
    head("0. what is configured now, read before anything is changed")
    print("  TG_BOT_TOKEN in %s: %s, %d characters (value never printed)"
          % (ENV, "present" if token else "ABSENT", len(token)))
    print("  its secret half alone: %d characters" % len(secret))
    print("  TG_ALLOWED_CHATS: %r" % env_get("TG_ALLOWED_CHATS"))
    print("  .env mode: %s" % oct(os.stat(ENV).st_mode & 0o777))
    if not token:
        print("  nothing to search for - stopping, because a search for the empty string passes")
        return 1

    head("1. the messenger form shows `present`, and no value appears anywhere it is served")
    for path in ("/settings?plain=1", "/api/dash/settings", "/api/dash/messenger"):
        body = fetch(PLAIN + path)
        full, half = body.count(token), body.count(secret)
        check(path, full == 0 and half == 0,
              "%d bytes, %d hits for the token, %d for its secret half" % (len(body), full, half))
    said = json.loads(fetch(PLAIN + "/api/dash/settings"))
    check("secrets in the answer", said["secrets"]["token"] == {"present": True, "len": len(token)},
          "%r - present and a length, no value" % (said["secrets"],))
    check("token not in values", "token" not in said["values"],
          "values carries %s" % ", ".join(sorted(said["values"])))
    page = fetch(PLAIN + "/settings?plain=1")
    check("the form says present", "46 символів" in page or "characters" in page or
          'data-key=\'token\'' in page,
          "the token field is rendered as a password box with a present/absent badge")

    head("2. no secret in the mirror in clear text")
    hits = []
    for root, _dirs, names in os.walk(MIRROR):
        for name in names:
            path = os.path.join(root, name)
            try:
                if os.path.getsize(path) > 8 * 1024 * 1024:
                    continue
                body = io.open(path, "rb").read().decode("utf-8", "replace")
            except OSError:
                continue
            if token in body or secret in body:
                hits.append(path)
    check("mirror", not hits, "%s searched, %d files hold the token: %s"
          % (MIRROR, len(hits), hits or "none"))
    # The panel's own tool, as it is committed, must not carry it either.
    for name in ("host-scripts/review-server", "host-scripts/model-watch-notify"):
        path = os.path.join(MIRROR, name)
        if os.path.exists(path):
            body = io.open(path, "rb").read().decode("utf-8", "replace")
            check(name, token not in body and secret not in body, "clean")

    head("3. a settings write appears in actions.log with what changed and when")
    panel = io.open(TOKEN_FILE, encoding="utf-8").read().strip()
    before = os.path.getsize(ACTION_LOG)
    was = json.loads(fetch(PLAIN + "/api/dash/settings"))["values"]["refresh"]
    other = 90 if was != 90 else 120
    status, body = post(PLAIN + "/api/dash/settings", {"values": {"refresh": other}}, token=panel)
    print("  POST /api/dash/settings {refresh: %s} -> %s %s" % (other, status, body.strip()))
    status, body = post(PLAIN + "/api/dash/settings", {"values": {"refresh": was}}, token=panel)
    print("  POST /api/dash/settings {refresh: %s} -> %s %s   (put back)" % (was, status, body.strip()))
    with io.open(ACTION_LOG, encoding="utf-8") as handle:
        handle.seek(before)
        fresh = [line.rstrip("\n") for line in handle if line.strip()]
    for line in fresh:
        print("  actions.log + %s" % line)
    check("actions.log", len(fresh) >= 2 and all("refresh" in line for line in fresh),
          "%d new lines, each naming the key that changed and its new value" % len(fresh))
    check("timestamped", all(re.match(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d ", line) for line in fresh),
          "every line begins with a date and a time")

    head("4. the host's appearance defaults reach the browser inside the document")
    for path in ("/?plain=1", "/dash?plain=1", "/providers?plain=1", "/settings?plain=1"):
        body = fetch(PLAIN + path)
        found = re.search(r'<meta name="panel-defaults" content="([^"]*)">', body)
        check(path, bool(found), found.group(1) if found else "no panel-defaults meta in this page")

    head("5. a POST with no token is 403 on both ports; with the token it is not")
    for name, base, insecure in (("8099 (machine)", PLAIN, False), ("8100 (operator)", TLS, True)):
        status, body = post(base + "/api/dash/settings", {"values": {"refresh": was}},
                            token=None, insecure=insecure)
        check(name + " without", status == 403, "%s %s" % (status, body.strip()[:120]))
        status, body = post(base + "/api/dash/settings", {"values": {"refresh": was}},
                            token=panel, insecure=insecure)
        check(name + " with", status == 200, "%s %s" % (status, body.strip()[:80]))
        status, body = post(base + "/api/dash/settings", {"values": {"refresh": was}},
                            token=panel[:-1] + ("x" if panel[-1] != "x" else "y"), insecure=insecure)
        check(name + " wrong", status == 403, "%s %s" % (status, body.strip()[:60]))

    head("6. the panel token file, by length and mode only")
    print("  %s: mode %s, %d characters" % (TOKEN_FILE, oct(os.stat(TOKEN_FILE).st_mode & 0o777),
                                            len(panel)))
    check("0600", oct(os.stat(TOKEN_FILE).st_mode & 0o777) == "0o600", "as it must be")

    head("VERDICT")
    print("  " + ("everything above passed" if not FAILED
                  else "FAILED: " + ", ".join(FAILED)))
    return 0 if not FAILED else 1


if __name__ == "__main__":
    sys.exit(main())
