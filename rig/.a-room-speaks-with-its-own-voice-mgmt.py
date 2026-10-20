#!/usr/bin/env python3
"""Mint (once) the restricted management key the dispatcher needs, on the gateway, and print only its
alias and what it is allowed to do.

The problem this solves. `/key/generate` is a management route, and the only key on this rig that can
call one is the master — which stays on the gateway by a rule the session record and the panel's own
code both state:

    review-server.dash_usage: "Not read live: `/spend/logs` needs the gateway's master key, and that
                               key stays on the gateway."

The dispatcher runs on LXC 109. Carrying the master there to mint room keys would trade an accounting
problem for a credential problem. So the gateway mints one virtual key whose `user_id` is a
`proxy_admin` user and whose `allowed_routes` is exactly six routes. Measured on this gateway before
writing it (LiteLLM 1.99.0):

    mgmt key mints a room key            -> 200  alias=… budget=2.0 rpm=60
    mgmt key lists room keys             -> 200  spend + metadata present
    mgmt key revokes by alias            -> 200  {"deleted_keys": [...]}
    mgmt key tries /chat/completions     -> 403  Virtual key is not allowed to call this route.
                                                 Only allowed to call routes: [...]
    mgmt key tries /model/new            -> 403  (same shape)

`allowed_routes` is enforced for every role, admin included — `route_checks.py`'s
`is_virtual_key_allowed_to_call_route` is documented "Applies to all Roles" and is called before the
role check — so this is a real boundary and not a label.

The master key is read from `/etc/litellm/.env` at call time, used, and never written, echoed or
kept. `LITELLM_MASTER_KEY` and `LITELLM_KEY` are not touched: this is additive, and the rotation
`keys.md` owes is a different, deferred decision.

Idempotent: if the alias already exists the key is not re-minted (a `/key/generate` with a used alias
is refused `400` by the gateway anyway) and the token file is left alone. `--rotate` replaces it.
"""
import argparse
import io
import json
import os
import sys
import urllib.error
import urllib.request

MARKER = "a-room-speaks-with-its-own-voice"
BASE = "http://127.0.0.1:4000"
ENV = "/etc/litellm/.env"
ALIAS = "rig-room-keys"
USER = "rig-room-keys"
ROUTES = ["/key/generate", "/key/delete", "/key/list", "/key/info", "/key/update",
          # What a room cost and how often it was refused, per key: spend, prompt/completion tokens,
          # `successful_requests` and `failed_requests` in one answer. `/key/spend/report` and
          # `/global/spend/report` would have been the obvious routes and both are Enterprise-gated on
          # this licence - measured: `403 /spend/report endpoint You must be a LiteLLM Enterprise
          # user to use this feature`. This one is not.
          "/user/daily/activity",
          # Kept for a plain row count with an explicit `status_filter`, which the activity route
          # does not offer.
          "/spend/logs/v2"]
# Where the gateway parks it for the carry. 0600, and /etc/litellm is not in any mirror.
OUT = "/etc/litellm/room-keys.token"


def master():
    """The master key, read at call time. Never printed, never stored anywhere by this script."""
    for line in io.open(ENV, encoding="utf-8", errors="replace"):
        if line.startswith("LITELLM_MASTER_KEY="):
            got = line.split("=", 1)[1].strip().strip('"').strip("'")
            if got:
                return got
    raise SystemExit("no LITELLM_MASTER_KEY in %s" % ENV)


