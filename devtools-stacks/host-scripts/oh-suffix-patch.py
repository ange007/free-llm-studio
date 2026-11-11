#!/usr/bin/env python3
"""Push the canonical system-message suffix to both backends, idempotently.

The suffix is always-on context: it is charged on every single request, so it holds only rules that
apply to every task, and it must not repeat what `00-defaults` already says (the language rule lived
in three places at once, which is where ~1 200 tokens per request were going). Keeping the text in a
file rather than in whatever the UI last saved is what makes it survive an upgrade — re-run this after
one and both backends are back to the intended value.

Legacy takes POST /api/v1/settings with a *_diff payload; Canvas takes PATCH /api/settings with the
same shape. Neither accepts the GET payload echoed back verbatim.

The file on disk carries a placeholder, `{{DEFAULT_LANG_CLAUSE}}`, instead of a language - see
`render()`, which fills it in from `/etc/rig.conf`'s `DEFAULT_LANG` on every push, empty by default
(`rig-i18n-28`). The disk file itself is never rewritten, so this stays correct across a value the
panel changes later without anyone re-running `oh-provision`.

`--check`: the same comparison, read-only - `[ ? ]` and exit 1 when the stored suffix is not the rendered file (`canvas-apply --check` runs it).
"""
import io
import json
import os
import sys
import urllib.error
import urllib.request

sys.path.insert(0, "/usr/local/lib")
import rigconf                     # /etc/rig.conf: what differs between rigs

SRC = "/etc/openhands/system-suffix.md"

# The one clause that depends on this host, filled in fresh on every push rather than baked in at some
# past provisioning run - see the module docstring. Same shape as `brief_language()` in `review-server`.
SUFFIX_MARK = "{{DEFAULT_LANG_CLAUSE}}"


def default_lang():
    """`DEFAULT_LANG`, environment first, then /etc/rig.conf (`rigconf.get`) - "" if this rig has not named one."""
    return rigconf.get("DEFAULT_LANG", "").strip()


def render(text):
    """Fill in `SUFFIX_MARK`. Empty `DEFAULT_LANG` erases the clause rather than naming nothing."""
    lang = default_lang()
    clause = ""
    if lang:
        clause = (" When the request itself gives no language to go on, this rig's configured default "
                  "is **%s** (`DEFAULT_LANG` in `/etc/rig.conf`, set from the panel; empty mirrors "
                  "only). Reading task files, source or docs in another language does not count as "
                  "being written to in it - only an actual message from a person does." % lang)
    return text.replace(SUFFIX_MARK, clause)


# One backend: the legacy server is gone, and its address here would mean a connection error every
# minute that nobody reads.
BACKENDS = [
    ("canvas", "http://localhost:8000/api/settings", "PATCH"),
]


def req(url, method, body=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method=method,
                               headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=40) as resp:
        raw = resp.read().decode()
    return json.loads(raw) if raw.strip() else {}


def detail(exc):
    if hasattr(exc, "read"):
        try:
            return exc.read().decode()[:300]
        except Exception:
            return ""
    return ""


def main(check=False):
    want = render(open(SRC, encoding="utf-8").read()).strip()
    rc = 0
    for name, url, method in BACKENDS:
        try:
            cur = req(url, "GET")
        except Exception as e:
            print("  [!!] %-6s the GET did not go through: %s" % (name, str(e)[:70]))
            rc = 1
            continue
        agent = (cur.get("agent_settings") or {})
        ctx = dict(agent.get("agent_context") or {})
        have = (ctx.get("system_message_suffix") or "").strip()
        if have == want:
            print("  [ok] %-6s the suffix is already current (%d B)" % (name, len(want)))
            continue
        if check:
            print("  [ ? ] %-6s the stored suffix (%d B) is not %s rendered (%d B)" % (name, len(have), SRC, len(want)))
            rc = 1
            continue
        ctx["system_message_suffix"] = want
        try:
            req(url, method, {"agent_settings_diff": {"agent_context": ctx}})
        except Exception as e:
            print("  [!!] %-6s the %s did not go through: %s %s" % (name, method, str(e)[:60], detail(e)))
            rc = 1
            continue
        after = ((req(url, "GET").get("agent_settings") or {}).get("agent_context") or {})
        got = (after.get("system_message_suffix") or "").strip()
        print("  [->] %-6s %d B -> %d B%s"
              % (name, len(have), len(got), "" if got == want else "  WARNING: did not match"))
        if got != want:
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main(check="--check" in sys.argv[1:]))