def call(path, key, body=None, method=None, timeout=45):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(
        BASE + path, data=data, method=method or ("POST" if data else "GET"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
            return response.status, (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as error:
        return error.code, error.read()[:400].decode("utf-8", "replace")
    except Exception as error:                                     # noqa: BLE001
        return 0, str(error)[:200]


def existing(key):
    """The management key's row, or None. Asked by alias so no value is needed to find it."""
    status, got = call("/key/list?return_full_object=true&size=100&key_alias=" + ALIAS, key)
    if status != 200 or not isinstance(got, dict):
        return None
    for row in got.get("keys") or []:
        if isinstance(row, dict) and str(row.get("key_alias") or "") == ALIAS:
            return row
    return None


def write_token(value):
    """0600 before a byte is written: a token that is briefly world-readable is a leaked token."""
    tmp = OUT + ".tmp-" + MARKER
    handle = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with io.open(handle, "w", encoding="utf-8") as out:
        out.write(value + "\n")
        out.flush()
        os.fsync(out.fileno())
    os.replace(tmp, OUT)
    os.chmod(OUT, 0o600)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rotate", action="store_true",
                        help="revoke the current management key and mint a new one")
    parser.add_argument("--check", action="store_true", help="report, change nothing")
    args = parser.parse_args()

    key = master()

    row = existing(key)
    if args.check:
        print("alias %s: %s" % (ALIAS, "present" if row else "absent"))
        if row:
            print("  allowed_routes: %s" % json.dumps(row.get("allowed_routes")))
            print("  user_id: %s   spend: %s" % (row.get("user_id"), row.get("spend")))
        print("token file %s: %s" % (OUT, "present" if os.path.exists(OUT) else "absent"))
        return 0

    if row and not args.rotate:
        print("alias %s already exists - nothing minted" % ALIAS)
        # The route list may have grown since the key was minted. Narrowing or widening it must not
        # need a rotation: a rotation means writing the value somewhere again, and the fewer times a
        # credential is written the better.
        if sorted(row.get("allowed_routes") or []) != sorted(ROUTES):
            status, got = call("/key/update", key, {"key_alias": ALIAS, "allowed_routes": ROUTES})
            print("  allowed_routes brought up to date -> %s %s"
                  % (status, json.dumps((got or {}).get("allowed_routes")
                                        if isinstance(got, dict) else got)[:200]))
        print("  allowed_routes: %s" % json.dumps(ROUTES))
        if not os.path.exists(OUT):
            print("  [!!] %s is missing and the value of an existing key cannot be read back."
                  % OUT)
            print("       Re-run with --rotate to replace the key and write the file.")
            return 2
        print("  token file present, mode %s" % oct(os.stat(OUT).st_mode & 0o777))
        return 0

    if row and args.rotate:
        status, got = call("/key/delete", key, {"key_aliases": [ALIAS]})
        print("rotate: revoked the old key -> %s %s" % (status, json.dumps(got)[:160]))

    # A `proxy_admin` user is what lets a virtual key through the management gate at all
    # (`auth_checks._is_user_proxy_admin`); `allowed_routes` is what then narrows it back down to six.
    status, got = call("/user/new", key, {"user_id": USER, "user_role": "proxy_admin",
                                          "auto_create_key": False})
    if status == 200:
        print("user %s: created with user_role proxy_admin" % USER)
    else:
        # Already there is the normal case on a second run.
        print("user %s: %s (taken as already present)" % (USER, str(got)[:120]))

    status, got = call("/key/generate", key, {
        "key_alias": ALIAS,
        "user_id": USER,
        "allowed_routes": ROUTES,
        # No model access at all: this key is not for asking a model anything, and the 403 above is
        # the proof rather than the intention.
        "models": [],
        "metadata": {"purpose": "mint and revoke one gateway key per dispatched room",
                     "installed_by": MARKER},
    })
    if status != 200 or not isinstance(got, dict) or not got.get("key"):
        print("FAILED to mint %s -> %s %s" % (ALIAS, status, str(got)[:300]))
        return 1
    write_token(str(got["key"]))
    print("minted %s" % ALIAS)
    print("  allowed_routes: %s" % json.dumps(ROUTES))
    print("  written to %s, mode %s, %d bytes"
          % (OUT, oct(os.stat(OUT).st_mode & 0o777), os.path.getsize(OUT)))

    # And prove the boundary from here, so nobody has to take it on trust.
    value = io.open(OUT, encoding="utf-8").read().strip()
    status, got = call("/chat/completions", value,
                       {"model": "code", "messages": [{"role": "user", "content": "hi"}],
                        "max_tokens": 1})
    print("  proof: the new key on /chat/completions -> %s %s" % (status, str(got)[:200]))
    status, got = call("/key/list?size=1", value)
    print("  proof: the new key on /key/list -> %s (%s)"
          % (status, "answered" if status == 200 else str(got)[:160]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
